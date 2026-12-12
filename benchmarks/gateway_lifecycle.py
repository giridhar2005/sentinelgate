"""Measure process and application ownership over repeated local gateway lifespans."""

from __future__ import annotations

import argparse
import asyncio
import gc
import gzip
import json
import logging
import os
import platform
import subprocess
import threading
import tracemalloc
import weakref
from pathlib import Path
from typing import Any

from benchmarks.gateway_reliability import ledger_state
from benchmarks.gateway_soak import Job, gateway, seed, window, workload
from benchmarks.process_metrics import task_memory_and_threads
from sentinelgate.services.cache import _MAX_EMBEDDING_CACHE_ENTRIES, _MAX_MEMORY_ENTRIES


def process_snapshot() -> dict[str, Any]:
    proc = str(os.getpid())
    if platform.system() == "Darwin":
        objects = subprocess.check_output(["lsof", "-n", "-P", "-a", "-p", proc, "-Ff"], text=True)
        fds = sum(line[1:].isdigit() for line in objects.splitlines() if line.startswith("f"))
    else:
        fds = len(list(Path(f"/proc/{proc}/fd").iterdir()))
    rss, native_threads = task_memory_and_threads(int(proc))
    traced = tracemalloc.get_traced_memory()
    return {
        "rss_bytes": rss,
        "open_descriptors": fds,
        "native_threads": native_threads,
        "python_threads": len(threading.enumerate()),
        "python_heap_bytes": traced[0],
        "python_heap_peak_bytes": traced[1],
    }


async def collect() -> dict[str, Any]:
    cycles = []
    # Initialize the intentional process-wide ONNX session and interpreter caches.
    async with gateway() as (app, client, tokens, counts, _, encoder):
        await seed(client, tokens)
        await window(app, client, tokens, counts, encoder, workload(64137, "heap-warm", 80), 4)
    gc.collect()
    tracemalloc.start(3)
    try:
        baseline = process_snapshot()
        baseline_allocations = tracemalloc.take_snapshot()
        for index in range(4):
            tracemalloc.reset_peak()
            async with gateway() as (app, client, tokens, counts, _, encoder):
                await seed(client, tokens)
                jobs = (
                    [Job("semantic_cold", f"flood-{i}", i % 2) for i in range(1050)]
                    if index == 1
                    else workload(64137, f"life-{index}", 240)
                )
                report = await window(app, client, tokens, counts, encoder, jobs, 10)
                assert all(sample["complete"] for sample in report.pop("samples"))
                cache = app.state.cache
                with cache._connect() as conn:
                    cached_rows = conn.execute("SELECT COUNT(*) FROM semantic_cache").fetchone()[0]
                assert cached_rows <= _MAX_MEMORY_ENTRIES
                assert len(cache._embedding_vectors) <= _MAX_EMBEDDING_CACHE_ENTRIES
                if index == 1:
                    assert cached_rows == _MAX_MEMORY_ENTRIES
                assert not cache._embedding_inflight
                account = ledger_state(app)
                assert account["counts"] == {"settled": sum(counts.values())}
                active = process_snapshot()
                active.update(cache_rows=cached_rows, memo_entries=len(cache._embedding_vectors))
            assert cache._memory is None and not cache._embedding_vectors
            assert not cache._embedding_inflight and app.state.workers.active == 0
            assert app.state.router.client.is_closed
            assert app.state.evals.pipeline.queue.empty()
            assert app.state.evals.pipeline._worker_task is None
            assert not any(t.name.startswith("sentinelgate") for t in threading.enumerate())
            application = weakref.ref(app)
            del cache, app, client, tokens, encoder, counts
            gc.collect()
            stopped = process_snapshot()
            stopped["pending_tasks"] = sum(
                task is not asyncio.current_task() for task in asyncio.all_tasks()
            )
            stopped["application_collected"] = application() is None
            assert stopped["pending_tasks"] == 0
            assert stopped["application_collected"]
            assert stopped["open_descriptors"] <= baseline["open_descriptors"] + 2, stopped
            cycles.append({"index": index, "active": active, "stopped": stopped, "window": report})
        deltas = tracemalloc.take_snapshot().compare_to(baseline_allocations, "lineno")
        retained = [
            {
                "file": Path(entry.traceback[0].filename).name,
                "line": entry.traceback[0].lineno,
                "bytes": entry.size_diff,
                "objects": entry.count_diff,
            }
            for entry in deltas[:12]
        ]
    finally:
        tracemalloc.stop()
    return {"baseline_after_model_warmup": baseline, "cycles": cycles, "retained_sites": retained}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    logging.getLogger("httpx").setLevel(logging.WARNING)
    result = asyncio.run(collect())
    result["commit"] = subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()
    args.output.write_bytes(gzip.compress(json.dumps(result, allow_nan=False).encode(), mtime=0))


if __name__ == "__main__":
    main()
