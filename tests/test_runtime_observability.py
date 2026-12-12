from __future__ import annotations

import asyncio
import sqlite3
from contextlib import closing

import httpx
import pytest
import respx

from sentinelgate.core.runtime_metrics import Stage
from sentinelgate.services.discovery import ProviderDiscovery
from sentinelgate.services.telemetry_queue import AsyncTelemetryPipeline


@respx.mock
def test_metrics_track_real_cache_and_accounting_boundaries(test_app, monkeypatch):
    client, app = test_app
    respx.post("https://api.openai.com/v1/chat/completions").mock(
        return_value=httpx.Response(
            200,
            json={
                "choices": [
                    {"message": {"role": "assistant", "content": "Shared public fixture."}}
                ],
                "usage": {"prompt_tokens": 5, "completion_tokens": 4, "total_tokens": 9},
            },
        )
    )
    body = {"messages": [{"role": "user", "content": "Private benchmark message."}]}
    first = client.post("/v1/chat/completions", json=body)
    second = client.post("/v1/chat/completions", json=body)
    assert (first.status_code, second.status_code) == (200, 200)
    assert second.headers["x-cache-match"] == "exact"
    metrics = client.get("/metrics").text
    for event in (
        "cache_exact",
        "cache_miss",
        "provider_attempt",
        "budget_reserved",
        "budget_settled",
    ):
        assert f'sentinelgate_runtime_events_total{{event="{event}"}} 1' in metrics
    for stage in ("admission", "completion", "cache_lookup"):
        assert f'sentinelgate_runtime_stage_seconds_count{{stage="{stage}"}} 2' in metrics
    assert "Private benchmark message" not in metrics
    assert "Shared public fixture" not in metrics

    # A broken observation slot must leave the request and durable charges intact.
    monkeypatch.delitem(app.state.runtime_metrics._buckets, Stage.CACHE_LOOKUP)
    assert client.post("/v1/chat/completions", json=body).status_code == 200
    assert "sentinelgate_runtime_observation_errors_total 1" in client.get("/metrics").text


@pytest.mark.asyncio
async def test_failed_telemetry_write_reports_loss_and_releases_queue(tmp_path):
    path = tmp_path / "missing-schema.db"
    pipeline = AsyncTelemetryPipeline(str(path), max_queue_size=1)
    pipeline.start()
    pipeline.enqueue_request("request", "model", "provider", 1, False, 0, 0, 0)
    pipeline.enqueue_request("request-two", "model", "provider", 1, False, 0, 0, 0)
    await pipeline.stop()
    assert pipeline.dropped_items == 1 and pipeline.failed_items == 1
    await asyncio.wait_for(pipeline.queue.join(), timeout=1)


@pytest.mark.asyncio
async def test_startup_cancellation_closes_owned_resources(test_app, monkeypatch):
    _, app = test_app
    started = asyncio.Event()

    async def discover():
        started.set()
        await asyncio.Event().wait()

    monkeypatch.setattr(ProviderDiscovery, "discover", discover)

    async def start():
        async with app.router.lifespan_context(app):
            raise AssertionError("cancelled startup should not yield application")

    task = asyncio.create_task(start())
    await started.wait()
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert app.state.evals.pipeline._worker_task is None
    assert app.state.workers.active == 0
    with pytest.raises(RuntimeError, match="closed"):
        with app.state.cache._connect():
            pass
    with closing(sqlite3.connect(app.state.db_path)) as conn, conn:
        assert conn.execute("SELECT COUNT(*) FROM provider_attempts").fetchone() == (0,)


def test_cache_closes_connection_when_schema_creation_fails(monkeypatch):
    from sentinelgate.services import cache

    class CapturedConnection(sqlite3.Connection):
        pass

    connection = sqlite3.connect(":memory:", factory=CapturedConnection)

    def reject_schema(conn):
        assert conn is connection
        raise sqlite3.OperationalError("fixture schema failure")

    monkeypatch.setattr(cache, "init_cache_schema", reject_schema)
    monkeypatch.setattr(cache.sqlite3, "connect", lambda *args, **kwargs: connection)
    try:
        with pytest.raises(sqlite3.OperationalError, match="fixture schema failure"):
            cache.SemanticCache()
        with pytest.raises(sqlite3.ProgrammingError, match="closed"):
            connection.execute("SELECT 1")
    finally:
        connection.close()


@pytest.mark.asyncio
async def test_stopped_app_is_collectible_with_authenticated_docs(tmp_path, monkeypatch):
    import gc
    import weakref

    from sentinelgate.main import create_app

    admin = "sg_test_application_lifecycle_xn29"
    config = tmp_path / "config.yaml"
    config.write_text("server: {}\n")
    monkeypatch.setenv("SENTINELGATE_CONFIG", str(config))
    monkeypatch.setenv("SENTINELGATE_ADMIN_TOKEN", admin)

    async def no_discovery():
        return {}

    monkeypatch.setattr(ProviderDiscovery, "discover", no_discovery)
    app = create_app(str(config), str(tmp_path / "lifecycle.db"))
    reference = weakref.ref(app)
    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://gateway.test"
        ) as client,
    ):
        for path in ("/openapi.json", "/docs", "/redoc"):
            assert (await client.get(path)).status_code == 401
            response = await client.get(path, headers={"Authorization": f"Bearer {admin}"})
            assert response.status_code == 200
            assert "SentinelGate" in response.text
    del client, app
    gc.collect()
    assert reference() is None
