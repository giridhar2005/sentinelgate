"""
SentinelGate Real-Time Analytics API
=====================================
Production-grade analytics endpoints surfacing per-key usage, model breakdowns,
latency percentiles, budget burn rates, and tier utilisation — all from the
local SQLite WAL with no external data warehouse.

Endpoints
---------
GET  /api/analytics/summary          — Gateway-wide summary (last 24 h)
GET  /api/analytics/keys             — Per-virtual-key breakdown
GET  /api/analytics/models           — Per-model usage and latency
GET  /api/analytics/latency          — Request latency histogram + p50/p95/p99
GET  /api/analytics/budget           — Daily/monthly spend burn rate
GET  /api/tiers/catalog              — Available plan tiers
GET  /api/tiers/assignments          — Current key → tier mapping
POST /api/tiers/assign               — Assign/upgrade a key's tier
"""

from __future__ import annotations

import sqlite3
import time
from contextlib import closing
from dataclasses import asdict
from typing import Dict, List, Literal, Optional

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel

from sentinelgate.core.security import reporting_scope
from sentinelgate.services.accounting import NANODOLLARS
from sentinelgate.services.tiers import TIER_ORDER, TIERS, TierManager

router = APIRouter(tags=["Analytics & Tier Management"])


class AnalyticsSummaryResponse(BaseModel):
    window: Literal["last_24h"]
    total_requests: int
    successful_requests: int
    cache_hits: int
    cache_hit_rate_pct: float
    total_tokens: int
    total_cost_usd: float
    total_saved_usd: float
    avg_latency_ms: float
    errors: int
    blocked_requests: int
    active_keys: int
    generated_at: float


class KeyAnalyticsItem(BaseModel):
    key_prefix: str
    name: str
    tier: str
    is_active: bool
    rate_limit_rpm: int
    rate_limit_tpm: int
    daily_budget_usd: float
    monthly_budget_usd: float
    requests: int
    tokens: int


class KeyAnalyticsResponse(BaseModel):
    window_hours: int
    keys: list[KeyAnalyticsItem]


class ModelAnalyticsItem(BaseModel):
    model: str
    provider: str
    requests: int
    tokens: int
    cost_usd: float
    cost_saved_usd: float
    avg_latency_ms: float
    min_latency_ms: float
    max_latency_ms: float
    cache_hits: int
    errors: int


class ModelAnalyticsResponse(BaseModel):
    window_hours: int
    models: list[ModelAnalyticsItem]


class LatencyAnalyticsResponse(BaseModel):
    window_hours: int
    sample_count: int
    p50_ms: float
    p95_ms: float
    p99_ms: float
    min_ms: float
    max_ms: float
    avg_ms: float
    histogram: dict[str, int]


class SpendWindow(BaseModel):
    date: str
    spend_usd: float
    reserved_usd: float
    uncertain_usd: float
    request_count: int


class MonthlySpendWindow(BaseModel):
    month: str
    spend_usd: float
    reserved_usd: float
    uncertain_usd: float
    request_count: int


class ActiveKeyBudget(BaseModel):
    key_prefix: str
    name: str
    daily_budget_usd: float
    monthly_budget_usd: float
    requests_24h: int
    tokens_24h: int


class BudgetAnalyticsResponse(BaseModel):
    today: SpendWindow
    month: MonthlySpendWindow
    active_key_budgets: list[ActiveKeyBudget]


class TierCatalogItem(BaseModel):
    name: str
    rpm: int
    tpm: int
    daily_budget_usd: float
    monthly_budget_usd: float
    max_keys: int
    shadow_evals: bool
    audit_trail: bool
    prometheus: bool
    analytics: bool
    description: str
    tier_rank: int


class TierCatalogResponse(BaseModel):
    tiers: list[TierCatalogItem]


class TierAssignmentItem(BaseModel):
    key_hash: str
    tier: str
    assigned_at: float
    assigned_by: str
    notes: str | None = None
    key_prefix: str | None = None
    key_name: str | None = None


class TierAssignmentsResponse(BaseModel):
    assignments: list[TierAssignmentItem]


class TierLimits(BaseModel):
    name: str
    rpm: int
    tpm: int
    daily_budget_usd: float
    monthly_budget_usd: float
    max_keys: int
    shadow_evals: bool
    audit_trail: bool
    prometheus: bool
    analytics: bool
    description: str


class TierAssignResponse(BaseModel):
    key_hash: str
    tier: str
    limits: TierLimits


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _db(request: Request) -> str:
    return str(request.app.state.db_path)


async def _flush_telemetry(request: Request) -> None:
    """Drain queued telemetry writes before reading analytics tables."""
    evals = getattr(request.app.state, "evals", None)
    pipeline = getattr(evals, "pipeline", None) if evals is not None else None
    if pipeline is not None and hasattr(pipeline, "flush"):
        await pipeline.flush()


def _clamp_hours(hours: int) -> int:
    return max(1, min(8760, hours))


def _percentile(sorted_vals: List[float], p: float) -> float:
    if not sorted_vals:
        return 0.0
    idx = int(len(sorted_vals) * p / 100)
    idx = min(idx, len(sorted_vals) - 1)
    return round(sorted_vals[idx], 3)


# ---------------------------------------------------------------------------
# Analytics endpoints
# ---------------------------------------------------------------------------


@router.get("/api/analytics/summary", response_model=AnalyticsSummaryResponse)
async def analytics_summary(request: Request) -> AnalyticsSummaryResponse:
    """Stats for the caller’s reporting scope over the last 24 hours."""
    scope = reporting_scope(request)
    await _flush_telemetry(request)
    db_path = _db(request)
    since = time.time() - 86_400
    with closing(sqlite3.connect(db_path, timeout=10.0)) as conn, conn:
        conn.row_factory = sqlite3.Row
        row = conn.execute(
            """
            SELECT
                COUNT(*)                                                                AS total_requests,
                COALESCE(SUM(prompt_tokens + completion_tokens), 0)                     AS total_tokens,
                COALESCE(SUM(cost_usd), 0.0)                                            AS total_cost_usd,
                COALESCE(SUM(cost_saved_usd), 0.0)                                      AS total_saved_usd,
                COALESCE(AVG(latency_ms), 0.0)                                          AS avg_latency_ms,
                COALESCE(SUM(CASE WHEN UPPER(status) != 'ERROR' THEN 1 ELSE 0 END), 0)  AS successful,
                COALESCE(SUM(CASE WHEN cache_hit = 1 THEN 1 ELSE 0 END), 0)             AS cache_hits,
                COALESCE(SUM(CASE WHEN UPPER(status) = 'ERROR' THEN 1 ELSE 0 END), 0)   AS errors
            FROM request_metrics
            WHERE timestamp >= ? AND (? IS NULL OR principal_id = ?)
            """,
            (since, *scope),
        ).fetchone()

        active_keys = conn.execute(
            "SELECT COUNT(*) FROM virtual_keys WHERE is_active = 1 AND (? IS NULL OR principal_id = ?)",
            scope,
        ).fetchone()[0]

        blocked = conn.execute(
            """
            SELECT COUNT(*) FROM audit_events
            WHERE event_type IN (
                'guardrail_block',
                'rate_limit_hit',
                'budget_exceeded',
                'rate_limit.exceeded',
                'budget.exceeded',
                'security.block'
            )
            AND timestamp >= ? AND (? IS NULL OR principal_id = ?)
            """,
            (since, *scope),
        ).fetchone()[0]

    d = dict(row) if row else {}
    total_requests = int(d.get("total_requests") or 0)
    cache_hits = int(d.get("cache_hits") or 0)
    return AnalyticsSummaryResponse.model_validate(
        {
            "window": "last_24h",
            "total_requests": total_requests,
            "successful_requests": int(d.get("successful") or 0),
            "cache_hits": cache_hits,
            "cache_hit_rate_pct": round(100 * cache_hits / max(1, total_requests), 2),
            "total_tokens": int(d.get("total_tokens") or 0),
            "total_cost_usd": round(float(d.get("total_cost_usd") or 0.0), 6),
            "total_saved_usd": round(float(d.get("total_saved_usd") or 0.0), 6),
            "avg_latency_ms": round(float(d.get("avg_latency_ms") or 0.0), 2),
            "errors": int(d.get("errors") or 0),
            "blocked_requests": int(blocked or 0),
            "active_keys": int(active_keys or 0),
            "generated_at": time.time(),
        }
    )


@router.get("/api/analytics/keys", response_model=KeyAnalyticsResponse)
async def analytics_per_key(request: Request, hours: int = 24) -> KeyAnalyticsResponse:
    """Per-virtual-key usage breakdown over the last N hours."""
    hours = _clamp_hours(hours)
    db_path = _db(request)
    TierManager(db_path)
    since_minute = int((time.time() - hours * 3600) // 60)
    with closing(sqlite3.connect(db_path, timeout=10.0)) as conn, conn:
        conn.row_factory = sqlite3.Row
        rows = conn.execute(
            """
            SELECT
                vk.key_prefix,
                vk.name,
                COALESCE(kt.tier, 'FREE')                 AS tier,
                vk.is_active,
                vk.rate_limit_rpm,
                vk.rate_limit_tpm,
                vk.daily_budget_usd,
                vk.monthly_budget_usd,
                COALESCE(SUM(krl.request_count), 0)       AS requests,
                COALESCE(SUM(krl.token_count), 0)         AS tokens
            FROM virtual_keys vk
            LEFT JOIN key_rate_limits krl
                ON vk.key_hash = krl.key_hash AND krl.window_minute >= ?
            LEFT JOIN key_tiers kt
                ON vk.key_hash = kt.key_hash
            GROUP BY
                vk.key_hash, vk.key_prefix, vk.name, kt.tier, vk.is_active,
                vk.rate_limit_rpm, vk.rate_limit_tpm, vk.daily_budget_usd, vk.monthly_budget_usd
            ORDER BY requests DESC, vk.created_at DESC
            LIMIT 50
            """,
            (since_minute,),
        ).fetchall()
    return KeyAnalyticsResponse.model_validate(
        {
            "window_hours": hours,
            "keys": [
                {
                    "key_prefix": r["key_prefix"],
                    "name": r["name"],
                    "tier": r["tier"],
                    "is_active": bool(r["is_active"]),
                    "rate_limit_rpm": int(r["rate_limit_rpm"]),
                    "rate_limit_tpm": int(r["rate_limit_tpm"]),
                    "daily_budget_usd": float(r["daily_budget_usd"]),
                    "monthly_budget_usd": float(r["monthly_budget_usd"]),
                    "requests": int(r["requests"]),
                    "tokens": int(r["tokens"]),
                }
                for r in rows
            ],
        }
    )


@router.get("/api/analytics/models", response_model=ModelAnalyticsResponse)
async def analytics_per_model(request: Request, hours: int = 24) -> ModelAnalyticsResponse:
    """Per-model usage and latency over the last N hours."""
    scope = reporting_scope(request)
    await _flush_telemetry(request)
    hours = _clamp_hours(hours)
    db_path = _db(request)
    since = time.time() - hours * 3600
    with closing(sqlite3.connect(db_path, timeout=10.0)) as conn, conn:
        conn.row_factory = sqlite3.Row
        rows = conn.execute(
            """
            SELECT
                model,
                provider,
                COUNT(*)                                                            AS requests,
                COALESCE(SUM(prompt_tokens + completion_tokens), 0)                 AS tokens,
                COALESCE(SUM(cost_usd), 0.0)                                        AS cost_usd,
                COALESCE(SUM(cost_saved_usd), 0.0)                                  AS cost_saved_usd,
                COALESCE(AVG(latency_ms), 0.0)                                      AS avg_latency_ms,
                COALESCE(MIN(latency_ms), 0.0)                                      AS min_latency_ms,
                COALESCE(MAX(latency_ms), 0.0)                                      AS max_latency_ms,
                COALESCE(SUM(CASE WHEN cache_hit = 1 THEN 1 ELSE 0 END), 0)         AS cache_hits,
                COALESCE(SUM(CASE WHEN UPPER(status) = 'ERROR' THEN 1 ELSE 0 END), 0) AS errors
            FROM request_metrics
            WHERE timestamp >= ? AND (? IS NULL OR principal_id = ?)
            GROUP BY model, provider
            ORDER BY requests DESC
            """,
            (since, *scope),
        ).fetchall()
    return ModelAnalyticsResponse.model_validate(
        {
            "window_hours": hours,
            "models": [
                {
                    **dict(r),
                    "tokens": int(r["tokens"]),
                    "cost_usd": round(float(r["cost_usd"]), 6),
                    "cost_saved_usd": round(float(r["cost_saved_usd"]), 6),
                    "avg_latency_ms": round(float(r["avg_latency_ms"]), 2),
                    "min_latency_ms": round(float(r["min_latency_ms"]), 2),
                    "max_latency_ms": round(float(r["max_latency_ms"]), 2),
                    "cache_hits": int(r["cache_hits"]),
                    "errors": int(r["errors"]),
                }
                for r in rows
            ],
        }
    )


@router.get("/api/analytics/latency", response_model=LatencyAnalyticsResponse)
async def analytics_latency(request: Request, hours: int = 24) -> LatencyAnalyticsResponse:
    """Latency histogram and percentiles (p50 / p95 / p99) over the last N hours."""
    scope = reporting_scope(request)
    await _flush_telemetry(request)
    hours = _clamp_hours(hours)
    db_path = _db(request)
    since = time.time() - hours * 3600
    with closing(sqlite3.connect(db_path, timeout=10.0)) as conn, conn:
        raw = conn.execute(
            "SELECT latency_ms FROM request_metrics WHERE timestamp >= ? AND (? IS NULL OR principal_id = ?) AND latency_ms IS NOT NULL ORDER BY latency_ms",
            (since, *scope),
        ).fetchall()
    vals = sorted(float(r[0]) for r in raw if r[0] is not None)
    buckets = [0, 50, 100, 200, 500, 1000, 2000, 5000]
    histogram: Dict[str, int] = {}
    for i in range(len(buckets) - 1):
        label = f"{buckets[i]}-{buckets[i + 1]}ms"
        histogram[label] = sum(1 for v in vals if buckets[i] <= v < buckets[i + 1])
    histogram[f"{buckets[-1]}ms+"] = sum(1 for v in vals if v >= buckets[-1])
    return LatencyAnalyticsResponse.model_validate(
        {
            "window_hours": hours,
            "sample_count": len(vals),
            "p50_ms": _percentile(vals, 50),
            "p95_ms": _percentile(vals, 95),
            "p99_ms": _percentile(vals, 99),
            "min_ms": round(vals[0], 3) if vals else 0,
            "max_ms": round(vals[-1], 3) if vals else 0,
            "avg_ms": round(sum(vals) / len(vals), 3) if vals else 0,
            "histogram": histogram,
        }
    )


@router.get("/api/analytics/budget", response_model=BudgetAnalyticsResponse)
async def analytics_budget(request: Request) -> BudgetAnalyticsResponse:
    """Daily and monthly spend burn rate with configured virtual-key limits."""
    await _flush_telemetry(request)
    db_path = _db(request)
    today_key = time.strftime("%Y-%m-%d", time.gmtime())
    month_key = today_key[:7]
    since_minute = int((time.time() - 86_400) // 60)
    with closing(sqlite3.connect(db_path, timeout=10.0)) as conn, conn:
        conn.row_factory = sqlite3.Row
        daily = conn.execute(
            "SELECT COALESCE(SUM(spend_usd),0), COALESCE(SUM(request_count),0) FROM daily_spend WHERE day_key = ?",
            (today_key,),
        ).fetchone()
        monthly = conn.execute(
            "SELECT COALESCE(SUM(spend_usd),0), COALESCE(SUM(request_count),0) FROM daily_spend WHERE day_key LIKE ?",
            (f"{month_key}%",),
        ).fetchone()
        exposures = conn.execute(
            """
            SELECT state, SUM(CASE WHEN day_key = ? THEN amount ELSE 0 END), SUM(amount)
            FROM (
                SELECT state, day_key, CASE WHEN state = 'reserved' THEN reserved_ns ELSE charged_ns END AS amount
                FROM provider_attempts
                WHERE state IN ('reserved', 'uncertain') AND day_key BETWEEN ? AND ?
            )
            GROUP BY state
            """,
            (today_key, month_key + "-01", today_key),
        ).fetchall()
        exposure_by_state = {
            state: (today / NANODOLLARS, month / NANODOLLARS) for state, today, month in exposures
        }
        reserved_today, reserved_month = exposure_by_state.get("reserved", (0.0, 0.0))
        uncertain_today, uncertain_month = exposure_by_state.get("uncertain", (0.0, 0.0))
        per_key = conn.execute(
            """
            SELECT
                vk.key_prefix,
                vk.name,
                vk.daily_budget_usd,
                vk.monthly_budget_usd,
                COALESCE(SUM(krl.request_count), 0) AS requests_24h,
                COALESCE(SUM(krl.token_count), 0)   AS tokens_24h
            FROM virtual_keys vk
            LEFT JOIN key_rate_limits krl
                ON vk.key_hash = krl.key_hash AND krl.window_minute >= ?
            WHERE vk.is_active = 1
            GROUP BY vk.key_hash, vk.key_prefix, vk.name, vk.daily_budget_usd, vk.monthly_budget_usd
            ORDER BY tokens_24h DESC, requests_24h DESC
            LIMIT 20
            """,
            (since_minute,),
        ).fetchall()

    return BudgetAnalyticsResponse.model_validate(
        {
            "today": {
                "date": today_key,
                "spend_usd": round(float(daily[0]), 6),
                "reserved_usd": reserved_today,
                "uncertain_usd": uncertain_today,
                "request_count": int(daily[1]),
            },
            "month": {
                "month": month_key,
                "spend_usd": round(float(monthly[0]), 6),
                "reserved_usd": reserved_month,
                "uncertain_usd": uncertain_month,
                "request_count": int(monthly[1]),
            },
            "active_key_budgets": [
                {
                    "key_prefix": r["key_prefix"],
                    "name": r["name"],
                    "daily_budget_usd": float(r["daily_budget_usd"]),
                    "monthly_budget_usd": float(r["monthly_budget_usd"]),
                    "requests_24h": int(r["requests_24h"]),
                    "tokens_24h": int(r["tokens_24h"]),
                }
                for r in per_key
            ],
        }
    )


# ---------------------------------------------------------------------------
# Tier endpoints
# ---------------------------------------------------------------------------


class TierAssignRequest(BaseModel):
    key_hash: str
    tier: str
    assigned_by: Optional[str] = "admin"
    notes: Optional[str] = None


@router.get("/api/tiers/catalog", response_model=TierCatalogResponse)
async def tiers_catalog() -> TierCatalogResponse:
    """Return all available plan tiers with their limits and feature flags."""
    return TierCatalogResponse(
        tiers=[
            TierCatalogItem.model_validate({**asdict(t), "tier_rank": TIER_ORDER.index(t.name)})
            for t in TIERS.values()
        ]
    )


@router.get("/api/tiers/assignments", response_model=TierAssignmentsResponse)
async def tiers_assignments(request: Request) -> TierAssignmentsResponse:
    """List current key → tier assignments."""
    tm = getattr(request.app.state, "tiers", None) or TierManager(_db(request))
    return TierAssignmentsResponse(
        assignments=[TierAssignmentItem.model_validate(item) for item in tm.list_tier_assignments()]
    )


@router.post("/api/tiers/assign", response_model=TierAssignResponse)
async def assign_tier(
    request: Request,
    body: TierAssignRequest,
) -> TierAssignResponse:
    """Assign or upgrade a virtual key to a named tier."""
    db_path = _db(request)
    tm = getattr(request.app.state, "tiers", None) or TierManager(db_path)
    with closing(sqlite3.connect(db_path, timeout=10.0)) as conn, conn:
        target = conn.execute(
            "SELECT principal_id FROM virtual_keys WHERE key_hash = ?", (body.key_hash,)
        ).fetchone()
    if not target:
        raise HTTPException(status_code=404, detail="Virtual key not found.")
    try:
        result = tm.assign_tier(
            key_hash=body.key_hash,
            tier_name=body.tier,
            assigned_by=request.state.auth_context.principal_id,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    from sentinelgate.services.audit import record_audit_event

    try:
        record_audit_event(
            db_path=db_path,
            event_type="tier.assigned",
            principal_id=target[0],
            subject=target[0] or "",
            action="assign_tier",
            outcome="success",
            detail=f"tier={result['tier']}",
        )
    except Exception:
        pass
    return TierAssignResponse.model_validate(result)
