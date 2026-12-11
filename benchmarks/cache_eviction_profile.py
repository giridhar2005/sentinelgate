"""Synthetic trace replay comparing insertion-order FIFO with LRU."""

from __future__ import annotations

import argparse
import json
import platform
import random
import subprocess
import time
from collections import OrderedDict, defaultdict
from pathlib import Path
from typing import Any, Sequence

CacheKey = tuple[str, int]


def _traces(seed: int, requests: int) -> dict[str, list[CacheKey]]:
    rng = random.Random(seed)
    traces: dict[str, list[CacheKey]] = {}

    hot = [("tenant-a", i) for i in range(256)]
    long_tail = [("tenant-a", i) for i in range(256, 5000)]
    traces["skewed_hot_plus_tail"] = [
        rng.choice(hot if rng.random() < 0.9 else long_tail) for _ in range(requests)
    ]

    hotset = [("tenant-a", i) for i in range(800)]
    scan = [("tenant-a", 10_000 + i) for i in range(2000)]
    traces["hot_then_one_time_scan_then_hot"] = (
        [rng.choice(hotset) for _ in range(requests // 3)]
        + scan
        + [rng.choice(hotset) for _ in range(requests - requests // 3 - len(scan))]
    )

    phase_a = [("tenant-a", i) for i in range(900)]
    phase_b = [("tenant-a", 2000 + i) for i in range(900)]
    phase = requests // 3
    traces["working_set_shift"] = (
        [rng.choice(phase_a) for _ in range(phase)]
        + [rng.choice(phase_b) for _ in range(phase)]
        + [rng.choice(phase_a) for _ in range(requests - 2 * phase)]
    )

    tenant_b = [("tenant-b", i) for i in range(64)]
    tenant_a = [("tenant-a", i) for i in range(4000)]
    traces["mixed_tenant_heavy_writer"] = [
        rng.choice(tenant_b) if rng.random() < 0.1 else rng.choice(tenant_a)
        for _ in range(requests)
    ]

    burst: list[CacheKey] = []
    batch = 0
    while len(burst) < requests:
        group = [("tenant-a", batch * 800 + i) for i in range(800)]
        burst.extend(key for key in group for _ in range(2))
        batch += 1
    traces["bursty_disjoint_batches"] = burst[:requests]
    return traces


def _replay(trace: Sequence[CacheKey], capacity: int, policy: str) -> dict[str, Any]:
    entries: OrderedDict[CacheKey, None] = OrderedDict()
    hits: dict[str, int] = defaultdict(int)
    requests: dict[str, int] = defaultdict(int)
    evictions = 0
    started = time.perf_counter_ns()
    for key in trace:
        tenant = key[0]
        requests[tenant] += 1
        if key in entries:
            hits[tenant] += 1
            if policy == "lru":
                entries.move_to_end(key)
        else:
            if len(entries) == capacity:
                entries.popitem(last=False)
                evictions += 1
            entries[key] = None
    elapsed_ms = (time.perf_counter_ns() - started) / 1_000_000
    total_requests = len(trace)
    total_hits = sum(hits.values())
    return {
        "policy": policy,
        "requests": total_requests,
        "hits": total_hits,
        "misses": total_requests - total_hits,
        "hit_ratio": total_hits / total_requests,
        "evictions": evictions,
        "elapsed_ms": elapsed_ms,
        "per_tenant": {
            tenant: {
                "requests": count,
                "hits": hits.get(tenant, 0),
                "hit_ratio": hits.get(tenant, 0) / count,
            }
            for tenant, count in sorted(requests.items())
        },
    }


def run(seed: int, requests: int, capacity: int) -> dict[str, Any]:
    if type(seed) is not int or not 0 <= seed <= 2**32 - 1:
        raise ValueError("seed must be an integer in [0, 2**32-1].")
    if type(requests) is not int or not 10_000 <= requests <= 250_000:
        raise ValueError("requests must be in [10000, 250000].")
    if type(capacity) is not int or not 16 <= capacity <= 1024:
        raise ValueError("capacity must be in [16, 1024].")
    traces = _traces(seed, requests)
    reports = {}
    for name, trace in traces.items():
        reports[name] = {
            "trace_requests": len(trace),
            "fifo": _replay(trace, capacity, "fifo"),
            "lru": _replay(trace, capacity, "lru"),
        }
    return {
        "schema": 1,
        "evidence_type": "synthetic_cache_eviction_trace_replay",
        "git_revision": subprocess.run(
            ["git", "rev-parse", "HEAD"], check=True, capture_output=True, text=True
        ).stdout.strip(),
        "environment": {
            "platform": platform.platform(),
            "python": platform.python_version(),
            "processor": platform.processor(),
        },
        "configuration": {
            "seed": seed,
            "capacity": capacity,
            "target_requests_per_trace": requests,
            "trace_keys_contain_prompt_text": False,
            "production_traces_used": False,
        },
        "complexity": {
            "fifo": "expected O(1) lookup/insert/evict; hit does not mutate order",
            "lru": "expected O(1) lookup/touch/insert/evict; hit mutates recency order",
            "space_both": "O(capacity) keys plus policy metadata",
        },
        "traces": reports,
        "limitations": [
            "Keys and access sequences are synthetic and do not represent customer traffic.",
            "The replay measures admission/hit behavior only; it omits SQLite, response bytes, TTL, synchronization, and correctness labels.",
            "Policy-only elapsed time is not a gateway latency comparison.",
            "No independent outcomes or protected evaluation data are used.",
        ],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=int, default=20261214)
    parser.add_argument("--requests", type=int, default=20_000)
    parser.add_argument("--capacity", type=int, default=1024)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    result = run(args.seed, args.requests, args.capacity)
    args.output.write_text(json.dumps(result, sort_keys=True, indent=2) + "\n")
    print(json.dumps({"output": str(args.output), "traces": len(result["traces"])}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
