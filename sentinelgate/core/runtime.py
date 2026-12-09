from __future__ import annotations

import asyncio
import time
from collections.abc import Callable, Coroutine
from concurrent.futures import ThreadPoolExecutor
from contextvars import ContextVar, copy_context
from dataclasses import dataclass, field
from functools import partial
from threading import Lock
from typing import Any, TypeVar

from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from sentinelgate.core.config import RuntimeConfig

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
        self._capacity = capacity
        self._lock = Lock()
        self._active = 0
        self._closed = False

    @property
    def active(self) -> int:
        with self._lock:
            return self._active

    async def run(self, fn: Callable[..., _T], *args, **kwargs) -> _T:
        with self._lock:
            if self._closed or self._active >= self._capacity:
                raise RuntimeOverloaded("Inference worker capacity is occupied.")
            future = self._pool.submit(copy_context().run, partial(fn, *args, **kwargs))
            self._active += 1

        def release(_):
            with self._lock:
                self._active -= 1

        future.add_done_callback(release)
        return await asyncio.wrap_future(future)

    async def close(self) -> None:
        with self._lock:
            self._closed = True
        await asyncio.to_thread(self._pool.shutdown, wait=True, cancel_futures=True)


class InferenceAdmission:
    _PATHS = {"/v1/chat/completions", "/v1/messages", "/v1/embeddings", "/api/replay"}

    def __init__(self, app: ASGIApp, settings: RuntimeConfig):
        self.app = app
        self.settings = settings
        self._active = 0
        self._lock = Lock()

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or scope["method"] != "POST" or scope["path"] not in self._PATHS:
            await self.app(scope, receive, send)
            return

        with self._lock:
            admitted = self._active < self.settings.max_inflight_requests
            if admitted:
                self._active += 1
        if not admitted:
            await self._error(scope, receive, send, 503, "Inference capacity is occupied.")
            return

        committed = False

        async def track_commit(message: Message) -> None:
            nonlocal committed
            if message["type"] == "http.response.start":
                committed = True
            await send(message)

        runtime = RequestRuntime(self.settings)
        token = current_runtime.set(runtime)
        try:
            async with asyncio.timeout(runtime.remaining):
                await self.app(scope, receive, track_commit)
        except TimeoutError:
            if committed:
                raise
            await self._error(scope, receive, send, 504, "Inference deadline exceeded.")
        except RuntimeOverloaded:
            if committed:
                raise
            await self._error(scope, receive, send, 503, "Inference worker capacity is occupied.")
        finally:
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
