from __future__ import annotations

import json
import sqlite3
import time
from contextlib import closing
from typing import Any, Dict, Optional

import numpy as np

from sentinelgate.services.evaluation import EvaluationProvenance, EvaluationResult
from sentinelgate.services.telemetry_queue import AsyncTelemetryPipeline

_EVAL_CAPACITY = 100_000


class EvalsManager:
    """Telemetry logging, performance metrics aggregation, and shadow evaluations."""

    def __init__(self, db_path: str = "sentinelgate.db", sample_rate: float = 0.10):
        self.db_path = db_path
        self.sample_rate = sample_rate
        self.pipeline = AsyncTelemetryPipeline(db_path=db_path)

    def log_request(
        self,
        request_id: str,
        model: str,
        provider: str,
        latency_ms: float,
        cache_hit: bool,
        prompt_tokens: int,
        completion_tokens: int,
        cost_usd: float,
        cost_saved_usd: float = 0.0,
        ttft_ms: float = 0.0,
        status: str = "UPSTREAM",
        prompt_snippet: str = "",
        similarity_score: float = 0.0,
        timing_breakdown: Optional[Dict[str, float]] = None,
        response_snippet: str = "",
        *,
        principal_id: Optional[str] = None,
    ):
        self.pipeline.enqueue_request(
            request_id=request_id,
            model=model,
            provider=provider,
            latency_ms=latency_ms,
            cache_hit=cache_hit,
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            cost_usd=cost_usd,
            cost_saved_usd=cost_saved_usd,
            ttft_ms=ttft_ms,
            status=status,
            prompt_snippet=prompt_snippet,
            similarity_score=similarity_score,
            timing_breakdown=timing_breakdown,
            response_snippet=response_snippet,
            principal_id=principal_id,
        )

    def log_guardrail_event(
        self,
        request_id: str,
        event_type: str,
        threat_detail: str,
        blocked: bool,
        *,
        principal_id: Optional[str] = None,
    ):
        self.pipeline.enqueue_guardrail(
            request_id=request_id,
            event_type=event_type,
            threat_detail=threat_detail,
            blocked=blocked,
            principal_id=principal_id,
        )

    def record_evaluation(self, provenance: EvaluationProvenance, result: EvaluationResult) -> int:
        """Record one outcome for each sample and run. Replays must be idempotent."""
        payload = provenance.model_dump_json()
        values = (
            provenance.run_id,
            provenance.dataset,
            provenance.dataset_version,
            provenance.sample_id,
            provenance.method,
            result.outcome.value,
            result.score,
            result.reason,
            payload,
        )
        with closing(sqlite3.connect(self.db_path, timeout=5.0)) as conn, conn:
            conn.execute("BEGIN IMMEDIATE")
            seen = conn.execute(
                """SELECT id, method, outcome, score, reason, provenance FROM evaluation_results
                   WHERE run_id = ? AND dataset = ? AND dataset_version = ? AND sample_id = ?""",
                values[:4],
            ).fetchone()
            if seen is not None:
                if tuple(seen[1:]) != values[4:]:
                    raise ValueError("Conflicting outcome for the same evaluation sample and run.")
                return int(seen[0])
            if (
                conn.execute("SELECT COUNT(*) FROM evaluation_results").fetchone()[0]
                >= _EVAL_CAPACITY
            ):
                raise OverflowError("Evaluation store is full.")
            row = conn.execute(
                """INSERT INTO evaluation_results
                   (run_id, dataset, dataset_version, sample_id, method, outcome, score, reason,
                    provenance, timestamp) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?) RETURNING id""",
                (*values, time.time()),
            ).fetchone()
            return int(row[0])

    def get_metrics_summary(self) -> Dict[str, Any]:
        self.pipeline._flush_sync_drain()
        with closing(sqlite3.connect(self.db_path, timeout=15.0)) as conn:
            conn.row_factory = sqlite3.Row
            agg = dict(
                conn.execute("""
                SELECT COUNT(*) as total_requests, SUM(cache_hit) as cache_hits,
                       SUM(cost_usd) as total_cost, SUM(cost_saved_usd) as total_saved,
                       SUM(prompt_tokens) as total_prompt_tokens, SUM(completion_tokens) as total_completion_tokens
                FROM request_metrics
            """).fetchone()
                or {}
            )

            latencies = [
                r[0]
                for r in conn.execute(
                    "SELECT latency_ms FROM request_metrics ORDER BY latency_ms ASC"
                ).fetchall()
            ]
            p50 = float(np.percentile(latencies, 50)) if latencies else 0.0
            p95 = float(np.percentile(latencies, 95)) if latencies else 0.0
            avg_ttft = float(
                conn.execute(
                    "SELECT AVG(ttft_ms) FROM request_metrics WHERE ttft_ms > 0"
                ).fetchone()[0]
                or 0.0
            )

            shadow_agg = dict(
                conn.execute("""
                SELECT COUNT(*) AS total_evals, COUNT(score) AS valid_evals,
                       SUM(CASE WHEN method = 'judge_preference_v1' AND score >= 7 THEN 1 ELSE 0 END)
                           AS total_wins,
                       COUNT(CASE WHEN method = 'judge_preference_v1' THEN score END) AS valid_judgments,
                       AVG(CASE WHEN method = 'judge_preference_v1' THEN score END) AS avg_score
                FROM evaluation_results
            """).fetchone()
            )
            outcomes = [
                dict(row)
                for row in conn.execute("""
                SELECT method, outcome, COUNT(*) AS count FROM evaluation_results GROUP BY method, outcome
            """)
            ]

            recent_requests = [
                dict(r)
                for r in conn.execute(
                    """
                    SELECT request_id, model, provider, latency_ms, cache_hit, prompt_tokens,
                           completion_tokens, cost_usd, cost_saved_usd, timestamp, ttft_ms,
                           COALESCE(status, CASE WHEN cache_hit = 1 THEN 'CACHE_HIT' ELSE 'UPSTREAM' END) as status,
                           '' AS prompt_snippet,
                           COALESCE(similarity_score, 0.0) as similarity_score,
                           COALESCE(timing_breakdown, '{}') as timing_breakdown,
                           '' AS response_snippet
                    FROM request_metrics ORDER BY id DESC LIMIT 50
                    """
                ).fetchall()
            ]

            recent_shadows = [
                self._export_result(row)
                for row in conn.execute(
                    "SELECT * FROM evaluation_results ORDER BY id DESC LIMIT 10"
                )
            ]

            guardrail_count = (
                conn.execute("SELECT COUNT(*) FROM guardrail_events WHERE blocked = 1").fetchone()[
                    0
                ]
                or 0
            )
            scrubbed_count = (
                conn.execute(
                    "SELECT COUNT(*) FROM guardrail_events WHERE event_type = 'SECRET_REDACTED'"
                ).fetchone()[0]
                or 0
            )

        total_req = agg.get("total_requests") or 0
        cache_hits = agg.get("cache_hits") or 0
        hit_rate = round((cache_hits / total_req * 100), 1) if total_req > 0 else 0.0

        total_evals = shadow_agg.get("total_evals") or 0
        wins = shadow_agg.get("total_wins") or 0
        valid_judgments = shadow_agg.get("valid_judgments") or 0
        win_rate = round(wins / valid_judgments * 100, 1) if valid_judgments else None

        return {
            "total_requests": total_req,
            "cache_hits": cache_hits,
            "cache_hit_rate": hit_rate,
            "total_cost_usd": round(agg.get("total_cost") or 0.0, 6),
            "total_saved_usd": round(agg.get("total_saved") or 0.0, 6),
            "total_prompt_tokens": agg.get("total_prompt_tokens") or 0,
            "total_completion_tokens": agg.get("total_completion_tokens") or 0,
            "p50_latency_ms": round(p50, 1),
            "p95_latency_ms": round(p95, 1),
            "avg_ttft_ms": round(avg_ttft, 1),
            "blocked_guardrail_events": guardrail_count,
            "secrets_scrubbed": scrubbed_count,
            "shadow_evals": {
                "total_evals": total_evals,
                "total_wins": wins,
                "win_rate": win_rate,
                "avg_score": shadow_agg.get("avg_score"),
                "valid_evals": shadow_agg.get("valid_evals", 0),
                "valid_judgments": valid_judgments,
                "outcomes": outcomes,
            },
            "recent_requests": recent_requests,
            "recent_shadow_evals": recent_shadows,
        }

    @staticmethod
    def _export_result(row: sqlite3.Row) -> dict[str, Any]:
        provenance = json.loads(row["provenance"])
        return {
            "id": row["id"],
            "outcome": row["outcome"],
            "reason_code": row["reason"],
            "score": row["score"],
            "parity_win": (
                row["score"] >= 7
                if row["method"] == "judge_preference_v1" and row["score"] is not None
                else None
            ),
            "provenance": provenance,
            "timestamp": row["timestamp"],
        }

    def export_evaluations(
        self, limit: int = 100, after_id: int = 0, through_id: int | None = None
    ) -> dict[str, Any]:
        bound = max(1, min(1000, limit))
        with closing(sqlite3.connect(self.db_path, timeout=5.0)) as conn, conn:
            conn.row_factory = sqlite3.Row
            conn.execute("BEGIN")
            latest = conn.execute("SELECT COALESCE(MAX(id), 0) FROM evaluation_results").fetchone()[
                0
            ]
            watermark = latest if through_id is None else min(latest, through_id)
            rows = conn.execute(
                "SELECT * FROM evaluation_results WHERE id > ? AND id <= ? ORDER BY id LIMIT ?",
                (after_id, watermark, bound + 1),
            ).fetchall()
            legacy = conn.execute("SELECT COUNT(*) FROM shadow_evals").fetchone()[0]
        return {
            "schema_version": 1,
            "dataset": [self._export_result(row) for row in rows[:bound]],
            "through_id": watermark,
            "next_after_id": rows[bound - 1]["id"] if len(rows) > bound else None,
            "unverified_legacy_count": legacy,
        }
