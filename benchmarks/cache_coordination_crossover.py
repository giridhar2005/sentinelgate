"""Paired cold embedding coordination diagnostic. It makes no upstream calls."""

from __future__ import annotations

import argparse
import json
import random
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

from benchmarks.cache_adversarial_profile import DelayedEmbedder, _key, _percentiles, _rss_bytes
from sentinelgate.services import cache as cache_module
from sentinelgate.services.cache import RequestCacheKey, SemanticCache

SEEDS = (34631, 62983)
REPETITIONS = 5
WAVES = 16


def sample(waves: list[list[RequestCacheKey]], workers: int, enabled: bool) -> dict:
    model = DelayedEmbedder(0.001)
    with patch.object(SemanticCache, "_init_embedder", return_value=None):
        cache = SemanticCache(memory_only=True)
    cache.embedding_model = model

    def invoke(key: RequestCacheKey, barrier: threading.Barrier) -> tuple[float, float]:
        admitted = time.perf_counter_ns()
        barrier.wait(timeout=10)
        started = time.perf_counter_ns()
        vector = cache._request_vector(key.semantic_prompt, key)
        finished = time.perf_counter_ns()
        if vector is None or vector.shape != (384,):
            raise RuntimeError("Missing benchmark embedding.")
        return (finished - started) / 1e6, (started - admitted) / 1e6

    latencies: list[tuple[float, float]] = []
    limit = cache_module._MAX_INFLIGHT_EMBEDDINGS if enabled else 0
    try:
        with (
            patch.object(cache_module, "_MAX_INFLIGHT_EMBEDDINGS", limit),
            ThreadPoolExecutor(max_workers=workers) as pool,
        ):
            warm = threading.Barrier(workers)
            for future in [pool.submit(invoke, _key(10_000 + i), warm) for i in range(workers)]:
                future.result()
            model.calls = model.peak_active = 0
            cpu_start, wall_start = time.process_time(), time.perf_counter()
            for wave in waves:
                barrier = threading.Barrier(workers)
                futures = [pool.submit(invoke, key, barrier) for key in wave]
                latencies.extend(future.result() for future in futures)
            elapsed, cpu = time.perf_counter() - wall_start, time.process_time() - cpu_start
        assert not cache._embedding_inflight
        return {
            "enabled": enabled,
            "requests": len(latencies),
            "errors": 0,
            "encoder_calls": model.calls,
            "peak_encoder_calls": model.peak_active,
            "provider_attempts": 0,
            "latency_ms": _percentiles([latency for latency, _ in latencies]),
            "wave_arrival_skew_ms": _percentiles([wait for _, wait in latencies]),
            "requests_per_second": len(latencies) / elapsed,
            "process_cpu_seconds": cpu,
            "process_peak_rss_bytes": _rss_bytes(),
        }
    finally:
        cache.close()


def run() -> list[dict]:
    results = []
    for seed in SEEDS:
        randomizer = random.Random(seed)
        for repetition in range(REPETITIONS):
            for workers in (4, 16):
                for duplicate_pairs in sorted({0, 1, workers // 4, workers // 2}):
                    waves = []
                    for wave in range(WAVES):
                        keys = [_key(wave * workers + i) for i in range(workers - duplicate_pairs)]
                        keys.extend(keys[:duplicate_pairs])
                        randomizer.shuffle(keys)
                        waves.append(keys)
                    first_enabled = (SEEDS.index(seed) + repetition) % 2 == 0
                    arms = [
                        sample(waves, workers, enabled)
                        for enabled in (first_enabled, not first_enabled)
                    ]
                    results.append(
                        dict(
                            seed=seed,
                            repetition=repetition,
                            workers=workers,
                            duplicate_pairs_per_wave=duplicate_pairs,
                            arms=arms,
                        )
                    )
    return results


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--commit", required=True)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    with args.output.open("x") as stream:
        json.dump({"commit": args.commit, "pairs": run()}, stream, indent=2, allow_nan=False)
        stream.write("\n")


if __name__ == "__main__":
    main()
