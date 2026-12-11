"""Bounded A/B cache embedding workloads for a supplied source revision."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import random
import resource
import threading
import time
import tracemalloc
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, Sequence

import numpy as np

from sentinelgate.services import cache as cache_module
from sentinelgate.services.cache import RequestCacheKey, SemanticCache


def _percentiles(values: Sequence[float]) -> dict[str, float]:
    return {
        name: float(np.percentile(values, quantile, method="higher"))
        for name, quantile in (("p50", 50), ("p95", 95), ("p99", 99))
    }


def _rss_bytes() -> int:
    raw = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return int(raw if platform.system() == "Darwin" else raw * 1024)


def _name(index: int) -> str:
    chars: list[str] = []
    value = index
    while True:
        value, digit = divmod(value, 26)
        chars.append(chr(ord("a") + digit))
        if value == 0:
            break
    return "City" + "".join(reversed(chars))


def _key(index: int) -> RequestCacheKey:
    text = f"Name the capital city of {_name(index)}."
    return RequestCacheKey.build(
        "phase5dr-adversarial-tenant",
        "openai/mock-model",
        "openai",
        [{"role": "user", "content": text}],
        {"temperature": 0.0},
        {"profile": "phase5dr-adversarial-v1"},
        semantic=True,
    )


class DelayedEmbedder:
    def __init__(self, delay_seconds: float) -> None:
        self.delay_seconds = delay_seconds
        self.calls = 0
        self.active = 0
        self.peak_active = 0
        self.lock = threading.Lock()

    def embed(self, texts, **kwargs):
        with self.lock:
            self.calls += 1
            self.active += 1
            self.peak_active = max(self.peak_active, self.active)
        try:
            time.sleep(self.delay_seconds)
            for text in texts:
                seed = sum(text.encode("utf-8")) % (2**32)
                vector = np.random.default_rng(seed).standard_normal(384).astype(np.float32)
                yield vector
        finally:
            with self.lock:
                self.active -= 1


def _workload(name: str, count: int) -> list[RequestCacheKey]:
    hot = _key(0)
    unique = [_key(index + 1) for index in range(count)]
    if name == "repeated":
        return [hot] * count
    if name == "unique":
        return unique
    if name == "mixed":
        return [hot if index % 2 == 0 else unique[index] for index in range(count)]
    raise ValueError(f"unsupported workload: {name}")


def _one_trial(
    cache: SemanticCache,
    embedder: DelayedEmbedder,
    name: str,
    count: int,
    workers: int,
) -> dict[str, Any]:
    lock = getattr(cache, "_embedding_cache_lock")
    with lock:
        cache._embedding_vectors.clear()
        pending = getattr(cache, "_embedding_inflight", {})
        if pending:
            raise RuntimeError("profile started with pending single-flight identities")
    embedder.calls = 0
    embedder.peak_active = 0
    keys = _workload(name, count)
    first_wave = threading.Barrier(workers)
    latencies = [0.0] * count
    errors: list[str] = []

    def invoke(index: int) -> None:
        if index < workers:
            first_wave.wait(timeout=10)
        key = keys[index]
        started = time.perf_counter_ns()
        try:
            result = cache._request_vector(key.semantic_prompt, key)
            if result is None or result.shape != (384,):
                raise RuntimeError("invalid vector result")
        except Exception as exc:  # benchmark reports errors rather than hiding them
            errors.append(type(exc).__name__)
        latencies[index] = (time.perf_counter_ns() - started) / 1_000_000

    rss_before = _rss_bytes()
    tracemalloc.start()
    tracemalloc.reset_peak()
    cpu_start = time.process_time()
    wall_start = time.perf_counter()
    try:
        with ThreadPoolExecutor(max_workers=workers) as pool:
            list(pool.map(invoke, range(count)))
    finally:
        elapsed = time.perf_counter() - wall_start
        cpu_seconds = time.process_time() - cpu_start
        traced_current, traced_peak = tracemalloc.get_traced_memory()
        tracemalloc.stop()
    with lock:
        pending_after = len(getattr(cache, "_embedding_inflight", {}))
        retained = len(cache._embedding_vectors)
    return {
        "workload": name,
        "requests": count,
        "workers": workers,
        "latency_ms": _percentiles(latencies),
        "elapsed_ms": elapsed * 1000.0,
        "throughput_requests_per_second": count / elapsed,
        "embedding_invocations": embedder.calls,
        "peak_simultaneous_embedding_calls": embedder.peak_active,
        "errors": errors,
        "process_peak_rss_before_bytes": rss_before,
        "process_peak_rss_after_bytes": _rss_bytes(),
        "python_tracemalloc_current_bytes": traced_current,
        "python_tracemalloc_peak_bytes": traced_peak,
        "retained_vector_entries": retained,
        "pending_identities_after": pending_after,
        "process_cpu_percent": 100 * cpu_seconds / max(elapsed, 1e-9),
    }


def _large_input_profile(repeats: int = 3) -> list[dict[str, Any]]:
    observations: list[dict[str, Any]] = []
    for size in (1 * 1024 * 1024, 9 * 1024 * 1024):
        text = "x" * size
        latencies: list[float] = []
        peaks: list[int] = []
        for _ in range(repeats):
            tracemalloc.start()
            tracemalloc.reset_peak()
            started = time.perf_counter_ns()
            RequestCacheKey.build(
                "phase5dr-large-input-tenant",
                "openai/mock-model",
                "openai",
                [{"role": "user", "content": text}],
                {},
                {},
            )
            latencies.append((time.perf_counter_ns() - started) / 1_000_000)
            peaks.append(tracemalloc.get_traced_memory()[1])
            tracemalloc.stop()
        observations.append(
            {
                "input_text_bytes": size,
                "repeats": repeats,
                "canonicalization_latency_ms": _percentiles(latencies),
                "python_tracemalloc_peak_bytes_max": max(peaks),
                "raw_text_recorded": False,
            }
        )
        del text
    return observations


def run(
    *,
    revision: str,
    workloads: Sequence[str],
    workers: Sequence[int],
    trials: int,
    requests: int,
    seed: int,
    delay_ms: float,
) -> dict[str, Any]:
    if not revision or any(c.isspace() for c in revision):
        raise ValueError("revision label must be a nonempty single token")
    if set(workloads) - {"repeated", "unique", "mixed"} or not workloads:
        raise ValueError("workloads must be selected from repeated, unique, mixed")
    if any(type(n) is not int or n not in (1, 4, 16, 32) for n in workers):
        raise ValueError("workers must be one of 1, 4, 16, 32")
    if type(trials) is not int or not 3 <= trials <= 10:
        raise ValueError("trials must be in [3, 10]")
    if type(requests) is not int or not 32 <= requests <= 1024 or requests % 2:
        raise ValueError("requests must be even and in [32, 1024]")
    if not 0 <= delay_ms <= 20:
        raise ValueError("delay_ms must be in [0, 20]")

    cache = SemanticCache(memory_only=True)
    embedder = DelayedEmbedder(delay_ms / 1000.0)
    cache.embedding_model = embedder
    # Fully counterbalance arm ordering by deterministic shuffled cell order.
    cells = [(name, worker) for name in workloads for worker in workers]
    rng = random.Random(seed)
    rows: list[dict[str, Any]] = []
    try:
        for trial in range(trials):
            order = cells.copy()
            rng.shuffle(order)
            for name, worker_count in order:
                row = _one_trial(cache, embedder, name, requests, worker_count)
                row["trial"] = trial + 1
                rows.append(row)
    finally:
        cache.close()
    return {
        "schema": 1,
        "evidence_type": "bounded_synthetic_embedding_contention_profile",
        "revision": revision,
        "cache_module_sha256": hashlib.sha256(Path(cache_module.__file__).read_bytes()).hexdigest(),
        "environment": {
            "platform": platform.platform(),
            "processor": platform.processor(),
            "logical_cpus": os.cpu_count(),
            "python": platform.python_version(),
            "source_revision": revision,
        },
        "configuration": {
            "seed": seed,
            "trials": trials,
            "requests_per_cell": requests,
            "workers": list(workers),
            "delay_ms_per_encoder_call": delay_ms,
            "encoder": "deterministic local synthetic vector generator",
            "network": False,
            "provider_calls": 0,
            "request_text_recorded": False,
            "singleflight_identity_capacity": 64,
            "embedding_lru_capacity": 64,
        },
        "trials": rows,
        "large_input_identity_profile": _large_input_profile(),
        "limitations": [
            "Synthetic encoder isolates coordination and memory behavior; it is not ONNX latency.",
            "ThreadPool worker count bounds active computations in this harness; the cache class alone does not globally cap direct external callers.",
            "Process RSS is cumulative high-water; tracemalloc does not include all native allocations.",
            "Request identities are synthetic capital-query fixtures and do not estimate production duplicate rates.",
        ],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--revision", required=True)
    parser.add_argument("--workloads", nargs="+", default=["repeated", "unique", "mixed"])
    parser.add_argument("--workers", nargs="+", type=int, default=[1, 4, 16])
    parser.add_argument("--trials", type=int, default=3)
    parser.add_argument("--requests", type=int, default=128)
    parser.add_argument("--seed", type=int, default=20261212)
    parser.add_argument("--delay-ms", type=float, default=1.0)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    result = run(
        revision=args.revision,
        workloads=args.workloads,
        workers=args.workers,
        trials=args.trials,
        requests=args.requests,
        seed=args.seed,
        delay_ms=args.delay_ms,
    )
    args.output.parent.mkdir(parents=True, exist_ok=True)
    temporary = args.output.with_name(f".{args.output.name}.tmp")
    temporary.write_text(json.dumps(result, sort_keys=True, indent=2) + "\n")
    os.replace(temporary, args.output)
    print(json.dumps({"output": str(args.output), "cells": len(result["trials"])}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
