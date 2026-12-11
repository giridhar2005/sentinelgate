"""Bounded local profile of the real SQLite and BGE cache lookup path.

Rows above the runtime's 1,024-entry cap are inserted directly into a temporary
in-memory cache only to expose index/search scaling. They never touch the
configured gateway database. No provider is called and no prompt text is saved.
"""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import os
import platform
import resource
import statistics
import subprocess
import sys
import tempfile
import time
from dataclasses import replace
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path
from typing import Callable, Sequence, TypeVar

import numpy as np

from sentinelgate.core.runtime import BoundedWorkers
from sentinelgate.core.runtime_metrics import RuntimeMetrics, current_metrics
from sentinelgate.services.cache import RequestCacheKey, SemanticCache

_T = TypeVar("_T")
_CANDIDATE_SQL = """SELECT id, embedding FROM semantic_cache
                   WHERE tenant_id = ? AND model = ? AND system_hash = ? AND tools_hash = ?
                     AND expires_at > ? ORDER BY id DESC LIMIT ?"""
_WORKERS = (1, 4, 16)
_PROMPT_QUERY = "Name the capital city of France."
_PROMPT_CACHE = _PROMPT_QUERY


def _version(package: str) -> str | None:
    try:
        return version(package)
    except PackageNotFoundError:
        return None


def _rss_peak_bytes() -> int:
    raw = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return int(raw if sys.platform == "darwin" else raw * 1024)


def _hardware_model() -> str | None:
    if sys.platform == "darwin":
        result = subprocess.run(
            ["sysctl", "-n", "machdep.cpu.brand_string"],
            check=False,
            capture_output=True,
            text=True,
        )
        return result.stdout.strip() or None
    return platform.processor() or None


def _summary(samples_ms: Sequence[float]) -> dict[str, float | int]:
    ordered = sorted(samples_ms)
    if not ordered:
        return {"count": 0}

    def percentile(q: float) -> float:
        index = max(0, min(len(ordered) - 1, int(np.ceil(q * len(ordered))) - 1))
        return ordered[index]

    return {
        "count": len(ordered),
        "p50_ms": percentile(0.50),
        "p95_ms": percentile(0.95),
        "p99_ms": percentile(0.99),
        "mean_ms": statistics.fmean(ordered),
    }


def _measure(function: Callable[[], _T], repeats: int) -> tuple[dict[str, float | int], _T]:
    samples = []
    value: _T
    cpu_start = time.process_time()
    wall_start = time.perf_counter()
    for _ in range(repeats):
        started = time.perf_counter_ns()
        value = function()
        samples.append((time.perf_counter_ns() - started) / 1_000_000)
    elapsed = max(time.perf_counter() - wall_start, 1e-12)
    cpu_seconds = time.process_time() - cpu_start
    result = _summary(samples)
    result["process_cpu_percent"] = 100.0 * cpu_seconds / elapsed
    return result, value


def _insert_rows(
    cache: SemanticCache, key: RequestCacheKey, vector: np.ndarray, start: int, end: int
) -> None:
    assert cache._memory is not None
    vector_blob = vector.tobytes()
    now = time.monotonic()
    response_json = '{"object":"chat.completion","choices":[{"index":0,"message":{"role":"assistant","content":"Paris"},"finish_reason":"stop"}]}'
    with cache._connect() as conn:
        for batch_start in range(start, end, 512):
            records = []
            for index in range(batch_start, min(end, batch_start + 512)):
                prompt_hash = (
                    key.exact_hash
                    if index == 0
                    else hashlib.sha256(f"profile-row:{index}".encode()).hexdigest()
                )
                records.append(
                    (
                        key.principal,
                        key.model,
                        key.context_hash,
                        cache._vector_space,
                        prompt_hash,
                        vector_blob,
                        response_json,
                        now,
                        now + 3600,
                    )
                )
            conn.executemany(
                """INSERT INTO semantic_cache
                (tenant_id, model, system_hash, tools_hash, temperature, prompt_hash, prompt_text,
                 embedding, response_json, prompt_tokens, completion_tokens, created_at, expires_at)
                VALUES (?, ?, ?, ?, 0, ?, '', ?, ?, 0, 0, ?, ?)""",
                records,
            )


def _database_bytes(cache: SemanticCache) -> int:
    assert cache._memory is not None
    page_count = cache._memory.execute("PRAGMA page_count").fetchone()[0]
    page_size = cache._memory.execute("PRAGMA page_size").fetchone()[0]
    return int(page_count * page_size)


def _queue_probe(
    cache: SemanticCache, key: RequestCacheKey, workers_count: int, requests: int
) -> dict[str, object]:
    metrics = RuntimeMetrics()
    token = current_metrics.set(metrics)
    workers = BoundedWorkers(workers_count, max(workers_count, requests))

    async def execute() -> list[float]:
        latencies_ms: list[float] = []

        async def measured_lookup() -> None:
            started_ns = time.perf_counter_ns()
            await workers.run(cache.lookup_request, key)
            latencies_ms.append((time.perf_counter_ns() - started_ns) / 1_000_000)

        await asyncio.gather(*(measured_lookup() for _ in range(requests)))
        return latencies_ms

    try:
        cpu_started = time.process_time()
        started = time.perf_counter_ns()
        request_latencies = asyncio.run(execute())
        elapsed = (time.perf_counter_ns() - started) / 1_000_000
        cpu_seconds = time.process_time() - cpu_started
        lines = metrics.prometheus()
    finally:
        asyncio.run(workers.close())
        current_metrics.reset(token)
    queue_lines = [line for line in lines if 'stage="worker_queue"' in line]
    return {
        "workers": workers_count,
        "requests": requests,
        "batch_elapsed_ms": elapsed,
        "request_latency_ms": _summary(request_latencies),
        "process_cpu_percent": 100.0 * cpu_seconds / max(elapsed / 1000.0, 1e-12),
        "queue_histogram": queue_lines,
    }


def run_profile(
    *,
    sizes: Sequence[int],
    iterations: int = 40,
    max_database_mib: int = 256,
    queue_requests: int = 64,
) -> dict[str, object]:
    if not sizes or any(type(size) is not int or size < 1 or size > 100_000 for size in sizes):
        raise ValueError("sizes must be non-empty integers between 1 and 100000.")
    if type(iterations) is not int or not 5 <= iterations <= 1000:
        raise ValueError("iterations must be in [5, 1000].")
    if type(max_database_mib) is not int or not 64 <= max_database_mib <= 1024:
        raise ValueError("max_database_mib must be in [64, 1024].")
    if type(queue_requests) is not int or not 16 <= queue_requests <= 256:
        raise ValueError("queue_requests must be in [16, 256].")

    init_started = time.perf_counter_ns()
    cache = SemanticCache(memory_only=True)
    init_ms = (time.perf_counter_ns() - init_started) / 1_000_000
    if cache.model_status != "ready" or cache.embedding_model is None:
        cache.close()
        raise RuntimeError(f"Pinned offline BGE initialization failed: {cache.model_status}")
    key = RequestCacheKey.build(
        "phase5ar-synthetic-principal",
        "openai/gpt-4o-mini",
        "openai",
        [{"role": "user", "content": _PROMPT_QUERY}],
        {"temperature": 0.0, "max_tokens": 2048},
        {"policy_version": "profile-v1"},
        semantic=True,
    )
    assert key.semantic_prompt is not None
    first_embedding_started = time.perf_counter_ns()
    cached_vector = cache._request_vector(_PROMPT_CACHE)
    query_embedding_started = time.perf_counter_ns()
    query_vector = cache._request_vector(key.semantic_prompt)
    first_embedding_ms = (query_embedding_started - first_embedding_started) / 1_000_000
    query_embedding_ms = (time.perf_counter_ns() - query_embedding_started) / 1_000_000
    if cached_vector is None or query_vector is None:
        cache.close()
        raise RuntimeError("Pinned offline BGE did not return normalized vectors.")
    forced_miss = replace(key, exact_hash=hashlib.sha256(b"forced-semantic-miss").hexdigest())
    miss_key = replace(
        key, semantic_prompt=None, exact_hash=hashlib.sha256(b"exact-miss").hexdigest()
    )

    results: list[dict[str, object]] = []
    previous = 0
    for population in sorted(set(sizes)):
        estimate_bytes = population * (cached_vector.nbytes + 512)
        if estimate_bytes > max_database_mib * 1024 * 1024:
            cache.close()
            raise MemoryError(
                f"Population {population} conservative estimate ({estimate_bytes} bytes) exceeds configured in-memory cap."
            )
        _insert_rows(cache, key, cached_vector, previous, population)
        previous = population
        db_bytes = _database_bytes(cache)
        limit_bytes = max_database_mib * 1024 * 1024
        if db_bytes > limit_bytes:
            cache.close()
            raise MemoryError(
                f"Population {population} exceeded configured in-memory database cap ({db_bytes} > {limit_bytes})."
            )
        assert cache._memory is not None
        plan = [
            tuple(row)
            for row in cache._memory.execute(
                "EXPLAIN QUERY PLAN " + _CANDIDATE_SQL,
                (
                    key.principal,
                    key.model,
                    key.context_hash,
                    cache._vector_space,
                    time.monotonic(),
                    64,
                ),
            ).fetchall()
        ]

        exact_hit_key = key
        exact_miss, _ = _measure(lambda: cache.lookup_request(miss_key), iterations)
        exact_hit, _ = _measure(lambda: cache.lookup_request(exact_hit_key), iterations)
        memory = cache._memory
        assert memory is not None
        sql_profile, candidates = _measure(
            lambda: memory.execute(
                _CANDIDATE_SQL,
                (
                    key.principal,
                    key.model,
                    key.context_hash,
                    cache._vector_space,
                    time.monotonic(),
                    64,
                ),
            ).fetchall(),
            iterations,
        )
        scoring_profile, _ = _measure(
            lambda: _score_candidate_blobs(query_vector, [row[1] for row in candidates]), iterations
        )
        embedding_profile, _ = _measure(
            lambda: cache._request_vector(key.semantic_prompt), iterations
        )
        semantic_profile, match = _measure(lambda: cache.lookup_request(forced_miss), iterations)
        if match is None or match.kind != "semantic":
            cache.close()
            raise RuntimeError("Semantic performance fixture did not produce a semantic cache hit.")
        serialization_profile, _ = _measure(
            lambda: json.dumps(match.response, sort_keys=True, separators=(",", ":")), iterations
        )
        concurrent = []
        if population <= 1024 or population == max(sizes):
            for worker_count in _WORKERS:
                concurrent.append(_queue_probe(cache, forced_miss, worker_count, queue_requests))
        results.append(
            {
                "population": population,
                "production_population_cap": 1024,
                "outside_production_cap": population > 1024,
                "database_page_bytes": db_bytes,
                "process_peak_rss_bytes": _rss_peak_bytes(),
                "sqlite_query_plan": plan,
                "candidate_rows_returned": len(candidates),
                "exact_hit_lookup": exact_hit,
                "exact_miss_lookup": exact_miss,
                "candidate_sql": sql_profile,
                "embedding_cpu": embedding_profile,
                "vector_scoring": scoring_profile,
                "semantic_lookup_complete": semantic_profile,
                "response_serialization": serialization_profile,
                "concurrency": concurrent,
            }
        )

    cache.close()
    return {
        "schema_version": 1,
        "evidence_type": "local_synthetic_cache_performance_fixture",
        "created_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "git_revision": subprocess.run(
            ["git", "rev-parse", "HEAD"], check=True, capture_output=True, text=True
        ).stdout.strip(),
        "environment": {
            "python": platform.python_version(),
            "platform": platform.platform(),
            "machine": platform.machine(),
            "processor": _hardware_model(),
            "logical_cpu_count": os.cpu_count(),
            "numpy": _version("numpy"),
            "onnxruntime": _version("onnxruntime"),
            "starlette": _version("starlette"),
            "sqlite": __import__("sqlite3").sqlite_version,
            "embedding_contract": cache._vector_space,
            "embedding_status": cache.model_status,
            "cold_model_initialization_ms": init_ms,
            "first_embedding_call_ms": first_embedding_ms,
            "second_embedding_call_ms": query_embedding_ms,
        },
        "configuration": {
            "sizes": list(sorted(set(sizes))),
            "iterations_per_stage": iterations,
            "max_database_mib": max_database_mib,
            "queue_requests_per_worker_count": queue_requests,
            "worker_counts": list(_WORKERS),
            "concurrency_includes_embedding": True,
            "offline_model_only": True,
            "upstream_calls": 0,
            "configured_database_touched": False,
        },
        "populations": results,
        "limitations": [
            "Rows beyond 1,024 are direct in-memory diagnostic inserts that bypass the production insertion cap and eviction only to profile read-index scaling.",
            "Synthetic prompts and repeated embeddings do not model production traffic distribution or answer correctness.",
            "Process peak RSS is a high-water mark for this process, not an isolated per-cache delta.",
            "The concurrency probe uses production BoundedWorkers but a local direct cache call, not complete gateway work.",
        ],
    }


def _score_candidate_blobs(query: np.ndarray, blobs: Sequence[bytes]) -> list[float]:
    scores: list[float] = []
    for blob in blobs:
        if len(blob) != query.nbytes:
            continue
        vector = np.frombuffer(blob, dtype="<f4")
        if not np.isfinite(vector).all() or not np.isclose(np.linalg.norm(vector), 1.0, atol=1e-5):
            continue
        score = float(np.dot(query, vector))
        if np.isfinite(score):
            scores.append(min(1.0, score))
    return scores


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sizes", default="16,64,256,1024,10000,100000")
    parser.add_argument("--iterations", type=int, default=40)
    parser.add_argument("--max-database-mib", type=int, default=256)
    parser.add_argument("--queue-requests", type=int, default=64)
    parser.add_argument(
        "--output", type=Path, default=Path("benchmarks/artifacts/phase5ar/cache_profile.json")
    )
    args = parser.parse_args()
    sizes = [int(part) for part in args.sizes.split(",") if part]
    report = run_profile(
        sizes=sizes,
        iterations=args.iterations,
        max_database_mib=args.max_database_mib,
        queue_requests=args.queue_requests,
    )
    args.output.parent.mkdir(parents=True, exist_ok=True)
    temporary_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=args.output.parent,
            prefix=f".{args.output.name}.",
            delete=False,
        ) as handle:
            temporary_path = Path(handle.name)
            json.dump(report, handle, sort_keys=True, separators=(",", ":"), allow_nan=False)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary_path, args.output)
    except BaseException:
        if temporary_path is not None:
            temporary_path.unlink(missing_ok=True)
        raise
    print(json.dumps({"output": str(args.output), "populations": len(set(sizes))}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
