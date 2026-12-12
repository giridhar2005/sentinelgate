from __future__ import annotations

import asyncio
import logging
import platform
import resource
import sqlite3
import time
import uuid
from contextlib import closing
from typing import Any, Optional

import numpy as np
from fastapi import APIRouter, Query, Request
from pydantic import BaseModel

from sentinelgate.core.security import reporting_scope
from sentinelgate.services.accounting import BillingScope, billing_scope
from sentinelgate.services.cache import RequestCacheKey

logger = logging.getLogger("sentinelgate.dashboard_api")

api_router = APIRouter(tags=["Observability & Dashboard APIs"])


class BenchmarkRunRequest(BaseModel):
    concurrency: Optional[int] = 10
    requests: Optional[int] = 50
    test_type: Optional[str] = "cache_hit"


class BenchmarkLatencyResponse(BaseModel):
    p50_ms: float
    p90_ms: float
    p95_ms: float
    p99_ms: float
    avg_ms: float
    min_ms: float
    max_ms: float


class BenchmarkResponse(BaseModel):
    status: str
    test_type: str
    total_requests: int
    concurrency: int
    duration_seconds: float
    throughput_rps: float
    latencies: BenchmarkLatencyResponse
    process_rss_mb: float


class GuardrailAuditEvent(BaseModel):
    id: int | None = None
    request_id: str | None = None
    event_type: str
    threat_detail: str
    blocked: bool
    timestamp: float


class GuardrailAuditResponse(BaseModel):
    events: list[GuardrailAuditEvent]


class AuditEvent(BaseModel):
    id: int | None = None
    timestamp: float
    event_type: str
    request_id: str | None = None
    subject: str
    action: str
    outcome: str
    detail: str


class AuditEventsResponse(BaseModel):
    events: list[AuditEvent]


class OTelSpansResponse(BaseModel):
    spans: list[dict[str, Any]]


@api_router.post("/api/benchmark/run", response_model=BenchmarkResponse)
async def run_live_benchmark(request: Request, body: Optional[BenchmarkRunRequest] = None):
    """Execute high-speed in-process micro-benchmark and return real latency percentiles."""
    req_body = body or BenchmarkRunRequest()
    concurrency = max(1, min(50, req_body.concurrency or 10))
    n_requests = max(5, min(200, req_body.requests or 50))
    test_type = req_body.test_type or "cache_hit"

    cache = request.app.state.cache
    workers = request.app.state.workers
    sample = [{"role": "user", "content": "What is connection pooling in async HTTP clients?"}]
    principal = request.state.auth_context.principal_id
    key = RequestCacheKey.build(principal, "dashboard-benchmark", "benchmark", sample, {}, {})
    if test_type == "cache_hit":
        await workers.run(
            cache.store_request,
            key,
            {
                "choices": [
                    {
                        "finish_reason": "stop",
                        "message": {"content": "Connection pooling reuses active sockets."},
                    }
                ]
            },
        )

    sem = asyncio.Semaphore(concurrency)
    latencies: list[float] = []

    async def _worker_task(idx: int):
        async with sem:
            t0 = time.perf_counter()
            if test_type == "cache_hit":
                match = await workers.run(cache.lookup_request, key)
                if match is None:
                    raise RuntimeError("Benchmark cache entry was evicted.")
            else:
                token = billing_scope.set(BillingScope(principal, uuid.uuid4().hex))
                try:
                    await request.app.state.router.execute_request(
                        {
                            "model": "gpt-4o-mini",
                            "messages": [
                                {"role": "user", "content": f"Compute test payload {idx}"}
                            ],
                        },
                        stream=False,
                    )
                finally:
                    billing_scope.reset(token)
            lat_ms = (time.perf_counter() - t0) * 1000.0
            latencies.append(lat_ms)

    t_bench_start = time.perf_counter()
    tasks = [_worker_task(i) for i in range(n_requests)]
    await asyncio.gather(*tasks)
    total_elapsed = time.perf_counter() - t_bench_start

    arr = np.array(latencies) if latencies else np.array([0.0])
    raw_rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    rss_mb = round(raw_rss / (1024 * 1024) if platform.system() == "Darwin" else raw_rss / 1024, 2)

    return {
        "status": "success",
        "test_type": test_type,
        "total_requests": n_requests,
        "concurrency": concurrency,
        "duration_seconds": round(total_elapsed, 4),
        "throughput_rps": round(n_requests / max(0.0001, total_elapsed), 1),
        "latencies": {
            "p50_ms": round(float(np.percentile(arr, 50)), 2),
            "p90_ms": round(float(np.percentile(arr, 90)), 2),
            "p95_ms": round(float(np.percentile(arr, 95)), 2),
            "p99_ms": round(float(np.percentile(arr, 99)), 2),
            "avg_ms": round(float(np.mean(arr)), 2),
            "min_ms": round(float(np.min(arr)), 2),
            "max_ms": round(float(np.max(arr)), 2),
        },
        "process_rss_mb": rss_mb,
    }


@api_router.get(
    "/api/guardrails/audit", response_model=GuardrailAuditResponse, response_model_exclude_none=True
)
async def get_guardrail_audit_logs(request: Request, limit: int = 50):
    """Return guardrail outcomes in the caller’s reporting scope."""
    scope = reporting_scope(request)
    evals = request.app.state.evals
    await evals.pipeline.flush()
    with closing(sqlite3.connect(evals.db_path, timeout=15.0)) as conn:
        conn.row_factory = sqlite3.Row
        rows = conn.execute(
            """
            SELECT id, request_id, event_type, '' AS threat_detail, blocked, timestamp
            FROM guardrail_events
            WHERE (? IS NULL OR principal_id = ?)
            ORDER BY id DESC LIMIT ?
            """,
            (*scope, max(1, min(limit, 1000))),
        ).fetchall()
    return {"events": _scoped_events(rows, scope[0])}


@api_router.get(
    "/api/audit/events", response_model=AuditEventsResponse, response_model_exclude_none=True
)
async def get_audit_events(
    request: Request,
    limit: int = 100,
    event_type: Optional[str] = None,
    exclude_event_type: Optional[str] = Query(default=None, max_length=100),
):
    """Return decision audit events in the caller’s reporting scope."""
    scope = reporting_scope(request)
    evals = request.app.state.evals
    await evals.pipeline.flush()
    with closing(sqlite3.connect(evals.db_path, timeout=15.0)) as conn:
        conn.row_factory = sqlite3.Row
        rows = conn.execute(
            """
            SELECT id, timestamp, event_type, request_id, COALESCE(principal_id, '') AS subject,
                   action, outcome, CASE WHEN principal_id IS NULL THEN '' ELSE detail END AS detail
            FROM audit_events
            WHERE (? IS NULL OR principal_id = ?) AND (? IS NULL OR event_type = ?)
              AND (? IS NULL OR event_type != ?)
            ORDER BY id DESC LIMIT ?
            """,
            (
                *scope,
                event_type,
                event_type,
                exclude_event_type,
                exclude_event_type,
                max(1, min(limit, 1000)),
            ),
        ).fetchall()
    return {"events": _scoped_events(rows, scope[0])}


def _scoped_events(rows: list[sqlite3.Row], principal_id: Optional[str]) -> list[dict]:
    events = [dict(row) for row in rows]
    if principal_id is not None:
        for event in events:
            event.pop("id")
    return events


@api_router.get("/api/traces/otel", response_model=OTelSpansResponse)
async def get_otel_spans(request: Request, limit: int = Query(default=50, ge=1, le=200)):
    """Return recent OpenTelemetry spans from the in-memory ring buffer."""
    exporter = request.app.state.otlp_exporter
    return {"spans": exporter.get_recent_spans(limit=limit)}
