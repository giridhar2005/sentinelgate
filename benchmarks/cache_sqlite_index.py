"""Controlled SQLite A/B benchmark for the semantic candidate index.

Uses the production semantic-cache schema and query against two in-memory
databases with identical deterministic rows. No model is loaded and no prompts,
responses, provider calls, or production database are involved.
"""

from __future__ import annotations

import argparse
import json
import os
import platform
import random
import sqlite3
import statistics
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sentinelgate.core.database import init_cache_schema

_N = 1024
_VECTOR_SPACE = "1:BAAI/bge-small-en-v1.5:offline-fixture:384:<f4:l2"
_QUERY = """SELECT id, embedding FROM semantic_cache
           WHERE tenant_id = ? AND model = ? AND system_hash = ? AND tools_hash = ?
             AND expires_at > ? ORDER BY id DESC LIMIT ?"""
_INDEX = "CREATE INDEX idx_cache_semantic_scope_recent ON semantic_cache(tenant_id, model, system_hash, tools_hash, id DESC)"
_NOW = 1000.0


def _percentiles(samples: list[float]) -> dict[str, float]:
    values = sorted(samples)

    def at(q: float) -> float:
        index = max(0, min(len(values) - 1, int(q * len(values) + 0.999999) - 1))
        return values[index]

    return {
        "p50_ms": at(0.50),
        "p95_ms": at(0.95),
        "p99_ms": at(0.99),
        "mean_ms": statistics.fmean(values),
    }


def _rows(scenario: str, seed: int) -> list[tuple[Any, ...]]:
    rng = random.Random(seed)
    blob = bytes((rng.randrange(256) for _ in range(384 * 4)))
    response = '{"choices":[{"message":{"role":"assistant","content":"fixture"}}]}'
    rows = []
    for i in range(_N):
        if scenario == "hot_scope":
            tenant, model, context = "tenant-0", "model-0", "context-0"
        else:
            tenant = f"tenant-{i % 8}"
            model = f"model-{(i // 8) % 4}"
            context = f"context-{(i // 32) % 8}"
        rows.append(
            (
                tenant,
                model,
                context,
                _VECTOR_SPACE,
                f"{i:064x}",
                "",
                blob,
                response,
                0,
                0,
                _NOW,
                _NOW + 3600,
            )
        )
    return rows


def _connect(with_index: bool, rows: list[tuple[Any, ...]]) -> tuple[sqlite3.Connection, float]:
    conn = sqlite3.connect(":memory:")
    conn.execute("PRAGMA temp_store=MEMORY")
    init_cache_schema(conn)
    if with_index:
        conn.execute(_INDEX)
    started = time.perf_counter_ns()
    conn.executemany(
        """INSERT INTO semantic_cache
        (tenant_id, model, system_hash, tools_hash, prompt_hash, prompt_text, embedding,
         response_json, prompt_tokens, completion_tokens, created_at, expires_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        rows,
    )
    conn.commit()
    return conn, (time.perf_counter_ns() - started) / 1_000_000


def _measure_variant(
    with_index: bool,
    rows: list[tuple[Any, ...]],
    scope: tuple[str, str, str],
    *,
    reads: int,
    writes: int,
) -> dict[str, Any]:
    conn, bulk_insert_ms = _connect(with_index, rows)
    params = (*scope, _VECTOR_SPACE, _NOW, 64)
    plan = [list(row) for row in conn.execute("EXPLAIN QUERY PLAN " + _QUERY, params)]
    reference = conn.execute(_QUERY, params).fetchall()
    if not reference:
        conn.close()
        raise RuntimeError("The benchmark fixture produced no eligible candidates.")

    for _ in range(20):
        conn.execute(_QUERY, params).fetchall()
    read_samples: list[float] = []
    for _ in range(reads):
        started = time.perf_counter_ns()
        result = conn.execute(_QUERY, params).fetchall()
        read_samples.append((time.perf_counter_ns() - started) / 1_000_000)
        if result != reference:
            conn.close()
            raise AssertionError("Candidate-index query changed selected rows or order.")

    write_samples: list[float] = []
    for step in range(writes):
        record = list(rows[-1])
        record[4] = f"write-{step:060d}"
        record[10] = _NOW + step + 1
        record[11] = _NOW + 3600 + step + 1
        started = time.perf_counter_ns()
        conn.execute("DELETE FROM semantic_cache WHERE expires_at <= ?", (_NOW,))
        conn.execute(
            """DELETE FROM semantic_cache WHERE id IN (
                 SELECT id FROM semantic_cache ORDER BY id DESC LIMIT -1 OFFSET ?
               )""",
            (_N - 1,),
        )
        conn.execute(
            """INSERT INTO semantic_cache
            (tenant_id, model, system_hash, tools_hash, prompt_hash, prompt_text, embedding,
             response_json, prompt_tokens, completion_tokens, created_at, expires_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            record,
        )
        conn.commit()
        write_samples.append((time.perf_counter_ns() - started) / 1_000_000)

    page_size = conn.execute("PRAGMA page_size").fetchone()[0]
    pages = conn.execute("PRAGMA page_count").fetchone()[0]
    entries = conn.execute("SELECT count(*) FROM semantic_cache").fetchone()[0]
    conn.close()
    if entries != _N:
        raise AssertionError(f"Cache cap fixture changed size: {entries} != {_N}")
    return {
        "index_enabled": with_index,
        "candidate_count": len(reference),
        "bulk_insert_1024_ms": bulk_insert_ms,
        "read_latency": _percentiles(read_samples),
        "insert_plus_eviction_latency": _percentiles(write_samples),
        "database_page_bytes": page_size * pages,
        "sqlite_query_plan": plan,
        "result_order_verified": True,
        "entry_count_after_writes": entries,
    }


def run(
    *, seed: int = 20261212, repetitions: int = 5, reads: int = 400, writes: int = 40
) -> dict[str, Any]:
    if not 1 <= repetitions <= 20 or not 20 <= reads <= 10_000 or not 1 <= writes <= 1000:
        raise ValueError("repetitions, reads, or writes exceeds the registered benchmark bounds.")
    rng = random.Random(seed)
    rounds = []
    for repetition in range(repetitions):
        for scenario in ("hot_scope", "partitioned_scope"):
            rows = _rows(scenario, seed + repetition)
            scope = (
                ("tenant-0", "model-0", "context-0")
                if scenario == "hot_scope"
                else ("tenant-0", "model-0", "context-0")
            )
            order = [False, True]
            rng.shuffle(order)
            variants = {}
            for enabled in order:
                label = "composite_index" if enabled else "current_index"
                variants[label] = _measure_variant(enabled, rows, scope, reads=reads, writes=writes)
            rounds.append(
                {
                    "repetition": repetition,
                    "scenario": scenario,
                    "variant_order": ["composite_index" if x else "current_index" for x in order],
                    "variants": variants,
                }
            )
    return {
        "schema_version": 1,
        "evidence_type": "synthetic_sqlite_index_microbenchmark",
        "git_revision": subprocess.run(
            ["git", "rev-parse", "HEAD"], check=True, capture_output=True, text=True
        ).stdout.strip(),
        "hardware": {
            "platform": platform.platform(),
            "machine": platform.machine(),
            "processor": platform.processor(),
            "logical_cpu_count": os.cpu_count(),
            "sqlite": sqlite3.sqlite_version,
        },
        "configuration": {
            "cache_population": _N,
            "production_cap": _N,
            "candidate_limit": 64,
            "repetitions": repetitions,
            "reads_per_variant_repetition": reads,
            "writes_per_variant_repetition": writes,
            "seed": seed,
            "warmup_reads": 20,
            "network": False,
            "provider_calls": 0,
            "embedding_calls": 0,
            "production_database_touched": False,
        },
        "rounds": rounds,
        "limitations": [
            "Synthetic fixed-width embeddings, responses, and timestamps test SQLite behavior, not production request composition.",
            "Read and write timings exclude embedding generation, Python gateway work, auth, billing, and HTTP serialization.",
            "The composite-index variant is a research candidate and was not enabled in production by this script.",
        ],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=int, default=20261212)
    parser.add_argument("--repetitions", type=int, default=5)
    parser.add_argument("--reads", type=int, default=400)
    parser.add_argument("--writes", type=int, default=40)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    report = run(seed=args.seed, repetitions=args.repetitions, reads=args.reads, writes=args.writes)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    tmp = args.output.with_name(f".{args.output.name}.tmp")
    try:
        with tmp.open("w", encoding="utf-8") as handle:
            json.dump(report, handle, sort_keys=True, separators=(",", ":"), allow_nan=False)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp, args.output)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise
    print(json.dumps({"output": str(args.output), "rounds": len(report["rounds"])}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
