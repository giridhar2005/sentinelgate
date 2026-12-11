"""Paired cold-key profile of scoped semantic embedding single-flight."""

from __future__ import annotations

import argparse
import json
import os
import platform
import resource
import subprocess
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, Sequence

import numpy as np

from sentinelgate.services import cache as cache_module
from sentinelgate.services.cache import RequestCacheKey, SemanticCache


def _percentile(values: Sequence[float], quantile: float) -> float:
    return float(np.percentile(values, quantile, method="higher"))


def _run_batch(
    cache: SemanticCache,
    key: RequestCacheKey,
    workers: int,
    *,
    singleflight: bool,
) -> dict[str, Any]:
    with cache._embedding_cache_lock:
        if cache._embedding_inflight:
            raise RuntimeError("Cannot start a profile batch with pending embeddings.")
        cache._embedding_vectors.clear()

    original_capacity = cache_module._MAX_INFLIGHT_EMBEDDINGS
    cache_module._MAX_INFLIGHT_EMBEDDINGS = original_capacity if singleflight else 0
    barrier = threading.Barrier(workers)

    def one(_: int) -> tuple[float, np.ndarray | None]:
        barrier.wait(timeout=30)
        started = time.perf_counter_ns()
        vector = cache._request_vector(key.semantic_prompt, key)
        return (time.perf_counter_ns() - started) / 1_000_000, vector

    cpu_start = time.process_time()
    wall_start = time.perf_counter()
    try:
        with ThreadPoolExecutor(max_workers=workers) as pool:
            samples = list(pool.map(one, range(workers)))
    finally:
        cache_module._MAX_INFLIGHT_EMBEDDINGS = original_capacity
    elapsed = time.perf_counter() - wall_start
    vectors = [vector for _, vector in samples]
    if not vectors or any(vector is None for vector in vectors):
        raise RuntimeError("The pinned encoder failed during the concurrent profile.")
    reference = vectors[0]
    if reference is None or any(not np.array_equal(reference, vector) for vector in vectors):
        raise RuntimeError("Concurrent vectors differ for one frozen request identity.")
    return {
        "workers": workers,
        "singleflight_enabled": singleflight,
        "embedding_calls": cache_module_count(cache),
        "batch_elapsed_ms": elapsed * 1000.0,
        "task_latency_ms": {
            "p50": _percentile([duration for duration, _ in samples], 50),
            "p95": _percentile([duration for duration, _ in samples], 95),
            "p99": _percentile([duration for duration, _ in samples], 99),
        },
        "process_cpu_percent": 100.0 * (time.process_time() - cpu_start) / max(elapsed, 1e-9),
        "process_peak_rss_bytes": _peak_rss_bytes(),
        "all_vectors_bitwise_equal": True,
        "retained_vectors": len(cache._embedding_vectors),
        "pending_after_batch": len(cache._embedding_inflight),
    }


def cache_module_count(cache: SemanticCache) -> int:
    return int(getattr(cache.embedding_model, "profile_call_count", 0))


def _peak_rss_bytes() -> int:
    raw = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return int(raw if platform.system() == "Darwin" else raw * 1024)


def _hardware_model() -> str | None:
    if platform.system() != "Darwin":
        return platform.processor() or None
    result = subprocess.run(
        ["sysctl", "-n", "hw.model"], check=False, capture_output=True, text=True
    )
    return result.stdout.strip() or None


def run(*, workers: Sequence[int], trials: int) -> dict[str, Any]:
    if not workers or any(type(worker) is not int or not 1 <= worker <= 16 for worker in workers):
        raise ValueError("workers must be integers in [1, 16].")
    if type(trials) is not int or not 3 <= trials <= 10:
        raise ValueError("trials must be in [3, 10].")

    init_started = time.perf_counter_ns()
    cache = SemanticCache(memory_only=True)
    init_ms = (time.perf_counter_ns() - init_started) / 1_000_000
    model = cache.embedding_model
    if cache.model_status != "ready" or model is None:
        cache.close()
        raise RuntimeError(f"Pinned offline BGE initialization failed: {cache.model_status}")

    class CountedEmbedder:
        def __init__(self, inner: Any) -> None:
            self.inner = inner
            self.profile_call_count = 0
            self._lock = threading.Lock()

        def embed(self, *args: Any, **kwargs: Any) -> Any:
            with self._lock:
                self.profile_call_count += 1
            return self.inner.embed(*args, **kwargs)

    counted = CountedEmbedder(model)
    cache.embedding_model = counted
    key = RequestCacheKey.build(
        "phase5d-profile-tenant",
        "openai/mock-model",
        "openai",
        [{"role": "user", "content": "Name the capital city of France."}],
        {"temperature": 0.0},
        {"policy_version": "phase5d-singleflight-v1"},
        semantic=True,
    )
    if key.semantic_prompt is None:
        cache.close()
        raise RuntimeError("Frozen profile request was unexpectedly ineligible.")

    trials_out: list[dict[str, Any]] = []
    try:
        # Warm ONNX/runtime initialization without priming the measured identity.
        cache._request_vector("warmup without a cache identity")
        with cache._embedding_cache_lock:
            cache._embedding_vectors.clear()
        counted.profile_call_count = 0
        for trial in range(trials):
            for worker in workers:
                modes = (False, True) if trial % 2 == 0 else (True, False)
                for mode in modes:
                    trial_start = counted.profile_call_count
                    row = _run_batch(cache, key, worker, singleflight=mode)
                    row["trial"] = trial + 1
                    row["embedding_calls_this_batch"] = row.pop("embedding_calls") - trial_start
                    trials_out.append(row)
    finally:
        cache.close()

    return {
        "schema": 1,
        "evidence_type": "local_synthetic_cold_embedding_singleflight_profile",
        "git_revision": subprocess.run(
            ["git", "rev-parse", "HEAD"], check=True, capture_output=True, text=True
        ).stdout.strip(),
        "environment": {
            "platform": platform.platform(),
            "processor": platform.processor(),
            "hardware_model": _hardware_model(),
            "machine": platform.machine(),
            "logical_cpu_count": os.cpu_count(),
            "python": platform.python_version(),
            "model_contract": cache._vector_space,
            "model_initialization_ms": init_ms,
        },
        "configuration": {
            "workers": list(workers),
            "trials_per_mode": trials,
            "inflight_capacity": cache_module._MAX_INFLIGHT_EMBEDDINGS,
            "request_text_recorded": False,
            "network": False,
            "provider_calls": 0,
            "database_access": False,
            "singleflight_off_arm": "sets pending-map capacity to zero; retains identical embedding LRU behavior",
        },
        "trials": trials_out,
        "limitations": [
            "Cold here means cold per-request embedding memo; ONNX model initialization and one unrelated warmup are excluded.",
            "One synthetic fully scoped request identity does not estimate real traffic duplicate rates.",
            "This profiles embedding computation only; it does not coalesce SQLite lookups or upstream model requests.",
            "Process RSS is cumulative high-water memory and cannot isolate pending-future allocations.",
        ],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers", nargs="+", type=int, default=[1, 4, 16])
    parser.add_argument("--trials", type=int, default=3)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    result = run(workers=args.workers, trials=args.trials)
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
    print(json.dumps({"output": str(args.output), "trials": len(result["trials"])}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
