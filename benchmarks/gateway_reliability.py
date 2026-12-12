"""Exercise bounded gateway resource ownership using only local fixtures."""

from __future__ import annotations

import argparse
import asyncio
import gzip
import json
import logging
import subprocess
import time
from collections import Counter
from pathlib import Path
from typing import Any

from benchmarks.gateway_soak import Job, gateway, send, window
from sentinelgate.core.database import get_db


def ledger_state(app: Any) -> dict[str, Any]:
    with get_db(app.state.db_path) as conn:
        rows = conn.execute(
            """SELECT state, COUNT(*), SUM(charged_ns), COUNT(DISTINCT attempt_id)
               FROM provider_attempts GROUP BY state"""
        ).fetchall()
        recorded = conn.execute("SELECT COALESCE(SUM(spend_usd), 0) FROM daily_spend").fetchone()[0]
    assert all(row[1] == row[3] for row in rows)
    charged = sum(row[2] for row in rows)
    assert abs(round(recorded * 1_000_000_000) - charged) <= 1
    return {"counts": {row[0]: row[1] for row in rows}, "charged_nanodollars": charged}


async def overload() -> dict[str, Any]:
    sweep = []
    async with gateway(inflight=8) as (app, client, tokens, counts, settings, encoder):
        settings["delay"] = 0.10
        for trial in range(2):
            levels = (1, 4, 8, 16, 32) if trial == 0 else (32, 16, 8, 4, 1)
            for concurrency in levels:
                jobs = [
                    Job("short", f"overload-{trial}-{concurrency}-{i}", i % 2) for i in range(40)
                ]
                row = await window(app, client, tokens, counts, encoder, jobs, concurrency)
                success = sum(sample["complete"] for sample in row["samples"])
                rejected = [sample for sample in row["samples"] if not sample["complete"]]
                assert all(s["status"] == 503 and s["retry_after"] == "1" for s in rejected)
                assert sum(row["upstream_counts"].values()) == success
                assert row["runtime_events"].get("admission_saturated", 0) == len(rejected)
                row.update(trial=trial, concurrency=concurrency)
                sweep.append(row)
        settings["delay"] = 0.0
        settings["hang"] = True
        occupied = [
            asyncio.create_task(send(client, tokens, Job("short", f"hold-{i}", 0), None))
            for i in range(8)
        ]
        try:
            before = counts["primary"]
            async with asyncio.timeout(5):
                while counts["primary"] < before + 8:
                    await asyncio.sleep(0.005)
            rejected_after = await asyncio.gather(
                *(send(client, tokens, Job("short", f"reject-{i}", 1), None) for i in range(24))
            )
            assert all(s.status == 503 and s.retry_after == "1" for s in rejected_after)
            assert counts["primary"] == before + 8
        finally:
            settings["hang_release"].set()
            occupied_results = await asyncio.gather(*occupied)
        assert all(sample.complete for sample in occupied_results)
        settings["hang"] = False
        started = time.monotonic()
        recovered = await window(
            app,
            client,
            tokens,
            counts,
            encoder,
            [Job("short", f"recovery-{i}", i % 2) for i in range(48)],
            4,
        )
        recovered["first_recovered_response_ms"] = recovered["samples"][0]["latency_ms"]
        recovered["resources_drained_s"] = time.monotonic() - started
        assert all(sample["complete"] for sample in recovered["samples"])
        accounting = ledger_state(app)
        assert accounting["counts"] == {"settled": sum(counts.values())}
        assert app.state.workers.active == 0

    async with gateway(worker_threads=1, worker_capacity=1) as (
        app,
        client,
        tokens,
        counts,
        _,
        encoder,
    ):
        worker_capacity = await window(
            app,
            client,
            tokens,
            counts,
            encoder,
            [Job("long", f"worker-test-{i}", i % 2) for i in range(96)],
            24,
        )
        assert worker_capacity["peak_worker_outstanding_sampled"] <= 1
        assert all(sample["complete"] for sample in worker_capacity["samples"])
        assert ledger_state(app)["counts"] == {"settled": worker_capacity["scheduled"]}
        with get_db(app.state.db_path) as conn:
            worker_capacity["auth_audits"] = conn.execute(
                "SELECT COUNT(*) FROM audit_events WHERE event_type='auth.success'"
            ).fetchone()[0]
        assert worker_capacity["auth_audits"] == worker_capacity["scheduled"]
    return {
        "sweep": sweep,
        "held_slots_status": dict(Counter(sample.status for sample in occupied_results)),
        "second_principal_status": dict(Counter(sample.status for sample in rejected_after)),
        "recovery": recovered,
        "accounting": accounting,
        "worker_capacity": worker_capacity,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    logging.getLogger("httpx").setLevel(logging.WARNING)
    result = asyncio.run(overload())
    result["commit"] = subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()
    args.output.write_bytes(gzip.compress(json.dumps(result, allow_nan=False).encode(), mtime=0))


if __name__ == "__main__":
    main()
