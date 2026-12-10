import asyncio
from pathlib import Path
from threading import Event as ThreadEvent

import httpx
import pytest

from sentinelgate.core.database import get_db
from sentinelgate.core.runtime_metrics import RuntimeMetrics
from sentinelgate.services.observation_artifact import CANDIDATE_SHA256
from sentinelgate.services.routing_observation import MAX_OBSERVATION_CHARS, RoutingObserver

SETTINGS = {
    "mode": "observation_only",
    "artifact_path": str(Path("research/routing/artifacts/phase4br4/candidate.json")),
    "artifact_sha256": CANDIDATE_SHA256,
}
CONTENT = "Which answer fits?\nA. Mercury\nB. Saturn"
HEADER = {"X-SentinelGate-Observation": "mcq-en-v1", "X-No-Cache": "1"}
PAYLOAD = {
    "model": "auto",
    "temperature": 0,
    "messages": [{"role": "user", "content": CONTENT}],
}


def metric(metrics: RuntimeMetrics, event: str, amount: int) -> bool:
    return f'sentinelgate_runtime_events_total{{event="{event}"}} {amount}' in metrics.prometheus()


def test_configuration_failure_is_private_and_defaults_to_disabled(caplog) -> None:
    metrics = RuntimeMetrics()
    assert RoutingObserver.start(None, metrics) is None
    assert RoutingObserver.start({"mode": "active"}, metrics) is None
    assert RoutingObserver.start({**SETTINGS, "artifact_path": "private-path"}, metrics) is None
    assert metric(metrics, "observation_config_error", 1)
    assert metric(metrics, "observation_load_error", 1)
    assert "private-path" not in caplog.text


def test_candidate_never_changes_upstream_or_spend_and_tenant_cannot_observe(test_app) -> None:
    client, app = test_app
    attempts = []

    def upstream(req: httpx.Request) -> httpx.Response:
        attempts.append(req.content)
        return httpx.Response(
            200,
            json={
                "choices": [{"message": {"content": "B."}, "finish_reason": "stop"}],
                "usage": {"prompt_tokens": 10, "completion_tokens": 2},
            },
        )

    app.state.router.client = httpx.AsyncClient(transport=httpx.MockTransport(upstream))
    baseline = client.post("/v1/chat/completions", json=PAYLOAD, headers=HEADER)
    metrics = app.state.runtime_metrics
    assert metric(metrics, "observation_recommendation", 0)
    observer = RoutingObserver.start(SETTINGS, metrics)
    assert observer is not None
    app.state.pipeline.routing_observer = observer
    observed = client.post("/v1/chat/completions", json=PAYLOAD, headers=HEADER)
    assert baseline.status_code == observed.status_code == 200
    assert baseline.headers["X-Model-Used"] == observed.headers["X-Model-Used"]
    assert attempts[0] == attempts[1]
    tenant = client.post("/v1/keys", json={"name": "tenant", "daily_budget_usd": 10}).json()
    tenant_result = client.post(
        "/v1/chat/completions",
        json=PAYLOAD,
        headers={**HEADER, "Authorization": f"Bearer {tenant['key']}"},
    )
    assert tenant_result.status_code == 200
    unfunded = client.post("/v1/keys", json={"name": "unfunded", "daily_budget_usd": 0}).json()
    denied = client.post(
        "/v1/chat/completions",
        json=PAYLOAD,
        headers={**HEADER, "Authorization": f"Bearer {unfunded['key']}"},
    )
    assert denied.status_code == 429
    asyncio.run(observer.close())
    assert len(attempts) == 3
    with get_db(app.state.db_path) as conn:
        rows = conn.execute("SELECT state, charged_ns FROM provider_attempts").fetchall()
    assert len(rows) == 3 and all(row[0] == "settled" for row in rows)
    assert rows[0][1] == rows[1][1] == rows[2][1] > 0
    metrics_text = "\n".join(metrics.prometheus())
    assert CONTENT not in metrics_text and tenant["key"] not in metrics_text
    assert metric(metrics, "observation_recommendation", 1) or metric(
        metrics, "observation_deadline", 1
    )
    assert metric(metrics, "observation_agreed", 0) or metric(metrics, "observation_disagreed", 0)


@pytest.mark.asyncio
async def test_busy_deadline_failure_and_shutdown(monkeypatch) -> None:
    metrics = RuntimeMetrics()
    observer = RoutingObserver.start(SETTINGS, metrics)
    assert observer is not None
    began, release = ThreadEvent(), ThreadEvent()

    def stall(_features):
        began.set()
        assert release.wait(5)
        return 0.0

    monkeypatch.setattr(type(observer.scorer), "score", lambda self, x: stall(x))
    messages = PAYLOAD["messages"]
    observer.offer(messages, {"classification": "simple"})
    assert await asyncio.to_thread(began.wait, 1)
    for _ in range(16):
        observer.offer(messages, {"classification": "simple"})
    assert metric(metrics, "observation_busy", 16)
    # Asynchronous shutdown waits for the one real job without cancelling production requests.
    close = asyncio.create_task(observer.close())
    await asyncio.sleep(0.02)
    assert not close.done()
    release.set()
    await asyncio.wait_for(close, 2)
    assert metric(metrics, "observation_deadline", 1)
    assert metric(metrics, "observation_recommendation", 0)


def test_invalid_input_and_scoring_exception_are_counted(monkeypatch) -> None:
    metrics = RuntimeMetrics()
    observer = RoutingObserver.start(SETTINGS, metrics)
    assert observer is not None
    observer.offer(
        [{"role": "user", "content": "x" * (MAX_OBSERVATION_CHARS + 1)}],
        {"classification": "simple"},
    )
    assert metric(metrics, "observation_unsupported", 1)

    def invalid_score(*_args):
        raise ValueError("sensitive-score-diagnostic")

    monkeypatch.setattr("sentinelgate.services.routing_observation.DEADLINE_SECONDS", 60)
    monkeypatch.setattr(type(observer.scorer), "score", invalid_score)
    observer.offer(PAYLOAD["messages"], {"classification": "simple"})
    # The fixture explicitly drains the only queued work to measure the exception.
    asyncio.run(observer.close())
    assert metric(metrics, "observation_error", 1)
    assert "sensitive-score-diagnostic" not in "\n".join(metrics.prometheus())


def test_stream_observation_waits_for_admitted_stream_and_respects_privacy(test_app) -> None:
    client, app = test_app
    provider_calls = []

    def response(request: httpx.Request) -> httpx.Response:
        provider_calls.append(request.content)
        return httpx.Response(
            200,
            headers={"content-type": "text/event-stream"},
            content=(
                b'data: {"choices":[{"index":0,"delta":{"content":"B"},"finish_reason":null}]}\n\n'
                b'data: {"choices":[{"index":0,"delta":{},"finish_reason":"stop"}],'
                b'"usage":{"prompt_tokens":10,"completion_tokens":2}}\n\ndata: [DONE]\n\n'
            ),
        )

    app.state.router.client = httpx.AsyncClient(transport=httpx.MockTransport(response))
    metrics = app.state.runtime_metrics
    observer = RoutingObserver.start(SETTINGS, metrics)
    assert observer is not None
    app.state.pipeline.routing_observer = observer
    for headers in ({**HEADER, "Cache-Control": "no-store"}, HEADER):
        with client.stream(
            "POST", "/v1/chat/completions", json={**PAYLOAD, "stream": True}, headers=headers
        ) as stream:
            assert stream.status_code == 200
            assert "data: [DONE]" in "".join(stream.iter_text())
    asyncio.run(observer.close())
    assert len(provider_calls) == 2
    assert provider_calls[0] == provider_calls[1]
    assert metric(metrics, "observation_recommendation", 1) or metric(
        metrics, "observation_deadline", 1
    )
    with get_db(app.state.db_path) as conn:
        assert (
            conn.execute(
                "SELECT COUNT(*) FROM provider_attempts WHERE state = 'settled'"
            ).fetchone()[0]
            == 2
        )


def test_gateway_lifespan_owns_the_observer(test_app, monkeypatch) -> None:
    client, app = test_app
    from sentinelgate.services.discovery import ProviderDiscovery

    async def no_discovery():
        return {}

    monkeypatch.setattr(ProviderDiscovery, "discover", no_discovery)
    app.state.config.routing_observation = SETTINGS
    assert app.state.pipeline.routing_observer is None
    with client:
        assert app.state.pipeline.routing_observer is not None
        assert metric(app.state.runtime_metrics, "observation_available_ridge_v1", 1)
    assert app.state.pipeline.routing_observer is None
