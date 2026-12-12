from __future__ import annotations

import asyncio
import threading
from concurrent.futures import Future
from types import SimpleNamespace

import httpx
import pytest

from sentinelgate.core import circuit
from sentinelgate.core.circuit import ProviderCircuitBreaker
from sentinelgate.core.config import RuntimeConfig
from sentinelgate.core.database import get_db
from sentinelgate.core.runtime import BoundedWorkers, InferenceAdmission, RuntimeOverloaded
from sentinelgate.services.router.contracts import ProviderUnavailable


@pytest.mark.asyncio
async def test_worker_completion_callback_is_safe_when_submit_finishes_immediately():
    pool = BoundedWorkers(workers=1, capacity=1)
    lock = pool._lock

    class CompletedFuture(Future):
        def add_done_callback(self, callback):
            # Future invokes a callback inline if work completed before registration.
            # Registration must not happen while BoundedWorkers owns this non-reentrant lock.
            assert not lock.locked()
            return super().add_done_callback(callback)

    class ImmediateExecutor:
        def submit(self, _fn, *_args):
            result = CompletedFuture()
            result.set_result("done")
            return result

        def shutdown(self, *, wait, cancel_futures):
            assert wait is True
            assert cancel_futures is True

    pool._pool.shutdown(wait=True, cancel_futures=True)
    pool._pool = ImmediateExecutor()
    assert await pool.run(lambda: "unused") == "done"
    assert pool.active == 0
    await pool.close()


def test_circuit_uses_one_probe_and_ignores_stale_success(monkeypatch):
    clock = SimpleNamespace(now=100.0)
    monkeypatch.setattr(circuit, "time", SimpleNamespace(monotonic=lambda: clock.now))
    breaker = ProviderCircuitBreaker(failure_threshold=1, cooldown_seconds=10)
    first = breaker.begin("provider")
    stale = breaker.begin("provider")
    assert first and stale
    breaker.finish(first, 500)
    breaker.finish(stale, 200)
    assert breaker.filter_available_candidates([("provider", "model")]) == []
    clock.now += 10
    probe = breaker.begin("provider")
    assert probe and probe.probe
    assert breaker.begin("provider") is None
    breaker.finish(probe, None)
    replacement = breaker.begin("provider")
    assert replacement and replacement.probe
    breaker.finish(replacement, 200)
    assert breaker.begin("provider").probe is False


@pytest.mark.asyncio
async def test_cancelled_thread_work_retains_capacity_until_it_really_finishes():
    release = threading.Event()
    entered = asyncio.Event()
    loop = asyncio.get_running_loop()
    pool = BoundedWorkers(workers=1, capacity=1)

    def work():
        loop.call_soon_threadsafe(entered.set)
        release.wait(timeout=2)

    operation = asyncio.create_task(pool.run(work))
    try:
        await asyncio.wait_for(entered.wait(), timeout=2)
        operation.cancel()
        with pytest.raises(asyncio.CancelledError):
            await operation
        assert pool.active == 1
        with pytest.raises(RuntimeOverloaded):
            await pool.run(lambda: None)
    finally:
        release.set()
        await pool.close()
    assert pool.active == 0


@pytest.mark.asyncio
async def test_inference_admission_bounds_active_requests_and_reclaims_slots():
    entered = asyncio.Event()
    release = asyncio.Event()

    async def serve(scope, receive, send):
        entered.set()
        await release.wait()
        await send({"type": "http.response.start", "status": 200, "headers": []})
        await send({"type": "http.response.body", "body": b"ok"})

    app = InferenceAdmission(serve, RuntimeConfig(max_inflight_requests=1))
    async with httpx.AsyncClient(
        base_url="http://gateway.test", transport=httpx.ASGITransport(app=app)
    ) as client:
        pending = asyncio.create_task(client.post("/v1/chat/completions"))
        await asyncio.wait_for(entered.wait(), timeout=2)
        rejected = await client.post("/v1/chat/completions")
        assert rejected.status_code == 503
        assert rejected.headers["Retry-After"] == "1"
        release.set()
        assert (await pending).status_code == 200
        assert (await client.post("/v1/chat/completions")).status_code == 200


def test_unknown_explicit_model_sends_no_provider_request(test_app):
    client, app = test_app

    def unexpected(request):
        pytest.fail("An unconfigured alias reached the provider")

    app.state.router.client = httpx.AsyncClient(transport=httpx.MockTransport(unexpected))
    response = client.post(
        "/v1/chat/completions",
        json={
            "model": "unconfigured-explicit-model",
            "messages": [{"role": "user", "content": "Hi"}],
        },
    )
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "model_not_found"


@pytest.mark.asyncio
async def test_hedges_share_one_attempt_budget(test_app):
    _, app = test_app
    app.state.config.runtime.max_provider_attempts = 1
    observed = []

    async def respond(request):
        observed.append(request.url.host)
        await asyncio.sleep(0.05)
        return httpx.Response(500)

    async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as provider:
        app.state.router.client = provider
        with pytest.raises(ProviderUnavailable):
            await app.state.router.execute_hedged_request(
                {
                    "model": "gpt-4o-mini",
                    "messages": [{"role": "user", "content": "Hi"}],
                },
                hedge_delay_sec=0.001,
            )
    assert observed == ["api.openai.com"]
    with get_db(app.state.db_path) as conn:
        assert [row[0] for row in conn.execute("SELECT state FROM provider_attempts")] == [
            "uncertain"
        ]


@pytest.mark.asyncio
async def test_attempt_timeout_cleans_up_and_retains_uncertain_charge(test_app, monkeypatch):
    from sentinelgate.services.router import failover

    _, app = test_app
    app.state.config.runtime.max_provider_attempts = 1
    app.state.config.runtime.attempt_timeout_seconds = 0.05
    app.state.router.providers["openai"].api_keys = ["synthetic"]
    app.state.router.providers["openai"].models["gpt-4o-mini"].fallbacks = []
    cancelled = asyncio.Event()
    timeout = asyncio.timeout(None)

    def attempt_deadline(delay):
        assert delay == 0.05
        return timeout

    monkeypatch.setattr(failover, "asyncio", SimpleNamespace(timeout=attempt_deadline))

    async def respond(request):
        # Exercise actual cancellation after mock transport starts. SQLite thread
        # scheduling before dispatch is outside this post-dispatch assertion.
        timeout.reschedule(asyncio.get_running_loop().time() + 0.05)
        try:
            await asyncio.Future()
        finally:
            cancelled.set()

    async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as provider:
        app.state.router.client = provider
        async with (
            asyncio.timeout(5),
            httpx.AsyncClient(
                base_url="http://gateway.test", transport=httpx.ASGITransport(app=app)
            ) as client,
        ):
            result = await client.post(
                "/v1/chat/completions",
                headers={
                    "Authorization": "Bearer sg_test_q8Y3KX5g9uT6N4RpE2vL7bM0A1cF",
                },
                json={"model": "gpt-4o-mini", "messages": [{"role": "user", "content": "Hi"}]},
            )
    assert result.status_code == 504
    assert cancelled.is_set()
    with get_db(app.state.db_path) as conn:
        state, reserved, charged = conn.execute(
            "SELECT state, reserved_ns, charged_ns FROM provider_attempts"
        ).fetchone()
    assert state == "uncertain" and charged == reserved > 0


@pytest.mark.asyncio
async def test_lifespan_closes_owned_pool_client_and_cache(test_app, monkeypatch):
    from sentinelgate.services.discovery import ProviderDiscovery

    _, app = test_app

    async def discover():
        return {}

    monkeypatch.setattr(ProviderDiscovery, "discover", discover)
    async with app.router.lifespan_context(app):
        provider = app.state.router.client
        assert not provider.is_closed
    assert provider.is_closed
    with pytest.raises(RuntimeOverloaded):
        await app.state.workers.run(lambda: None)
    with pytest.raises(RuntimeError, match="cache is closed"):
        with app.state.cache._connect():
            pass


@pytest.mark.asyncio
async def test_request_deadline_returns_504_before_commit():
    cancelled = asyncio.Event()

    async def serve(scope, receive, send):
        try:
            await asyncio.Future()
        finally:
            cancelled.set()

    app = InferenceAdmission(serve, RuntimeConfig(request_timeout_seconds=0.02))
    async with httpx.AsyncClient(
        base_url="http://gateway.test", transport=httpx.ASGITransport(app=app)
    ) as client:
        response = await client.post("/v1/messages")
    assert response.status_code == 504
    assert response.json()["type"] == "error"
    assert cancelled.is_set()


@pytest.mark.asyncio
async def test_connection_failure_releases_budget_before_the_next_request(test_app):
    _, app = test_app
    app.state.config.runtime.max_provider_attempts = 1
    app.state.router.providers["openai"].api_keys = ["fixture"]
    app.state.router.providers["openai"].models["gpt-4o-mini"].fallbacks = []
    calls = 0

    async def upstream(request):
        nonlocal calls
        calls += 1
        if calls == 1:
            raise httpx.ConnectError("synthetic connection refused", request=request)
        return httpx.Response(
            200,
            json={
                "choices": [{"message": {"content": "recovered"}, "finish_reason": "stop"}],
                "usage": {"prompt_tokens": 20, "completion_tokens": 10, "total_tokens": 30},
            },
        )

    async with (
        httpx.AsyncClient(transport=httpx.MockTransport(upstream)) as provider,
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="http://gateway.test",
            headers={
                "Authorization": "Bearer sg_test_q8Y3KX5g9uT6N4RpE2vL7bM0A1cF",
                "X-No-Cache": "1",
            },
        ) as gateway,
    ):
        app.state.router.client = provider
        body = {
            "model": "gpt-4o-mini",
            "messages": [{"role": "user", "content": "Recovery fixture."}],
        }
        failed = await gateway.post("/v1/chat/completions", json=body)
        recovered = await gateway.post("/v1/chat/completions", json=body)
    assert failed.status_code == 503
    assert recovered.status_code == 200
    assert recovered.json()["choices"][0]["message"]["content"] == "recovered"
    assert calls == 2
    with get_db(app.state.db_path) as conn:
        rows = conn.execute("SELECT state, charged_ns FROM provider_attempts ORDER BY created_at")
        assert [tuple(row) for row in rows] == [("released", 0), ("settled", 9000)]
    assert app.state.budget.get_today_spend() == (0.000009, 1)


@pytest.mark.asyncio
@pytest.mark.parametrize("stream", [False, True])
async def test_paid_completion_waits_for_validation_worker(test_app, monkeypatch, stream):
    _, app = test_app
    await app.state.workers.close()
    pool = BoundedWorkers(workers=1, capacity=1)
    app.state.workers = app.state.pipeline.workers = pool
    app.state.router.providers["openai"].api_keys = ["fixture"]
    occupied, validating = asyncio.Event(), asyncio.Event()
    release = threading.Event()
    loop = asyncio.get_running_loop()
    holder = None

    def occupy():
        loop.call_soon_threadsafe(occupied.set)
        assert release.wait(timeout=5)

    def track_validation(run):
        async def tracked(fn, *args, **kwargs):
            if fn.__name__ in ("inspect_response", "complete_choices"):
                validating.set()
            return await run(fn, *args, **kwargs)

        return tracked

    monkeypatch.setattr(pool, "run", track_validation(pool.run))
    if hasattr(pool, "run_completion"):
        monkeypatch.setattr(pool, "run_completion", track_validation(pool.run_completion))

    async def upstream(_):
        nonlocal holder
        assert holder is None
        holder = asyncio.create_task(pool.run(occupy))
        await occupied.wait()
        if stream:
            return httpx.Response(
                200,
                text=(
                    'data: {"choices":[{"index":0,"delta":{"content":"verified"}}]}\n\n'
                    'data: {"choices":[{"index":0,"delta":{},"finish_reason":"stop"}],'
                    '"usage":{"prompt_tokens":20,"completion_tokens":10,"total_tokens":30}}\n\n'
                    "data: [DONE]\n\n"
                ),
                headers={"content-type": "text/event-stream"},
            )
        return httpx.Response(
            200,
            json={
                "choices": [{"message": {"content": "verified"}, "finish_reason": "stop"}],
                "usage": {"prompt_tokens": 20, "completion_tokens": 10, "total_tokens": 30},
            },
        )

    try:
        async with (
            httpx.AsyncClient(transport=httpx.MockTransport(upstream)) as provider,
            httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app),
                base_url="http://gateway.test",
                headers={
                    "Authorization": "Bearer sg_test_q8Y3KX5g9uT6N4RpE2vL7bM0A1cF",
                    "X-No-Cache": "1",
                },
            ) as gateway,
        ):
            app.state.router.client = provider
            call = asyncio.create_task(
                gateway.post(
                    "/v1/chat/completions",
                    json={
                        "model": "gpt-4o-mini",
                        "messages": [{"role": "user", "content": "Ordinary request."}],
                        "stream": stream,
                    },
                )
            )
            try:
                await asyncio.wait_for(validating.wait(), timeout=5)
                assert pool.active == 1
            finally:
                release.set()
            result = await asyncio.wait_for(call, timeout=5)
    finally:
        release.set()
        if holder is not None:
            await holder
        await pool.close()
    assert result.status_code == 200
    assert "verified" in result.text
    if stream:
        assert "data: [DONE]" in result.text
    with get_db(app.state.db_path) as conn:
        rows = conn.execute("SELECT state, charged_ns FROM provider_attempts")
        assert [tuple(row) for row in rows] == [("settled", 9000)]


@pytest.mark.asyncio
async def test_cancelled_validation_wait_does_not_submit_or_leak_capacity():
    pool = BoundedWorkers(workers=1, capacity=1)
    entered = asyncio.Event()
    release = threading.Event()
    loop = asyncio.get_running_loop()

    def hold():
        loop.call_soon_threadsafe(entered.set)
        assert release.wait(timeout=5)

    def forbidden():
        pytest.fail("Cancelled waiter submitted work")

    running = asyncio.create_task(pool.run(hold))
    try:
        await asyncio.wait_for(entered.wait(), timeout=5)
        waiting = asyncio.create_task(pool.run_completion(forbidden))
        await asyncio.sleep(0)
        assert not waiting.done()
        with pytest.raises(RuntimeOverloaded):
            await pool.run(forbidden)
        waiting.cancel()
        with pytest.raises(asyncio.CancelledError):
            await waiting
        assert pool.active == 1
    finally:
        release.set()
        await running
        try:
            assert await asyncio.wait_for(pool.run_completion(lambda: "complete"), 5) == "complete"
        finally:
            await pool.close()


@pytest.mark.asyncio
async def test_admitted_authentication_audit_survives_worker_contention(tmp_path, monkeypatch):
    from sentinelgate.core.database import init_db
    from sentinelgate.core.runtime import RequestRuntime, current_runtime
    from sentinelgate.core.security import _emit_audit

    path = str(tmp_path / "audit-contention.db")
    init_db(path)
    pool = BoundedWorkers(workers=1, capacity=1)
    occupied, attempting_audit = asyncio.Event(), asyncio.Event()
    release = threading.Event()
    loop = asyncio.get_running_loop()

    def hold():
        loop.call_soon_threadsafe(occupied.set)
        assert release.wait(timeout=5)

    def track(run):
        async def tracked(fn, *args, **kwargs):
            if fn.__name__ == "record_audit_event":
                attempting_audit.set()
            return await run(fn, *args, **kwargs)

        return tracked

    monkeypatch.setattr(pool, "run", track(pool.run))
    monkeypatch.setattr(pool, "run_completion", track(pool.run_completion))
    context = current_runtime.set(RequestRuntime(RuntimeConfig()))
    blocker = asyncio.create_task(pool.run(hold))
    request = SimpleNamespace(
        app=SimpleNamespace(state=SimpleNamespace(db_path=path, workers=pool))
    )
    try:
        await asyncio.wait_for(occupied.wait(), timeout=5)
        audit = asyncio.create_task(
            _emit_audit(request, "auth.success", "success", "fixture", "test")
        )
        try:
            await asyncio.wait_for(attempting_audit.wait(), timeout=5)
        finally:
            release.set()
        await asyncio.wait_for(audit, timeout=5)
    finally:
        release.set()
        await blocker
        await pool.close()
        current_runtime.reset(context)
    with get_db(path) as conn:
        row = conn.execute("SELECT event_type, principal_id FROM audit_events").fetchone()
        assert row is not None and tuple(row) == ("auth.success", "fixture")
