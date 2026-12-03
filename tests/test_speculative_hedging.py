from __future__ import annotations

import asyncio

import httpx
import pytest
import respx


@pytest.mark.asyncio
async def test_speculative_hedging_primary_wins(test_app):
    client, app = test_app
    gateway_router = app.state.router
    # Force sandbox mode for deterministic testing
    gateway_router.demo_mode = True

    req_data = {
        "model": "gpt-4o-mini",
        "messages": [{"role": "user", "content": "fast speculative prompt"}],
    }

    res, provider, model, hedge_meta = await gateway_router.execute_hedged_request(
        req_data, hedge_delay_sec=0.5
    )
    assert res is not None
    assert hedge_meta["winner"] == "primary"
    assert hedge_meta["hedged_triggered"] is False


@pytest.mark.asyncio
async def test_speculative_hedging_race_trigger(test_app):
    client, app = test_app
    gateway_router = app.state.router
    gateway_router.demo_mode = True

    req_data = {
        "model": "gpt-4o-mini",
        "messages": [{"role": "user", "content": "speculative race prompt"}],
    }

    # Setting hedge_delay_sec to 0.001 forces hedge trigger
    res, provider, model, hedge_meta = await gateway_router.execute_hedged_request(
        req_data, hedge_delay_sec=0.001
    )
    assert res is not None
    assert hedge_meta["hedged_triggered"] is True
    assert hedge_meta["winner"] in ("primary", "hedge")


@respx.mock
def test_speculative_hedging_http_endpoint_headers(test_app):
    client, app = test_app
    app.state.router.client = None
    app.state.router.demo_mode = False

    respx.post("https://api.openai.com/v1/chat/completions").mock(
        return_value=httpx.Response(
            200,
            json={
                "id": "chatcmpl-hedge",
                "object": "chat.completion",
                "choices": [
                    {"index": 0, "message": {"role": "assistant", "content": "Hedge race OK"}}
                ],
                "usage": {"prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15},
            },
        )
    )

    req_body = {
        "model": "gpt-4o-mini",
        "messages": [{"role": "user", "content": "Hedged request test"}],
        "hedge": True,
    }

    r = client.post("/v1/chat/completions", headers={"X-No-Cache": "true"}, json=req_body)
    assert r.status_code == 200
    assert r.headers.get("x-hedged-request") == "true"
    assert "x-hedge-winner" in r.headers


@pytest.mark.asyncio
async def test_primary_winner_uses_task_identity(test_app):
    _, app = test_app
    router = app.state.router

    async def execute(payload, stream=False):
        if payload["model"] == "gpt-4o-mini":
            await asyncio.sleep(0.02)
            return {"choices": []}, "groq", "llama-3.1-8b-instant"
        await asyncio.sleep(5)
        return {"choices": []}, "openai", "gpt-4o-mini"

    router.execute_request = execute
    _, provider, _, meta = await router.execute_hedged_request(
        {"model": "gpt-4o-mini", "messages": []}, hedge_delay_sec=0.001
    )
    assert meta["winner"] == "primary"
    assert provider == "groq"


@pytest.mark.asyncio
async def test_caller_cancellation_joins_both_runners(test_app):
    _, app = test_app
    router = app.state.router
    started = asyncio.Event()
    cancelled = []
    runners = []

    async def execute(payload, stream=False):
        runners.append(payload["model"])
        if len(runners) == 2:
            started.set()
        try:
            await asyncio.sleep(60)
        finally:
            cancelled.append(payload["model"])

    router.execute_request = execute
    task = asyncio.create_task(
        router.execute_hedged_request({"model": "gpt-4o-mini"}, hedge_delay_sec=0.001)
    )
    await asyncio.wait_for(started.wait(), timeout=2.0)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert len(cancelled) == 2
