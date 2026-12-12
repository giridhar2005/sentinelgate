from __future__ import annotations

import sqlite3
from contextlib import closing

import httpx


def test_sandbox_mode_chat_completion(test_app, monkeypatch):
    client, app = test_app
    monkeypatch.setenv("DEMO_MODE", "true")

    # Non-streaming prompt in sandbox mode
    resp = client.post(
        "/v1/chat/completions",
        headers={"X-No-Cache": "true"},
        json={
            "model": "gpt-4o-mini",
            "messages": [{"role": "user", "content": "Explain raft consensus in two sentences"}],
        },
    )
    assert resp.status_code == 200
    data = resp.json()
    assert "choices" in data
    assert len(data["choices"]) > 0
    content = data["choices"][0]["message"]["content"]
    assert "Raft" in content
    assert data["usage"]["prompt_tokens"] > 0
    assert data["usage"]["completion_tokens"] > 0
    assert resp.headers.get("X-Cache") == "MISS"
    assert resp.headers.get("X-Provider-Used") == "openai"


def test_sandbox_mode_streaming(test_app, monkeypatch):
    client, app = test_app
    monkeypatch.setenv("DEMO_MODE", "true")

    resp = client.post(
        "/v1/chat/completions",
        headers={"X-No-Cache": "true"},
        json={
            "model": "gpt-4o-mini",
            "stream": True,
            "messages": [{"role": "user", "content": "Explain quicksort"}],
        },
    )
    assert resp.status_code == 200
    assert resp.headers.get("content-type").startswith("text/event-stream")
    assert "data: " in resp.text
    assert "[DONE]" in resp.text
    assert "QuickSort" in resp.text


def test_chaos_toggle_and_automatic_failover(test_app, monkeypatch):
    client, app = test_app
    monkeypatch.setenv("DEMO_MODE", "true")

    # 1. Verify chaos status endpoint
    status_resp = client.get("/api/chaos")
    assert status_resp.status_code == 200
    assert status_resp.json()["enabled"] is False

    # 2. Enable chaos targeting openai
    toggle_resp = client.post(
        "/api/chaos", json={"enabled": True, "target_provider": "openai", "status_code": 429}
    )
    assert toggle_resp.status_code == 200
    assert toggle_resp.json()["enabled"] is True
    assert toggle_resp.json()["target_provider"] == "openai"

    # 3. Send request targeting gpt-4o-mini (whose primary provider is openai)
    req_resp = client.post(
        "/v1/chat/completions",
        headers={"X-No-Cache": "true"},
        json={
            "model": "gpt-4o-mini",
            "messages": [{"role": "user", "content": "Chaos failover simulation prompt"}],
        },
    )
    assert req_resp.status_code == 200
    # Because openai had 429 chaos injected, it failed over to groq!
    assert req_resp.headers.get("X-Provider-Used") == "groq"

    # 4. Turn chaos off
    disable_resp = client.post("/api/chaos", json={"enabled": False})
    assert disable_resp.status_code == 200
    assert disable_resp.json()["enabled"] is False

    # Request now uses openai normally
    normal_resp = client.post(
        "/v1/chat/completions",
        headers={"X-No-Cache": "true"},
        json={
            "model": "gpt-4o-mini",
            "messages": [{"role": "user", "content": "Back to normal prompt"}],
        },
    )
    assert normal_resp.status_code == 200
    assert normal_resp.headers.get("X-Provider-Used") == "openai"


def test_guided_mock_provider_budget_outage_and_recovery_demo(test_app):
    """Exercise the owner demo entirely against an in-process mock transport."""
    client, app = test_app
    completion = {
        "id": "chatcmpl-demo",
        "choices": [
            {"message": {"role": "assistant", "content": "Mock response"}, "finish_reason": "stop"}
        ],
        "usage": {"prompt_tokens": 20, "completion_tokens": 10},
    }
    upstream_calls = []

    def respond(request):
        upstream_calls.append(request.url.host)
        return httpx.Response(200, json=completion)

    app.state.router.client = httpx.AsyncClient(transport=httpx.MockTransport(respond))
    tenant = client.post("/v1/keys", json={"name": "guided-demo", "daily_budget_usd": 0.01}).json()
    headers = {"Authorization": f"Bearer {tenant['key']}"}
    request_body = {
        "model": "gpt-4o-mini",
        "max_tokens": 20,
        "messages": [{"role": "user", "content": "Explain the demo cache."}],
    }

    first = client.post("/v1/chat/completions", headers=headers, json=request_body)
    repeated = client.post("/v1/chat/completions", headers=headers, json=request_body)
    assert first.status_code == repeated.status_code == 200
    assert repeated.headers.get("X-Cache") == "HIT"
    assert len(upstream_calls) == 1

    # Inject a 429 at the primary, fall back to the mock provider, and observe cooldown.
    app.state.router.circuit_breaker.cooldown_seconds = 5.0
    opened = client.post(
        "/api/chaos",
        json={"enabled": True, "target_provider": "openai", "status_code": 429},
    )
    assert opened.status_code == 200 and opened.json()["enabled"] is True
    outage = client.post(
        "/v1/chat/completions",
        headers={**headers, "X-No-Cache": "true"},
        json={**request_body, "messages": [{"role": "user", "content": "Outage step."}]},
    )
    assert outage.status_code == 200
    assert outage.headers.get("X-Provider-Used") == "groq"
    status = client.get("/v1/providers/health").json()["providers"]["openai"]
    assert status["status"] == "cooldown"
    assert status["cooldown_remaining_sec"] > 0

    # The demo's operator recovery control clears injected failure and circuit state.
    recovered_toggle = client.post("/api/chaos", json={"enabled": False})
    assert recovered_toggle.status_code == 200
    recovered = client.post(
        "/v1/chat/completions",
        headers={**headers, "X-No-Cache": "true"},
        json={**request_body, "messages": [{"role": "user", "content": "Recovery step."}]},
    )
    assert recovered.status_code == 200
    assert recovered.headers.get("X-Provider-Used") == "openai"
    assert client.get("/v1/providers/health").json()["providers"]["openai"]["status"] == "healthy"

    # A zero-budget principal is denied before dispatch, and accounting is unchanged.
    unfunded = client.post("/v1/keys", json={"name": "unfunded-demo", "daily_budget_usd": 0}).json()
    calls_before_denial = len(upstream_calls)
    denied = client.post(
        "/v1/chat/completions",
        headers={"Authorization": f"Bearer {unfunded['key']}", "X-No-Cache": "true"},
        json={**request_body, "messages": [{"role": "user", "content": "Over budget."}]},
    )
    assert denied.status_code == 429
    assert len(upstream_calls) == calls_before_denial
    telemetry = client.get("/api/dashboard/snapshot")
    assert telemetry.status_code == 200
    snapshot = telemetry.json()
    assert snapshot["metrics"]["total_requests"] >= 3
    assert snapshot["providers"]["openai"]["status"] == "healthy"
    assert any(event["event_type"] == "budget.exceeded" for event in snapshot["audit"])

    with closing(sqlite3.connect(app.state.db_path)) as conn:
        conn.row_factory = sqlite3.Row
        rows = conn.execute(
            "SELECT state, charged_ns FROM provider_attempts ORDER BY created_at"
        ).fetchall()
        denial_audit = conn.execute(
            "SELECT COUNT(*) FROM audit_events WHERE event_type = 'budget.exceeded'"
        ).fetchone()[0]
    assert len(rows) == 3  # Cache hit and injected primary fault made no provider attempt.
    assert [row["state"] for row in rows] == ["settled"] * 3
    assert sum(row["charged_ns"] > 0 for row in rows) == 3
    assert denial_audit == 1


def test_shadow_replay_cost_estimator(test_app, monkeypatch):
    client, app = test_app
    monkeypatch.setenv("DEMO_MODE", "true")

    replay_payload = {
        "prompt": "Explain the raft consensus algorithm in two sentences.",
        "original_model": "gpt-4o",
        "candidate_model": "groq/llama-3.1-8b-instant",
        "original_latency_ms": 520.0,
        "original_cost_usd": 0.002500,
        "original_response": "Raft is a leader-based consensus algorithm...",
    }

    resp = client.post("/api/replay", json=replay_payload)
    assert resp.status_code == 200
    data = resp.json()

    assert data["candidate_model"] == "groq/llama-3.1-8b-instant"
    assert data["candidate_provider"] == "groq"
    assert "candidate_response" in data
    assert data["candidate_latency_ms"] > 0
    assert data["latency_diff_ms"] < 0  # Faster than 520ms!
    assert data["projected_monthly_savings_100k"] > 0.0
    assert data["savings_percent"] > 50.0  # Llama-3.1-8b is drastically cheaper than GPT-4o
