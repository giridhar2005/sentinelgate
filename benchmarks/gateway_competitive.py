"""Compare authenticated gateway paths against one local provider fixture."""

from __future__ import annotations

import argparse
import asyncio
import gzip
import json
import logging
import os
import resource
import socket
import subprocess
import sys
import tempfile
import time
from collections import Counter
from contextlib import asynccontextmanager, suppress
from pathlib import Path
from typing import Any

import httpx
import yaml

from benchmarks.gateway_soak import Job, send, with_max
from benchmarks.process_metrics import task_memory_and_threads
from benchmarks.runtime_lab import CHAT, config, serve, upstream_fixture

PAIRS = 6
CONCURRENCY = (1, 4, 16, 32)
TOKEN = "sk-local-competitive-fixture-only-8db6285"

SENTINEL_CHILD = """
import logging
import sys
import uvicorn
from benchmarks.gateway_soak import no_discovery
from sentinelgate.services.discovery import ProviderDiscovery
from sentinelgate.main import create_app
ProviderDiscovery.discover = no_discovery
logging.getLogger("httpx").setLevel(logging.WARNING)
uvicorn.run(create_app(), host="127.0.0.1", port=int(sys.argv[1]), access_log=False, log_level="warning")
"""


def local_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


@asynccontextmanager
async def launch(engine: str, upstream: str, lite: Path, root: Path, results: dict[str, Any]):
    port = local_port()
    scratch = Path(tempfile.mkdtemp(dir=root, prefix=engine + "-"))
    config_path = scratch / "config.yaml"
    if engine == "sentinelgate":
        settings = config(upstream, daily_limit_usd=10)
        settings["runtime"]["max_provider_attempts"] = 1
        config_path.write_text(yaml.safe_dump(settings))
        command = [sys.executable, "-c", SENTINEL_CHILD, str(port)]
        ready = "/health/ready"
    else:
        log_config = scratch / "logging.json"
        log_config.write_text(
            json.dumps(
                {
                    "version": 1,
                    "disable_existing_loggers": False,
                    "loggers": {
                        name: {"level": "WARNING"}
                        for name in ("uvicorn", "uvicorn.access", "uvicorn.error", "httpx")
                    },
                }
            )
        )
        settings = {
            "model_list": [
                {
                    "model_name": "mock-model",
                    "litellm_params": {
                        "model": "openai/mock-model",
                        "api_base": upstream + "/primary/v1",
                        "api_key": "fixture",
                        "timeout": 3,
                    },
                    "model_info": {
                        "mode": "chat",
                        "input_cost_per_token": 0.00000015,
                        "output_cost_per_token": 0.0000006,
                    },
                }
            ],
            "litellm_settings": {"num_retries": 0, "telemetry": False, "cache": False},
            "router_settings": {"num_retries": 0, "timeout": 10},
            "general_settings": {"master_key": TOKEN, "disable_spend_logs": True},
        }
        config_path.write_text(yaml.safe_dump(settings))
        command = [
            str(lite),
            "--host",
            "127.0.0.1",
            "--port",
            str(port),
            "--config",
            str(config_path),
            "--num_workers",
            "1",
            "--log_config",
            str(log_config),
        ]
        ready = "/health/liveliness"
    env = {
        "PATH": os.defpath,
        "FASTEMBED_CACHE_PATH": os.environ["FASTEMBED_CACHE_PATH"],
        "HF_HUB_OFFLINE": "1",
        "HF_HUB_DISABLE_TELEMETRY": "1",
        "ORT_DISABLE_TELEMETRY": "1",
        "OMP_NUM_THREADS": "1",
        "OPENBLAS_NUM_THREADS": "1",
        "LITELLM_OFFLINE_MODE": "true",
        "LITELLM_LOCAL_MODEL_COST_MAP": "True",
        "LITELLM_TELEMETRY": "false",
        "LITELLM_LOG": "WARNING",
        "NO_PROXY": "*",
        "SENTINELGATE_CONFIG": str(config_path),
        "SENTINELGATE_DB": str(scratch / "disposable.db"),
        "SENTINELGATE_ADMIN_TOKEN": TOKEN,
    }
    url = f"http://127.0.0.1:{port}"
    before = resource.getrusage(resource.RUSAGE_CHILDREN)
    started = time.monotonic()
    with (scratch / "startup.log").open("wb") as output:
        process = await asyncio.create_subprocess_exec(
            *command, stdout=output, stderr=output, env=env
        )
        try:
            async with (
                httpx.AsyncClient(base_url=url, timeout=12, trust_env=False) as client,
                asyncio.timeout(30),
            ):
                while True:
                    if process.returncode is not None:
                        raise RuntimeError(
                            f"{engine} exited at startup. See {scratch / 'startup.log'}"
                        )
                    with suppress(httpx.HTTPError):
                        response = await client.get(
                            ready, headers={"Authorization": f"Bearer {TOKEN}"}
                        )
                        if response.status_code == 200:
                            break
                    await asyncio.sleep(0.02)
                results["startup_ms"] = (time.monotonic() - started) * 1000
                result = await client.post(
                    CHAT,
                    json={
                        "model": "mock-model",
                        "messages": [{"role": "user", "content": "fixture"}],
                    },
                )
                assert result.status_code == 401, (engine, result.status_code)
            yield url, process.pid
        finally:
            if process.returncode is None:
                process.terminate()
                async with asyncio.timeout(15):
                    await process.wait()
            usage = resource.getrusage(resource.RUSAGE_CHILDREN)
            elapsed = time.monotonic() - started
            results["cpu_pct_lifetime"] = (
                100
                * (usage.ru_utime + usage.ru_stime - before.ru_utime - before.ru_stime)
                / elapsed
            )


async def cell(client: httpx.AsyncClient, kind: str, concurrency: int, identity: str, size: int):
    source = iter(Job(kind, f"{identity}-{i}", 0) for i in range(size))
    samples = []

    async def consume() -> None:
        for job in source:
            samples.append(await send(client, (TOKEN, TOKEN), job, None))

    started = time.monotonic()
    await asyncio.gather(*(consume() for _ in range(concurrency)))
    elapsed = time.monotonic() - started
    return {
        "kind": kind,
        "concurrency": concurrency,
        "requests": size,
        "completed": sum(sample.complete for sample in samples),
        "statuses": dict(Counter(sample.status for sample in samples)),
        "elapsed_s": elapsed,
        "goodput_rps": sum(sample.complete for sample in samples) / elapsed,
        "latency_ms": with_max([sample.latency_ms for sample in samples]),
        "ttft_ms": with_max([sample.ttft_ms for sample in samples if sample.ttft_ms is not None]),
        "raw_latency_ms": [sample.latency_ms for sample in samples],
    }


async def profile(base: str, pid: int | None, trial: int, preflight: bool):
    rows = []
    levels = (4,) if preflight else CONCURRENCY if trial % 2 == 0 else CONCURRENCY[::-1]
    async with httpx.AsyncClient(
        base_url=base, timeout=12, trust_env=False, limits=httpx.Limits(max_connections=40)
    ) as client:
        for kind in ("short", "stream"):
            for concurrency in levels:
                identity = f"{trial}-{kind}-{concurrency}"
                await cell(client, kind, concurrency, "warmup-" + identity, 16)
                row = await cell(client, kind, concurrency, identity, 32 if preflight else 120)
                if pid is not None:
                    row["gateway_rss_bytes"] = task_memory_and_threads(pid)[0]
                rows.append(row)
    return rows


async def run(lite: Path, root: Path, preflight: bool):
    upstream_app, counts, fixture = upstream_fixture()
    records = []
    async with serve(upstream_app) as upstream:
        for trial in range(1 if preflight else PAIRS):
            arms = ("direct", "sentinelgate", "litellm")
            offset = trial % len(arms)
            ordered = arms[offset:] + arms[:offset]
            if trial >= len(arms):
                ordered = ordered[::-1]
            for name in ordered:
                stats: dict[str, Any] = {"arm": name, "trial": trial}
                prior = counts.copy()
                if name == "direct":
                    stats["rows"] = await profile(upstream + "/primary", None, trial, preflight)
                else:
                    async with launch(name, upstream, lite, root, stats) as (base, pid):
                        stats["rows"] = await profile(base, pid, trial, preflight)
                        if trial == 0 and not preflight:
                            fixture["delay"] = 0.075
                            try:
                                async with httpx.AsyncClient(
                                    base_url=base, timeout=12, trust_env=False
                                ) as client:
                                    stats["slow"] = await cell(client, "short", 32, "slow", 64)
                            finally:
                                fixture["delay"] = 0.004
                            fixture["failed_both"] = True
                            try:
                                async with httpx.AsyncClient(
                                    base_url=base, timeout=12, trust_env=False
                                ) as client:
                                    stats["failure"] = await cell(client, "short", 4, "failure", 8)
                                    fixture["failed_both"] = False
                                    outage_end = time.monotonic()
                                    for probe in range(37):
                                        response = await cell(
                                            client, "short", 1, f"probe-{probe}", 1
                                        )
                                        if response["completed"]:
                                            break
                                        await asyncio.sleep(1)
                                    stats["recovery_s"] = time.monotonic() - outage_end
                                    stats["recovered"] = bool(response["completed"])
                            finally:
                                fixture["failed_both"] = False
                stats["upstream_requests"] = dict(counts - prior)
                records.append(stats)
                print(trial, name, [row["completed"] for row in stats["rows"]], flush=True)
    return records


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--litellm", type=Path, required=True)
    parser.add_argument("--scratch", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--preflight", action="store_true")
    args = parser.parse_args()
    logging.getLogger("httpx").setLevel(logging.WARNING)
    output = {
        "source_commit": subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip(),
        "preflight": args.preflight,
        "records": asyncio.run(run(args.litellm.resolve(), args.scratch.resolve(), args.preflight)),
    }
    args.output.write_bytes(gzip.compress(json.dumps(output, allow_nan=False).encode(), mtime=0))


if __name__ == "__main__":
    main()
