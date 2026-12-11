"""Loopback-only comparison of disabled and observation-only routing."""

from __future__ import annotations

import argparse
import asyncio
import gzip
import json
import logging
import os
import platform
import random
import secrets
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any
from unittest.mock import patch

import httpx
import yaml

from benchmarks.runtime_lab import config, percentiles, serve, trial, upstream_fixture
from research.routing.research_io import publish_bytes
from sentinelgate.main import create_app
from sentinelgate.services.discovery import ProviderDiscovery
from sentinelgate.services.observation_artifact import CANDIDATE_SHA256, load_artifact
from sentinelgate.services.observation_features import engineered, parse_prompt
from sentinelgate.services.observation_score import SignedRidge

CANDIDATE = Path("research/routing/artifacts/phase4br4/candidate.json")
TEXT = "Which number matches the equation?\nA. 11\nB. 42\nC. 310"
WORKLOADS = ("observation_chat", "observation_stream", "observation_sustained")


def snapshot(app) -> dict[str, float]:
    return {
        name: float(value)
        for line in app.state.runtime_metrics.prometheus()
        if not line.startswith("#")
        and any(
            token in line for token in ('"observation_', '"budget_', '"admission"', '"routing"')
        )
        for name, value in (line.rsplit(" ", 1),)
    }


def kernel() -> dict[str, Any]:
    start = time.perf_counter_ns()
    scorer = SignedRidge.compile(load_artifact(CANDIDATE, CANDIDATE_SHA256))
    initialized = (time.perf_counter_ns() - start) / 1e6

    def score(submitted: int, text: str = TEXT) -> list[float]:
        started = time.perf_counter_ns()
        vector = engineered(parse_prompt(text))
        extracted = time.perf_counter_ns()
        value = scorer.score(vector)
        predicted = time.perf_counter_ns()
        scorer.cutoff.decide(value)
        decided = time.perf_counter_ns()
        return [
            (hi - lo) / 1e6
            for hi, lo in (
                (started, submitted),
                (extracted, started),
                (predicted, extracted),
                (decided, predicted),
                (decided, submitted),
            )
        ]

    cold = score(time.perf_counter_ns())
    cases = {"serial": [score(time.perf_counter_ns()) for _ in range(512)]}
    for count in (1, 4, 16):
        rows: list[list[float]] = []
        with ThreadPoolExecutor(max_workers=count) as pool:
            for _ in range(512 // count):
                tasks = [pool.submit(score, time.perf_counter_ns()) for _ in range(count)]
                rows.extend(task.result() for task in tasks)
        cases[str(count)] = rows
    labels = ("queue", "features", "score", "policy", "end_to_end")
    suffix = "\nA. Mercury\nB. Saturn"
    sweep = {}
    for length in (128, 512, 4096, 8192, 16384):
        text = ("Compare equation A and sample 42. " * length)[: length - len(suffix)] + suffix
        sweep[str(length)] = percentiles(
            [score(time.perf_counter_ns(), text)[-1] for _ in range(128)]
        )
    return {
        "initialize_ms": initialized,
        "cold_ms": dict(zip(labels, cold, strict=True)),
        "warm_ms": {
            name: {
                stage: percentiles(values) for stage, values in zip(labels, zip(*rows), strict=True)
            }
            for name, rows in cases.items()
        },
        "length_sweep_serial_ms": sweep,
    }


async def measure(args) -> dict[str, Any]:
    logging.disable(logging.CRITICAL)
    os.environ["DEMO_MODE"] = "false"
    token = secrets.token_urlsafe(40)
    os.environ["SENTINELGATE_ADMIN_TOKEN"] = token
    upstream_app, counts, _ = upstream_fixture()
    cases = []
    cells = [(workload, count) for workload in WORKLOADS for count in args.concurrency]
    rng = random.Random(args.seed)
    cold_start = time.monotonic()

    async def no_discovery():
        return {}

    async with serve(upstream_app) as upstream:
        with tempfile.TemporaryDirectory(prefix="sg-observation-lab-") as directory:
            lab = Path(directory)
            settings = config(upstream)
            settings["cache"]["enabled"] = False
            if args.mode == "observation_only":
                settings["routing_observation"] = {
                    "mode": args.mode,
                    "artifact_path": str(CANDIDATE.resolve()),
                    "artifact_sha256": CANDIDATE_SHA256,
                }
            path = lab / "config.yaml"
            path.write_text(yaml.safe_dump(settings))
            with patch.dict(os.environ, {"SENTINELGATE_CONFIG": str(path)}):
                app = create_app(str(path), str(lab / "bench.db"))
            with patch.object(ProviderDiscovery, "discover", no_discovery):
                async with (
                    serve(app) as gateway,
                    httpx.AsyncClient(
                        headers={"Authorization": f"Bearer {token}"}, timeout=15
                    ) as client,
                ):
                    cold_open = (time.monotonic() - cold_start) * 1000
                    start = 0

                    async def cell(workload: str, count: int, size: int) -> dict[str, Any]:
                        nonlocal start
                        before = snapshot(app)
                        report = await trial(
                            client, gateway, workload, size, count, start, app, counts
                        )
                        start += size
                        # Capture the background worker after the bounded request wave.
                        await asyncio.sleep(0.012)
                        after = snapshot(app)
                        report["stages"] = {
                            name: value - before[name]
                            for name, value in after.items()
                            if value != before[name]
                        }
                        return report

                    cold = await cell("observation_chat", 1, 1)
                    cold["startup_ms"] = cold_open
                    cold["artifact_stage"] = {
                        name: value
                        for name, value in snapshot(app).items()
                        if value and ('"observation_load"' in name or "available_ridge_v1" in name)
                    }
                    warmup = await cell("observation_chat", 4, 32)
                    for repeat in range(args.trials):
                        rng.shuffle(cells)
                        for workload, count in cells:
                            size = (
                                args.sustained
                                if workload == "observation_sustained"
                                else args.samples
                            )
                            result = await cell(workload, count, size)
                            result.update(workload=workload, concurrency=count, trial=repeat + 1)
                            cases.append(result)

    return {
        "schema_version": 1,
        "commit": args.commit,
        "mode": args.mode,
        "seed": args.seed,
        "platform": platform.platform(),
        "python": platform.python_version(),
        "logical_cpus": os.cpu_count(),
        "provider": "loopback HTTP fixture",
        "cold": cold,
        "warmup_statuses": warmup["statuses"],
        "trials": cases,
        "kernel": kernel() if args.mode == "observation_only" else None,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=("disabled", "observation_only", "kernel"), required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--commit", required=True)
    parser.add_argument("--seed", type=int, default=20261230)
    parser.add_argument("--samples", type=int, default=80)
    parser.add_argument("--sustained", type=int, default=240)
    parser.add_argument("--trials", type=int, default=2)
    parser.add_argument("--concurrency", type=int, nargs="+", default=[1, 4, 16, 32])
    args = parser.parse_args()
    if not all(1 <= n <= 32 for n in args.concurrency) or not (
        1 <= args.samples <= 1000 and 1 <= args.sustained <= 5000 and 1 <= args.trials <= 5
    ):
        parser.error("Benchmark bounds exceeded.")
    result = (
        {"schema_version": 1, "commit": args.commit, "kernel": kernel()}
        if args.mode == "kernel"
        else asyncio.run(measure(args))
    )
    data = gzip.compress(
        json.dumps(result, separators=(",", ":"), allow_nan=False).encode(), mtime=0
    )
    publish_bytes(args.output, data)


if __name__ == "__main__":
    main()
