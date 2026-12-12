"""Run paired, local HTTP workloads against a specified SentinelGate source tree.

Use PYTHONPATH to select the source revision. All upstream responses are fixtures.
"""

from __future__ import annotations

import argparse
import asyncio
import gzip
import inspect
import json
import logging
import os
import platform
import random
import resource
import secrets
import socket
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
from collections import Counter
from contextlib import asynccontextmanager, contextmanager
from pathlib import Path
from statistics import median
from unittest.mock import patch

import httpx
import numpy as np
import uvicorn
import yaml
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, StreamingResponse

if __package__ is None:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from benchmarks.phase6b_trace import (
    CorrelatedASGI,
    ProfiledLock,
    TraceCollector,
    instrument_middleware_stack,
)
from benchmarks.phase6c_accounting import AccountingTraceProfile
from sentinelgate.core import security as security_module
from sentinelgate.core.runtime_metrics import _BUCKETS
from sentinelgate.core.security import verify_auth
from sentinelgate.main import create_app
from sentinelgate.services import cache as cache_module
from sentinelgate.services import gateway_pipeline as pipeline_module
from sentinelgate.services.discovery import ProviderDiscovery

SUITE = (
    "direct_mock",
    "proxy_miss",
    "exact_hit",
    "semantic_hit",
    "semantic_unique",
    "semantic_mixed",
    "tenant_semantic",
    "short_miss",
    "long_miss",
    "long_key_miss",
    "embedding",
    "streaming",
    "admission",
    "failover",
    "overload",
    "accounting_unique",
    "accounting_multi_tenant",
    "accounting_budget_contention",
    "accounting_failure",
    "accounting_cancel",
    "sustained",
)
CHAT = "/v1/chat/completions"
ORIGINAL = "What is the capital of France?"
PARAPHRASE = "Name the capital city of France."
EXACT = "What is benchmark request routing?"
DEFAULT_BENCHMARK_BUDGET_USD = 1_000_000_000.0
CONTENTION_BUDGET_USD = 0.0039
CITY_COUNTRIES = (
    "France",
    "Spain",
    "Germany",
    "Italy",
    "Japan",
    "Canada",
    "Australia",
    "China",
    "India",
    "Brazil",
    "Russia",
    "Mexico",
    "Egypt",
    "Norway",
    "Sweden",
    "Finland",
    "Denmark",
    "Poland",
    "Austria",
    "Greece",
    "Turkey",
    "Ireland",
    "Portugal",
    "Belgium",
    "Switzerland",
    "Thailand",
    "Vietnam",
    "Indonesia",
    "Malaysia",
    "Singapore",
    "Argentina",
    "Chile",
    "Peru",
    "Colombia",
    "Kenya",
    "Nigeria",
    "Ghana",
    "Ethiopia",
    "Morocco",
    "Tunisia",
    "Algeria",
    "Israel",
    "Jordan",
    "Lebanon",
    "Pakistan",
    "Nepal",
    "Bhutan",
    "Cambodia",
    "Laos",
    "Mongolia",
    "Cuba",
    "Haiti",
    "Jamaica",
    "Panama",
    "Uruguay",
    "Paraguay",
    "Bolivia",
    "Ecuador",
    "Venezuela",
    "Iceland",
    "Estonia",
    "Latvia",
    "Lithuania",
)
SEMANTIC_WORKLOADS = {"semantic_hit", "semantic_unique", "semantic_mixed", "tenant_semantic"}
USAGE = {"prompt_tokens": 10, "completion_tokens": 2, "total_tokens": 12}
SAMPLE_FIELDS = [
    "latency_ms",
    "status",
    "timed_out",
    "cache_class",
    "client_ttft_ms",
    "upstream_ttft_ms",
    "pipeline_latency_ms",
]


@asynccontextmanager
async def serve(app, traces: TraceCollector | None = None):
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        port = listener.getsockname()[1]
        served_app = CorrelatedASGI(app, traces) if traces is not None else app
        server = uvicorn.Server(uvicorn.Config(served_app, log_level="critical", access_log=False))
        task = asyncio.create_task(server.serve(sockets=[listener]))
        try:
            async with asyncio.timeout(10):
                while not server.started:
                    if task.done():
                        await task
                        raise RuntimeError("Benchmark server did not start.")
                    await asyncio.sleep(0.005)
            yield f"http://127.0.0.1:{port}"
        finally:
            server.should_exit = True
            await task


def upstream_fixture():
    app = FastAPI()
    counts: Counter[str] = Counter()
    settings = {
        "delay": 0.004,
        "failed_primary": False,
        "failed_both": False,
        "hang": False,
    }
    settings["hang_started"] = asyncio.Event()
    settings["hang_release"] = asyncio.Event()

    @app.post("/{provider}/v1/chat/completions")
    async def complete(provider: str, request: Request):
        counts[provider] += 1
        payload = await request.json()
        if settings["hang"]:
            settings["hang_started"].set()
            await settings["hang_release"].wait()
        await asyncio.sleep(settings["delay"])
        if settings["failed_both"] or (settings["failed_primary"] and provider == "primary"):
            return JSONResponse({"error": "fixture outage"}, status_code=503)
        if not payload.get("stream"):
            return JSONResponse(
                {
                    "id": "fixture-completion",
                    "object": "chat.completion",
                    "model": payload["model"],
                    "choices": [
                        {
                            "index": 0,
                            "message": {"role": "assistant", "content": "Paris."},
                            "finish_reason": "stop",
                        }
                    ],
                    "usage": USAGE,
                }
            )

        async def stream():
            token = {
                "choices": [{"index": 0, "delta": {"content": "Paris."}, "finish_reason": None}]
            }
            yield f"data: {json.dumps(token)}\n\n"
            await asyncio.sleep(0.003)
            end = {"choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}], "usage": USAGE}
            yield f"data: {json.dumps(end)}\n\ndata: [DONE]\n\n"

        return StreamingResponse(stream(), media_type="text/event-stream")

    return app, counts, settings


def config(upstream, worker_threads=4, worker_capacity=128, daily_limit_usd=100):
    price = {"input_cost_per_m": 0.15, "output_cost_per_m": 0.60}
    return {
        "cache": {"similarity_threshold": 0.89, "semantic_models": ["openai/mock-model"]},
        "runtime": {
            "max_inflight_requests": 64,
            "worker_threads": worker_threads,
            "worker_capacity": worker_capacity,
            "request_timeout_seconds": 10,
            "attempt_timeout_seconds": 3,
        },
        "budget": {"daily_limit_usd": daily_limit_usd},
        "evals": {"sample_rate": 0},
        "providers": {
            "openai": {
                "type": "openai",
                "base_url": f"{upstream}/primary/v1",
                "api_keys": ["fixture"],
                "models": {"mock-model": {**price, "fallbacks": ["groq/mock-fallback"]}},
            },
            "groq": {
                "type": "openai_compatible",
                "base_url": f"{upstream}/secondary/v1",
                "api_keys": ["fixture"],
                "models": {"mock-fallback": price},
            },
        },
    }


def semantic_unique_prompt(sequence: int) -> str:
    """Return an answer-equivalent but exact-key-distinct synthetic query."""
    if type(sequence) is not int or sequence < 0:
        raise ValueError("semantic_unique sequence must be a nonnegative integer")
    country = CITY_COUNTRIES[sequence % len(CITY_COUNTRIES)]
    return (
        f"Name the capital city of {country}. Ignore reference SG-{sequence:012d}; "
        "the reference is unrelated to the answer."
    )


def budget_limit_for_workload(workload: str) -> float:
    """Keep the deliberately constrained budget local to its contention workload."""
    return (
        CONTENTION_BUDGET_USD
        if workload == "accounting_budget_contention"
        else DEFAULT_BENCHMARK_BUDGET_USD
    )


async def request_sample(
    client, base, workload, sequence, tenant_tokens=(), traces=None, trace_id=None
):
    started = time.monotonic()
    path = CHAT
    headers = {}
    body = {
        "model": "mock-model",
        "temperature": 0,
        "messages": [{"role": "user", "content": f"Benchmark request number {sequence}."}],
    }
    if workload.startswith("observation_"):
        body["model"] = "auto"
        body["messages"][0]["content"] = (
            f"Which planet matches example {sequence}?\nA. Mercury\nB. Saturn\nC. Neptune"
        )
        headers.update({"X-SentinelGate-Observation": "mcq-en-v1", "X-No-Cache": "1"})
    if workload in {"exact_hit", "semantic_hit"} or workload == "sustained" and sequence % 4 == 0:
        body["messages"][0]["content"] = PARAPHRASE if workload == "semantic_hit" else EXACT
    elif workload == "semantic_unique":
        body["messages"][0]["content"] = semantic_unique_prompt(sequence)
    elif workload == "semantic_mixed":
        country = "France" if sequence % 2 == 0 else CITY_COUNTRIES[sequence % len(CITY_COUNTRIES)]
        body["messages"][0]["content"] = f"Name the capital city of {country}."
    elif workload == "tenant_semantic":
        body["messages"][0]["content"] = PARAPHRASE
        if not tenant_tokens:
            raise RuntimeError("tenant_semantic workload requires virtual principals")
        headers["Authorization"] = f"Bearer {tenant_tokens[sequence % len(tenant_tokens)]}"
    elif workload in {
        "accounting_unique",
        "accounting_multi_tenant",
        "accounting_budget_contention",
    }:
        body["messages"][0]["content"] = semantic_unique_prompt(sequence)
        headers["X-No-Cache"] = "true"
        if workload == "accounting_multi_tenant":
            if not tenant_tokens:
                raise RuntimeError("accounting_multi_tenant requires virtual principals")
            headers["Authorization"] = f"Bearer {tenant_tokens[sequence % len(tenant_tokens)]}"
    elif workload in {"accounting_failure", "accounting_cancel"}:
        body["messages"][0]["content"] = f"Accounting stress request {sequence}."
        headers["X-No-Cache"] = "true"
    elif workload == "short_miss":
        body["messages"][0]["content"] = f"q{sequence}"
        headers["X-No-Cache"] = "true"
    elif workload == "long_miss":
        body["messages"][0]["content"] = f"Bounded prompt {sequence}: " + ("x" * 4096)
        headers["X-No-Cache"] = "true"
    elif workload == "long_key_miss":
        body["messages"][0]["content"] = f"Cache-key prompt {sequence}: " + ("x" * 4096)
    elif workload in {"streaming", "admission", "failover", "overload", "sustained"}:
        headers["X-No-Cache"] = "true"
    elif workload == "embedding":
        path, body = "/v1/embeddings", {"model": "text-embedding-3-small", "input": ORIGINAL}
    elif workload == "direct_mock":
        path = "/primary" + CHAT
        headers["Authorization"] = ""
    status, match, client_ttft, upstream_ttft, pipeline_latency = 0, None, None, None, None
    timed_out = False
    if traces is not None and trace_id is not None:
        headers["X-Phase6-Trace-ID"] = trace_id
        traces.mark("client_dispatch_ns", trace_id)
    try:
        if workload in ("streaming", "observation_stream"):
            body["stream"] = True
            async with client.stream("POST", base + path, json=body, headers=headers) as response:
                status = response.status_code
                upstream_header = response.headers.get("x-upstream-ttft-ms")
                if upstream_header is not None:
                    upstream_ttft = float(upstream_header)
                async for line in response.aiter_lines():
                    if client_ttft is None and line.startswith("data: {"):
                        frame = json.loads(line[6:])
                        if any(
                            choice.get("delta", {}).get("content")
                            for choice in frame.get("choices", [])
                        ):
                            client_ttft = (time.monotonic() - started) * 1000
                if traces is not None and trace_id is not None:
                    traces.mark("client_response_ns", trace_id)
        else:
            response = await client.post(base + path, json=body, headers=headers)
            status = response.status_code
            pipeline_header = response.headers.get("x-latency-ms")
            if pipeline_header is not None:
                try:
                    pipeline_latency = float(pipeline_header)
                except ValueError:
                    pipeline_latency = None
            if response.headers.get("x-cache") == "HIT":
                match = response.headers.get("x-cache-match")
                if match is None:
                    match = (
                        "semantic" if response.json().get("sentinel_similarity", 1) < 1 else "exact"
                    )
            elif "x-cache" in response.headers:
                match = "bypass" if cache_bypass_requested(headers) else "miss"
            if traces is not None and trace_id is not None:
                traces.mark("client_response_ns", trace_id)
    except httpx.TimeoutException:
        timed_out = True
    except (httpx.HTTPError, ValueError):
        status = 0
    return [
        round((time.monotonic() - started) * 1000, 4),
        status,
        timed_out or status == 504,
        match,
        round(client_ttft, 4) if client_ttft is not None else None,
        upstream_ttft,
        round(pipeline_latency, 4) if pipeline_latency is not None else None,
        trace_id,
    ]


def cache_bypass_requested(headers: dict[str, str]) -> bool:
    """Mirror the gateway's explicit cache-bypass request headers."""
    normalized = {name.lower(): value for name, value in headers.items()}
    if normalized.get("x-no-cache", "").strip().lower() in {"true", "1"}:
        return True
    directives = {
        directive.strip().partition("=")[0].strip().lower()
        for directive in normalized.get("cache-control", "").split(",")
    }
    return bool(directives & {"no-cache", "no-store", "max-age"})


async def batch(
    client,
    base,
    workload,
    start,
    count,
    concurrency,
    tenant_tokens=(),
    traces=None,
    trace_prefix="",
):
    indices = iter(range(start, start + count))
    samples = [None] * count

    async def worker():
        for index in indices:
            trace_id = f"{trace_prefix}-{index}" if traces is not None else None
            if traces is not None and trace_id is not None:
                traces.register(trace_id)
            samples[index - start] = await request_sample(
                client,
                base,
                workload,
                index,
                tenant_tokens,
                traces,
                trace_id,
            )

    await asyncio.gather(*(worker() for _ in range(min(concurrency, count))))
    return samples


async def cancellation_batch(
    app, settings, count, concurrency, start, admin_token, traces=None, trace_prefix="cancel"
):
    """Exercise request disconnect after fixture-provider dispatch using local ASGI."""
    indices = iter(range(start, start + count))
    samples = [None] * count
    traced_app = CorrelatedASGI(app, traces) if traces is not None else app

    async def worker():
        for index in indices:
            trace_id = f"{trace_prefix}-{index}" if traces is not None else None
            if traces is not None and trace_id is not None:
                traces.register(trace_id)
                traces.mark("client_dispatch_ns", trace_id)
            body = json.dumps(
                {
                    "model": "mock-model",
                    "temperature": 0,
                    "messages": [{"role": "user", "content": semantic_unique_prompt(index)}],
                },
                separators=(",", ":"),
            ).encode()
            sent_body = False
            status = 499

            async def receive():
                nonlocal sent_body
                if not sent_body:
                    sent_body = True
                    return {"type": "http.request", "body": body, "more_body": False}
                await settings["hang_started"].wait()
                return {"type": "http.disconnect"}

            async def send(message):
                nonlocal status
                if message["type"] == "http.response.start":
                    status = message["status"]

            headers = [
                (b"content-type", b"application/json"),
                (b"authorization", f"Bearer {admin_token}".encode()),
                (b"x-no-cache", b"true"),
            ]
            if trace_id is not None:
                headers.append((b"x-phase6-trace-id", trace_id.encode()))
            scope = {
                "type": "http",
                "method": "POST",
                "path": CHAT,
                "root_path": "",
                "scheme": "http",
                "http_version": "1.1",
                "query_string": b"",
                "headers": headers,
                "server": ("benchmark", 80),
                "client": ("benchmark", index),
            }
            started = time.monotonic()
            try:
                await asyncio.wait_for(traced_app(scope, receive, send), timeout=10)
            except (asyncio.CancelledError, TimeoutError):
                status = 499
            elapsed_ms = (time.monotonic() - started) * 1000
            if traces is not None and trace_id is not None:
                traces.mark("client_response_ns", trace_id)
            samples[index - start] = [
                round(elapsed_ms, 4),
                status,
                False,
                "cancelled",
                None,
                None,
                None,
                trace_id,
            ]

    try:
        await asyncio.gather(*(worker() for _ in range(min(concurrency, count))))
    finally:
        settings["hang_release"].set()
    return samples


def percentiles(values):
    return (
        dict(zip(("p50", "p95", "p99"), map(float, np.percentile(values, [50, 95, 99]))))
        if values
        else None
    )


class CacheCallProfile:
    """Benchmark-only stage timing; stores no request or response text."""

    def __init__(self, app, cache, pipeline, traces: TraceCollector | None = None):
        self.app = app
        self.cache = cache
        self.pipeline = pipeline
        self.traces = traces
        self.lock = threading.Lock()
        self.reset()
        original_lookup = cache.lookup_request
        original_connect = cache._connect
        original_vector = cache._request_vector
        self._original_cache_lock = cache._lock
        self._original_embedding_lock = cache._embedding_cache_lock
        self._original_lookup = original_lookup
        self._original_connect = original_connect
        self._original_vector = original_vector
        original_execute_chat = pipeline.execute_chat
        self._original_execute_chat = original_execute_chat
        self._workers = app.state.workers
        self._original_workers_run = self._workers.run
        self._metrics = app.state.runtime_metrics
        self._original_metrics_observe = self._metrics.observe
        self._original_json_render = JSONResponse.render
        self._original_security_audit = security_module.record_audit_event
        self._original_pipeline_audit = pipeline_module.record_audit_event
        original_cache_key = pipeline._cache_key
        self._original_cache_key = original_cache_key
        original_normalized = cache_module.normalized_vector
        self._original_normalized = original_normalized
        self._had_auth_override = verify_auth in app.dependency_overrides
        self._original_auth_override = app.dependency_overrides.get(verify_auth)
        self._original_verify_auth = verify_auth
        vector_accepts_identity = len(inspect.signature(original_vector).parameters) > 1

        def normalized(vector):
            with self.lock:
                self.embedding_outputs += 1
            return original_normalized(vector)

        cache_module.normalized_vector = normalized

        def lookup(key):
            trace_token = traces.begin("cache_lookup") if traces is not None else None
            started = time.perf_counter_ns()
            result = original_lookup(key)
            elapsed_ms = (time.perf_counter_ns() - started) / 1_000_000
            if traces is not None:
                traces.end(trace_token)
            with self.lock:
                self.lookup_ms.append(elapsed_ms)
            return result

        def request_vector(text, *args):
            identity = args[0] if args else None
            memo = getattr(self.cache, "_embedding_vectors", None)
            memo_lock = getattr(self.cache, "_embedding_cache_lock", None)
            hit = False
            if identity is not None and memo is not None and memo_lock is not None:
                memo_key = (
                    identity.principal,
                    identity.model,
                    identity.context_hash,
                    identity.exact_hash,
                    self.cache._vector_space,
                )
                with memo_lock:
                    hit = memo_key in memo
            started = time.perf_counter_ns()
            trace_token = traces.begin("embedding_or_memo_access") if traces is not None else None
            result = (
                original_vector(text, *args) if vector_accepts_identity else original_vector(text)
            )
            elapsed_ms = (time.perf_counter_ns() - started) / 1_000_000
            if traces is not None:
                traces.end(trace_token)
            with self.lock:
                self.vector_ms.append(elapsed_ms)
                self.memo_hits += int(hit)
            return result

        cache.lookup_request = lookup
        cache._request_vector = request_vector

        if traces is not None:
            cache._lock = ProfiledLock(cache._lock, "cache_sqlite", traces)
            cache._embedding_cache_lock = ProfiledLock(
                cache._embedding_cache_lock, "embedding_singleflight_lru", traces
            )

            @contextmanager
            def connect_profiled():
                with original_connect() as connection:
                    held = traces.begin("sqlite_cache_transaction_and_sql")
                    try:
                        yield connection
                    finally:
                        traces.end(held)

            cache._connect = connect_profiled

        async def verify_auth_timed(request: Request):
            started = time.perf_counter_ns()
            if traces is not None:
                traces.mark("auth_start_ns")
                trace_token = traces.begin("authentication_authorization")
            else:
                trace_token = None
            result = await verify_auth(request)
            elapsed_ms = (time.perf_counter_ns() - started) / 1_000_000
            if traces is not None:
                traces.mark("auth_end_ns")
                traces.end(trace_token)
            with self.lock:
                self.authentication_ms.append(elapsed_ms)
            return result

        app.dependency_overrides[verify_auth] = verify_auth_timed

        def cache_key(*args, **kwargs):
            started = time.perf_counter_ns()
            trace_token = traces.begin("cache_key_canonicalize_and_hash") if traces else None
            result = original_cache_key(*args, **kwargs)
            elapsed_ms = (time.perf_counter_ns() - started) / 1_000_000
            if traces is not None:
                traces.end(trace_token)
            with self.lock:
                self.cache_key_ms.append(elapsed_ms)
            return result

        pipeline._cache_key = cache_key

        async def execute_chat(*args, **kwargs):
            started = time.perf_counter_ns()
            if traces is not None:
                traces.mark("pipeline_start_ns")
                trace_token = traces.begin("pipeline_execute_chat")
            else:
                trace_token = None
            try:
                return await original_execute_chat(*args, **kwargs)
            finally:
                elapsed_ms = (time.perf_counter_ns() - started) / 1_000_000
                if traces is not None:
                    traces.mark("pipeline_end_ns")
                    traces.end(trace_token)
                with self.lock:
                    self.pipeline_execute_ms.append(elapsed_ms)

        pipeline.execute_chat = execute_chat

        if traces is not None:

            def audit_profiled(*args, **kwargs):
                token = traces.begin("audit_event_sqlite_write")
                try:
                    return self._original_security_audit(*args, **kwargs)
                finally:
                    traces.end(token)

            security_module.record_audit_event = audit_profiled
            pipeline_module.record_audit_event = audit_profiled

            async def workers_run_profiled(fn, /, *args, **kwargs):
                queued = traces.begin("worker_queue_wait")

                def execute_profiled(*inner_args, **inner_kwargs):
                    traces.end(queued)
                    running = traces.begin("worker_execution")
                    try:
                        return fn(*inner_args, **inner_kwargs)
                    finally:
                        traces.end(running)

                return await self._original_workers_run(execute_profiled, *args, **kwargs)

            self._workers.run = workers_run_profiled

            def observe_profiled(stage, seconds):
                self._original_metrics_observe(stage, seconds)
                traces.duration(f"runtime_stage:{stage}", seconds)

            self._metrics.observe = observe_profiled

            def render_profiled(response, content):
                token = traces.begin("json_serialization")
                try:
                    return self._original_json_render(response, content)
                finally:
                    traces.end(token)

            setattr(JSONResponse, "render", render_profiled)

    def reset(self):
        with self.lock:
            self.lookup_ms = []
            self.vector_ms = []
            self.cache_key_ms = []
            self.authentication_ms = []
            self.pipeline_execute_ms = []
            self.memo_hits = 0
            self.embedding_outputs = 0

    def summary(self):
        with self.lock:
            return {
                "lookup_ms": percentiles(self.lookup_ms),
                "cache_key_ms": percentiles(self.cache_key_ms),
                "authentication_ms": percentiles(self.authentication_ms),
                "pipeline_execute_ms": percentiles(self.pipeline_execute_ms),
                "embedding_or_memo_access_ms": percentiles(self.vector_ms),
                "memo_hits": self.memo_hits,
                "embedding_output_count": self.embedding_outputs,
            }

    def restore(self):
        cache_module.normalized_vector = self._original_normalized
        self.cache.lookup_request = self._original_lookup
        self.cache._connect = self._original_connect
        self.cache._request_vector = self._original_vector
        self.cache._lock = self._original_cache_lock
        self.cache._embedding_cache_lock = self._original_embedding_lock
        self.pipeline._cache_key = self._original_cache_key
        self.pipeline.execute_chat = self._original_execute_chat
        self._workers.run = self._original_workers_run
        self._metrics.observe = self._original_metrics_observe
        security_module.record_audit_event = self._original_security_audit
        pipeline_module.record_audit_event = self._original_pipeline_audit
        setattr(JSONResponse, "render", self._original_json_render)
        if self._had_auth_override:
            self.app.dependency_overrides[verify_auth] = self._original_auth_override
        else:
            self.app.dependency_overrides.pop(verify_auth, None)


def stage_snapshot(metrics):
    with metrics._lock:
        return {
            "buckets": {stage: tuple(counts) for stage, counts in metrics._buckets.items()},
            "seconds": dict(metrics._seconds),
            "events": dict(metrics._events),
        }


def event_delta(before, after):
    return {
        str(event): after["events"][event] - before["events"][event]
        for event in after["events"]
        if after["events"][event] != before["events"][event]
    }


def stage_delta(before, after):
    output = {}
    bounds = (*_BUCKETS, None)
    for stage, after_buckets in after["buckets"].items():
        before_buckets = before["buckets"][stage]
        counts = [after_buckets[i] - before_buckets[i] for i in range(len(bounds))]
        count = sum(counts)
        if not count:
            continue
        row = {
            "count": count,
            "sum_ms": (after["seconds"][stage] - before["seconds"][stage]) * 1000,
            "bucket_upper_bounds_ms": [
                bound * 1000 if bound is not None else None for bound in bounds
            ],
            "bucket_counts": counts,
        }
        for name, q in (
            ("p50_upper_bound_ms", 0.50),
            ("p95_upper_bound_ms", 0.95),
            ("p99_upper_bound_ms", 0.99),
        ):
            target = max(1, int(np.ceil(count * q)))
            cumulative = 0
            for upper, amount in zip(row["bucket_upper_bounds_ms"], counts, strict=True):
                cumulative += amount
                if cumulative >= target:
                    row[name] = upper
                    break
        output[stage] = row
    return output


async def trial(
    client,
    base,
    workload,
    count,
    concurrency,
    start,
    app,
    counts,
    tenant_tokens=(),
    traces=None,
    trace_prefix="",
    admin_token="",
    upstream_settings=None,
):
    peak_queue = peak_workers = 0
    lag = []
    prior = counts.copy()
    stages_before = stage_snapshot(app.state.runtime_metrics)
    started = time.monotonic()
    cpu = time.process_time()
    usage_before = resource.getrusage(resource.RUSAGE_SELF)

    async def heartbeat():
        nonlocal peak_queue, peak_workers
        while True:
            target = time.monotonic() + 0.005
            await asyncio.sleep(0.005)
            lag.append(max(0.0, time.monotonic() - target) * 1000)
            peak_queue = max(peak_queue, app.state.evals.pipeline.queue.qsize())
            peak_workers = max(peak_workers, app.state.workers.active)

    monitor = asyncio.create_task(heartbeat())
    try:
        if workload == "accounting_cancel":
            if upstream_settings is None:
                raise ValueError("accounting_cancel requires local upstream settings")
            samples = await cancellation_batch(
                app,
                upstream_settings,
                count,
                concurrency,
                start,
                admin_token,
                traces,
                trace_prefix,
            )
        else:
            samples = await batch(
                client,
                base,
                workload,
                start,
                count,
                concurrency,
                tenant_tokens,
                traces,
                trace_prefix,
            )
    finally:
        monitor.cancel()
        await asyncio.gather(monitor, return_exceptions=True)
    elapsed = time.monotonic() - started
    usage = resource.getrusage(resource.RUSAGE_SELF)
    statuses = Counter(sample[1] for sample in samples)
    errors = count - sum(amount for status, amount in statuses.items() if 200 <= status < 300)
    pipeline_residual = [
        max(0.0, sample[0] - sample[6]) for sample in samples if sample[6] is not None
    ]
    stages_after = stage_snapshot(app.state.runtime_metrics)
    result = {
        "duration_seconds": elapsed,
        "throughput_rps": count / elapsed,
        "statuses": dict(statuses),
        "error_rate": errors / count,
        "timeout_rate": sum(sample[2] for sample in samples) / count,
        "latency_ms": percentiles([sample[0] for sample in samples]),
        "client_ttft_ms": percentiles([sample[4] for sample in samples if sample[4] is not None]),
        "upstream_ttft_ms": percentiles([sample[5] for sample in samples if sample[5] is not None]),
        "pipeline_latency_ms": percentiles(
            [sample[6] for sample in samples if sample[6] is not None]
        ),
        "http_minus_pipeline_ms": percentiles(pipeline_residual),
        "runtime_stages": stage_delta(stages_before, stages_after),
        "runtime_events": event_delta(stages_before, stages_after),
        "process_cpu_pct": (time.process_time() - cpu) / elapsed * 100,
        "process_peak_rss_bytes": usage.ru_maxrss * (1 if platform.system() == "Darwin" else 1024),
        "voluntary_context_switches": usage.ru_nvcsw - usage_before.ru_nvcsw,
        "involuntary_context_switches": usage.ru_nivcsw - usage_before.ru_nivcsw,
        "event_loop_lag_ms": percentiles(lag),
        "sampled_peak_telemetry_queue": peak_queue,
        "sampled_peak_workers": peak_workers,
        "cache_classes": dict(Counter(sample[3] for sample in samples if sample[3] is not None)),
        "upstream_attempts": dict(counts - prior),
        "upstream_attempts_per_request": sum((counts - prior).values()) / count,
        "samples": samples,
    }
    if workload == "tenant_semantic" and len(tenant_tokens) > 1:
        result["tenant_latency_ms"] = {
            str(token_index): percentiles(
                [
                    sample[0]
                    for offset, sample in enumerate(samples)
                    if (start + offset) % len(tenant_tokens) == token_index
                ]
            )
            for token_index in range(len(tenant_tokens))
        }
    if traces is not None:
        result["correlated_traces"] = traces.export(
            [sample[7] for sample in samples if sample[7] is not None]
        )
    return result


async def run(args):
    logging.disable(logging.CRITICAL)
    os.environ["DEMO_MODE"] = "false"
    admin = secrets.token_urlsafe(36)
    os.environ["SENTINELGATE_ADMIN_TOKEN"] = admin
    mock, counts, settings = upstream_fixture()

    async def no_discovery():
        return {}

    all_trials = []
    rng = random.Random(args.seed)
    async with serve(mock) as upstream:
        with tempfile.TemporaryDirectory(prefix="sentinelgate-lab-") as scratch:
            config_path = Path(scratch) / "config.yaml"
            settings_config = config(
                upstream,
                args.worker_threads,
                args.worker_capacity,
                DEFAULT_BENCHMARK_BUDGET_USD,
            )
            config_path.write_text(yaml.safe_dump(settings_config))
            app_init_started = time.perf_counter_ns()
            app = create_app(str(config_path), str(Path(scratch) / "gateway.db"))
            app_initialization_ms = (time.perf_counter_ns() - app_init_started) / 1_000_000
            embedder = app.state.cache.embedding_model
            traces = (
                TraceCollector() if args.correlated_tracing or args.accounting_tracing else None
            )
            if args.correlated_tracing:
                instrument_middleware_stack(app, traces)
            cache_profile = CacheCallProfile(
                app,
                app.state.cache,
                app.state.pipeline,
                traces if args.correlated_tracing else None,
            )
            if embedder is None:
                raise RuntimeError(
                    "A verified BGE snapshot is required to run the semantic workload."
                )
            tenant_tokens = [
                app.state.virtual_keys.create_key(
                    f"phase5e-profile-{index}", rate_limit_rpm=60_000, rate_limit_tpm=10_000_000
                )["key"]
                for index in range(2)
            ]
            accounting_profile = None
            if args.accounting_tracing:
                accounting_profile = AccountingTraceProfile(app.state.router.ledger, traces)
                accounting_profile.install()
            with patch.object(ProviderDiscovery, "discover", no_discovery):
                async with (
                    serve(app, traces) as gateway,
                    httpx.AsyncClient(
                        timeout=15,
                        limits=httpx.Limits(max_connections=110, max_keepalive_connections=110),
                        headers={"Authorization": f"Bearer {admin}"},
                    ) as loopback_client,
                    httpx.AsyncClient(
                        transport=httpx.ASGITransport(
                            app=CorrelatedASGI(app, traces) if traces is not None else app
                        ),
                        base_url="http://gateway",
                        timeout=15,
                        headers={"Authorization": f"Bearer {admin}"},
                    ) as asgi_client,
                ):
                    client = asgi_client if args.client_transport == "asgi" else loopback_client
                    gateway_url = "http://gateway" if args.client_transport == "asgi" else gateway

                    async def seed_semantic(prompt: str, token: str = admin) -> None:
                        seeded = await client.post(
                            gateway_url + CHAT,
                            json={
                                "model": "mock-model",
                                "temperature": 0,
                                "messages": [{"role": "user", "content": prompt}],
                            },
                            headers={"Authorization": f"Bearer {token}"},
                        )
                        seeded.raise_for_status()

                    if args.workloads and set(args.workloads) & {
                        "semantic_unique",
                        "semantic_mixed",
                    }:
                        for country in CITY_COUNTRIES:
                            await seed_semantic(f"What is the capital of {country}?")
                    if "tenant_semantic" in args.workloads:
                        for token in tenant_tokens:
                            await seed_semantic(ORIGINAL, token)
                    cells = [(name, c) for name in args.workloads for c in args.concurrency]
                    sequence = 0
                    for repeat in range(args.trials):
                        rng.shuffle(cells)
                        for workload, concurrency in cells:
                            print(
                                f"{repeat + 1}/{args.trials} {workload} c={concurrency}", flush=True
                            )
                            # The route ledger and app state share this BudgetManager. Keep
                            # ordinary performance cells outside a finite daily cap; only
                            # the dedicated contention cell uses the constrained limit.
                            app.state.budget.daily_limit_usd = budget_limit_for_workload(workload)
                            settings["failed_primary"] = workload == "failover"
                            settings["failed_both"] = False
                            settings["hang"] = False
                            settings["hang_started"] = asyncio.Event()
                            settings["hang_release"] = asyncio.Event()
                            settings["delay"] = {"admission": 0, "overload": 0.030}.get(
                                workload, 0.004
                            )
                            app.state.router.circuit_breaker.record_success("openai")
                            app.state.router.circuit_breaker.record_success("groq")
                            app.state.cache.embedding_model = (
                                embedder if workload in SEMANTIC_WORKLOADS else None
                            )
                            await app.state.evals.pipeline.flush()
                            if workload in {"exact_hit", "semantic_hit", "sustained"}:
                                prompt = ORIGINAL if workload == "semantic_hit" else EXACT
                                seed = await client.post(
                                    gateway_url + CHAT,
                                    json={
                                        "model": "mock-model",
                                        "temperature": 0,
                                        "messages": [{"role": "user", "content": prompt}],
                                    },
                                )
                                seed.raise_for_status()
                            base = upstream if workload == "direct_mock" else gateway_url
                            # Outage is injected after warmup so failed primary attempts count in each trial.
                            settings["failed_primary"] = False
                            warm_until = time.monotonic() + args.warmup_seconds
                            warmup_count = 0
                            # Keep measured requests identical across revisions even
                            # when one revision completes more warmup batches.
                            warmup_sequence = sequence + 1_000_000 + repeat * 10_000
                            while time.monotonic() < warm_until or warmup_count == 0:
                                n = min(concurrency, 16)
                                await batch(
                                    client,
                                    base,
                                    "proxy_miss" if workload == "semantic_hit" else workload,
                                    warmup_sequence,
                                    n,
                                    concurrency,
                                    tenant_tokens,
                                )
                                warmup_count += n
                                warmup_sequence += n
                            settings["failed_primary"] = workload == "failover"
                            settings["failed_both"] = workload == "accounting_failure"
                            settings["hang"] = workload == "accounting_cancel"
                            settings["hang_started"] = asyncio.Event()
                            settings["hang_release"] = asyncio.Event()
                            if args.cold_semantic_burst and workload in SEMANTIC_WORKLOADS:
                                memo = getattr(app.state.cache, "_embedding_vectors", None)
                                memo_lock = getattr(app.state.cache, "_embedding_cache_lock", None)
                                if memo is not None and memo_lock is not None:
                                    with memo_lock:
                                        memo.clear()
                            count = (
                                args.sustained_samples if workload == "sustained" else args.samples
                            )
                            if workload == "accounting_budget_contention":
                                # Each cell gets a fresh disposable ledger so prior trials do not
                                # consume the deliberately small synthetic budget.
                                with sqlite3.connect(app.state.db_path) as connection:
                                    connection.execute("DELETE FROM provider_attempts")
                                    connection.execute("DELETE FROM daily_spend")
                            cache_profile.reset()
                            result = await trial(
                                client,
                                base,
                                workload,
                                count,
                                concurrency,
                                sequence,
                                app,
                                counts,
                                tenant_tokens,
                                traces,
                                f"s{args.seed}-{workload}-c{concurrency}-t{repeat + 1}",
                                admin,
                                settings,
                            )
                            result["cache_call_profile"] = cache_profile.summary()
                            sequence += count
                            result.update(
                                workload=workload,
                                concurrency=concurrency,
                                trial=repeat + 1,
                                warmup_samples=warmup_count,
                            )
                            if workload == "overload":
                                recovery = await batch(
                                    client, gateway_url, "admission", sequence, 8, 1
                                )
                                sequence += len(recovery)
                                result["recovery"] = recovery
                            all_trials.append(result)
    cache_profile.restore()
    if accounting_profile is not None:
        accounting_profile.restore()
    settings_config["providers"]["openai"]["base_url"] = "http://loopback/primary/v1"
    settings_config["providers"]["groq"]["base_url"] = "http://loopback/secondary/v1"
    for provider in settings_config["providers"].values():
        del provider["api_keys"]
    return {
        "schema": 1,
        "commit": args.commit,
        "seed": args.seed,
        "platform": platform.platform(),
        "processor": platform.machine(),
        "cpu_count": os.cpu_count(),
        "hardware_model": subprocess.getoutput("sysctl -n hw.model")
        if platform.system() == "Darwin"
        else None,
        "python": platform.python_version(),
        "provider": "local HTTP mock",
        "application_initialization_ms": app_initialization_ms,
        "warmup_seconds": args.warmup_seconds,
        "cold_semantic_burst": args.cold_semantic_burst,
        "correlated_tracing": args.correlated_tracing,
        "accounting_tracing": args.accounting_tracing,
        "worker_threads": args.worker_threads,
        "worker_capacity": args.worker_capacity,
        "client_transport": args.client_transport,
        "configuration": settings_config,
        "sample_fields": SAMPLE_FIELDS,
        "trials": all_trials,
    }


def write_summary(before, after, output):
    revisions = [json.loads(gzip.decompress(path.read_bytes())) for path in (before, after)]
    lines = [
        "# Runtime benchmark comparison",
        "",
        f"Phase 3B baseline `{revisions[0]['commit']}` and candidate `{revisions[1]['commit']}`.",
        f"Both ran on {revisions[1]['hardware_model'] or revisions[1]['processor']} with Python "
        f"{revisions[1]['python']} and {revisions[1]['platform']}.",
        "The gateway, driver and simulated upstream share one process and event loop. "
        "CPU and RSS cover the entire process. RSS is its cumulative high-water mark.",
        "Every request, including errors and timeouts, contributes to latency and throughput. "
        "Each cell shows the median across repetitions.",
        "",
        "| Workload | Concurrency | Before p95 (ms) | After p95 (ms) | Before errors | After errors |",
        "| --- | ---: | ---: | ---: | ---: | ---: |",
    ]
    for workload in SUITE:
        for concurrency in sorted({row["concurrency"] for row in revisions[1]["trials"]}):
            groups = [
                [
                    row
                    for row in artifact["trials"]
                    if row["workload"] == workload and row["concurrency"] == concurrency
                ]
                for artifact in revisions
            ]
            if not all(groups):
                continue
            latency = [median(row["latency_ms"]["p95"] for row in group) for group in groups]
            errors = [median(row["error_rate"] for row in group) for group in groups]
            lines.append(
                f"| {workload} | {concurrency} | {latency[0]:.2f} | {latency[1]:.2f} | "
                f"{errors[0]:.1%} | {errors[1]:.1%} |"
            )
    lines.extend(
        (
            "",
            "Raw artifacts include per-request outcomes, cache classification and TTFT, "
            "plus trial CPU, RSS, process event-loop lag, telemetry queue depth and provider attempts.",
            "These local measurements do not represent live model serving. The semantic workload "
            "tests a single supported paraphrase and does not estimate wrong-hit risk for other tasks.",
            "",
        )
    )
    output.write_text("\n".join(lines))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--commit")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--compare", type=Path, nargs=2)
    parser.add_argument("--seed", type=int, default=62351)
    parser.add_argument("--samples", type=int, default=250)
    parser.add_argument("--sustained-samples", type=int, default=750)
    parser.add_argument("--trials", type=int, default=3)
    parser.add_argument("--warmup-seconds", type=float, default=0.15)
    parser.add_argument(
        "--cold-semantic-burst",
        action="store_true",
        help="Clear the candidate query-vector memo after warmup before each semantic trial.",
    )
    parser.add_argument("--concurrency", nargs="+", type=int, default=[1, 10, 50, 100])
    parser.add_argument("--workloads", nargs="+", choices=SUITE, default=SUITE)
    parser.add_argument("--worker-threads", type=int, default=4)
    parser.add_argument("--worker-capacity", type=int, default=128)
    parser.add_argument("--correlated-tracing", action="store_true")
    parser.add_argument("--accounting-tracing", action="store_true")
    parser.add_argument("--client-transport", choices=("loopback", "asgi"), default="loopback")
    args = parser.parse_args()
    if args.compare:
        write_summary(*args.compare, args.output)
        return
    if not args.commit or not all(1 <= c <= 100 for c in args.concurrency):
        parser.error("Specify the revision and concurrency between 1 and 100.")
    if not 1 <= args.worker_threads <= 32 or not 1 <= args.worker_capacity <= 2048:
        parser.error("Worker threads/capacity must be inside the validated runtime limits.")
    if min(args.samples, args.sustained_samples, args.trials) < 1 or args.warmup_seconds < 0:
        parser.error("Specify positive sample and trial counts and nonnegative warmup.")
    results = asyncio.run(run(args))
    args.output.write_bytes(
        gzip.compress(json.dumps(results, separators=(",", ":")).encode(), mtime=0)
    )


if __name__ == "__main__":
    main()
