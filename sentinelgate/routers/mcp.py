"""Model Context Protocol (MCP) Security Proxy & JSON-RPC Firewall.

Inspects incoming MCP tool executions (tools/call) for destructive shell commands,
unsafe SQL, and SSRF before forwarding to local or remote MCP servers.
"""

from __future__ import annotations

import asyncio
import ipaddress
import json
import logging
import socket
import urllib.parse
import uuid
from typing import Any, Dict, Literal, Optional, Set, Tuple

import httpx
from fastapi import APIRouter, Header, Request
from fastapi.responses import JSONResponse
from httpx import AsyncClient
from pydantic import BaseModel, Field, StrictInt, StrictStr

from sentinelgate.core.config import MCPDestination
from sentinelgate.routers.api_responses import MCPJsonRpcResponse
from sentinelgate.services.agent_guard import AgentToolGuard
from sentinelgate.services.request_policy import validate_json

logger = logging.getLogger("sentinelgate.mcp")

router = APIRouter(prefix="/v1/mcp", tags=["Model Context Protocol (MCP)"])
MCP_FORWARD_TIMEOUT_SECONDS = 30.0

# Allowed default target schemes
ALLOWED_MCP_SCHEMES: Set[str] = {"http", "https"}

# Disallowed loopback/metadata hostnames and internal suffixes
PROHIBITED_HOSTNAMES: Set[str] = {
    "localhost",
    "ip6-localhost",
    "ip6-loopback",
    "metadata.google.internal",
}
PROHIBITED_SUFFIXES: Tuple[str, ...] = (
    ".local",
    ".internal",
    ".lan",
    ".corp",
    ".home",
)


def validate_mcp_target(
    target: Optional[str],
    allowed_hosts: Optional[Set[str]] = None,
) -> Tuple[bool, Optional[str], Optional[str]]:
    """Validate and sanitize an upstream MCP target URL to prevent SSRF vulnerabilities.

    Enforces:
    1. Valid HTTP/HTTPS scheme only.
    2. Non-empty hostname with length <= 2048 chars.
    3. No embedded credentials (user:pass@host).
    4. Rejection of cloud metadata endpoints (169.254.169.254, metadata.google.internal).
    5. Rejection of private RFC 1918, loopback, link-local, multicast, and reserved IP ranges.
    6. Rejection of internal domain suffixes (.local, .internal, etc.).
    7. Optional strict host allowlist validation when configured.

    Returns:
        (is_valid, sanitized_url, error_message)
    """
    if not target or not isinstance(target, str):
        return False, None, "MCP target must be a non-empty string."

    target_clean = target.strip()
    if len(target_clean) > 2048:
        return False, None, "MCP target URL exceeds maximum permitted length of 2048 characters."

    try:
        parsed = urllib.parse.urlsplit(target_clean)
    except Exception:
        return False, None, "Failed to parse MCP target URL."

    scheme = parsed.scheme.lower()
    if scheme not in ALLOWED_MCP_SCHEMES:
        return (
            False,
            None,
            f"Disallowed scheme '{parsed.scheme}'. Only HTTP and HTTPS protocols are permitted.",
        )

    hostname = parsed.hostname
    if not hostname:
        return False, None, "MCP target URL must include a valid hostname."

    # Disallow embedded credentials
    if parsed.username or parsed.password:
        return False, None, "Embedded user credentials in MCP target URL are strictly prohibited."

    # Intercept known SSRF / cloud metadata regex patterns
    is_safe, threat_type, detail = AgentToolGuard.inspect_text_payload(target_clean)
    if not is_safe:
        return False, None, f"Target URL violates SSRF security policy: {detail}"

    # Evaluate IP address safety (including IPv6 brackets and decimal/hex/octal encodings)
    clean_host = hostname.strip("[]")
    ip = None
    try:
        ip = ipaddress.ip_address(clean_host)
    except ValueError:
        try:
            raw_bytes = socket.inet_aton(clean_host)
            ip = ipaddress.IPv4Address(raw_bytes)
        except (OSError, ValueError):
            pass

    if ip is not None:
        if (
            ip.is_loopback
            or ip.is_private
            or ip.is_link_local
            or ip.is_multicast
            or ip.is_reserved
            or ip.is_unspecified
        ):
            return (
                False,
                None,
                f"Target IP address '{hostname}' is in a prohibited restricted range (loopback, private, or link-local).",
            )
    else:
        # Hostname is a domain name rather than an IP literal
        lowered_host = hostname.lower()
        if lowered_host in PROHIBITED_HOSTNAMES:
            return False, None, f"Prohibited loopback/metadata host '{hostname}'."
        if any(lowered_host.endswith(suffix) for suffix in PROHIBITED_SUFFIXES):
            return False, None, f"Prohibited internal network domain '{hostname}'."

    # Check configured host allowlist (if provided)
    if allowed_hosts:
        normalized_allowed = {h.lower().strip() for h in allowed_hosts if h.strip()}
        if normalized_allowed and hostname.lower() not in normalized_allowed:
            return (
                False,
                None,
                f"Host '{hostname}' is not in the configured allowed MCP upstream hosts list.",
            )

    # Reconstruct sanitized URL safely
    try:
        port = parsed.port
    except ValueError:
        return False, None, "Invalid MCP target port."
    port_str = f":{port}" if port else ""
    netloc = f"{hostname.lower()}{port_str}"
    path = parsed.path if parsed.path else "/"
    query = f"?{parsed.query}" if parsed.query else ""
    sanitized_url = f"{scheme}://{netloc}{path}{query}"

    return True, sanitized_url, None


class MCPJsonRpcRequest(BaseModel):
    jsonrpc: Literal["2.0"] = "2.0"
    id: StrictInt | StrictStr | None = 1
    method: str = Field(min_length=1, max_length=128)
    params: Optional[Dict[str, Any]] = None


async def forward_mcp(destination: MCPDestination, body: Dict[str, Any]) -> JSONResponse:
    origin = httpx.URL(str(destination.url))
    connect_url = origin.copy_with(host=destination.connect_ip)
    async with (
        asyncio.timeout(MCP_FORWARD_TIMEOUT_SECONDS),
        AsyncClient(
            timeout=MCP_FORWARD_TIMEOUT_SECONDS, follow_redirects=False, trust_env=False
        ) as client,
        client.stream(
            "POST",
            connect_url,
            headers={"Host": origin.netloc.decode("ascii"), "Accept-Encoding": "identity"},
            extensions={"sni_hostname": origin.host},
            json=body,
        ) as upstream,
    ):
        if (
            upstream.is_redirect
            or upstream.headers.get("content-encoding", "identity") != "identity"
        ):
            raise ValueError("Unsupported MCP upstream response")
        result = bytearray()
        async for chunk in upstream.aiter_bytes(chunk_size=65536):
            if len(result) + len(chunk) > 1024 * 1024:
                raise ValueError("MCP response exceeds the size limit")
            result.extend(chunk)
        return JSONResponse(
            content=json.loads(result),
            status_code=upstream.status_code,
            headers={"X-Agent-Firewall-Blocked": "false"},
        )


@router.post(
    "/proxy",
    responses={
        200: {"model": MCPJsonRpcResponse},
        400: {"model": MCPJsonRpcResponse},
        401: {"description": "Missing or invalid authentication credentials."},
        403: {"description": "Authenticated principal lacks administrator access."},
        502: {"model": MCPJsonRpcResponse},
    },
)
@router.post(
    "/inspect",
    responses={
        200: {"model": MCPJsonRpcResponse},
        400: {"model": MCPJsonRpcResponse},
        401: {"description": "Missing or invalid authentication credentials."},
    },
)
async def mcp_proxy(
    req: Dict[str, Any],
    request: Request,
    x_mcp_target: Optional[str] = Header(None, alias="X-MCP-Target"),
    x_mcp_destination: Optional[str] = Header(None, alias="X-MCP-Destination"),
):
    """Inspect and proxy MCP JSON-RPC requests through the SentinelGate Agent Firewall."""
    evals = request.app.state.evals
    req_id = f"mcp-{uuid.uuid4().hex[:12]}"
    try:
        validate_json(req)
        envelope = MCPJsonRpcRequest.model_validate(req)
        params = envelope.params or {}
        if not isinstance(params.get("name", ""), str):
            raise ValueError("Invalid MCP tool name")
    except (ValueError, RecursionError):
        return JSONResponse(
            {
                "jsonrpc": "2.0",
                "id": None,
                "error": {"code": -32600, "message": "Invalid MCP request."},
            },
            status_code=400,
        )

    is_safe, threat_type, detail = await request.app.state.workers.run(
        AgentToolGuard.inspect_mcp_message, {"method": envelope.method, "params": params}
    )
    if not is_safe:
        logger.warning("Agent firewall blocked an MCP tool call")
        evals.log_guardrail_event(
            request_id=req_id,
            event_type="MCP_TOOL_BLOCKED",
            threat_detail="",
            principal_id=request.state.auth_context.principal_id,
            blocked=True,
        )
        return JSONResponse(
            content={
                "jsonrpc": req.get("jsonrpc", "2.0"),
                "id": req.get("id", 1),
                "result": {
                    "content": [
                        {
                            "type": "text",
                            "text": f"SentinelGate Agent Security Firewall blocked tool execution: {detail}. Operation halted by policy.",
                        }
                    ],
                    "isError": True,
                },
            },
            headers={
                "X-Agent-Firewall-Blocked": "true",
                "X-Agent-Firewall-Reason": str(threat_type),
            },
        )

    if request.scope["route"].path == "/v1/mcp/proxy" and (x_mcp_destination or x_mcp_target):
        destinations = request.app.state.config.mcp_destinations
        destination = None
        if x_mcp_destination and not x_mcp_target:
            destination = destinations.get(x_mcp_destination)
        elif x_mcp_target and not x_mcp_destination:
            destination = next(
                (entry for entry in destinations.values() if str(entry.url) == x_mcp_target),
                None,
            )
        if destination is None:
            logger.warning("Agent firewall blocked an MCP target")
            evals.log_guardrail_event(
                request_id=req_id,
                event_type="MCP_SSRF_BLOCKED",
                threat_detail="",
                principal_id=request.state.auth_context.principal_id,
                blocked=True,
            )
            return JSONResponse(
                status_code=400,
                content={
                    "jsonrpc": req.get("jsonrpc", "2.0"),
                    "id": req.get("id", 1),
                    "error": {
                        "code": -32602,
                        "message": "SentinelGate Agent Security Firewall rejected upstream target. Configure an approved MCP destination.",
                    },
                },
                headers={
                    "X-Agent-Firewall-Blocked": "true",
                    "X-Agent-Firewall-Reason": "SSRF_DISALLOWED_TARGET",
                },
            )

        try:
            return await forward_mcp(destination, req)
        except Exception as e:
            logger.warning("Upstream MCP forward failed (%s)", type(e).__name__)
            return JSONResponse(
                content={
                    "jsonrpc": req.get("jsonrpc", "2.0"),
                    "id": req.get("id", 1),
                    "error": {
                        "code": -32000,
                        "message": "Upstream MCP forward failed: communication or network error.",
                    },
                },
                status_code=502,
            )

    # Standalone validation response
    return JSONResponse(
        content={
            "jsonrpc": req.get("jsonrpc", "2.0"),
            "id": req.get("id", 1),
            "result": {
                "content": [
                    {
                        "type": "text",
                        "text": "SentinelGate Agent Security Firewall verified MCP payload: Safe.",
                    }
                ],
                "isError": False,
            },
        },
        headers={"X-Agent-Firewall-Blocked": "false"},
    )
