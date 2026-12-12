from __future__ import annotations

import json
import logging
import os
import time
from contextlib import closing
from typing import Any, Optional

from fastapi import APIRouter, Query, Request
from fastapi.responses import HTMLResponse, JSONResponse, Response
from pydantic import BaseModel, ConfigDict

from sentinelgate.core.security import reporting_scope
from sentinelgate.routers.api_responses import TraceJsonlRow
from sentinelgate.services.router.contracts import UnknownModel

logger = logging.getLogger("sentinelgate.dashboard")

router = APIRouter(tags=["Observability & Dashboard"])


class _DashboardPayload(BaseModel):
    """A typed dashboard contract that preserves separately versioned diagnostics."""

    model_config = ConfigDict(extra="allow")


class _RecentRequest(_DashboardPayload):
    request_id: str
    model: str
    provider: str
    status: str
    latency_ms: float
    cache_hit: bool | int
    prompt_tokens: int
    completion_tokens: int
    cost_usd: float
    cost_saved_usd: float
    timestamp: float


class _MetricsBudget(_DashboardPayload):
    spent_today_usd: float
    limit_usd: float
    percent_used: float
    is_allowed: bool
    request_count_today: int


class _ProviderStatus(_DashboardPayload):
    status: str
    failures: int
    cooldown_remaining_sec: float


class _DashboardMetrics(_DashboardPayload):
    total_requests: int
    cache_hits: int
    cache_hit_rate: float
    total_prompt_tokens: int
    total_completion_tokens: int
    blocked_guardrail_events: int
    secrets_scrubbed: int
    recent_requests: list[_RecentRequest]
    budget: _MetricsBudget
    providers: dict[str, _ProviderStatus]
    demo_mode: bool
    cache_enabled: bool
    semantic_cache_enabled: bool
    embedding_model_status: str
    similarity_threshold: float | None
    chaos: dict[str, Any]
    hedging: dict[str, int]


class _DashboardSummary(_DashboardPayload):
    total_requests: int
    total_tokens: int
    total_cost_usd: float
    total_saved_usd: float
    cache_hits: int
    cache_hit_rate_pct: float
    errors: int
    blocked_requests: int


class _LatencySnapshot(_DashboardPayload):
    sample_count: int
    p50_ms: float
    p95_ms: float
    p99_ms: float
    histogram: dict[str, int]


class _ModelUsage(_DashboardPayload):
    model: str
    provider: str
    requests: int
    tokens: int
    cost_usd: float
    avg_latency_ms: float
    errors: int


class _SpendPeriod(_DashboardPayload):
    spend_usd: float
    reserved_usd: float
    uncertain_usd: float
    request_count: int


class _DashboardSpend(_DashboardPayload):
    today: _SpendPeriod
    month: _SpendPeriod


class _AuditEvent(_DashboardPayload):
    timestamp: str | float
    event_type: str
    action: str
    outcome: str
    request_id: str | None = None


class _DashboardReadiness(_DashboardPayload):
    status: str
    subsystems: dict[str, str]
    timestamp: float


class DashboardSnapshot(_DashboardPayload):
    """Field-level contract for the authenticated dashboard's rendered data."""

    demo_mode: bool
    cache_enabled: bool
    semantic_cache_enabled: bool
    embedding_model_status: str
    similarity_threshold: float | None
    metrics: _DashboardMetrics
    summary: _DashboardSummary
    latency: _LatencySnapshot
    models: list[_ModelUsage]
    spend: _DashboardSpend
    providers: dict[str, _ProviderStatus]
    audit: list[_AuditEvent]
    readiness: _DashboardReadiness


class ChaosConfigRequest(BaseModel):
    enabled: Optional[bool] = None
    target_provider: Optional[str] = "openai"
    status_code: Optional[int] = 429


class ReplayRequest(BaseModel):
    prompt: str
    original_model: str = "gpt-4o"
    candidate_model: str = "groq/llama-3.1-8b-instant"
    original_latency_ms: Optional[float] = None
    original_cost_usd: Optional[float] = None
    original_response: Optional[str] = None


class _ChaosStatus(BaseModel):
    enabled: bool
    target_provider: str
    status_code: int


class _ChaosUpdateResponse(_ChaosStatus):
    message: str


class _ProvidersHealthResponse(BaseModel):
    providers: dict[str, _ProviderStatus]


class _ReplayTokens(BaseModel):
    prompt: int
    completion: int
    total: int


class _ReplayResponse(BaseModel):
    prompt: str
    original_model: str
    original_provider: str
    original_response: str
    original_latency_ms: float
    original_cost_per_req: float
    candidate_model: str
    candidate_provider: str
    candidate_response: str
    candidate_latency_ms: float
    candidate_cost_per_req: float
    latency_diff_ms: float
    cost_saved_per_req: float
    savings_percent: float
    projected_monthly_savings_100k: float
    projected_orig_monthly_usd: float
    projected_cand_monthly_usd: float
    tokens: _ReplayTokens


@router.get("/dashboard", response_class=HTMLResponse)
async def serve_dashboard():
    """Serve the static dashboard shell; data remains behind API authorization."""
    pkg_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    candidates = [
        os.path.abspath(os.path.join(pkg_dir, "..", "frontend", "dist", "index.html")),
        os.path.join(pkg_dir, "static", "dashboard", "index.html"),
        "/app/frontend/dist/index.html",
        os.path.join(pkg_dir, "templates", "dashboard.html"),
        "frontend/dist/index.html",
        "dashboard.html",
        "app/templates/dashboard.html",
        "sentinelgate/templates/dashboard.html",
    ]
    for path in candidates:
        if os.path.exists(path):
            with open(path, "r", encoding="utf-8") as f:
                return HTMLResponse(content=f.read())
    return HTMLResponse(content="<h1>SentinelGate Dashboard not found</h1>", status_code=404)


@router.get("/api/metrics", response_model=_DashboardMetrics)
async def get_metrics(request: Request):
    evals = request.app.state.evals
    budget = request.app.state.budget
    gateway_router = request.app.state.router

    await evals.pipeline.flush()
    summary = await request.app.state.workers.run(evals.get_metrics_summary)
    spent_today, req_cnt_today = budget.get_today_spend()
    limit = budget.daily_limit_usd
    percent = round((spent_today / limit * 100.0), 1) if limit > 0 else 0.0

    summary["budget"] = {
        "spent_today_usd": spent_today,
        "limit_usd": limit,
        "percent_used": percent,
        "is_allowed": spent_today < limit,
        "request_count_today": req_cnt_today,
    }
    summary["providers"] = gateway_router.get_provider_statuses()
    summary["chaos"] = {
        "enabled": getattr(gateway_router, "chaos_enabled", False),
        "target_provider": getattr(gateway_router, "chaos_target_provider", "openai"),
        "status_code": getattr(gateway_router, "chaos_status_code", 429),
    }
    summary["hedging"] = {
        "triggered": getattr(gateway_router, "hedged_triggered_count", 0),
        "primary_won": getattr(gateway_router, "hedged_primary_won_count", 0),
        "secondary_won": getattr(gateway_router, "hedged_secondary_won_count", 0),
    }
    summary["demo_mode"] = bool(request.app.state.demo_mode)
    summary["cache_enabled"] = bool(request.app.state.config.cache.enabled)
    summary["semantic_cache_enabled"] = bool(
        request.app.state.config.cache.enabled
        and request.app.state.config.cache.semantic_models
        and request.app.state.cache.is_semantic_enabled()
    )
    summary["embedding_model_status"] = request.app.state.cache.model_status
    summary["similarity_threshold"] = request.app.state.config.cache.similarity_threshold
    return _DashboardMetrics.model_validate(summary)


@router.get("/api/dashboard/snapshot", response_model=DashboardSnapshot)
async def dashboard_snapshot(request: Request):
    """Return the dashboard view through one authenticated, durably audited request."""
    from sentinelgate.routers import analytics, health
    from sentinelgate.routers.dashboard_api import get_audit_events

    async def content(value: Any) -> dict:
        if isinstance(value, Response):
            return json.loads(bytes(value.body))
        if isinstance(value, BaseModel):
            return value.model_dump(mode="json")
        if isinstance(value, dict):
            return value
        raise TypeError(f"Unsupported dashboard subresponse: {type(value).__name__}")

    metrics = await content(await get_metrics(request))
    summary = await content(await analytics.analytics_summary(request))
    latency = await content(await analytics.analytics_latency(request))
    model_data = await content(await analytics.analytics_per_model(request))
    spend = await content(await analytics.analytics_budget(request))
    audit_data = await content(
        await get_audit_events(request, limit=20, exclude_event_type="auth.success")
    )
    readiness_response = await health.readiness_probe(request)

    return {
        "demo_mode": metrics["demo_mode"],
        "cache_enabled": metrics["cache_enabled"],
        "semantic_cache_enabled": metrics["semantic_cache_enabled"],
        "embedding_model_status": metrics["embedding_model_status"],
        "similarity_threshold": metrics["similarity_threshold"],
        "metrics": metrics,
        "summary": summary,
        "latency": latency,
        "models": model_data["models"],
        "spend": spend,
        "providers": metrics["providers"],
        "audit": audit_data["events"],
        "readiness": await content(readiness_response),
    }


@router.get("/v1/providers/health", response_model=_ProvidersHealthResponse)
async def provider_health(request: Request):
    gateway_router = request.app.state.router
    return _ProvidersHealthResponse(providers=gateway_router.get_provider_statuses())


@router.get("/api/chaos", response_model=_ChaosStatus)
async def get_chaos_status(request: Request):
    gateway_router = request.app.state.router
    return _ChaosStatus(
        enabled=gateway_router.chaos_enabled,
        target_provider=gateway_router.chaos_target_provider,
        status_code=gateway_router.chaos_status_code,
    )


@router.post("/api/chaos", response_model=_ChaosUpdateResponse)
async def toggle_chaos(request: Request, body: Optional[ChaosConfigRequest] = None):
    gateway_router = request.app.state.router
    new_state = (
        (not gateway_router.chaos_enabled)
        if (body is None or body.enabled is None)
        else body.enabled
    )
    target = (
        body.target_provider
        if (body and body.target_provider)
        else gateway_router.chaos_target_provider
    )
    status_code = (
        body.status_code if (body and body.status_code) else gateway_router.chaos_status_code
    )

    gateway_router.set_chaos(enabled=new_state, target_provider=target, status_code=status_code)
    return _ChaosUpdateResponse(
        enabled=gateway_router.chaos_enabled,
        target_provider=gateway_router.chaos_target_provider,
        status_code=gateway_router.chaos_status_code,
        message=f"Chaos fault injection {'enabled' if new_state else 'disabled'} for provider '{target}' (HTTP {status_code})",
    )


@router.post("/api/replay", response_model=_ReplayResponse)
async def shadow_replay_estimator(request: Request, payload: ReplayRequest):
    """Replay prompt against a cheaper/candidate model and calculate projected monthly unit economics."""
    gateway_router = request.app.state.router
    prompt = payload.prompt.strip()
    if not prompt:
        return JSONResponse(content={"error": "Prompt cannot be empty"}, status_code=400)

    # 1. Execute candidate model
    t0 = time.perf_counter()
    try:
        response = await request.app.state.pipeline.execute_chat(
            request=request,
            model=payload.candidate_model,
            messages=[{"role": "user", "content": prompt}],
            bypass_cache=True,
        )
        if response.status_code != 200:
            return response
        cand_res = json.loads(response.body)
        cand_provider = response.headers["X-Provider-Used"]
        cand_model = response.headers["X-Model-Used"]
        cand_lat_ms = (time.perf_counter() - t0) * 1000.0
    except Exception as e:
        logger.warning("Candidate model execution failed (%s)", type(e).__name__)
        return JSONResponse(content={"error": "Candidate model execution failed."}, status_code=502)

    cand_text = cand_res.get("choices", [{}])[0].get("message", {}).get("content", "")
    usage = cand_res.get("usage", {})
    prompt_tokens = usage.get("prompt_tokens", max(1, len(prompt) // 4))
    completion_tokens = usage.get("completion_tokens", max(1, len(cand_text) // 4))

    # 2. Cost calculations
    try:
        orig_provider, orig_mod, _ = gateway_router.resolve_model(payload.original_model)
    except UnknownModel:
        # A reference model is used only to estimate price. No request is routed to it.
        orig_provider, orig_mod = "unconfigured", payload.original_model
    cand_cost = gateway_router.get_model_cost(
        cand_provider, cand_model, prompt_tokens, completion_tokens
    )

    orig_cost = payload.original_cost_usd
    if orig_cost is None or orig_cost <= 0.0:
        orig_cost = gateway_router.get_model_cost(
            orig_provider, orig_mod, prompt_tokens, completion_tokens
        )

    cost_saved_per_req = max(0.0, orig_cost - cand_cost)
    savings_percent = round((cost_saved_per_req / orig_cost * 100.0), 1) if orig_cost > 0 else 0.0

    monthly_volume = 100_000
    orig_monthly = round(orig_cost * monthly_volume, 2)
    cand_monthly = round(cand_cost * monthly_volume, 2)
    projected_monthly_savings = round(cost_saved_per_req * monthly_volume, 2)

    orig_lat = payload.original_latency_ms or 0.0
    lat_diff_ms = round(cand_lat_ms - orig_lat, 2)

    return _ReplayResponse.model_validate(
        {
            "prompt": prompt,
            "original_model": payload.original_model,
            "original_provider": orig_provider,
            "original_response": payload.original_response or "",
            "original_latency_ms": round(orig_lat, 2),
            "original_cost_per_req": round(orig_cost, 6),
            "candidate_model": payload.candidate_model,
            "candidate_provider": cand_provider,
            "candidate_response": cand_text,
            "candidate_latency_ms": round(cand_lat_ms, 2),
            "candidate_cost_per_req": round(cand_cost, 6),
            "latency_diff_ms": lat_diff_ms,
            "cost_saved_per_req": round(cost_saved_per_req, 6),
            "savings_percent": savings_percent,
            "projected_monthly_savings_100k": projected_monthly_savings,
            "projected_orig_monthly_usd": orig_monthly,
            "projected_cand_monthly_usd": cand_monthly,
            "tokens": {
                "prompt": prompt_tokens,
                "completion": completion_tokens,
                "total": prompt_tokens + completion_tokens,
            },
        }
    )


@router.get(
    "/api/export/traces.jsonl",
    responses={
        200: {
            "description": "One privacy-filtered JSON object per line.",
            "content": {
                "application/x-ndjson": {
                    "schema": {
                        "type": "string",
                        "x-line-schema": TraceJsonlRow.model_json_schema(),
                    }
                }
            },
        }
    },
)
async def export_traces_jsonl(request: Request, limit: int = Query(default=500, ge=1, le=500)):
    """Export captured SQLite traces in OpenAI Fine-Tuning & Evaluation JSONL format."""
    import sqlite3

    evals = request.app.state.evals
    with closing(sqlite3.connect(evals.db_path, timeout=15.0)) as conn, conn:
        conn.row_factory = sqlite3.Row
        rows = conn.execute(
            """
            SELECT request_id, model, provider, latency_ms, cost_usd, cost_saved_usd,
                   '' AS prompt_snippet, '' AS response_snippet, timestamp, status
            FROM request_metrics WHERE (? IS NULL OR principal_id = ?) ORDER BY id DESC LIMIT ?
            """,
            (*reporting_scope(request), limit),
        ).fetchall()

    lines = []
    for r in rows:
        item = {
            "messages": [
                {"role": "user", "content": r["prompt_snippet"] or ""},
                {"role": "assistant", "content": r["response_snippet"] or ""},
            ],
            "metadata": {
                "request_id": r["request_id"],
                "model": r["model"],
                "provider": r["provider"],
                "latency_ms": r["latency_ms"],
                "cost_usd": r["cost_usd"],
                "status": r["status"],
                "timestamp": r["timestamp"],
            },
        }
        lines.append(json.dumps(item))

    return Response(
        content="\n".join(lines),
        media_type="application/x-ndjson",
        headers={"Content-Disposition": "attachment; filename=sentinelgate_eval_traces.jsonl"},
    )


@router.get(
    "/api/export/traces.csv",
    responses={
        200: {
            "description": "CSV rows with the documented ordered header; prompt snippets are blank.",
            "content": {"text/csv": {"schema": {"type": "string"}}},
        }
    },
)
async def export_traces_csv(request: Request, limit: int = Query(default=500, ge=1, le=500)):
    """Export captured SQLite traces as CSV for analytical inspection."""
    import csv
    import io
    import sqlite3

    evals = request.app.state.evals
    with closing(sqlite3.connect(evals.db_path, timeout=15.0)) as conn, conn:
        conn.row_factory = sqlite3.Row
        rows = conn.execute(
            """
            SELECT request_id, timestamp, model, provider, status, latency_ms,
                   cost_usd, cost_saved_usd, prompt_tokens, completion_tokens, '' AS prompt_snippet
            FROM request_metrics WHERE (? IS NULL OR principal_id = ?) ORDER BY id DESC LIMIT ?
            """,
            (*reporting_scope(request), limit),
        ).fetchall()

    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(
        [
            "request_id",
            "timestamp",
            "model",
            "provider",
            "status",
            "latency_ms",
            "cost_usd",
            "cost_saved_usd",
            "prompt_tokens",
            "completion_tokens",
            "prompt_snippet",
        ]
    )
    for r in rows:
        writer.writerow(
            [
                r["request_id"],
                r["timestamp"],
                r["model"],
                r["provider"],
                r["status"],
                r["latency_ms"],
                r["cost_usd"],
                r["cost_saved_usd"],
                r["prompt_tokens"],
                r["completion_tokens"],
                (r["prompt_snippet"] or "").replace("\n", " ")[:120],
            ]
        )

    return Response(
        content=output.getvalue(),
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=sentinelgate_traces.csv"},
    )


from sentinelgate.routers.dashboard_api import api_router

router.include_router(api_router)
