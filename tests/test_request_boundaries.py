from __future__ import annotations

import asyncio

import httpx
import pytest
from fastapi.testclient import TestClient

from sentinelgate.core.config import EvalsConfig, MCPDestination, ServerConfig
from sentinelgate.core.security import RequestBodyLimitMiddleware
from sentinelgate.routers import mcp


@pytest.mark.asyncio
@pytest.mark.parametrize("declared", [None, b"2"])
async def test_request_body_limits_count_actual_received_bytes(declared):
    async def downstream(scope, receive, send):
        pytest.fail("Oversized body reached the application")

    chunks = iter(
        [
            {"type": "http.request", "body": b"1234", "more_body": True},
            {"type": "http.request", "body": b"5678", "more_body": False},
        ]
    )
    sent = []

    async def receive():
        return next(chunks)

    async def send(message):
        sent.append(message)

    headers = [(b"content-length", declared)] if declared is not None else []
    await RequestBodyLimitMiddleware(downstream, max_body_size=7)(
        {"type": "http", "headers": headers}, receive, send
    )
    assert sent[0]["status"] == 413


@pytest.mark.asyncio
async def test_request_body_buffer_is_replayed_byte_exactly_and_then_receives_disconnect():
    payload = b"first chunk\x00second chunk"
    incoming = iter(
        [
            {"type": "http.request", "body": b"first chunk\x00", "more_body": True},
            {"type": "http.request", "body": b"second chunk", "more_body": False},
            {"type": "http.disconnect"},
        ]
    )
    received = []

    async def receive():
        return next(incoming)

    async def downstream(scope, replay, send):
        received.append(await replay())
        received.append(await replay())

    async def send(message):
        pytest.fail(f"Unexpected response: {message}")

    await RequestBodyLimitMiddleware(downstream, max_body_size=64)(
        {"type": "http", "headers": []}, receive, send
    )

    assert received == [
        {"type": "http.request", "body": payload, "more_body": False},
        {"type": "http.disconnect"},
    ]


@pytest.mark.asyncio
async def test_aggregate_body_buffer_budget_rejects_and_releases_capacity(monkeypatch):
    monkeypatch.setattr(RequestBodyLimitMiddleware, "MAX_AGGREGATE_BODY_BYTES", 7)
    entered_downstream = asyncio.Event()
    release_downstream = asyncio.Event()
    reached_downstream = []

    async def downstream(scope, receive, send):
        reached_downstream.append(True)
        await receive()
        entered_downstream.set()
        await release_downstream.wait()

    async def invoke(middleware, body):
        sent = []

        async def receive():
            return {"type": "http.request", "body": body, "more_body": False}

        async def send(message):
            sent.append(message)

        await middleware({"type": "http", "headers": []}, receive, send)
        return sent

    middleware = RequestBodyLimitMiddleware(downstream, max_body_size=7)
    first = asyncio.create_task(invoke(middleware, b"1234567"))
    await entered_downstream.wait()
    overloaded = await invoke(middleware, b"x")
    assert overloaded[0]["status"] == 503
    assert len(reached_downstream) == 1

    release_downstream.set()
    await first
    assert middleware._buffered_bytes == 0

    next_call = asyncio.create_task(invoke(middleware, b"y"))
    await entered_downstream.wait()
    release_downstream.set()
    await next_call
    assert middleware._buffered_bytes == 0


def test_configured_body_limit_cannot_exceed_aggregate_buffer_bound():
    assert ServerConfig().max_body_size_bytes == 10 * 1024 * 1024
    with pytest.raises(ValueError):
        ServerConfig(max_body_size_bytes=64 * 1024 * 1024 + 1)


@pytest.mark.parametrize("value", [-0.01, 1.01, float("nan"), float("inf")])
def test_legacy_evaluation_sample_rate_still_has_a_finite_probability_contract(value):
    with pytest.raises(ValueError):
        EvalsConfig(sample_rate=value)


def test_mcp_forwarding_requires_operator_destination_and_uses_pinned_connection(
    test_app, monkeypatch
):
    client, app = test_app
    endpoint = "https://mcp.example.test/rpc"
    ip = "1.1.1.1"
    calls = []

    def forward(outbound):
        calls.append(outbound)
        if len(calls) == 1:
            return httpx.Response(200, json={"jsonrpc": "2.0", "result": {"tools": []}, "id": 1})
        return httpx.Response(302, headers={"Location": "https://unused.example.test/rpc"})

    def client_factory(**kwargs):
        assert kwargs["trust_env"] is kwargs["follow_redirects"] is False
        return httpx.AsyncClient(transport=httpx.MockTransport(forward), **kwargs)

    monkeypatch.setattr(mcp, "AsyncClient", client_factory)
    request = {"jsonrpc": "2.0", "method": "tools/list", "id": 1}

    assert client.post("/v1/mcp/proxy", json=request).status_code == 200
    assert (
        client.post("/v1/mcp/proxy", json=request, headers={"X-MCP-Target": endpoint}).status_code
        == 400
    )
    assert not calls

    app.state.config.mcp_destinations = {
        "approved": MCPDestination(url=endpoint, connect_ip=ip),
    }
    key = client.post("/v1/keys", json={"name": "tenant"}).json()["key"]
    tenant = TestClient(app, headers={"x-api-key": key, "X-MCP-Destination": "approved"})
    assert tenant.post("/v1/mcp/inspect", json=request).status_code == 200
    assert tenant.post("/v1/mcp/proxy", json=request).status_code == 403
    assert not calls

    result = client.post("/v1/mcp/proxy", json=request, headers={"X-MCP-Destination": "approved"})
    assert result.status_code == 200
    assert len(calls) == 1
    outbound = calls[0]
    assert str(outbound.url) == f"https://{ip}/rpc"
    assert outbound.headers["host"] == "mcp.example.test"
    assert outbound.extensions["sni_hostname"] == "mcp.example.test"
    assert "authorization" not in outbound.headers

    redirect = client.post("/v1/mcp/proxy", json=request, headers={"X-MCP-Destination": "approved"})
    assert redirect.status_code == 502
    assert len(calls) == 2


def test_mcp_configuration_requires_a_public_connection_and_https():
    with pytest.raises(ValueError):
        MCPDestination(url="https://mcp.example.test/rpc", connect_ip="127.0.0.1")
    with pytest.raises(ValueError):
        MCPDestination(url="http://mcp.example.test/rpc", connect_ip="1.1.1.1")


def test_mcp_forward_deadline_closes_upstream_response(test_app, monkeypatch):
    client, app = test_app
    closed = []

    class DelayedResponse(httpx.AsyncByteStream):
        async def __aiter__(self):
            await asyncio.sleep(0.15)
            yield b'{"jsonrpc":"2.0","id":1,"result":{}}'

        async def aclose(self):
            closed.append(True)

    def response(_):
        return httpx.Response(200, stream=DelayedResponse())

    monkeypatch.setattr(mcp, "MCP_FORWARD_TIMEOUT_SECONDS", 0.05)
    monkeypatch.setattr(
        mcp,
        "AsyncClient",
        lambda **kwargs: httpx.AsyncClient(transport=httpx.MockTransport(response), **kwargs),
    )
    app.state.config.mcp_destinations = {
        "approved": MCPDestination(url="https://mcp.example.test/rpc", connect_ip="1.1.1.1")
    }
    result = client.post(
        "/v1/mcp/proxy",
        json={"jsonrpc": "2.0", "method": "tools/list", "id": 1},
        headers={"X-MCP-Destination": "approved"},
    )
    assert result.status_code == 502
    assert closed == [True]


def test_all_inference_paths_keep_operator_secret_policy(test_app):
    client, app = test_app
    key = client.post("/v1/keys", json={"name": "policy-tenant"}).json()["key"]
    tenant = TestClient(app, headers={"x-api-key": key})
    synthetic = "sk-proj-1234567890abcdef1234567890"
    body = {"messages": [{"role": "user", "content": [{"type": "text", "text": synthetic}]}]}
    for path, payload in [
        ("/v1/chat/completions", body),
        ("/v1/messages", body),
        ("/v1/embeddings", {"model": "local", "input": [synthetic]}),
    ]:
        response = tenant.post(path, headers={"X-Secret-Action": "off"}, json=payload)
        assert response.status_code == 400
        assert synthetic not in response.text

    response = client.post("/api/replay", json={"prompt": synthetic})
    assert response.status_code == 400
    assert synthetic not in response.text


@pytest.mark.parametrize(
    ("path", "request_data"),
    [
        ("/v1/messages", ["not an object"]),
        (
            "/v1/messages",
            {"messages": [{"role": "user", "content": [{"type": "text", "text": 1}]}]},
        ),
        (
            "/v1/chat/completions",
            {
                "messages": [{"role": "user", "content": "Simple prompt"}],
                "_headers": {"X-Untrusted": "synthetic value"},
            },
        ),
        (
            "/v1/chat/completions",
            {
                "messages": [{"role": "user", "content": "Simple prompt"}],
                "tools": [{"type": "function", "function": {"name": "", "parameters": []}}],
            },
        ),
    ],
)
def test_invalid_structured_requests_are_rejected_before_provider(
    test_app, monkeypatch, path, request_data
):
    client, app = test_app

    async def should_not_execute(*args, **kwargs):
        pytest.fail("Invalid inference request reached a provider")

    monkeypatch.setattr(app.state.router, "execute_request", should_not_execute)
    reply = client.post(path, json=request_data)
    assert reply.status_code == 400


def test_tool_schema_and_structured_text_use_the_same_redaction(test_app, monkeypatch):
    client, app = test_app
    monkeypatch.setattr(app.state.config.guardrails, "block_secrets", False)
    synthetic = "sk-proj-1234567890abcdef1234567890"

    async def verify_payload(data, stream):
        assert synthetic not in str(data)
        assert "__SG_SECRET_" in data["messages"][0]["content"]
        assert "__SG_SECRET_" in data["tools"][0]["function"]["description"]
        assert data["temperature"] == 0
        return {"choices": [{"message": {"content": "OK"}}], "usage": {}}, "openai", "gpt-4o-mini"

    monkeypatch.setattr(app.state.router, "execute_request", verify_payload)
    response = client.post(
        "/v1/chat/completions",
        json={
            "messages": [{"role": "user", "content": [{"type": "text", "text": synthetic}]}],
            "temperature": 0,
            "tools": [
                {"type": "function", "function": {"name": "lookup", "description": synthetic}}
            ],
        },
    )
    assert response.status_code == 200
    assert response.headers["X-Secrets-Scrubbed"] == "1"


@pytest.mark.asyncio
async def test_mixed_stream_with_an_incomplete_tool_is_rejected():
    from sentinelgate.services.stream_validation import StreamValidationError, collect_stream

    async def upstream():
        yield 'data: {"choices":[{"delta":{"content":"Preview text"}}]}\n\n'
        yield 'data: {"choices":[{"delta":{"tool_calls":[{"function":{"name":"lookup","arguments":"{}"}}]}}]}\n\n'
        yield "data: [DONE]\n\n"

    with pytest.raises(StreamValidationError, match="Incomplete tool call"):
        await collect_stream(upstream(), {})


def test_mcp_rejects_malformed_parameters_before_inspection(test_app):
    client, _ = test_app
    payload = {"jsonrpc": "2.0", "method": "tools/call", "params": {"name": ["lookup"]}}
    assert client.post("/v1/mcp/inspect", json=payload).status_code == 400
