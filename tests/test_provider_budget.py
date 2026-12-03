from __future__ import annotations

import asyncio
import json

import httpx
import pytest
import respx

from sentinelgate.core.database import managed_connection
from sentinelgate.services.router.provider_budget import admit_attempt


def pending(manager):
    with managed_connection(manager.db_path) as conn:
        return conn.execute("SELECT COUNT(*) FROM spend_reservations").fetchone()[0]


@pytest.mark.asyncio
async def test_attempt_admission_is_concurrent(test_app):
    _, app = test_app
    manager = app.state.budget
    manager.daily_limit_usd = 0.001
    payload = {"messages": [{"role": "user", "content": "hello"}], "max_tokens": 1000}
    results = await asyncio.gather(
        *[
            admit_attempt(
                manager, True, "openai", "gpt-4o-mini", payload, app.state.router.providers
            )
            for _ in range(10)
        ],
        return_exceptions=True,
    )
    assert sum(not isinstance(r, BaseException) for r in results) == 1
    assert pending(manager) == 1


@respx.mock
def test_budget_denial_prevents_upstream_request(test_app):
    client, app = test_app
    app.state.budget.daily_limit_usd = 0.000001
    route = respx.post("https://api.openai.com/v1/chat/completions").mock(
        return_value=httpx.Response(200, json={})
    )
    response = client.post(
        "/v1/chat/completions",
        json={
            "model": "gpt-4o-mini",
            "messages": [{"role": "user", "content": "hello"}],
            "max_tokens": 1000,
        },
        headers={"X-No-Cache": "true"},
    )
    assert response.status_code == 429
    assert route.call_count == 0
    assert pending(app.state.budget) == 0


@respx.mock
def test_reported_stream_usage_settles_once(test_app):
    client, app = test_app
    frames = [
        {"choices": [{"index": 0, "delta": {"content": "Hello"}}]},
        {"choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}]},
        {"choices": [], "usage": {"prompt_tokens": 100, "completion_tokens": 100}},
    ]
    body = "".join("data: " + json.dumps(frame) + "\n\n" for frame in frames) + "data: [DONE]\n\n"
    respx.post("https://api.openai.com/v1/chat/completions").mock(
        return_value=httpx.Response(200, text=body, headers={"content-type": "text/event-stream"})
    )
    response = client.post(
        "/v1/chat/completions",
        json={
            "model": "gpt-4o-mini",
            "messages": [{"role": "user", "content": "hello"}],
            "stream": True,
        },
    )
    assert response.status_code == 200
    assert app.state.budget.get_today_spend() == (0.000075, 1)
    assert pending(app.state.budget) == 0


@respx.mock
def test_missing_usage_retains_reservation(test_app):
    client, app = test_app
    respx.post("https://api.openai.com/v1/chat/completions").mock(
        return_value=httpx.Response(
            200, json={"choices": [{"message": {"role": "assistant", "content": "Hello"}}]}
        )
    )
    response = client.post(
        "/v1/chat/completions",
        json={"model": "gpt-4o-mini", "messages": [{"role": "user", "content": "hello"}]},
        headers={"X-No-Cache": "true"},
    )
    assert response.status_code == 200
    assert pending(app.state.budget) == 1
    assert app.state.budget.get_today_spend() == (0.0, 0)
