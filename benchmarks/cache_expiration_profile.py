"""Bounded synthetic expiry-storm profile for the production SQLite cache schema."""

from __future__ import annotations

import argparse
import json
import os
import platform
import statistics
import subprocess
import tempfile
import time
from pathlib import Path
from typing import Any
from unittest.mock import patch

from sentinelgate.services import cache as cache_module
from sentinelgate.services.cache import RequestCacheKey, SemanticCache

_MAX_ROWS = 1024


def _seed_expired(cache: SemanticCache, count: int) -> None:
    connection = cache._memory
    if connection is None:
        raise RuntimeError("Cache was closed before expiry fixture setup.")
    rows = [
        (
            "phase5d-expiry-tenant",
            "openai/mock-model",
            "expiry-context",
            "expiry-tools",
            f"{index:064x}",
            "",
            b"",
            '{"choices":[]}',
            0,
            0,
            900.0,
            999.0,
        )
        for index in range(count)
    ]
    with cache._connect() as conn:
        conn.executemany(
            """INSERT INTO semantic_cache
            (tenant_id, model, system_hash, tools_hash, prompt_hash, prompt_text,
             embedding, response_json, prompt_tokens, completion_tokens, created_at, expires_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            rows,
        )


def _expired_count(cache: SemanticCache) -> int:
    connection = cache._memory
    if connection is None:
        return 0
    return int(connection.execute("SELECT COUNT(*) FROM semantic_cache").fetchone()[0])


def _trial(count: int, trial: int) -> dict[str, Any]:
    def no_model(self: SemanticCache) -> None:
        self.embedding_model = None
        self.model_status = "degraded_exact_match_only"

    with patch.object(SemanticCache, "_init_embedder", no_model):
        cache = SemanticCache(memory_only=True)
    now = [1000.0]
    original_monotonic = cache_module.time.monotonic
    cache_module.time.monotonic = lambda: now[0]
    key = RequestCacheKey.build(
        "phase5d-expiry-tenant",
        "openai/mock-model",
        "openai",
        [{"role": "user", "content": f"expiry miss {trial}"}],
        {},
        {},
    )
    try:
        _seed_expired(cache, count)
        started = time.perf_counter_ns()
        match = cache.lookup_request(key)
        elapsed_ms = (time.perf_counter_ns() - started) / 1_000_000
        if match is not None or _expired_count(cache) != 0:
            raise RuntimeError("Expired entries remained eligible after cleanup.")
        connection = cache._memory
        assert connection is not None
        plan = [
            str(row[3])
            for row in connection.execute(
                "EXPLAIN QUERY PLAN DELETE FROM semantic_cache WHERE expires_at <= ?",
                (now[0],),
            ).fetchall()
        ]
        return {
            "trial": trial,
            "expired_entries": count,
            "cleanup_lookup_ms": elapsed_ms,
            "plan": plan,
        }
    finally:
        cache_module.time.monotonic = original_monotonic
        cache.close()


def run(trials: int = 5) -> dict[str, Any]:
    if type(trials) is not int or not 3 <= trials <= 20:
        raise ValueError("trials must be in [3, 20].")
    groups = {
        str(count): [_trial(count, trial) for trial in range(1, trials + 1)]
        for count in (0, 256, _MAX_ROWS)
    }
    summary = {}
    for count, results in groups.items():
        samples = sorted(row["cleanup_lookup_ms"] for row in results)

        def at(q: float) -> float:
            index = max(0, min(len(samples) - 1, int(q * len(samples) + 0.999999) - 1))
            return samples[index]

        summary[count] = {
            "trials": trials,
            "cleanup_lookup_ms": {
                "p50": at(0.50),
                "p95": at(0.95),
                "p99": at(0.99),
                "mean": statistics.fmean(samples),
            },
            "expired_rows_remaining": 0,
        }
    return {
        "schema": 1,
        "evidence_type": "synthetic_bounded_sqlite_expiry_storm_profile",
        "git_revision": subprocess.run(
            ["git", "rev-parse", "HEAD"], check=True, capture_output=True, text=True
        ).stdout.strip(),
        "environment": {
            "platform": platform.platform(),
            "python": platform.python_version(),
            "processor": platform.processor(),
            "logical_cpu_count": os.cpu_count(),
            "sqlite": __import__("sqlite3").sqlite_version,
        },
        "configuration": {
            "trials_per_population": trials,
            "populations": [0, 256, _MAX_ROWS],
            "production_entry_cap": _MAX_ROWS,
            "clock": "deterministic monotonic=1000; expired_at=999",
            "database": "in-memory production schema; expired rows inserted directly as fixtures",
            "response_text_or_prompts_recorded": False,
            "network": False,
            "provider_calls": 0,
        },
        "summary": summary,
        "trials": groups,
        "limitations": [
            "Rows are synthetic fixtures inserted directly, not populated by request traffic.",
            "Measures one serialized expiry cleanup and exact miss, not sustained concurrent traffic.",
            "All measurements are local SQLite microbenchmarks, not gateway latency.",
        ],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--trials", type=int, default=5)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    result = run(args.trials)
    payload = json.dumps(result, sort_keys=True, indent=2) + "\n"
    with tempfile.NamedTemporaryFile(
        mode="w",
        encoding="utf-8",
        dir=args.output.parent,
        prefix=f".{args.output.name}.",
        delete=False,
    ) as handle:
        temporary = Path(handle.name)
        handle.write(payload)
    try:
        os.replace(temporary, args.output)
    finally:
        temporary.unlink(missing_ok=True)
    print(json.dumps({"output": str(args.output), "populations": len(result["summary"])}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
