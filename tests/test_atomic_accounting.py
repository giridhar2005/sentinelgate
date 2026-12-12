from __future__ import annotations

import asyncio
import threading
from concurrent.futures import ThreadPoolExecutor

import httpx
import pytest

from sentinelgate.core.config import TenantBudgetConfig
from sentinelgate.core.database import get_db, init_db
from sentinelgate.services.accounting import AttemptLedger, BillingScope, BudgetAdmissionError
from sentinelgate.services.budget import BudgetManager, VirtualKeyManager
from sentinelgate.services.router.provider_budget import ProviderAttempt, provider_attempt

_COMPLETION = {
    "choices": [{"message": {"content": "OK"}}],
    "usage": {"prompt_tokens": 20, "completion_tokens": 10},
}
_REQUEST = {
    "model": "gpt-4o-mini",
    "max_tokens": 20,
    "messages": [{"role": "user", "content": "Hello"}],
}


def test_concurrent_provider_reservations_and_settlement_are_atomic(tmp_path):
    path = str(tmp_path / "concurrent.db")
    init_db(path)
    budget = BudgetManager(path, daily_limit_usd=0.000001)
    ledger = AttemptLedger(budget, {})

    def reserve(index):
        try:
            return ledger.reserve(BillingScope("system", str(index)), "openai", "fixture", 100)
        except BudgetAdmissionError:
            return None

    with ThreadPoolExecutor(max_workers=12) as threads:
        admitted = [token for token in threads.map(reserve, range(24)) if token]
        assert len(admitted) == 10
        settled = list(
            threads.map(lambda _: ledger.finalize(admitted[0], "settled", 75), range(12))
        )
    assert sum(settled) == 1
    assert budget.get_today_spend() == (0.000000075, 1)


@pytest.mark.asyncio
async def test_repeated_cancellation_drains_durable_admission(tmp_path, monkeypatch):
    path = str(tmp_path / "repeated-admission.db")
    init_db(path)
    ledger = AttemptLedger(BudgetManager(path), {})
    entered, written = asyncio.Event(), asyncio.Event()
    unblock = threading.Event()
    loop = asyncio.get_running_loop()
    original = ledger.reserve

    def reserve(*args):
        loop.call_soon_threadsafe(entered.set)
        assert unblock.wait(timeout=5)
        try:
            return original(*args)
        finally:
            loop.call_soon_threadsafe(written.set)

    monkeypatch.setattr(ledger, "reserve", reserve)

    async def invoke():
        async with provider_attempt(
            ledger,
            BillingScope("system", "repeated-cancel"),
            "openai",
            "fixture",
            "openai",
            "https://provider.example.test",
            _REQUEST,
            _REQUEST,
            {"openai": {"models": {"fixture": {"input_cost_per_m": 1, "output_cost_per_m": 1}}}},
        ):
            pytest.fail("Provider dispatch followed cancelled admission.")

    task = asyncio.create_task(invoke())
    try:
        await asyncio.wait_for(entered.wait(), 5)
        task.cancel()
        await asyncio.sleep(0)
        task.cancel()
        await asyncio.sleep(0)
    finally:
        unblock.set()
    with pytest.raises(asyncio.CancelledError):
        await asyncio.wait_for(task, 5)
    await asyncio.wait_for(written.wait(), 5)
    with get_db(path) as conn:
        row = conn.execute("SELECT state, charged_ns FROM provider_attempts").fetchone()
        assert tuple(row) == ("released", 0)
    assert ledger.budget.get_today_spend() == (0.0, 0)


@pytest.mark.asyncio
async def test_repeated_cancellation_does_not_interrupt_settlement(tmp_path, monkeypatch):
    path = str(tmp_path / "repeated-settlement.db")
    init_db(path)
    ledger = AttemptLedger(BudgetManager(path), {})
    attempt_id = ledger.reserve(BillingScope("system", "settle"), "openai", "fixture", 100)
    attempt = ProviderAttempt(ledger, attempt_id, (1, 1))
    entered, written = asyncio.Event(), asyncio.Event()
    unblock = threading.Event()
    loop = asyncio.get_running_loop()
    original = ledger.finalize

    def finalize(*args):
        loop.call_soon_threadsafe(entered.set)
        assert unblock.wait(timeout=5)
        try:
            return original(*args)
        finally:
            loop.call_soon_threadsafe(written.set)

    monkeypatch.setattr(ledger, "finalize", finalize)
    task = asyncio.create_task(attempt.finish("settled", 75))
    try:
        await asyncio.wait_for(entered.wait(), 5)
        task.cancel()
        await asyncio.sleep(0)
        task.cancel()
        await asyncio.sleep(0)
    finally:
        unblock.set()
    with pytest.raises(asyncio.CancelledError):
        await asyncio.wait_for(task, 5)
    await asyncio.wait_for(written.wait(), 5)
    assert attempt.finished
    assert ledger.budget.get_today_spend() == (0.000000075, 1)


def test_per_key_and_shared_tenant_daily_and_monthly_limits(tmp_path, monkeypatch):
    path = str(tmp_path / "periods.db")
    init_db(path)
    manager = VirtualKeyManager(path)
    shared = {"daily_limit_usd": 0.000000150, "monthly_limit_usd": 0.000000200}
    ledger = AttemptLedger(BudgetManager(path), {"group": TenantBudgetConfig(**shared)})
    date = "2026-02-01"
    monkeypatch.setattr(ledger.budget, "get_today_key", lambda: date)

    def key(name, daily, monthly, group="group"):
        data = manager.create_key(
            name, daily_budget_usd=daily, monthly_budget_usd=monthly, budget_tenant=group
        )
        return BillingScope(data["principal_id"], name)

    a = key("a", 0.000001, 0.000001)
    b = key("b", 0.000001, 0.000001)
    c = key("c", 0.000000100, 0.000000150, group=None)
    first = ledger.reserve(a, "openai", "fixture", 100)
    with pytest.raises(BudgetAdmissionError, match="Daily"):
        ledger.reserve(b, "openai", "fixture", 100)
    assert ledger.finalize(first, "settled", 100)
    with pytest.raises(BudgetAdmissionError, match="Daily"):
        ledger.reserve(c, "openai", "fixture", 101)
    ledger.reserve(c, "openai", "fixture", 100)
    date = "2026-02-02"
    with pytest.raises(BudgetAdmissionError, match="Monthly"):
        ledger.reserve(b, "openai", "fixture", 101)
    with pytest.raises(BudgetAdmissionError, match="Monthly"):
        ledger.reserve(c, "openai", "fixture", 51)
    ledger.reserve(b, "openai", "fixture", 100)
    date = "2026-03-01"
    ledger.reserve(b, "openai", "fixture", 100)


@pytest.mark.parametrize(("rpm", "tpm", "expected"), [(3, 1000, 3), (1000, 12, 6)])
def test_parallel_key_quota_admission_never_overbooks(tmp_path, rpm, tpm, expected):
    path = str(tmp_path / "quota.db")
    init_db(path)
    manager = VirtualKeyManager(path)
    key = manager.create_key("quota", rate_limit_rpm=rpm, rate_limit_tpm=tpm)

    def request(_):
        _, denied, _ = manager.admit_key(key["key_hash"], 2, window_minute=123)
        return denied is None

    with ThreadPoolExecutor(max_workers=12) as threads:
        assert sum(threads.map(request, range(24))) == expected
    with get_db(path) as conn:
        row = conn.execute("SELECT request_count, token_count FROM key_rate_limits").fetchone()
        assert tuple(row) == (expected, expected * 2)


def test_provider_retries_are_distinct_and_only_final_usage_is_settled(test_app):
    client, app = test_app
    seen = []

    def respond(request):
        seen.append(request)
        if len(seen) == 1:
            return httpx.Response(429)
        return httpx.Response(200, json=_COMPLETION)

    app.state.router.client = httpx.AsyncClient(transport=httpx.MockTransport(respond))
    key = client.post("/v1/keys", json={"name": "billable"}).json()
    result = client.post(
        "/v1/chat/completions",
        headers={"Authorization": f"Bearer {key['key']}"},
        json=_REQUEST,
    )
    assert result.status_code == 200
    assert len(seen) == 2
    with get_db(app.state.db_path) as conn:
        rows = conn.execute(
            "SELECT state, principal_id, request_id, charged_ns FROM provider_attempts ORDER BY created_at"
        ).fetchall()
    assert [row["state"] for row in rows] == ["released", "settled"]
    assert {row["principal_id"] for row in rows} == {key["principal_id"]}
    assert {row["request_id"] for row in rows} == {result.headers["X-Request-ID"]}
    assert [row["charged_ns"] for row in rows] == [0, 9000]
    assert app.state.budget.get_today_spend() == (0.000009, 1)


@pytest.mark.parametrize("stream", [False, True])
def test_rejected_reservation_sends_no_provider_request(test_app, stream):
    client, app = test_app
    key = client.post("/v1/keys", json={"name": "unfunded", "daily_budget_usd": 0}).json()

    def unexpected(request):
        pytest.fail("Provider was called without a reservation")

    app.state.router.client = httpx.AsyncClient(transport=httpx.MockTransport(unexpected))
    response = client.post(
        "/v1/chat/completions",
        json={**_REQUEST, "stream": stream},
        headers={"Authorization": f"Bearer {key['key']}"},
    )
    assert response.status_code == 429
    assert response.json()["error"]["code"] == "budget_limit_exceeded"
    with get_db(app.state.db_path) as conn:
        assert conn.execute("SELECT COUNT(*) FROM provider_attempts").fetchone()[0] == 0


@pytest.mark.asyncio
async def test_cancellation_after_dispatch_conservatively_accounts_the_attempt(test_app):
    _, app = test_app
    started = asyncio.Event()

    async def respond(request):
        started.set()
        await asyncio.Future()

    async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as upstream:
        app.state.router.client = upstream
        call = asyncio.create_task(app.state.router.execute_request(_REQUEST))
        await asyncio.wait_for(started.wait(), timeout=2)
        call.cancel()
        with pytest.raises(asyncio.CancelledError):
            await call
    with get_db(app.state.db_path) as conn:
        result = conn.execute(
            "SELECT state, reserved_ns, charged_ns FROM provider_attempts"
        ).fetchone()
    assert result["state"] == "uncertain"
    assert result["charged_ns"] == result["reserved_ns"] > 0


def test_stream_settles_reported_usage_once(test_app):
    client, app = test_app
    sse = (
        'data: {"choices":[{"delta":{"content":"OK"},"finish_reason":"stop"}]}\n\n'
        'data: {"choices":[],"usage":{"prompt_tokens":20,"completion_tokens":10}}\n\n'
        "data: [DONE]\n\n"
    )

    def respond(request):
        return httpx.Response(
            200, content=sse.encode(), headers={"Content-Type": "text/event-stream"}
        )

    app.state.router.client = httpx.AsyncClient(transport=httpx.MockTransport(respond))
    response = client.post("/v1/chat/completions", json={**_REQUEST, "stream": True})
    assert response.status_code == 200
    assert "data: [DONE]" in response.text
    with get_db(app.state.db_path) as conn:
        assert [
            tuple(row) for row in conn.execute("SELECT state, charged_ns FROM provider_attempts")
        ] == [("settled", 9000)]
    assert app.state.budget.get_today_spend() == (0.000009, 1)


@pytest.mark.asyncio
async def test_hedge_winner_and_cancelled_attempt_both_have_ledger_records(test_app):
    _, app = test_app
    primary_sent = asyncio.Event()
    primary_cancelled = asyncio.Event()

    async def respond(request):
        if request.url.host == "api.openai.com":
            primary_sent.set()
            try:
                await asyncio.Future()
            finally:
                primary_cancelled.set()
        await asyncio.wait_for(primary_sent.wait(), timeout=2)
        return httpx.Response(200, json=_COMPLETION)

    async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as upstream:
        app.state.router.client = upstream
        result, _, _, hedge = await app.state.router.execute_hedged_request(
            _REQUEST, hedge_delay_sec=0.01
        )
    assert result["choices"] == [
        {"index": 0, "message": {"content": "OK"}, "finish_reason": "stop"}
    ]
    assert result["usage"] == {**_COMPLETION["usage"], "total_tokens": 30}
    assert hedge["winner"] == "hedge"
    assert primary_cancelled.is_set()
    with get_db(app.state.db_path) as conn:
        rows = conn.execute(
            "SELECT provider, state FROM provider_attempts ORDER BY created_at"
        ).fetchall()
    assert [tuple(row) for row in rows] == [("openai", "uncertain"), ("groq", "settled")]


@pytest.mark.asyncio
@pytest.mark.parametrize("stream", [False, True])
async def test_disconnected_http_request_cancels_provider_and_finalizes(test_app, stream):
    import json
    import os

    _, app = test_app
    provider_started = asyncio.Event()
    provider_cancelled = asyncio.Event()
    sent_frames = []
    sent_body = False
    payload = json.dumps({**_REQUEST, "stream": stream}).encode()

    async def respond(request):
        provider_started.set()
        try:
            await asyncio.Future()
        finally:
            provider_cancelled.set()

    async def receive():
        nonlocal sent_body
        if not sent_body:
            sent_body = True
            return {"type": "http.request", "body": payload, "more_body": False}
        await provider_started.wait()
        return {"type": "http.disconnect"}

    async def send(frame):
        sent_frames.append(frame)

    async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as upstream:
        app.state.router.client = upstream
        await asyncio.wait_for(
            app(
                {
                    "type": "http",
                    "method": "POST",
                    "path": "/v1/chat/completions",
                    "root_path": "",
                    "scheme": "http",
                    "http_version": "1.1",
                    "query_string": b"",
                    "headers": [
                        (b"content-type", b"application/json"),
                        (
                            b"authorization",
                            b"Bearer " + os.environ["SENTINELGATE_ADMIN_TOKEN"].encode(),
                        ),
                    ],
                    "server": ("testserver", 80),
                    "client": ("testclient", 1000),
                },
                receive,
                send,
            ),
            timeout=3,
        )
    assert provider_cancelled.is_set()
    with get_db(app.state.db_path) as conn:
        rows = conn.execute(
            "SELECT state, reserved_ns, charged_ns FROM provider_attempts"
        ).fetchall()
    assert len(rows) == 1
    assert rows[0]["state"] == "uncertain"
    assert rows[0]["charged_ns"] == rows[0]["reserved_ns"] > 0


def test_openai_token_alias_bounds_anthropic_attempt(test_app):
    import json

    client, app = test_app
    app.state.budget.daily_limit_usd = 0.003

    def respond(request):
        assert request.url.host == "api.anthropic.com"
        assert json.loads(request.content)["max_tokens"] == 20
        return httpx.Response(
            200,
            json={
                "content": [{"type": "text", "text": "OK"}],
                "usage": {"input_tokens": 10, "output_tokens": 2},
            },
        )

    app.state.router.client = httpx.AsyncClient(transport=httpx.MockTransport(respond))
    response = client.post(
        "/v1/chat/completions",
        json={
            "model": "claude-3-5-haiku-20241022",
            "max_completion_tokens": 20,
            "messages": [{"role": "user", "content": "Budget fixture"}],
        },
    )
    assert response.status_code == 200
    with get_db(app.state.db_path) as conn:
        assert tuple(conn.execute("SELECT state, provider FROM provider_attempts").fetchone()) == (
            "settled",
            "anthropic",
        )


def test_admin_budget_separates_reserved_and_uncertain_exposure(test_app):
    client, app = test_app
    ledger = app.state.router.ledger
    scope = BillingScope("system", "synthetic-report")
    ledger.reserve(scope, "openai", "fixture", 100)
    uncertain = ledger.reserve(scope, "openai", "fixture", 200)
    ledger.finalize(uncertain, "uncertain")

    report = client.get("/api/analytics/budget").json()
    for period in ("today", "month"):
        assert report[period]["reserved_usd"] == 0.000000100
        assert report[period]["uncertain_usd"] == 0.000000200
        assert report[period]["request_count"] == 1
