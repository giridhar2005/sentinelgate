"""Profile retained Python memory and SQLite growth for accounting traffic."""

from __future__ import annotations

import argparse
import json
import os
import platform
import resource
import sqlite3
import tempfile
import tracemalloc
from pathlib import Path
from typing import Any

from sentinelgate.core.database import init_db
from sentinelgate.services.accounting import AttemptLedger, BillingScope
from sentinelgate.services.budget import BudgetManager


def _peak_rss_bytes() -> int:
    value = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return int(value if platform.system() == "Darwin" else value * 1024)


def run(iterations: int) -> dict[str, Any]:
    if type(iterations) is not int or not 1 <= iterations <= 10_000:
        raise ValueError("iterations must be an integer in [1, 10000].")

    with tempfile.TemporaryDirectory(prefix="sentinelgate-phase6c-") as directory:
        database = Path(directory) / "accounting.db"
        init_db(str(database))
        ledger = AttemptLedger(BudgetManager(str(database), daily_limit_usd=1_000_000), {})
        tracemalloc.start()
        python_before, _ = tracemalloc.get_traced_memory()
        rss_before = _peak_rss_bytes()
        checkpoints: list[dict[str, int]] = []
        try:
            for index in range(iterations):
                attempt = ledger.reserve(
                    BillingScope("system", f"phase6c-{index}"), "fixture", "model", 1
                )
                if not ledger.finalize(attempt, "settled", 1):
                    raise RuntimeError("A newly reserved attempt failed settlement.")
                if (index + 1) % max(1, iterations // 4) == 0 or index + 1 == iterations:
                    current, peak = tracemalloc.get_traced_memory()
                    checkpoints.append(
                        {
                            "completed_operations": index + 1,
                            "python_current_bytes": current,
                            "python_peak_bytes": peak,
                            "sqlite_main_file_bytes": database.stat().st_size,
                            "sqlite_wal_file_bytes": Path(f"{database}-wal").stat().st_size
                            if Path(f"{database}-wal").exists()
                            else 0,
                        }
                    )
            python_after, python_peak = tracemalloc.get_traced_memory()
            with sqlite3.connect(database) as connection:
                page_count = connection.execute("PRAGMA page_count").fetchone()[0]
                page_size = connection.execute("PRAGMA page_size").fetchone()[0]
            return {
                "schema": 1,
                "evidence_type": "synthetic_accounting_memory_profile",
                "configuration": {
                    "iterations": iterations,
                    "reserve_finalize_pairs": iterations,
                    "provider_calls": 0,
                    "database_disposable": True,
                    "raw_identifiers_recorded": False,
                },
                "environment": {
                    "platform": platform.platform(),
                    "python": platform.python_version(),
                    "logical_cpu_count": os.cpu_count(),
                    "peak_rss_before_bytes": rss_before,
                    "peak_rss_after_bytes": _peak_rss_bytes(),
                },
                "memory": {
                    "python_current_before_bytes": python_before,
                    "python_current_after_bytes": python_after,
                    "python_peak_bytes": python_peak,
                    "python_peak_growth_bytes": python_peak - python_before,
                    "sqlite_page_count": page_count,
                    "sqlite_page_size_bytes": page_size,
                    "sqlite_page_bytes": page_count * page_size,
                    "checkpoints": checkpoints,
                },
                "limitations": [
                    "Synthetic system-scope reserve/settle workload; no provider or ONNX model is loaded.",
                    "tracemalloc excludes SQLite native allocations and allocator arenas retained by Python.",
                    "RSS is a process high-water mark, not a live per-operation allocation measurement.",
                    "The disposable database is removed after the run.",
                ],
            }
        finally:
            tracemalloc.stop()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--iterations", type=int, default=1000)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    result = run(args.iterations)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(
        mode="w",
        encoding="utf-8",
        dir=args.output.parent,
        prefix=f".{args.output.name}.",
        delete=False,
    ) as handle:
        temporary = Path(handle.name)
        handle.write(json.dumps(result, indent=2, sort_keys=True) + "\n")
    try:
        os.replace(temporary, args.output)
    finally:
        temporary.unlink(missing_ok=True)
    print(json.dumps({"output": str(args.output), "iterations": args.iterations}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
