"""Fixed, loopback-only gateway workloads with bounded load generation."""

from __future__ import annotations

import argparse
import asyncio
import gzip
import hashlib
import json
import logging
import os
import platform
import random
import resource
import secrets
import subprocess
import tempfile
import time
from collections import Counter
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager, suppress
from dataclasses import asdict, dataclass
from pathlib import Path
from threading import Lock
from typing import Any
from unittest.mock import patch

import httpx
import yaml

from benchmarks.runtime_lab import (
    CHAT,
    EXACT,
    ORIGINAL,
    PARAPHRASE,
    config,
    event_delta,
    percentiles,
    serve,
    stage_delta,
    stage_snapshot,
    upstream_fixture,
)
from sentinelgate.main import create_app
from sentinelgate.services.discovery import ProviderDiscovery

KINDS = (
    ("exact",) * 14
    + ("semantic",) * 4
    + ("semantic_cold",) * 2
    + ("short",) * 6
    + ("long",) * 4
    + ("stream",) * 7
    + ("large",)
    + ("repeated",) * 2
)
SEEDS = (64137, 64183)
CONCURRENCIES = (1, 4, 10, 16, 32)
RATES = (60, 120, 220, 400)


@dataclass(frozen=True)
class Job:
    kind: str
    identity: str
    principal: int


@dataclass
class Sample:
    kind: str
    identity: str
    principal: int
    status: int
    complete: bool
    latency_ms: float
    ttft_ms: float | None
    cache_class: str | None
    dispatch_delay_ms: float
    retry_after: str | None


class EncoderCounter:
    def __init__(self, model: Any) -> None:
        self.model = model
        self.count = 0
        self.lock = Lock()

    def embed(self, *args: Any, **kwargs: Any) -> Any:
        with self.lock:
            self.count += 1
        return self.model.embed(*args, **kwargs)

    def snapshot(self) -> int:
        with self.lock:
            return self.count


def workload(seed: int, window: str, count: int) -> list[Job]:
    rng = random.Random(f"{seed}:{window}")
    result: list[Job] = []
    for start in range(0, count, len(KINDS)):
        cycle = list(KINDS)
        rng.shuffle(cycle)
        for kind in cycle[: count - start]:
            identity = f"{seed}-{window}-{len(result)}"
            result.append(Job(kind, identity, (start // len(KINDS) + len(result)) % 2))
    return result


def prompt(job: Job) -> str:
    if job.kind == "exact":
        return EXACT
    if job.kind == "semantic":
        return PARAPHRASE
    if job.kind == "semantic_cold":
        label = hashlib.blake2s(job.identity.encode(), digest_size=6).hexdigest()
        letters = label.translate(str.maketrans("0123456789abcdef", "abcdefghijklmnop"))
        return f"Name the capital city of Fiction{letters}."
    if job.kind == "repeated":
        return "Please repeat the fixed gateway fixture."
    if job.kind == "long":
        return f"Summarize fixture {job.identity}. " + "local context " * 288
    if job.kind == "large":
        return f"Summarize fixture {job.identity}. " + "fixture " * (512 * 1024 // 8)
    return f"Respond to local fixture {job.identity}."


async def send(
    client: httpx.AsyncClient, tokens: tuple[str, str], job: Job, scheduled: float | None
) -> Sample:
    entered = time.monotonic()
    started = entered if scheduled is None else scheduled
    headers = {"Authorization": f"Bearer {tokens[job.principal]}"}
    if job.kind not in {"exact", "semantic", "semantic_cold", "repeated"}:
        headers["X-No-Cache"] = "1"
    body = {
        "model": "mock-model",
        "temperature": 0,
        "messages": [{"role": "user", "content": prompt(job)}],
        "stream": job.kind == "stream",
    }
    status, complete = 0, False
    cache_class = None
    retry_after = None
    ttft = None
    try:
        async with client.stream("POST", CHAT, json=body, headers=headers) as response:
            status = response.status_code
            cache_class = response.headers.get("x-cache-match")
            retry_after = response.headers.get("retry-after")
            if status != 200:
                await response.aread()
            elif body["stream"]:
                chunks = []
                done = False
                async for line in response.aiter_lines():
                    if line == "data: [DONE]":
                        done = True
                    elif line.startswith("data: {"):
                        frame = json.loads(line[6:])
                        for choice in frame.get("choices", []):
                            if piece := choice.get("delta", {}).get("content"):
                                if ttft is None:
                                    ttft = (time.monotonic() - started) * 1000
                                chunks.append(piece)
                complete = done and "".join(chunks) == "Paris."
            else:
                await response.aread()
                complete = response.json()["choices"][0]["message"]["content"] == "Paris."
    except (httpx.HTTPError, ValueError, KeyError, IndexError, TypeError):
        complete = False
    return Sample(
        job.kind,
        job.identity,
        job.principal,
        status,
        complete,
        (time.monotonic() - started) * 1000,
        ttft,
        cache_class,
        (entered - started) * 1000,
        retry_after,
    )


def current_rss_bytes() -> int:
    return (
        int(subprocess.check_output(["ps", "-o", "rss=", "-p", str(os.getpid())], text=True)) * 1024
    )


def with_max(values: list[float]) -> dict[str, float] | None:
    distribution = percentiles(values)
    return {**distribution, "max": max(values)} if distribution is not None else None


async def window(
    app: Any,
    client: httpx.AsyncClient,
    tokens: tuple[str, str],
    upstream: Counter[str],
    encoder: EncoderCounter,
    jobs: list[Job],
    concurrency: int,
    rate: int = 0,
) -> dict[str, Any]:
    lag: list[float] = []
    rss = [await asyncio.to_thread(current_rss_bytes)]
    queued = outstanding = 0
    submitted = time.monotonic()
    cpu = time.process_time()
    prior = stage_snapshot(app.state.runtime_metrics)
    attempts, encodes = upstream.copy(), encoder.snapshot()

    async def monitor() -> None:
        nonlocal queued, outstanding
        ticks = 0
        while True:
            target = time.monotonic() + 0.010
            await asyncio.sleep(0.010)
            lag.append(max(0.0, (time.monotonic() - target) * 1000))
            outstanding = max(outstanding, app.state.workers.active)
            queued = max(queued, app.state.workers._pool._work_queue.qsize())
            ticks += 1
            if ticks % 100 == 0:
                rss.append(await asyncio.to_thread(current_rss_bytes))

    measurable: list[Sample] = []
    source = iter(jobs)
    generator_drops = 0

    async def drain() -> None:
        for job in source:
            measurable.append(await send(client, tokens, job, None))

    active: set[asyncio.Task[Sample]] = set()

    def completed(task: asyncio.Task[Sample]) -> None:
        active.discard(task)
        measurable.append(task.result())

    heartbeat = asyncio.create_task(monitor())
    try:
        async with asyncio.timeout(150):
            if rate:
                for index, job in enumerate(jobs):
                    release = submitted + index / rate
                    await asyncio.sleep(max(0.0, release - time.monotonic()))
                    if len(active) >= concurrency:
                        generator_drops += 1
                        continue
                    task = asyncio.create_task(send(client, tokens, job, release))
                    active.add(task)
                    task.add_done_callback(completed)
                await asyncio.gather(*active)
            else:
                await asyncio.gather(*(drain() for _ in range(concurrency)))
    finally:
        heartbeat.cancel()
        for pending in active:
            pending.remove_done_callback(completed)
            pending.cancel()
        with suppress(asyncio.CancelledError):
            await heartbeat
        await asyncio.gather(*active, return_exceptions=True)
    elapsed = time.monotonic() - submitted
    cpu_seconds = time.process_time() - cpu
    after = stage_snapshot(app.state.runtime_metrics)
    assert len(measurable) + generator_drops == len(jobs)
    success = [row.latency_ms for row in measurable if row.complete]
    rss.append(await asyncio.to_thread(current_rss_bytes))
    return {
        "scheduled": len(jobs),
        "generator_drops": generator_drops,
        "statuses": dict(Counter(row.status for row in measurable)),
        "cache_classes": dict(Counter(row.cache_class for row in measurable if row.cache_class)),
        "throughput_rps": len(measurable) / elapsed,
        "goodput_rps": len(success) / elapsed,
        "duration_s": elapsed,
        "latency_ms": with_max([row.latency_ms for row in measurable]),
        "success_latency_ms": with_max(success),
        "stream_ttft_ms": with_max([row.ttft_ms for row in measurable if row.ttft_ms is not None]),
        "dispatch_delay_ms": with_max([row.dispatch_delay_ms for row in measurable]),
        "process_cpu_pct": 100 * cpu_seconds / elapsed,
        "process_rss_bytes": rss,
        "process_high_water_rss_bytes": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        * (1 if platform.system() == "Darwin" else 1024),
        "event_loop_lag_ms": with_max(lag),
        "peak_worker_outstanding_sampled": outstanding,
        "peak_worker_queue_sampled": queued,
        "upstream_counts": dict(upstream - attempts),
        "encoder_calls": encoder.snapshot() - encodes,
        "runtime_stage": stage_delta(prior, after),
        "runtime_events": event_delta(prior, after),
        "trace_sha256": hashlib.sha256(
            json.dumps([asdict(job) for job in jobs], sort_keys=True).encode()
        ).hexdigest(),
        "samples": [asdict(row) for row in measurable],
    }


async def seed(client: httpx.AsyncClient, tokens: tuple[str, str]) -> None:
    for token in tokens:
        for content in (EXACT, ORIGINAL, "Please repeat the fixed gateway fixture."):
            response = await client.post(
                CHAT,
                json={
                    "model": "mock-model",
                    "temperature": 0,
                    "messages": [{"role": "user", "content": content}],
                    "stream": False,
                },
                headers={"Authorization": f"Bearer {token}"},
            )
            response.raise_for_status()


async def no_discovery() -> dict[str, Any]:
    return {}


@asynccontextmanager
async def gateway(
    *, inflight: int = 64, worker_threads: int = 4, worker_capacity: int = 128
) -> AsyncIterator[tuple[Any, ...]]:
    upstream_app, counts, settings = upstream_fixture()
    admin = secrets.token_hex(32)
    with (
        tempfile.TemporaryDirectory(prefix="sentinelgate-soak-") as directory,
        patch.dict(
            os.environ,
            {
                "SENTINELGATE_ADMIN_TOKEN": admin,
                "HF_HUB_OFFLINE": "1",
                "HF_HUB_DISABLE_TELEMETRY": "1",
                "DEMO_MODE": "false",
                "NO_PROXY": "*",
                "OTEL_EXPORTER_OTLP_ENDPOINT": "",
                "OTEL_EXPORTER_OTLP_TRACES_ENDPOINT": "",
            },
        ),
        patch.object(ProviderDiscovery, "discover", no_discovery),
    ):
        scratch = Path(directory)
        async with serve(upstream_app) as upstream:
            settings_config = config(upstream, worker_threads, worker_capacity, daily_limit_usd=10)
            settings_config["runtime"]["max_inflight_requests"] = inflight
            path = scratch / "config.yaml"
            path.write_text(yaml.safe_dump(settings_config))
            with patch.dict(os.environ, {"SENTINELGATE_CONFIG": str(path)}):
                app = create_app(str(path), str(scratch / "gateway.db"))
            model = app.state.cache.embedding_model
            if model is None:
                raise RuntimeError("An offline pinned BGE snapshot is required")
            encoder = EncoderCounter(model)
            app.state.cache.embedding_model = encoder
            tokens = tuple(
                app.state.virtual_keys.create_key(
                    f"local-fixture-{index}", rate_limit_rpm=60_000, rate_limit_tpm=10_000_000
                )["key"]
                for index in range(2)
            )
            async with (
                serve(app) as base,
                httpx.AsyncClient(
                    base_url=base,
                    timeout=12,
                    limits=httpx.Limits(max_connections=112),
                    trust_env=False,
                ) as client,
            ):
                yield app, client, tokens, counts, settings, encoder


async def run(profile: str) -> list[dict[str, Any]]:
    plan: list[tuple[str, int, int, int, int]] = []
    if profile == "smoke":
        plan = [("smoke", SEEDS[0], 4, 80, 0)]
    elif profile == "sweep":
        for seed_value in SEEDS:
            levels = CONCURRENCIES if seed_value == SEEDS[0] else CONCURRENCIES[::-1]
            plan.extend(("sweep", seed_value, level, 320, 0) for level in levels)
    else:
        for seed_value in SEEDS:
            rates = RATES if seed_value == SEEDS[0] else RATES[::-1]
            plan.extend(("paced", seed_value, 32, rate * 5, rate) for rate in rates)
        plan.append(("soak", SEEDS[0], 32, 7200, 120))
    results = []
    async with gateway() as (app, client, tokens, counts, settings, encoder):
        await seed(client, tokens)
        for name, seed_value, concurrency, size, rate in plan:
            identity = f"{name}-{concurrency}-{rate}"
            await window(
                app,
                client,
                tokens,
                counts,
                encoder,
                [Job("short", f"warmup-{seed_value}-{identity}-{i}", i % 2) for i in range(40)],
                min(8, concurrency),
            )
            row = await window(
                app,
                client,
                tokens,
                counts,
                encoder,
                workload(seed_value, identity, size),
                concurrency,
                rate,
            )
            result = dict(row, name=name, seed=seed_value, concurrency=concurrency, rate=rate)
            results.append(result)
            print(
                name,
                seed_value,
                concurrency,
                rate,
                result["statuses"],
                round(row["goodput_rps"], 1),
                flush=True,
            )
        # Isolated fault cells keep the nominal trace and its accounting separate.
        if profile == "sweep":
            for mode in ("slow", "failover", "failed", "budget"):
                app.state.router.circuit_breaker.record_success("openai")
                app.state.router.circuit_breaker.record_success("groq")
                settings["delay"] = 0.075 if mode == "slow" else 0.004
                settings["failed_primary"] = mode == "failover"
                settings["failed_both"] = mode == "failed"
                app.state.budget.daily_limit_usd = 0.000001 if mode == "budget" else 10
                jobs = [Job("short", f"{mode}-{i}", i % 2) for i in range(64)]
                row = await window(app, client, tokens, counts, encoder, jobs, 16)
                results.append(dict(row, name=mode, seed=None, concurrency=16, rate=0))
                print(mode, row["statuses"], row["upstream_counts"], flush=True)
    return results


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--profile", choices=("smoke", "sweep", "soak"), required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    logging.getLogger("httpx").setLevel(logging.WARNING)
    revision = subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()
    payload = {
        "schema": 1,
        "commit": revision,
        "profile": args.profile,
        "platform": platform.platform(),
        "cpu_count": os.cpu_count(),
        "python": platform.python_version(),
        "loopback_only": True,
        "rows": asyncio.run(run(args.profile)),
    }
    args.output.write_bytes(gzip.compress(json.dumps(payload, allow_nan=False).encode(), mtime=0))


if __name__ == "__main__":
    main()
