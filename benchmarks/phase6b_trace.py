"""Low-overhead, request-correlated timing for local Phase 6B diagnostics.

The tracer is benchmark-only. It records synthetic trace identifiers, timestamps,
and durations; request bodies and responses are never captured.
"""

from __future__ import annotations

import time
from contextvars import ContextVar
from threading import Lock, local
from typing import Any

from starlette.types import ASGIApp, Receive, Scope, Send

TRACE_ID: ContextVar[str | None] = ContextVar("phase6b_trace_id", default=None)


class TraceCollector:
    def __init__(self) -> None:
        self._lock = Lock()
        self._records: dict[str, dict[str, Any]] = {}

    def register(self, trace_id: str) -> None:
        with self._lock:
            self._records[trace_id] = {"events_ns": {}, "spans_ns": []}

    def mark(self, name: str, trace_id: str | None = None) -> None:
        identity = trace_id if trace_id is not None else TRACE_ID.get()
        if identity is None:
            return
        with self._lock:
            record = self._records.get(identity)
            if record is not None:
                record["events_ns"].setdefault(name, time.perf_counter_ns())

    def begin(self, name: str, trace_id: str | None = None) -> tuple[str, str, int] | None:
        identity = trace_id if trace_id is not None else TRACE_ID.get()
        if identity is None:
            return None
        return identity, name, time.perf_counter_ns()

    def end(self, token: tuple[str, str, int] | None) -> None:
        if token is None:
            return
        identity, name, started_ns = token
        ended_ns = time.perf_counter_ns()
        with self._lock:
            record = self._records.get(identity)
            if record is not None:
                record["spans_ns"].append((name, started_ns, ended_ns))

    def duration(self, name: str, seconds: float, trace_id: str | None = None) -> None:
        identity = trace_id if trace_id is not None else TRACE_ID.get()
        if identity is None:
            return
        ended_ns = time.perf_counter_ns()
        started_ns = ended_ns - max(0, int(seconds * 1_000_000_000))
        with self._lock:
            record = self._records.get(identity)
            if record is not None:
                record["spans_ns"].append((name, started_ns, ended_ns))

    def export(self, trace_ids: list[str]) -> list[dict[str, Any]]:
        output = []
        with self._lock:
            records = {identity: self._records.pop(identity, None) for identity in trace_ids}
        for identity in trace_ids:
            record = records[identity]
            if record is None:
                output.append({"trace_id": identity, "incomplete": True})
                continue
            events = record["events_ns"]
            origin = events.get("client_dispatch_ns")
            output.append(
                {
                    "trace_id": identity,
                    "events_ms_from_dispatch": {
                        name: round((at_ns - origin) / 1_000_000, 4)
                        for name, at_ns in events.items()
                    }
                    if origin is not None
                    else {},
                    "spans_ms": [
                        {"name": name, "duration_ms": round((end - start) / 1_000_000, 4)}
                        for name, start, end in record["spans_ns"]
                    ],
                }
            )
        return output


class ProfiledLock:
    """Wrap a non-reentrant lock and record wait only after releasing it."""

    def __init__(self, lock: Any, name: str, collector: TraceCollector) -> None:
        self._lock = lock
        self._name = name
        self._collector = collector
        self._waits = local()

    def acquire(self, blocking: bool = True, timeout: float = -1) -> bool:
        started = time.perf_counter_ns()
        acquired = self._lock.acquire(blocking, timeout)
        if acquired:
            waits = getattr(self._waits, "values", None)
            if waits is None:
                waits = []
                self._waits.values = waits
            waits.append((started, time.perf_counter_ns()))
        return acquired

    def release(self) -> None:
        self._lock.release()
        started, ended = self._waits.values.pop()
        self._collector.duration(f"lock_wait:{self._name}", (ended - started) / 1e9)

    def __enter__(self) -> ProfiledLock:
        self.acquire()
        return self

    def __exit__(self, exc_type, exc_value, traceback) -> None:
        self.release()

    def locked(self) -> bool:
        return self._lock.locked()


class CorrelatedASGI:
    def __init__(self, app: ASGIApp, collector: TraceCollector) -> None:
        self.app = app
        self.collector = collector

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        trace_id = next(
            (
                value.decode("latin-1")
                for key, value in scope.get("headers", ())
                if key.lower() == b"x-phase6-trace-id"
            ),
            None,
        )
        if trace_id is None:
            await self.app(scope, receive, send)
            return
        token = TRACE_ID.set(trace_id)
        self.collector.mark("server_ingress_ns", trace_id)
        body_complete = False
        response_started = False

        async def traced_receive():
            nonlocal body_complete
            message = await receive()
            if (
                not body_complete
                and message["type"] == "http.request"
                and not message.get("more_body", False)
            ):
                body_complete = True
                self.collector.mark("request_body_complete_ns", trace_id)
            return message

        async def traced_send(message):
            nonlocal response_started
            if message["type"] == "http.response.start" and not response_started:
                response_started = True
                self.collector.mark("response_start_ns", trace_id)
            elif message["type"] == "http.response.body":
                self.collector.mark("first_response_body_ns", trace_id)
                if not message.get("more_body", False):
                    self.collector.mark("response_body_complete_ns", trace_id)
            await send(message)

        try:
            await self.app(scope, traced_receive, traced_send)
            self.collector.mark("asgi_app_return_ns", trace_id)
        finally:
            TRACE_ID.reset(token)


class TimedASGILayer:
    def __init__(self, app: ASGIApp, name: str, collector: TraceCollector) -> None:
        self.app = app
        self.name = name
        self.collector = collector

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or TRACE_ID.get() is None:
            await self.app(scope, receive, send)
            return
        token = self.collector.begin(f"middleware:{self.name}")
        try:
            await self.app(scope, receive, send)
        finally:
            self.collector.end(token)


_TIMED_MIDDLEWARE = {
    "CORSMiddleware",
    "InferenceAdmission",
    "RequestBodyLimitMiddleware",
    "SecurityHeadersMiddleware",
}


def instrument_middleware_stack(app: Any, collector: TraceCollector) -> None:
    """Wrap selected built middleware layers, retaining original ordering."""

    stack = app.build_middleware_stack()

    def wrap(node: Any) -> Any:
        inner = getattr(node, "app", None)
        if inner is not None:
            node.app = wrap(inner)
        if type(node).__name__ in _TIMED_MIDDLEWARE:
            return TimedASGILayer(node, type(node).__name__, collector)
        return node

    app.middleware_stack = wrap(stack)
