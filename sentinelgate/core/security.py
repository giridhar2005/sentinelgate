from __future__ import annotations

import asyncio
import hashlib
import ipaddress
import json
import logging
import os
import re
import secrets
import threading
import time
from collections import OrderedDict
from dataclasses import dataclass
from typing import Any, Dict, List, Literal, Optional

from fastapi import HTTPException, Request
from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from sentinelgate._version import __version__
from sentinelgate.core.runtime import current_runtime
from sentinelgate.services.audit import record_audit_event

logger = logging.getLogger("sentinelgate.security")

# Server-side pepper for hashing virtual keys at rest
PEPPER = os.getenv("SENTINELGATE_PEPPER", "sg_default_pepper_change_in_production_99a8b7")

# In-memory per-IP auth failure rate limiting
_ip_failures: OrderedDict[str, List[float]] = OrderedDict()
_ip_failures_lock = threading.Lock()
_LOCKOUT_WINDOW_SECONDS = 60.0
_MAX_AUTH_FAILURES_PER_WINDOW = 10
_MAX_TRACKED_AUTH_IPS = 4096


def get_pepper() -> str:
    return os.getenv("SENTINELGATE_PEPPER", PEPPER)


def hash_virtual_key(raw_key: str) -> str:
    """Hash virtual key with SHA-256 and server-side pepper for safe storage at rest."""
    pepper = get_pepper()
    return hashlib.sha256(f"{pepper}:{raw_key}".encode("utf-8")).hexdigest()


def record_auth_failure(ip: str) -> None:
    now = time.monotonic()
    with _ip_failures_lock:
        attempts = [
            timestamp
            for timestamp in _ip_failures.get(ip, ())
            if now - timestamp < _LOCKOUT_WINDOW_SECONDS
        ]
        attempts.append(now)
        # Ten recent failures are sufficient to preserve the lockout decision.
        _ip_failures[ip] = attempts[-_MAX_AUTH_FAILURES_PER_WINDOW:]
        _ip_failures.move_to_end(ip)
        while len(_ip_failures) > _MAX_TRACKED_AUTH_IPS:
            _ip_failures.popitem(last=False)


def is_ip_locked_out(ip: str) -> bool:
    now = time.monotonic()
    with _ip_failures_lock:
        attempts = _ip_failures.get(ip)
        if attempts is None:
            return False
        active = [t for t in attempts if now - t < _LOCKOUT_WINDOW_SECONDS]
        if not active:
            _ip_failures.pop(ip, None)
            return False
        _ip_failures[ip] = active
        _ip_failures.move_to_end(ip)
        return len(active) >= _MAX_AUTH_FAILURES_PER_WINDOW


def reset_ip_failures(ip: str) -> None:
    with _ip_failures_lock:
        _ip_failures.pop(ip, None)


Role = Literal["public", "tenant", "admin"]

ROUTE_ROLES: dict[tuple[str, str], Role] = {
    ("GET", "/health"): "public",
    ("GET", "/health/live"): "public",
    ("GET", "/health/ready"): "public",
    ("GET", "/livez"): "public",
    ("GET", "/readyz"): "public",
    ("GET", "/v1/models"): "tenant",
    ("POST", "/v1/chat/completions"): "tenant",
    ("POST", "/v1/messages"): "tenant",
    ("POST", "/v1/embeddings"): "tenant",
    ("POST", "/v1/mcp/inspect"): "tenant",
    ("POST", "/v1/mcp/proxy"): "admin",
    ("GET", "/"): "admin",
    # The dashboard route serves a static UI shell only. Every data and mutation
    # endpoint used by the UI retains its own role requirement below.
    ("GET", "/dashboard"): "public",
    ("GET", "/docs"): "admin",
    ("GET", "/redoc"): "admin",
    ("GET", "/openapi.json"): "admin",
    ("GET", "/metrics"): "admin",
    ("GET", "/api/metrics"): "admin",
    ("GET", "/api/dashboard/snapshot"): "admin",
    ("GET", "/v1/providers/health"): "admin",
    ("GET", "/v1/keys"): "admin",
    ("POST", "/v1/keys"): "admin",
    ("DELETE", "/v1/keys/{key_val}"): "admin",
    ("POST", "/v1/cache/warm"): "admin",
    ("GET", "/v1/evals/export"): "admin",
    ("GET", "/api/chaos"): "admin",
    ("POST", "/api/chaos"): "admin",
    ("POST", "/api/replay"): "admin",
    ("POST", "/api/benchmark/run"): "admin",
    ("GET", "/api/traces/otel"): "admin",
    ("GET", "/api/export/traces.jsonl"): "tenant",
    ("GET", "/api/export/traces.csv"): "tenant",
    ("GET", "/api/guardrails/audit"): "tenant",
    ("GET", "/api/audit/events"): "tenant",
    ("GET", "/api/analytics/summary"): "tenant",
    ("GET", "/api/analytics/keys"): "admin",
    ("GET", "/api/analytics/models"): "tenant",
    ("GET", "/api/analytics/latency"): "tenant",
    ("GET", "/api/analytics/budget"): "admin",
    ("GET", "/api/tiers/catalog"): "admin",
    ("GET", "/api/tiers/assignments"): "admin",
    ("POST", "/api/tiers/assign"): "admin",
}


def valid_admin_token(token: str) -> bool:
    return (
        bool(re.fullmatch(r"[A-Za-z0-9_-]{32,}", token))
        and len(set(token)) >= 12
        and not token.lower().startswith(("change-me", "changeme", "replace-me", "your-"))
    )


def parse_bearer_token(authorization_header: Optional[str]) -> Optional[str]:
    scheme, _, value = (authorization_header or "").partition(" ")
    return (value.strip() or None) if scheme.lower() == "bearer" else None


def extract_token(request: Request) -> Optional[str]:
    authorization = request.headers.get("authorization")
    if authorization is not None:
        return parse_bearer_token(authorization)
    return request.headers.get("x-api-key", "").strip() or None


@dataclass(frozen=True)
class AuthContext:
    principal_id: str
    role: Role
    key_hash: Optional[str] = None

    @property
    def is_admin(self) -> bool:
        return self.role == "admin"


def reporting_scope(request: Request) -> tuple[Optional[str], Optional[str]]:
    auth: AuthContext = request.state.auth_context
    principal = None if auth.is_admin else auth.principal_id
    return principal, principal


async def _emit_audit(
    request: Request, event_type: str, outcome: str, principal_id: Optional[str], detail: str
) -> None:
    try:
        fields = dict(
            db_path=request.app.state.db_path,
            event_type=event_type,
            principal_id=principal_id,
            subject=principal_id or "",
            action="token_verify",
            outcome=outcome,
            detail=detail,
        )
        workers = getattr(request.app.state, "workers", None)
        if workers is None:
            await asyncio.to_thread(record_audit_event, **fields)
        elif current_runtime.get() is not None:
            # Inference admission bounds the requests that can wait for audit.
            await workers.run_completion(record_audit_event, **fields)
        else:
            await workers.run(record_audit_event, **fields)
    except Exception:
        logger.warning("Failed to persist authentication event", exc_info=True)


def _is_loopback(host: str) -> bool:
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def _local_demo_request(request: Request) -> bool:
    server = request.scope.get("server")
    return bool(
        request.client
        and _is_loopback(request.client.host)
        and server
        and _is_loopback(server[0])
        and not any(
            name in request.headers
            for name in ("forwarded", "x-forwarded-for", "x-forwarded-host", "x-forwarded-proto")
        )
    )


async def _estimated_tokens(request: Request) -> int:
    if request.url.path not in ("/v1/chat/completions", "/v1/messages"):
        return 10
    try:
        body = await request.json()
        for message in reversed(body.get("messages", [])):
            if message.get("role") != "user":
                continue
            content = message.get("content", "")
            if isinstance(content, list):
                content = "".join(
                    block.get("text", "") for block in content if isinstance(block, dict)
                )
            if content:
                return max(1, len(str(content)) // 4)
            break
    except (ValueError, AttributeError, TypeError):
        pass
    return 10


async def verify_auth(request: Request) -> AuthContext:
    route = getattr(request.scope.get("route"), "path", None)
    required = ROUTE_ROLES.get((request.method, route)) if route else None
    if required is None:
        raise HTTPException(status_code=403, detail="Route has no authorization policy.")
    if required == "public":
        return AuthContext("public", "public")

    admin_token = request.app.state.config.server.admin_token
    if not request.app.state.demo_mode and not valid_admin_token(admin_token):
        raise HTTPException(status_code=503, detail="Gateway authentication is not configured.")

    client_ip = request.client.host if request.client else "unknown"
    if is_ip_locked_out(client_ip):
        raise HTTPException(
            status_code=429,
            detail="Too many failed authentication attempts. Please wait before retrying.",
        )

    token = extract_token(request)
    if (
        request.app.state.demo_mode
        and (
            token == "demo"
            or (
                not token
                and not any(name in request.headers for name in ("authorization", "x-api-key"))
            )
        )
        and _local_demo_request(request)
    ):
        auth = AuthContext("demo", "admin")
    elif not token:
        record_auth_failure(client_ip)
        await _emit_audit(request, "auth.failure", "denied", None, "missing_token")
        raise HTTPException(
            status_code=401,
            detail="Authentication required. Provide Authorization: Bearer <token> or x-api-key header.",
        )
    else:
        if valid_admin_token(admin_token) and secrets.compare_digest(
            token.encode(), admin_token.encode()
        ):
            auth = AuthContext("admin", "admin")
        else:
            key_hash = hash_virtual_key(token)
            manager = request.app.state.virtual_keys
            if required == "admin":
                principal_id = await asyncio.to_thread(manager.active_principal_for_key, key_hash)
                if principal_id is not None:
                    reset_ip_failures(client_ip)
                    await _emit_audit(
                        request, "auth.forbidden", "denied", principal_id, "admin_required"
                    )
                    raise HTTPException(status_code=403, detail="Administrator access required.")
            else:
                estimate = await _estimated_tokens(request)
                window_minute = int(time.time() // 60)
                principal_id, error, headers = await asyncio.to_thread(
                    manager.admit_key,
                    key_hash,
                    estimated_tokens=estimate,
                    window_minute=window_minute,
                )
                if principal_id is not None and error is None:
                    auth = AuthContext(principal_id, "tenant", key_hash)
                    request.state.rate_limit_headers = headers
                    request.state.estimated_tokens = estimate
                    request.state.admission_minute = window_minute
                    reset_ip_failures(client_ip)
                    request.state.auth_context = auth
                    await _emit_audit(
                        request, "auth.success", "success", principal_id, "virtual_key"
                    )
                    return auth
                if principal_id is not None:
                    await _emit_audit(
                        request, "rate_limit.exceeded", "denied", principal_id, "rate_limit"
                    )
                    raise HTTPException(status_code=429, detail=error, headers=headers)
            record_auth_failure(client_ip)
            await _emit_audit(request, "auth.failure", "denied", None, "invalid_token")
            raise HTTPException(status_code=401, detail="Invalid authentication token.")

    reset_ip_failures(client_ip)
    request.state.auth_context = auth
    await _emit_audit(request, "auth.success", "success", auth.principal_id, "administrator")
    return auth


class RequestBodyLimitMiddleware:
    """Enforce the limit before parsing or dispatching an HTTP request."""

    MAX_AGGREGATE_BODY_BYTES = 64 * 1024 * 1024

    def __init__(self, app: ASGIApp, max_body_size: int = 10 * 1024 * 1024):
        if not 0 < max_body_size <= self.MAX_AGGREGATE_BODY_BYTES:
            raise ValueError("Request body limit must fit the aggregate buffering budget.")
        self.app = app
        self.max_body_size = max_body_size
        self._buffered_bytes = 0
        self._buffer_lock = asyncio.Lock()

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        async def reject() -> None:
            response = JSONResponse(
                status_code=413,
                content={
                    "error": {
                        "message": f"Payload too large. Maximum allowed request size is {self.max_body_size} bytes.",
                        "type": "payload_too_large",
                    }
                },
            )
            await response(scope, receive, send)

        async def reject_buffer_capacity() -> None:
            response = JSONResponse(
                status_code=503,
                content={
                    "error": {
                        "message": "Request buffering capacity is temporarily occupied.",
                        "type": "overloaded",
                    }
                },
                headers={"Cache-Control": "no-store", "Retry-After": "1"},
            )
            await response(scope, receive, send)

        lengths = [v for k, v in scope["headers"] if k == b"content-length"]
        if lengths and (len(lengths) != 1 or not lengths[0].isdigit() or len(lengths[0]) > 20):
            await JSONResponse({"error": "Invalid Content-Length."}, status_code=400)(
                scope, receive, send
            )
            return
        if lengths and int(lengths[0]) > self.max_body_size:
            await reject()
            return

        body = bytearray()
        reserved = 0
        try:
            while True:
                message = await receive()
                if message["type"] == "http.disconnect":
                    return
                chunk = message.get("body", b"")
                if len(body) + len(chunk) > self.max_body_size:
                    await reject()
                    return
                if chunk:
                    async with self._buffer_lock:
                        available = self.MAX_AGGREGATE_BODY_BYTES - self._buffered_bytes
                        admitted = len(chunk) <= available
                        if admitted:
                            self._buffered_bytes += len(chunk)
                            reserved += len(chunk)
                    if not admitted:
                        await reject_buffer_capacity()
                        return
                    body.extend(chunk)
                if not message.get("more_body", False):
                    break

            # The immutable replay copy is retained only while downstream handles
            # the request. The aggregate byte reservation remains held for that
            # lifetime, bounding concurrent buffering across all routes.
            replay_body = bytes(body)
            body.clear()
            delivered = False

            async def replay() -> Message:
                nonlocal delivered
                if not delivered:
                    delivered = True
                    return {"type": "http.request", "body": replay_body, "more_body": False}
                return await receive()

            await self.app(scope, replay, send)
        finally:
            body.clear()
            if reserved:
                async with self._buffer_lock:
                    self._buffered_bytes -= reserved


class SecurityHeadersMiddleware(BaseHTTPMiddleware):
    """Enforces production-grade HTTP security response headers across all endpoints."""

    async def dispatch(self, request: Request, call_next):
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["X-XSS-Protection"] = "1; mode=block"
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
        response.headers["Permissions-Policy"] = "geolocation=(), camera=(), microphone=()"
        response.headers["Server"] = f"SentinelGate/{__version__}"
        if getattr(request.state, "auth_context", None):
            response.headers["Cache-Control"] = "no-store"
        return response


class LogSanitizationFilter(logging.Filter):
    """Redact credential-shaped values in formatted log messages."""

    PATTERNS = [
        re.compile(r"[?&](?:api[_-]?key|key|token|access_token)=[^&\s]*", re.IGNORECASE),
        re.compile(r"Bearer\s+[A-Za-z0-9_\-\.]+", re.IGNORECASE),
        re.compile(r"sg-live-[A-Za-z0-9_\-]+", re.IGNORECASE),
        re.compile(r"sk-[A-Za-z0-9_\-]+", re.IGNORECASE),
        re.compile(r"x-api-key['\":\s]+[A-Za-z0-9_\-]+", re.IGNORECASE),
    ]

    def _sanitize(self, message: str) -> str:
        for pattern in self.PATTERNS:
            message = pattern.sub("[REDACTED_CREDENTIAL]", message)
        return message

    def filter(self, record: logging.LogRecord) -> bool:
        if (
            record.name == "uvicorn.access"
            and isinstance(record.args, tuple)
            and len(record.args) == 5
        ):
            address, method, path, version, status = record.args
            record.args = (address, method, self._sanitize(str(path)), version, status)
            return True

        original = record.getMessage()
        sanitized = self._sanitize(original)
        if sanitized != original:
            record.msg = sanitized
            record.args = ()
        return True


class JSONLogFormatter(logging.Formatter):
    """Outputs structured JSON lines for enterprise log shippers (Datadog, Loki, CloudWatch)."""

    def format(self, record: logging.LogRecord) -> str:
        log_obj: Dict[str, Any] = {
            "timestamp": self.formatTime(record, self.datefmt),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }
        if record.exc_info:
            log_obj["exception"] = self.formatException(record.exc_info)
        return json.dumps(log_obj)


def make_openai_error(
    message: str,
    error_type: str = "invalid_request_error",
    code: Optional[str] = None,
    status_code: int = 400,
) -> JSONResponse:
    """Format standard OpenAI REST API error response."""
    payload: Dict[str, Any] = {
        "error": {
            "message": message,
            "type": error_type,
            "param": None,
            "code": code,
        }
    }
    return JSONResponse(status_code=status_code, content=payload)
