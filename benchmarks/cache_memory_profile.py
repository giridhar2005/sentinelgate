"""Bounded in-memory cache payload and embedding-retention profile."""

from __future__ import annotations

import argparse
import json
import os
import platform
import resource
import statistics
import subprocess
import tempfile
import time
import tracemalloc
from pathlib import Path
from typing import Any, Sequence

import numpy as np

from sentinelgate.services.cache import RequestCacheKey, SemanticCache


def _percentiles(values: Sequence[float]) -> dict[str, float | int]:
    ordered = sorted(values)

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


def _city(index: int) -> str:
    chars = []
    value = index
    while True:
        value, digit = divmod(value, 26)
        chars.append(chr(ord("a") + digit))
        if value == 0:
            break
    suffix = "".join(reversed(chars))
    return "City" + suffix


def run(entries: int = 1024) -> dict[str, Any]:
    if type(entries) is not int or not 1 <= entries <= 1024 or entries % 2:
        raise ValueError("entries must be an even integer in [2, 1024].")

    cache = SemanticCache(memory_only=True)
    if cache.model_status != "ready":
        cache.close()
        raise RuntimeError("The pinned BGE artifact is required for the memory profile.")

    class FixtureEmbedder:
        def embed(self, texts: Sequence[str], **kwargs: Any):
            for _ in texts:
                yield np.full(384, 1 / np.sqrt(384), dtype=np.float32)

    cache.embedding_model = FixtureEmbedder()
    sizes = (256, 4096, 32768, 60000)
    latencies: list[float] = []
    tracemalloc.start()
    python_before = tracemalloc.get_traced_memory()[0]
    rss_before = _peak_rss_bytes()
    stored = 0
    try:
        for index in range(entries):
            city = _city(index // 2)
            text = (
                f"What is the capital of {city}?"
                if index % 2 == 0
                else f"Name the capital city of {city}."
            )
            key = RequestCacheKey.build(
                "phase5d-memory-fixture",
                "openai/mock-model",
                "openai",
                [{"role": "user", "content": text}],
                {"temperature": 0.0},
                {"policy_version": "phase5d-memory-v1"},
                semantic=True,
            )
            response_text = "x" * sizes[index % len(sizes)]
            response = {
                "choices": [{"message": {"content": response_text}, "finish_reason": "stop"}]
            }
            started = time.perf_counter_ns()
            if not cache.store_request(key, response):
                raise RuntimeError(f"Fixture response was rejected at entry {index}.")
            latencies.append((time.perf_counter_ns() - started) / 1_000_000)
            stored += 1

        memory = cache._memory
        assert memory is not None
        page_count, page_size, free_pages = (
            memory.execute("PRAGMA page_count").fetchone()[0],
            memory.execute("PRAGMA page_size").fetchone()[0],
            memory.execute("PRAGMA freelist_count").fetchone()[0],
        )
        response_bytes, vector_bytes, row_count = memory.execute(
            "SELECT COALESCE(SUM(length(response_json)), 0), "
            "COALESCE(SUM(length(embedding)), 0), COUNT(*) FROM semantic_cache"
        ).fetchone()
        python_after, python_peak = tracemalloc.get_traced_memory()
        rss_after = _peak_rss_bytes()
        return {
            "schema": 1,
            "evidence_type": "synthetic_in_memory_cache_retained_memory_profile",
            "git_revision": subprocess.run(
                ["git", "rev-parse", "HEAD"], check=True, capture_output=True, text=True
            ).stdout.strip(),
            "environment": {
                "platform": platform.platform(),
                "python": platform.python_version(),
                "processor": platform.processor(),
                "hardware_model": _hardware_model(),
                "logical_cpu_count": os.cpu_count(),
                "peak_rss_before_bytes": rss_before,
                "peak_rss_after_bytes": rss_after,
            },
            "configuration": {
                "entries_requested": entries,
                "entries_stored": stored,
                "entry_limit": 1024,
                "response_byte_limit": 65536,
                "response_sizes_cycle_bytes": list(sizes),
                "embedding_dimensions": 384,
                "embedding_dtype": "float32",
                "embedding_memo_limit": 64,
                "embedding_memo_raw_byte_limit": 64 * 384 * 4,
                "request_text_or_response_text_recorded": False,
                "network": False,
                "provider_calls": 0,
            },
            "retained": {
                "sqlite_page_count": page_count,
                "sqlite_page_size_bytes": page_size,
                "sqlite_page_bytes": page_count * page_size,
                "sqlite_freelist_pages": free_pages,
                "sqlite_response_text_json_bytes": response_bytes,
                "sqlite_embedding_bytes": vector_bytes,
                "python_traced_current_before_bytes": python_before,
                "python_traced_current_after_bytes": python_after,
                "python_traced_peak_bytes": python_peak,
                "memo_entries": len(cache._embedding_vectors),
                "memo_vector_bytes": sum(v.nbytes for v in cache._embedding_vectors.values()),
                "rows": row_count,
            },
            "store_latency_ms": _percentiles(latencies),
            "limitations": [
                "Synthetic varied response text and deterministic fixture embeddings; not production traffic.",
                "SQLite page bytes measure retained database pages; tracemalloc excludes SQLite C allocations.",
                "Process RSS is cumulative high-water and includes the loaded ONNX model.",
                "The fixture holds no prompts or response text in the output artifact.",
            ],
        }
    finally:
        tracemalloc.stop()
        cache.close()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--entries", type=int, default=1024)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    result = run(args.entries)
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
    print(json.dumps({"output": str(args.output), "entries": result["retained"]["rows"]}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
