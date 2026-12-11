"""Paired offline profile of bounded semantic-query embedding memoization.

The baseline clears the new memo before each real cache lookup to reproduce the
former recompute-on-hit behavior. Both arms use the same in-memory SQLite row,
pinned BGE encoder, exact request keys, cosine calculation, and response checks.
"""

from __future__ import annotations

import argparse
import json
import os
import platform
import resource
import statistics
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any, Sequence

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import numpy as np

from sentinelgate.services.cache import (
    _MAX_EMBEDDING_CACHE_ENTRIES,
    RequestCacheKey,
    SemanticCache,
)

_CANDIDATE_SQL = """SELECT id, embedding FROM semantic_cache
                   WHERE tenant_id = ? AND model = ? AND system_hash = ? AND tools_hash = ?
                     AND expires_at > ? ORDER BY id DESC LIMIT ?"""


def _percentiles(values: Sequence[float]) -> dict[str, float | int]:
    ordered = sorted(values)
    if not ordered:
        raise ValueError("At least one timing sample is required.")

    def at(q: float) -> float:
        index = max(0, min(len(ordered) - 1, int(np.ceil(q * len(ordered))) - 1))
        return ordered[index]

    return {
        "count": len(ordered),
        "p50_ms": at(0.50),
        "p95_ms": at(0.95),
        "p99_ms": at(0.99),
        "mean_ms": statistics.fmean(ordered),
    }


def _timed(function, repeats: int) -> dict[str, float | int]:
    samples = []
    for _ in range(repeats):
        started = time.perf_counter_ns()
        function()
        samples.append((time.perf_counter_ns() - started) / 1_000_000)
    return _percentiles(samples)


def _request_key(prompt: str, *, principal: str = "phase5cr-synthetic") -> RequestCacheKey:
    return RequestCacheKey.build(
        principal,
        "openai/mock-model",
        "openai",
        [{"role": "user", "content": prompt}],
        {"temperature": 0.0, "max_tokens": 2048},
        {"policy_version": "phase5cr-v1"},
        semantic=True,
    )


def run(*, seed: int = 20261213, repetitions: int = 200, trials: int = 5) -> dict[str, Any]:
    if type(seed) is not int or not 0 <= seed <= 2**32 - 1:
        raise ValueError("seed must be an integer in [0, 2**32-1].")
    if type(repetitions) is not int or not 20 <= repetitions <= 5000:
        raise ValueError("repetitions must be in [20, 5000].")
    if type(trials) is not int or not 3 <= trials <= 20:
        raise ValueError("trials must be in [3, 20].")

    init_started = time.perf_counter_ns()
    cache = SemanticCache(memory_only=True, similarity_threshold=0.89)
    init_ms = (time.perf_counter_ns() - init_started) / 1_000_000
    if cache.model_status != "ready" or cache.embedding_model is None:
        cache.close()
        raise RuntimeError(f"Pinned offline BGE initialization failed: {cache.model_status}")

    original = _request_key("What is the capital of France?")
    alternate = _request_key("Name the capital city of France.")
    if original.semantic_prompt is None or alternate.semantic_prompt is None:
        cache.close()
        raise AssertionError("The fixture must satisfy the current semantic eligibility parser.")
    response = {"choices": [{"message": {"content": "Paris."}, "finish_reason": "stop"}]}
    if not cache.store_request(original, response):
        cache.close()
        raise RuntimeError("Unable to seed the in-memory semantic cache fixture.")
    assert cache._memory is not None
    candidates = cache._memory.execute(
        _CANDIDATE_SQL,
        (
            alternate.principal,
            alternate.model,
            alternate.context_hash,
            cache._vector_space,
            time.monotonic(),
            64,
        ),
    ).fetchall()
    if len(candidates) != 1:
        cache.close()
        raise AssertionError(f"Expected one production-eligible candidate, got {len(candidates)}.")

    baseline_vector = cache._request_vector(alternate.semantic_prompt)
    cache._embedding_vectors.clear()
    memo_vector = cache._request_vector(alternate.semantic_prompt, alternate)
    if baseline_vector is None or memo_vector is None:
        cache.close()
        raise RuntimeError("Unable to calculate the baseline and memoized vectors.")
    maximum_absolute_delta = float(np.max(np.abs(baseline_vector - memo_vector)))
    if not np.array_equal(baseline_vector, memo_vector):
        cache.close()
        raise AssertionError("Memoization changed pinned embedding values.")

    exact_timing = _timed(lambda: cache.lookup_request(original), repetitions)

    def assert_semantic_hit() -> None:
        result = cache.lookup_request(alternate)
        if (
            result is None
            or result.kind != "semantic"
            or result.response["choices"][0]["message"]["content"] != "Paris."
        ):
            raise AssertionError("The semantic cache decision or response changed.")

    result_trials: list[dict[str, Any]] = []
    for trial in range(trials):
        variant_order = (
            ("uncached", "memoized") if (seed + trial) % 2 == 0 else ("memoized", "uncached")
        )
        arm_results = {}
        for variant in variant_order:
            if variant == "uncached":

                def uncached_lookup() -> None:
                    cache._embedding_vectors.clear()
                    assert_semantic_hit()

                for _ in range(10):
                    uncached_lookup()
                arm_results[variant] = _timed(uncached_lookup, repetitions)
            else:
                cache._embedding_vectors.clear()
                if cache._request_vector(alternate.semantic_prompt, alternate) is None:
                    raise RuntimeError("Unable to warm the bounded query memo.")
                for _ in range(10):
                    assert_semantic_hit()
                arm_results[variant] = _timed(assert_semantic_hit, repetitions)
        result_trials.append({"trial": trial, "variant_order": variant_order, "arms": arm_results})

    memory_bytes = sum(vector.nbytes for vector in cache._embedding_vectors.values())
    report = {
        "schema_version": 1,
        "evidence_type": "local_synthetic_cache_performance_ab",
        "git_revision": subprocess.run(
            ["git", "rev-parse", "HEAD"], check=True, capture_output=True, text=True
        ).stdout.strip(),
        "environment": {
            "platform": platform.platform(),
            "machine": platform.machine(),
            "logical_cpu_count": os.cpu_count(),
            "python": platform.python_version(),
            "numpy": np.__version__,
            "sqlite": __import__("sqlite3").sqlite_version,
            "embedding_contract": cache._vector_space,
            "embedding_status": cache.model_status,
            "cold_model_initialization_ms": init_ms,
            "process_peak_rss_bytes": int(
                resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
                * (1 if sys.platform == "darwin" else 1024)
            ),
        },
        "configuration": {
            "seed": seed,
            "repetitions_per_arm_per_trial": repetitions,
            "trials": trials,
            "warmup_calls_per_arm": 10,
            "eligible_candidate_rows": len(candidates),
            "semantic_prompt_forms_for_context": 2,
            "cache_capacity_entries": 1024,
            "embedding_memo_capacity_entries": _MAX_EMBEDDING_CACHE_ENTRIES,
            "provider_calls": 0,
            "network": False,
            "production_database_touched": False,
        },
        "embedding_vector_parity": {
            "bitwise_identical": True,
            "maximum_absolute_delta": maximum_absolute_delta,
        },
        "exact_lookup_latency_uncached_semantic_memo": exact_timing,
        "paired_semantic_lookup_trials": result_trials,
        "embedding_memo": {
            "entries_after_run": len(cache._embedding_vectors),
            "stored_vector_bytes": memory_bytes,
            "contains_raw_prompt_text": False,
            "key_scope": ["principal", "model", "context_hash", "exact_hash", "vector_space"],
            "per_cache_instance": True,
        },
        "limitations": [
            "One verified prompt paraphrase family and a synthetic response test the existing narrow eligibility path only.",
            "The uncached arm clears the in-memory vector memo before each lookup to emulate the former implementation.",
            "This profile excludes ASGI, authentication, Pydantic validation, guardrails, accounting/audit, and HTTP serialization; the separate runtime lab measures complete gateway requests.",
        ],
    }
    cache.close()
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=int, default=20261213)
    parser.add_argument("--repetitions", type=int, default=200)
    parser.add_argument("--trials", type=int, default=5)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    report = run(seed=args.seed, repetitions=args.repetitions, trials=args.trials)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    tmp = args.output.with_name(f".{args.output.name}.tmp")
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=args.output.parent,
            prefix=f".{args.output.name}.",
            delete=False,
        ) as handle:
            tmp = Path(handle.name)
            json.dump(report, handle, sort_keys=True, separators=(",", ":"), allow_nan=False)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp, args.output)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise
    print(
        json.dumps(
            {"output": str(args.output), "trials": len(report["paired_semantic_lookup_trials"])}
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
