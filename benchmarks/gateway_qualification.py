"""Run registered regression cells or proposed release qualification on loopback."""

from __future__ import annotations

import argparse
import asyncio
import gzip
import hashlib
import json
import logging
import subprocess
import sys
from pathlib import Path
from typing import Any

PAIRED_SEEDS = (65537, 65543, 65551)
HOLDOUT_SEEDS = (66103, 66109, 66137)
RUNTIME_FILES = (
    "sentinelgate/core/runtime.py",
    "sentinelgate/core/security.py",
    "sentinelgate/main.py",
    "sentinelgate/services/embeddings.py",
    "sentinelgate/services/gateway_pipeline.py",
    "sentinelgate/services/stream_validation.py",
)


async def run(mode: str, seed_value: int) -> dict[str, Any]:
    from benchmarks.gateway_reliability import ledger_state
    from benchmarks.gateway_soak import Job, gateway, seed, window, workload

    if mode == "paired":
        plan = [
            ("exact", 4, 160, 0),
            ("short", 4, 160, 0),
            ("mix", 4, 280, 0),
            ("exact", 16, 160, 0),
            ("short", 16, 160, 0),
            ("mix", 16, 280, 0),
        ]
        if seed_value == PAIRED_SEEDS[1]:
            plan.reverse()
    else:
        plan = [("normal", 4, 320, 0), ("burst", 32, 320, 0), ("sustained", 32, 1200, 60)]

    rows = []
    async with gateway() as (app, client, tokens, counts, settings, encoder):
        await seed(client, tokens)
        for kind, concurrency, size, rate in plan:
            identity = f"{seed_value}-{kind}-{concurrency}"
            warmup = [Job("short", f"warmup-{identity}-{i}", i % 2) for i in range(40)]
            await window(app, client, tokens, counts, encoder, warmup, min(4, concurrency))
            if kind in {"exact", "short"}:
                jobs = [Job(kind, f"{identity}-{i}", i % 2) for i in range(size)]
            else:
                jobs = workload(seed_value, identity, size)
            result = await window(app, client, tokens, counts, encoder, jobs, concurrency, rate)
            result.update(kind=kind, concurrency=concurrency, rate=rate)
            rows.append(result)

        if mode == "holdout":
            for kind in ("slow", "all_providers_down", "budget_denied"):
                settings["delay"] = 0.075 if kind == "slow" else 0.004
                settings["failed_both"] = kind == "all_providers_down"
                app.state.budget.daily_limit_usd = 0.000001 if kind == "budget_denied" else 10
                app.state.router.circuit_breaker.record_success("openai")
                app.state.router.circuit_breaker.record_success("groq")
                jobs = [Job("short", f"{kind}-{seed_value}-{i}", i % 2) for i in range(48)]
                result = await window(app, client, tokens, counts, encoder, jobs, 16)
                result.update(kind=kind, concurrency=16, rate=0)
                rows.append(result)
        account = ledger_state(app)
        assert not account["counts"].get("reserved")
        assert sum(account["counts"].values()) == sum(counts.values())

    return {"rows": rows, "accounting": account}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=("paired", "holdout"), required=True)
    parser.add_argument("--seed", type=int, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--baseline-source", type=Path)
    args = parser.parse_args()
    seeds = PAIRED_SEEDS if args.mode == "paired" else HOLDOUT_SEEDS
    if args.seed not in seeds:
        parser.error(f"seed must be one of the registered values {seeds}")
    if args.baseline_source is not None:
        if args.mode != "paired":
            parser.error("a baseline source is only valid for paired windows")
        root = args.baseline_source.resolve()
        for name in RUNTIME_FILES:
            expected = subprocess.check_output(["git", "show", f"02d3983:{name}"])
            if (root / name).read_bytes() != expected:
                parser.error(f"baseline source differs from 02d3983 in {name}")
        sys.path.insert(0, str(root))
        revision = subprocess.check_output(["git", "rev-parse", "02d3983"], text=True).strip()
    else:
        root = Path.cwd()
        revision = subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()
    logging.getLogger("httpx").setLevel(logging.WARNING)
    payload = {
        "source_revision": revision,
        "runtime_sha256": {
            name: hashlib.sha256((root / name).read_bytes()).hexdigest() for name in RUNTIME_FILES
        },
        "mode": args.mode,
        "seed": args.seed,
        **asyncio.run(run(args.mode, args.seed)),
    }
    args.output.write_bytes(gzip.compress(json.dumps(payload, allow_nan=False).encode(), mtime=0))


if __name__ == "__main__":
    main()
