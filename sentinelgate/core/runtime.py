from __future__ import annotations

import asyncio
import time
from collections.abc import Callable, Coroutine
from concurrent.futures import ThreadPoolExecutor
from contextvars import ContextVar, copy_context
from dataclasses import dataclass, field
from threading import Lock
from typing import Any, TypeVar

from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from sentinelgate.core.config import RuntimeConfig
from sentinelgate.core.runtime_metrics import (
    Event,
    RuntimeMetrics,
    Stage,
    current_metrics,
    event,
    observe,
)

_T = TypeVar("_T")


class RuntimeOverloaded(RuntimeError):
    """The bounded serving capacity is occupied."""


class AttemptsExhausted(RuntimeError):
    """The inference request reached its configured attempt budget."""


@dataclass
class RequestRuntime:
    settings: RuntimeConfig
    started: float = field(default_factory=time.monotonic)
    attempts: int = 0
    transports: int = 0
    admission_observed: bool = False

    def observe_admission(self) -> None:
        if not self.admission_observed:
            self.admission_observed = True
            observe(Stage.ADMISSION, time.monotonic() - self.started)

    def start_transport(self) -> None:
        if self.transports:
            event(Event.PROVIDER_ADDITIONAL_ATTEMPT)
        self.transports += 1
        event(Event.PROVIDER_ATTEMPT)

    @property
    def remaining(self) -> float:
        return max(0.0, self.settings.request_timeout_seconds - (time.monotonic() - self.started))

    def take_attempt(self) -> float:
        if self.remaining <= 0:
            raise TimeoutError("Inference deadline expired.")
        if self.attempts >= self.settings.max_provider_attempts:
            raise AttemptsExhausted("Provider attempt budget exhausted.")
        self.attempts += 1
        return min(self.settings.attempt_timeout_seconds, self.remaining)


current_runtime: ContextVar[RequestRuntime | None] = ContextVar("inference_runtime", default=None)


async def run_until_disconnect(request: Request, call: Coroutine[Any, Any, _T]) -> _T | None:
    async def watch_disconnect() -> None:
        while (await request.receive())["type"] != "http.disconnect":
            pass

    operation = asyncio.create_task(call)
    watcher = asyncio.create_task(watch_disconnect())
    try:
        completed, _ = await asyncio.wait((operation, watcher), return_when=asyncio.FIRST_COMPLETED)
        if operation in completed:
            return await operation
        await watcher
        return None
    finally:
        for task in (operation, watcher):
            if not task.done():
                task.cancel()
        await asyncio.gather(operation, watcher, return_exceptions=True)


class BoundedWorkers:
    """Own a bounded executor whose slots follow real work through cancellation."""

    def __init__(self, workers: int, capacity: int) -> None:
        self._pool = ThreadPoolExecutor(max_workers=workers, thread_name_prefix="sentinelgate")
        self._slots = asyncio.Semaphore(capacity)
        self._lock = Lock()
        self._active = 0
        self._closed = False

    @property
    def active(self) -> int:
        with self._lock:
            return self._active

    async def run(self, fn: Callable[..., _T], *args, **kwargs) -> _T:
        if self._slots.locked():
            event(Event.WORKERS_SATURATED)
            raise RuntimeOverloaded("Inference worker capacity is occupied.")
        return await self.run_completion(fn, *args, **kwargs)

    async def run_completion(self, fn: Callable[..., _T], *args, **kwargs) -> _T:
        """Wait for mandatory work on an already admitted inference request."""
        submitted = time.monotonic()
        loop = asyncio.get_running_loop()

        def execute() -> _T:
            observe(Stage.WORKER_QUEUE, time.monotonic() - submitted)
            return fn(*args, **kwargs)

        await self._slots.acquire()
        try:
            with self._lock:
                if self._closed:
                    raise RuntimeOverloaded("Inference worker pool is closed.")
                future = self._pool.submit(copy_context().run, execute)
                self._active += 1
        except BaseException:
            self._slots.release()
            raise

        def release(_):
            with self._lock:
                self._active -= 1
            loop.call_soon_threadsafe(self._slots.release)

        future.add_done_callback(release)
        return await asyncio.wrap_future(future)

    async def close(self) -> None:
        with self._lock:
            self._closed = True
        await asyncio.to_thread(self._pool.shutdown, wait=True, cancel_futures=True)


class InferenceAdmission:
    _PATHS = {
        "/v1/chat/completions",
        "/v1/messages",
        "/v1/embeddings",
        "/v1/cache/warm",
        "/api/replay",
    }

    def __init__(
        self, app: ASGIApp, settings: RuntimeConfig, metrics: RuntimeMetrics | None = None
    ):
        self.app = app
        self.settings = settings
        self.metrics = metrics
        self._active = 0
        self._lock = Lock()

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or scope["method"] != "POST" or scope["path"] not in self._PATHS:
            await self.app(scope, receive, send)
            return

        runtime = RequestRuntime(self.settings)
        with self._lock:
            admitted = self._active < self.settings.max_inflight_requests
            if admitted:
                self._active += 1
        if not admitted:
            if self.metrics is not None:
                self.metrics.event(Event.ADMISSION_SATURATED)
                self.metrics.observe(Stage.COMPLETION, time.monotonic() - runtime.started)
            await self._error(scope, receive, send, 503, "Inference capacity is occupied.")
            return

        status = 0

        async def track_commit(message: Message) -> None:
            nonlocal status
            if message["type"] == "http.response.start":
                status = message["status"]
            await send(message)

        token = current_runtime.set(runtime)
        observations = current_metrics.set(self.metrics)
        event(Event.ADMITTED)
        outcome = Event.FAILED
        try:
            async with asyncio.timeout(runtime.remaining):
                await self.app(scope, receive, track_commit)
            if status == 499:
                outcome = Event.CANCELLED
            elif status == 504:
                outcome = Event.TIMED_OUT
            elif 200 <= status < 400:
                outcome = Event.SUCCEEDED
            elif 400 <= status < 500:
                outcome = Event.REJECTED
        except TimeoutError:
            outcome = Event.TIMED_OUT
            if status:
                raise
            await self._error(scope, receive, send, 504, "Inference deadline exceeded.")
        except RuntimeOverloaded:
            if status:
                raise
            await self._error(scope, receive, send, 503, "Inference worker capacity is occupied.")
        except asyncio.CancelledError:
            outcome = Event.CANCELLED
            raise
        finally:
            runtime.observe_admission()
            event(outcome)
            observe(Stage.COMPLETION, time.monotonic() - runtime.started)
            current_metrics.reset(observations)
            current_runtime.reset(token)
            with self._lock:
                self._active -= 1

    @staticmethod
    async def _error(scope: Scope, receive: Receive, send: Send, status: int, message: str) -> None:
        error_type = "timeout" if status == 504 else "overloaded"
        payload: dict[str, object] = {"error": {"type": error_type, "message": message}}
        if scope["path"] == "/v1/messages":
            payload["type"] = "error"
        headers = {"Cache-Control": "no-store"}
        if status == 503:
            headers["Retry-After"] = "1"
        await JSONResponse(payload, status_code=status, headers=headers)(scope, receive, send)
