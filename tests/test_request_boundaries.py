from __future__ import annotations

import httpx
import pytest
from fastapi.testclient import TestClient

from sentinelgate.core.config import MCPDestination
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
