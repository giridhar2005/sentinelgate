"""Bounded canonicalization, digest, and request-buffer allocation diagnostics."""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import os
import platform
import re
import resource
import tempfile
import time
import tracemalloc
from pathlib import Path
from typing import Any, Awaitable, Callable

from starlette.types import Message, Receive, Scope, Send

from sentinelgate.core.security import RequestBodyLimitMiddleware
from sentinelgate.services.cache import RequestCacheKey
from sentinelgate.services.guardrails import PromptOptimizer

_NOOP_TRIGGER = re.compile(r"```|[ \t]{2,}|\t|\s+(?=\n|$)|\n{3,}")


def optimize_reference(text: str) -> str:
    if not text or not isinstance(text, str):
        return text
    segments = re.split(r"(```[\s\S]*?```)", text)
    optimized_segments = []
    for index, segment in enumerate(segments):
        if index % 2 == 1:
            optimized_segments.append(segment)
        else:
            lines = [re.sub(r"[ \t]+", " ", line).rstrip() for line in segment.split("\n")]
            cleaned = "\n".join(lines)
            cleaned = re.sub(r"\n{3,}", "\n\n", cleaned)
            optimized_segments.append(cleaned.strip())
    return "".join(optimized_segments)


def optimize_fast_candidate(text: str) -> str:
    if (
        isinstance(text, str)
        and text
        and text == text.strip()
        and _NOOP_TRIGGER.search(text) is None
    ):
        return text
    return optimize_reference(text)


def digest_reference(value: Any) -> str:
    encoded = json.dumps(
        value, ensure_ascii=True, allow_nan=False, sort_keys=True, separators=(",", ":")
    ).encode()
    return hashlib.sha256(encoded).hexdigest()


def digest_streaming_candidate(value: Any) -> str:
    encoder = json.JSONEncoder(
        ensure_ascii=True, allow_nan=False, sort_keys=True, separators=(",", ":")
    )
    digest = hashlib.sha256()
    for chunk in encoder.iterencode(value):
        digest.update(chunk.encode())
    return digest.hexdigest()


def _quantiles(samples_ns: list[int]) -> dict[str, float]:
    ordered = sorted(samples_ns)

    def pick(q: float) -> float:
        return ordered[min(len(ordered) - 1, int((len(ordered) - 1) * q))] / 1_000_000

    return {"p50_ms": pick(0.50), "p95_ms": pick(0.95), "p99_ms": pick(0.99)}


def _profile_calls(fn: Callable[[Any], Any], value: Any, repetitions: int) -> dict[str, Any]:
    times: list[int] = []
    fn(value)
    for _ in range(repetitions):
        started = time.perf_counter_ns()
        fn(value)
        times.append(time.perf_counter_ns() - started)
    tracemalloc.start()
    tracemalloc.reset_peak()
    current_before = tracemalloc.get_traced_memory()[0]
    fn(value)
    current_after, peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    return {
        "repetitions": repetitions,
        "latency": _quantiles(times),
        "python_traced_peak_increment_bytes": max(0, peak - current_before),
        "python_traced_live_delta_bytes": current_after - current_before,
    }


def _text_cases(size: int) -> dict[str, str]:
    clean_unit = "Please review this request carefully. "
    clean = (clean_unit * (size // len(clean_unit) + 1))[:size]
    dirty_unit = "Please  review\tthis request.\n\n\n"
    dirty = (dirty_unit * (size // len(dirty_unit) + 1))[:size]
    return {"clean": clean, "dirty": dirty}


def _legacy_body_middleware(
    app: Callable[[Scope, Receive, Send], Awaitable[None]],
    max_body_size: int = 10 * 1024 * 1024,
) -> Callable[[Scope, Receive, Send], Awaitable[None]]:
    """Phase 6D baseline implementation, before the accumulation buffer release."""

    async def wrapped(scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await app(scope, receive, send)
            return
        body = bytearray()
        while True:
            message = await receive()
            if message["type"] == "http.disconnect":
                return
            chunk = message.get("body", b"")
            if len(body) + len(chunk) > max_body_size:
                raise AssertionError("Benchmark payload exceeded the request limit.")
            body.extend(chunk)
            if not message.get("more_body", False):
                break
        delivered = False

        async def replay() -> Message:
            nonlocal delivered
            if not delivered:
                delivered = True
                return {"type": "http.request", "body": bytes(body), "more_body": False}
            return await receive()

        await app(scope, replay, send)

    return wrapped


async def _measure_body_arm(size: int, concurrency: int, legacy: bool) -> dict[str, float | int]:
    """Compare prior and current ASGI middleware while downstream holds replay bodies."""
    payload = b"x" * size

    async def measure(use_legacy: bool) -> dict[str, float | int]:
        reached = 0
        all_ready = asyncio.Event()
        release = asyncio.Event()
        references: list[bytes] = []

        async def one() -> None:
            nonlocal reached
            incoming = False

            async def receive() -> Message:
                nonlocal incoming
                if not incoming:
                    incoming = True
                    return {"type": "http.request", "body": payload, "more_body": False}
                return {"type": "http.disconnect"}

            async def downstream(scope: Scope, replay: Receive, send: Send) -> None:
                nonlocal reached
                message = await replay()
                if message.get("body") != payload:
                    raise AssertionError("Body replay changed request bytes.")
                references.append(message["body"])
                reached += 1
                if reached == concurrency:
                    all_ready.set()
                await release.wait()

            async def send(message: Message) -> None:
                raise AssertionError(f"Unexpected benchmark response: {message}")

            middleware = (
                _legacy_body_middleware(downstream)
                if use_legacy
                else RequestBodyLimitMiddleware(downstream)
            )
            await middleware({"type": "http", "headers": []}, receive, send)

        tracemalloc.start()
        started = time.perf_counter_ns()
        tasks = [asyncio.create_task(one()) for _ in range(concurrency)]
        try:
            async with asyncio.timeout(30):
                await all_ready.wait()
                current, peak = tracemalloc.get_traced_memory()
                release.set()
                await asyncio.gather(*tasks)
            elapsed = (time.perf_counter_ns() - started) / 1_000_000
        finally:
            release.set()
            for task in tasks:
                if not task.done():
                    task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
            tracemalloc.stop()
        assert len(references) == concurrency and all(len(body) == size for body in references)
        return {
            "retained_python_bytes_at_downstream_barrier": current,
            "peak_python_bytes": peak,
            "elapsed_ms": elapsed,
        }

    return await measure(legacy)


async def run(repetitions: int, trials: int) -> dict[str, Any]:
    if type(repetitions) is not int or not 1 <= repetitions <= 500:
        raise ValueError("repetitions must be in [1, 500].")
    if type(trials) is not int or not 3 <= trials <= 20:
        raise ValueError("trials must be in [3, 20].")
    canonicalization: list[dict[str, Any]] = []
    digest: list[dict[str, Any]] = []
    request_key_build: list[dict[str, Any]] = []
    for size in (32, 4096, 65_536, 1_048_576, 9 * 1_048_576):
        for shape, text in _text_cases(size).items():
            reference = optimize_reference(text)
            candidate = optimize_fast_candidate(text)
            production = PromptOptimizer.optimize_text(text)
            if reference != candidate or reference != production:
                raise AssertionError("Prompt optimizer candidate changed output bytes.")
            count = max(1, min(repetitions, 50_000_000 // size))
            canonical_rows: list[dict[str, Any]] = []
            for trial_index in range(trials):
                order = ["reference", "fast_candidate"]
                if trial_index % 2:
                    order.reverse()
                canonical_row: dict[str, Any] = {"trial": trial_index + 1}
                for arm in order:
                    canonical_fn: Callable[[Any], Any] = (
                        optimize_reference if arm == "reference" else optimize_fast_candidate
                    )
                    canonical_row[arm] = _profile_calls(canonical_fn, text, count)
                canonical_rows.append(canonical_row)
            canonicalization.append({"input_chars": size, "shape": shape, "trials": canonical_rows})

        value = [
            ["request-v1", "principal-fixture", "openai/mock", "openai", None, {}, {}],
            [{"role": "user", "content": _text_cases(size)["clean"]}],
        ]
        reference_digest = digest_reference(value)
        if digest_streaming_candidate(value) != reference_digest:
            raise AssertionError("Streaming digest candidate changed the SHA-256 identity.")
        count = max(1, min(repetitions, 50_000_000 // size))
        digest_rows: list[dict[str, Any]] = []
        for trial_index in range(trials):
            order = ["reference", "streaming_candidate"]
            if trial_index % 2:
                order.reverse()
            digest_row: dict[str, Any] = {"trial": trial_index + 1}
            for arm in order:
                digest_fn: Callable[[Any], Any] = (
                    digest_reference if arm == "reference" else digest_streaming_candidate
                )
                digest_row[arm] = _profile_calls(digest_fn, value, count)
            digest_rows.append(digest_row)
        digest.append({"input_chars": size, "trials": digest_rows})

        messages = [{"role": "user", "content": _text_cases(size)["clean"]}]

        def build_key(_: Any) -> tuple[str, str]:
            key = RequestCacheKey.build(
                "principal-fixture", "openai/mock", "openai", messages, {}, {}
            )
            return key.exact_hash, key.context_hash

        first_key = build_key(None)
        if build_key(None) != first_key:
            raise AssertionError("Request key construction was not deterministic.")
        key_rows: list[dict[str, Any]] = []
        for trial_index in range(trials):
            key_rows.append(
                {
                    "trial": trial_index + 1,
                    "production_key_build": _profile_calls(
                        build_key, None, max(1, min(repetitions, 50_000_000 // size))
                    ),
                }
            )
        request_key_build.append({"input_chars": size, "trials": key_rows})

    buffers: dict[str, list[dict[str, Any]]] = {}
    for size, concurrency in (
        (1_048_576, 1),
        (1_048_576, 4),
        (1_048_576, 16),
        (9 * 1_048_576, 1),
        (9 * 1_048_576, 4),
    ):
        trial_pairs = []
        for trial in range(trials):
            arms = ["baseline_401bbb6", "candidate"]
            if trial % 2:
                arms.reverse()
            body_row: dict[str, Any] = {"trial": trial + 1}
            for arm in arms:
                is_legacy = arm == "baseline_401bbb6"
                body_row[arm] = await _measure_body_arm(size, concurrency, is_legacy)
            trial_pairs.append(body_row)
        buffers[f"{size}bytes_c{concurrency}"] = trial_pairs

    return {
        "schema": 1,
        "evidence_type": "synthetic_phase6d_computational_profile",
        "environment": {
            "platform": platform.platform(),
            "python": platform.python_version(),
            "logical_cpu_count": os.cpu_count(),
            "process_peak_rss_bytes": int(
                resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
                * (1 if platform.system() == "Darwin" else 1024)
            ),
        },
        "canonicalization": canonicalization,
        "digest": digest,
        "request_key_build": request_key_build,
        "body_buffer": buffers,
        "limitations": [
            "Synthetic strings and JSON values; not customer prompts or live traffic.",
            "tracemalloc excludes native allocations and process RSS is a cumulative high-water mark.",
            "Body-buffer profile exercises the actual ASGI middleware and an in-script reproduction of the 401bbb6 baseline; it excludes transport and JSON parser copies.",
            "The digest candidate is diagnostic only and is not wired into production.",
        ],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repetitions", type=int, default=30)
    parser.add_argument("--trials", type=int, default=5)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    result = asyncio.run(run(args.repetitions, args.trials))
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
    print(json.dumps({"output": str(args.output), "sizes": 5, "trials": args.trials}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
