"""Zero-Dependency OpenTelemetry (OTLP/HTTP JSON) Exporter & W3C traceparent Handler.

Provides standard OpenTelemetry trace and span creation without requiring
the 50MB opentelemetry-sdk dependency tree. Emits W3C-compliant traceparent headers
and dispatches OTLP JSON trace payloads to standard collectors (Jaeger, Grafana Tempo,
Datadog, OpenTelemetry Collector).
"""

from __future__ import annotations

import asyncio
import logging
import os
import re
import secrets
import time
from collections import deque
from typing import Any, Dict, List, Optional

import httpx
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from sentinelgate._version import __version__

logger = logging.getLogger("sentinelgate.otel")

W3C_TRACEPARENT_REGEX = re.compile(
    r"^00-([0-9a-f]{32})-([0-9a-f]{16})-([0-9a-f]{2})$", re.IGNORECASE
)


class TraceContext:
    """W3C Trace Context representation (RFC 0004 / W3C Recommendation)."""

    def __init__(
        self,
        trace_id: str,
        span_id: str,
        trace_flags: str = "01",
        parent_span_id: Optional[str] = None,
    ):
        self.trace_id = trace_id.lower()
        self.span_id = span_id.lower()
        self.trace_flags = trace_flags.lower()
        self.parent_span_id = parent_span_id.lower() if parent_span_id else None

    @classmethod
    def from_header(cls, header_val: Optional[str] = None) -> TraceContext:
        """Parse incoming traceparent header or generate a new trace context."""
        if header_val:
            m = W3C_TRACEPARENT_REGEX.fullmatch(header_val)
            if m and int(m.group(1), 16) and int(m.group(2), 16):
                incoming_trace_id = m.group(1)
                incoming_parent_id = m.group(2)
                flags = m.group(3)
                # Generate a child span for this gateway hop
                current_span_id = secrets.token_hex(8)
                return cls(
                    trace_id=incoming_trace_id,
                    span_id=current_span_id,
                    trace_flags=flags,
                    parent_span_id=incoming_parent_id,
                )

        # Generate fresh trace and span IDs
        return cls(
            trace_id=secrets.token_hex(16),
            span_id=secrets.token_hex(8),
            trace_flags="01",
            parent_span_id=None,
        )

    def to_header(self) -> str:
        """Serialize to standard W3C traceparent format."""
        return f"00-{self.trace_id}-{self.span_id}-{self.trace_flags}"

    def create_child(self) -> TraceContext:
        """Derive a child trace context for downstream hops."""
        return TraceContext(
            trace_id=self.trace_id,
            span_id=secrets.token_hex(8),
            trace_flags=self.trace_flags,
            parent_span_id=self.span_id,
        )


class OTLPSpan:
    """Zero-dependency OpenTelemetry Span data holder."""

    def __init__(
        self,
        name: str,
        trace_id: str,
        span_id: str,
        parent_span_id: Optional[str] = None,
        start_time_ns: Optional[int] = None,
        end_time_ns: Optional[int] = None,
        attributes: Optional[Dict[str, Any]] = None,
        status_code: int = 1,  # 1 = OK, 2 = ERROR, 0 = UNSET
        status_message: str = "",
    ):
        self.name = name
        self.trace_id = trace_id
        self.span_id = span_id
        self.parent_span_id = parent_span_id
        now_ns = int(time.time() * 1e9)
        self.start_time_ns = start_time_ns or now_ns
        self.end_time_ns = end_time_ns or now_ns
        self.attributes = attributes or {}
        self.status_code = status_code
        self.status_message = status_message

    def finish(self, status_code: Optional[int] = None, status_message: Optional[str] = None):
        """Set span end timestamp and optional status."""
        self.end_time_ns = int(time.time() * 1e9)
        if status_code is not None:
            self.status_code = status_code
        if status_message is not None:
            self.status_message = status_message

    def to_dict(self) -> Dict[str, Any]:
        """Convert to OpenTelemetry v1 OTLP JSON dictionary."""
        kv_attrs = []
        for k, v in self.attributes.items():
            val_node: Dict[str, Any]
            if isinstance(v, bool):
                val_node = {"boolValue": v}
            elif isinstance(v, int):
                val_node = {"intValue": str(v)}
            elif isinstance(v, float):
                val_node = {"doubleValue": float(v)}
            else:
                val_node = {"stringValue": str(v)}
            kv_attrs.append({"key": str(k), "value": val_node})

        span_dict: Dict[str, Any] = {
            "traceId": self.trace_id,
            "spanId": self.span_id,
            "name": self.name,
            "kind": 2,  # SPAN_KIND_SERVER
            "startTimeUnixNano": str(self.start_time_ns),
            "endTimeUnixNano": str(self.end_time_ns),
            "attributes": kv_attrs,
            "status": {
                "code": self.status_code,
            },
        }
        if self.parent_span_id:
            span_dict["parentSpanId"] = self.parent_span_id
        if self.status_message:
            span_dict["status"]["message"] = self.status_message
        return span_dict


class OTLPExporter:
    """Store bounded spans and optionally export them through one bounded worker."""

    MAX_PENDING_SPANS = 64

    def __init__(self, endpoint: Optional[str] = None, max_ring_buffer: int = 200):
        if max_ring_buffer < 1:
            raise ValueError("OTLP ring buffer must have positive capacity.")
        self.endpoint = (
            endpoint
            or os.getenv("OTEL_EXPORTER_OTLP_TRACES_ENDPOINT")
            or os.getenv("OTEL_EXPORTER_OTLP_ENDPOINT")
        )
        if self.endpoint and not self.endpoint.endswith("/v1/traces"):
            # If standard base URL like http://localhost:4318, append /v1/traces
            if self.endpoint.endswith("/"):
                self.endpoint = f"{self.endpoint}v1/traces"
            else:
                self.endpoint = f"{self.endpoint}/v1/traces"
        if self.endpoint:
            parsed = httpx.URL(self.endpoint)
            if (
                parsed.scheme not in ("http", "https")
                or not parsed.host
                or parsed.username
                or parsed.password
                or parsed.fragment
            ):
                raise ValueError("OTLP endpoint must be an HTTP(S) URL without credentials.")

        self._ring_buffer: deque[Dict[str, Any]] = deque(maxlen=max_ring_buffer)
        self._queue: asyncio.Queue[Dict[str, Any]] | None = None
        self._worker: asyncio.Task[None] | None = None
        self._client: httpx.AsyncClient | None = None
        self._closed = False
        self.dropped_spans = 0

    async def start(self) -> None:
        """Start the single export worker when a collector endpoint is configured."""
        if not self.endpoint or self._worker is not None or self._closed:
            return
        self._queue = asyncio.Queue(maxsize=self.MAX_PENDING_SPANS)
        self._client = httpx.AsyncClient(timeout=3.0, trust_env=False, follow_redirects=False)
        self._worker = asyncio.create_task(self._run_exporter(), name="sentinelgate-otlp-export")

    def record_span(self, span: OTLPSpan) -> None:
        """Append a span locally and enqueue best-effort export without spawning tasks."""
        span_payload = span.to_dict()
        self._ring_buffer.append(span_payload)

        if not self.endpoint:
            return
        if self._closed or self._queue is None:
            self.dropped_spans += 1
            return
        try:
            self._queue.put_nowait(span_payload)
        except asyncio.QueueFull:
            self.dropped_spans += 1

    async def _run_exporter(self) -> None:
        assert self._queue is not None
        while True:
            span = await self._queue.get()
            try:
                await self._send_otlp_span(span)
            finally:
                self._queue.task_done()

    async def _send_otlp_span(self, span: Dict[str, Any]) -> None:
        if not self.endpoint or self._client is None:
            return
        payload = {
            "resourceSpans": [
                {
                    "resource": {
                        "attributes": [
                            {"key": "service.name", "value": {"stringValue": "sentinelgate"}},
                            {"key": "service.version", "value": {"stringValue": __version__}},
                        ]
                    },
                    "scopeSpans": [
                        {
                            "scope": {"name": "sentinelgate.tracer", "version": __version__},
                            "spans": [span],
                        }
                    ],
                }
            ]
        }

        try:
            response = await self._client.post(
                self.endpoint,
                json=payload,
                headers={"Content-Type": "application/json"},
            )
            if response.status_code >= 400:
                logger.warning("OTLP collector rejected a span (HTTP %s).", response.status_code)
        except Exception:
            # Avoid logging a configured collector URL or request metadata.
            logger.debug("Failed to dispatch an OTLP span.")

    async def close(self) -> None:
        """Cancel bounded best-effort export work and release the HTTP connection pool."""
        if self._closed:
            return
        self._closed = True
        if self._worker is not None:
            self._worker.cancel()
            await asyncio.gather(self._worker, return_exceptions=True)
            self._worker = None
        if self._client is not None:
            await self._client.aclose()
            self._client = None

    def get_recent_spans(self, limit: int = 50) -> List[Dict[str, Any]]:
        """Return the most recent spans from the in-memory ring buffer."""
        if limit < 1:
            return []
        items = list(self._ring_buffer)
        return items[-min(limit, self._ring_buffer.maxlen or limit) :]


class OTLPRequestMiddleware:
    """Record privacy-minimal HTTP server spans without reading request bodies."""

    def __init__(self, app: ASGIApp, exporter: OTLPExporter) -> None:
        self.app = app
        self.exporter = exporter

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        headers = {key.lower(): value for key, value in scope.get("headers", [])}
        traceparent = headers.get(b"traceparent", b"").decode("ascii", errors="ignore")
        context = TraceContext.from_header(traceparent or None)
        start_time_ns = time.time_ns()
        start_mono_ns = time.perf_counter_ns()
        status_code = 499

        async def capture_status(message: Message) -> None:
            nonlocal status_code
            if message["type"] == "http.response.start":
                status_code = int(message["status"])
            await send(message)

        try:
            await self.app(scope, receive, capture_status)
        except asyncio.CancelledError:
            status_code = 499
            raise
        except BaseException:
            status_code = 500
            raise
        finally:
            elapsed_ns = time.perf_counter_ns() - start_mono_ns
            route = scope.get("route")
            route_template = getattr(route, "path", None)
            attributes: Dict[str, Any] = {
                "http.request.method": scope.get("method", ""),
                "http.response.status_code": status_code,
                "http.server.duration_ms": elapsed_ns / 1_000_000,
            }
            if isinstance(route_template, str) and route_template.startswith("/"):
                attributes["http.route"] = route_template[:256]
            self.exporter.record_span(
                OTLPSpan(
                    name="http.server.request",
                    trace_id=context.trace_id,
                    span_id=context.span_id,
                    parent_span_id=context.parent_span_id,
                    start_time_ns=start_time_ns,
                    end_time_ns=start_time_ns + elapsed_ns,
                    attributes=attributes,
                    status_code=2 if status_code >= 500 else 1,
                )
            )
