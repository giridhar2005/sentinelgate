"""Compare the current two global budget reads with one scalar-subquery statement."""

from __future__ import annotations

import argparse
import json
import os
import platform
import random
import resource
import sqlite3
import tempfile
import time
from contextlib import closing
from pathlib import Path
from typing import Any

from sentinelgate.core.database import init_db

CURRENT = "current_two_selects"
COMBINED = "combined_scalar_subqueries"


def read_global_exposure(connection: sqlite3.Connection, day: str, combined: bool):
    if combined:
        row = connection.execute(
            """SELECT
                   (SELECT spend_usd FROM daily_spend WHERE day_key = ?),
                   (SELECT COALESCE(SUM(reserved_ns), 0) FROM provider_attempts
                    WHERE state = 'reserved' AND day_key = ?)""",
            (day, day),
        ).fetchone()
        return tuple(row)
    settled = connection.execute(
        "SELECT spend_usd FROM daily_spend WHERE day_key = ?", (day,)
    ).fetchone()
    held = connection.execute(
        "SELECT COALESCE(SUM(reserved_ns), 0) FROM provider_attempts "
        "WHERE state = 'reserved' AND day_key = ?",
        (day,),
    ).fetchone()[0]
    return (settled[0] if settled else None, held)


def _percentile(values: list[float], fraction: float) -> float:
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, int((len(ordered) - 1) * fraction))]


def _seed_database(path: Path, rows: int, day: str) -> None:
    init_db(str(path))
    with sqlite3.connect(path) as connection:
        connection.execute(
            "INSERT INTO daily_spend(day_key, spend_usd, request_count, updated_at) "
            "VALUES (?, ?, ?, ?)",
            (day, 1.25, rows, time.time()),
        )
        connection.executemany(
            """INSERT INTO provider_attempts
               (attempt_id, request_id, principal_id, tenant_id, day_key, provider, model,
                reserved_ns, charged_ns, state, created_at, finalized_at)
               VALUES (?, ?, 'synthetic', 'synthetic', ?, 'fixture', 'model', ?, ?, ?, ?, ?)""",
            (
                (
                    f"a-{index}",
                    f"r-{index}",
                    day,
                    100 if index >= rows - max(1, rows // 100) else 0,
                    100 if index < rows - max(1, rows // 100) else 0,
                    "reserved" if index >= rows - max(1, rows // 100) else "settled",
                    float(index),
                    None if index >= rows - max(1, rows // 100) else float(index),
                )
                for index in range(rows)
            ),
        )


def _copy_database(source: Path, destination: Path) -> None:
    with sqlite3.connect(source) as src, sqlite3.connect(destination) as dst:
        src.backup(dst)


def _trial(path: Path, day: str, workers: int, iterations: int, reserved_rows: int, combined: bool):
    import concurrent.futures

    expected = (1.25, reserved_rows * 100)
    with closing(sqlite3.connect(path)) as connection:
        if read_global_exposure(connection, day, combined) != expected:
            raise AssertionError("Seeded global budget exposure did not match its reference.")
    latencies: list[float] = []

    def worker(worker_id: int) -> list[float]:
        del worker_id
        samples: list[float] = []
        connection = sqlite3.connect(path, timeout=30.0)
        try:
            for _ in range(iterations):
                started = time.perf_counter_ns()
                connection.execute("BEGIN IMMEDIATE")
                read_global_exposure(connection, day, combined)
                connection.commit()
                samples.append((time.perf_counter_ns() - started) / 1_000_000)
        finally:
            connection.close()
        return samples

    started = time.perf_counter()
    with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as executor:
        for samples in executor.map(worker, range(workers)):
            latencies.extend(samples)
    duration = time.perf_counter() - started
    return {
        "transactions": len(latencies),
        "duration_seconds": duration,
        "throughput_transactions_per_second": len(latencies) / duration,
        "latency_ms": {
            "p50": _percentile(latencies, 0.50),
            "p95": _percentile(latencies, 0.95),
            "p99": _percentile(latencies, 0.99),
        },
    }


def run(workers: int, iterations: int, trials: int, rows: int, seed: int) -> dict[str, Any]:
    if type(workers) is not int or not 1 <= workers <= 32:
        raise ValueError("workers must be in [1, 32].")
    if type(iterations) is not int or not 1 <= iterations <= 5000:
        raise ValueError("iterations must be in [1, 5000].")
    if type(trials) is not int or not 2 <= trials <= 20:
        raise ValueError("trials must be in [2, 20].")
    if type(rows) is not int or not 100 <= rows <= 100_000:
        raise ValueError("rows must be in [100, 100000].")

    day = "2099-01-01"
    rng = random.Random(seed)
    results = []
    with tempfile.TemporaryDirectory(prefix="sentinelgate-query-ab-") as directory:
        root = Path(directory)
        template = root / "seed.db"
        _seed_database(template, rows, day)
        for trial_index in range(trials):
            order = [CURRENT, COMBINED]
            if trial_index % 2:
                order.reverse()
            rng.shuffle(order) if trial_index > 1 else None
            for arm in order:
                database = root / f"trial-{trial_index}-{arm}.db"
                _copy_database(template, database)
                row = _trial(
                    database,
                    day,
                    workers,
                    iterations,
                    max(1, rows // 100),
                    combined=arm == COMBINED,
                )
                results.append({"trial": trial_index + 1, "arm": arm, **row})
                database.unlink(missing_ok=True)

    return {
        "schema": 1,
        "evidence_type": "synthetic_sql_query_candidate_ab",
        "seed": seed,
        "environment": {
            "platform": platform.platform(),
            "python": platform.python_version(),
            "logical_cpu_count": os.cpu_count(),
            "process_peak_rss_bytes": int(
                resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
                * (1 if platform.system() == "Darwin" else 1024)
            ),
        },
        "configuration": {
            "workers": workers,
            "transactions_per_worker_per_trial": iterations,
            "trials_per_arm": trials,
            "ledger_rows": rows,
            "reserved_rows": max(1, rows // 100),
            "provider_calls": 0,
            "production_database_touched": False,
        },
        "arms": results,
        "limitations": [
            "Synthetic read-only budget checks run in BEGIN IMMEDIATE transactions on disposable database copies.",
            "The combined statement preserves the two selected values but is not wired into production.",
            "This isolates SQL call count and SQLite writer admission, not complete gateway latency.",
        ],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--iterations", type=int, default=250)
    parser.add_argument("--trials", type=int, default=6)
    parser.add_argument("--rows", type=int, default=10_000)
    parser.add_argument("--seed", type=int, default=63093)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    result = run(args.workers, args.iterations, args.trials, args.rows, args.seed)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    temporary = args.output.with_name(f".{args.output.name}.tmp")
    temporary.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n")
    os.replace(temporary, args.output)
    print(
        json.dumps(
            {
                "output": str(args.output),
                "trials_per_arm": args.trials,
                "transactions_per_arm": args.workers * args.iterations * args.trials,
            }
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
