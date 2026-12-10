"""Measure complete offline policy overhead and bounded allocation scaling."""

from __future__ import annotations

import argparse
import cProfile
import hashlib
import json
import os
import platform
import subprocess
import sys
import tracemalloc
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from time import perf_counter_ns, process_time_ns
from types import CodeType
from typing import Any

import numpy as np

from research.routing.allocation import NS_PER_UNIT, Controller, Dual, fractional, nondominated
from research.routing.allocation_cost import Tokens
from research.routing.allocation_experiment import load_plan
from research.routing.benefit_experiment import canonical
from research.routing.features import RoutingPrompt, engineered
from research.routing.nonlinear_model import Artifact, Scorer
from research.routing.nonlinear_plan import THREAD_LIMITS
from research.routing.nonlinear_profile import rss_bytes, summarize_ns
from research.routing.representation_plan import development
from research.routing.research_io import publish_json
from research.routing.train import read_prompts


def worker(data: dict[str, Any], *, cold_only: bool) -> dict[str, Any]:
    load_start = perf_counter_ns()
    model = Scorer.compile(Artifact.model_validate_json(canonical(data["ridge"])))
    anchor = 2  # R.1 uses a grid indexed by 25% cheap here.
    saved = data["token_model"]
    costs = Tokens(*(np.asarray(saved[key]) for key in ("mean", "scale", "coefficients")))
    prices = np.asarray(data["prices"]) / NS_PER_UNIT
    constant = (
        costs.price_one(np.zeros(len(costs.mean)), prices) if data["mode"] == "constant" else None
    )
    dual = Dual(**data["dual"])
    mode = data["mode"]
    target_ns = data["target_ns"]
    prompts = [RoutingPrompt(row["question"], tuple(row["options"])) for row in data["prompts"]]
    plan = load_plan()
    if not 1 <= len(prompts) <= plan.profile_rows_per_fold:
        raise ValueError("Invalid local profile workload.")
    loaded = perf_counter_ns()

    def one(prompt: RoutingPrompt) -> tuple[int, int, int, int, int]:
        start = perf_counter_ns()
        x = engineered(prompt)
        features = perf_counter_ns()
        benefit = float(model.predict(x[None, :])[0][0])
        scored = perf_counter_ns()
        charge = (
            None
            if mode == "ridge"
            else constant
            if constant is not None
            else costs.price_one(x, prices)
        )
        quoted = perf_counter_ns()
        if charge is None:
            model.artifact.cutoffs[anchor].decide(benefit)
        elif mode == "pacing":
            # Isolated controller kernel, with synthetic prior feedback.
            # Sequential experiment measures real trajectory decisions.
            controller = Controller(min(dual.penalty, 64), target_ns, 16, 1, True, 64)
            controller.observe(target_ns)
            choice = Dual(controller.penalty, dual.upgrade_at_tie).choose(benefit, charge, 0.5)
            action = int(choice) if choice is not None else 0
            controller.observe(round(charge[action] * NS_PER_UNIT))
        else:
            dual.choose(benefit, charge, 0.5)
        decision = perf_counter_ns()
        return (
            features - start,
            scored - features,
            quoted - scored,
            decision - quoted,
            decision - start,
        )

    first = one(prompts[0])[-1]
    result: dict[str, Any] = {
        "first_complete_ms": first / 1e6,
        "load_ms": (loaded - load_start) / 1e6,
        "peak_rss_bytes": rss_bytes(),
    }
    if cold_only:
        return result
    repeated = prompts * plan.profile_repeats
    stages = [one(prompt) for prompt in repeated]
    result["serial"] = {
        key: summarize_ns(list(vals))
        for key, vals in zip(
            ("feature", "benefit", "quote", "policy", "complete"),
            zip(*stages, strict=True),
            strict=True,
        )
    }
    concurrent = {}
    for count in plan.profile_workers:

        def timed(prompt: RoutingPrompt, queued: int) -> tuple[int, int, int]:
            started = perf_counter_ns()
            elapsed = one(prompt)[-1]
            return elapsed, perf_counter_ns() - queued, started - queued

        with ThreadPoolExecutor(max_workers=count) as pool:
            list(pool.map(one, repeated[:count]))
            clock, cpu = perf_counter_ns(), process_time_ns()
            samples: list[tuple[int, int, int]] = []
            for start in range(0, len(repeated), count):
                futures = [
                    pool.submit(timed, p, perf_counter_ns())
                    for p in repeated[start : start + count]
                ]
                samples.extend(f.result() for f in futures)
            cpu, clock = process_time_ns() - cpu, perf_counter_ns() - clock
        execution, arrival, queue = zip(*samples, strict=True)
        concurrent[str(count)] = {
            "execution": summarize_ns(list(execution)),
            "submission": summarize_ns(list(arrival)),
            "time_before_worker": summarize_ns(list(queue)),
            "cpu_ms_per_request": cpu / len(samples) / 1e6,
            "cpu_core_equivalents": cpu / clock,
            "rps": len(samples) * 1e9 / clock,
        }
    result["concurrency"] = concurrent
    result["peak_rss_bytes"] = rss_bytes()
    tracer = cProfile.Profile()
    tracer.enable()
    for prompt in repeated:
        one(prompt)
    tracer.disable()
    result["top_self_wall_functions"] = [
        {
            "function": row.code.co_name if isinstance(row.code, CodeType) else row.code,
            "file": Path(row.code.co_filename).name if isinstance(row.code, CodeType) else None,
            "calls": row.callcount,
            "self_wall_s": row.inlinetime,
        }
        for row in sorted(tracer.getstats(), key=lambda entry: entry.inlinetime, reverse=True)[:8]
    ]
    tracemalloc.start()
    for prompt in prompts:
        one(prompt)
    _, peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    result["serial_python_traced_peak_bytes"] = peak
    return result


def measure(dataset: Path, evidence: Path) -> dict[str, Any]:
    model_data = json.loads((evidence / "fold_models.json").read_bytes())
    results = json.loads((evidence / "results.json").read_bytes())
    if model_data["run_id"] != results["run_id"]:
        raise ValueError("Inconsistent profile inputs.")
    from threadpoolctl import threadpool_info

    settings = {key: os.environ.get(key) for key in THREAD_LIMITS}
    if any(value != "1" for value in settings.values()):
        raise ValueError("Set the registered single-thread numerical settings before profiling.")
    plan = load_plan()
    study = development(dataset)
    prompts = read_prompts(study.rows)
    records: dict[str, list[Any]] = {
        name: [] for name in ("ridge", "constant", "request_cost", "pacing")
    }
    for fold, fit in zip(study.folds, model_data["folds"], strict=True):
        if fold.index != fit["fold"]:
            raise ValueError("Profile fold identities differ.")
        chosen = sorted(
            fold.outer,
            key=lambda i: hashlib.sha256(
                f"{plan.seed}:r4-profile:{study.rows[i].request_id}".encode()
            ).digest(),
        )[: plan.profile_rows_per_fold]
        for name in records:
            token = fit["cost_models"][
                "constant" if name in ("ridge", "constant") else "request_cost"
            ]
            spec = {
                "ridge": fit["ridge"],
                "token_model": token,
                "prices": results["price_ns_per_token"],
                "dual": fit["constant_dual"] if name == "constant" else fit["initial_dual"],
                "target_ns": fit["target_ns"],
                "mode": name,
            }
            raw = canonical(
                {
                    **spec,
                    "prompts": [
                        {"question": prompts[i].question, "options": prompts[i].options}
                        for i in chosen
                    ],
                }
            )
            command = [sys.executable, "-m", "research.routing.allocation_profile", "--worker"]
            start = perf_counter_ns()
            cold = json.loads(
                subprocess.check_output([*command, "--cold-only"], input=raw, timeout=30)
            )
            cold["process_round_trip_ms"] = (perf_counter_ns() - start) / 1e6
            warm = json.loads(subprocess.check_output(command, input=raw, timeout=30))
            # Count model and policy configuration, with no ephemeral replay fields.
            model_blob = {"ridge": fit["ridge"]}
            if name != "ridge":
                model_blob.update({"token_model": token, "dual": spec["dual"]})
            if name == "pacing":
                model_blob["target_ns"] = fit["target_ns"]
            records[name].append(
                {
                    "fold": fold.index,
                    "cold": cold,
                    "warm": warm,
                    "artifact_bytes": len(canonical(model_blob)),
                    "sample_ids": [study.rows[i].request_id for i in chosen],
                }
            )
        print(f"Profiled allocation fold {fold.index}.", flush=True)
    sums = {}
    for name, rows in records.items():
        sums[name] = {
            "stage_serial_worst_fold_p95_ms": {
                key: max(row["warm"]["serial"][key]["p95_ms"] for row in rows)
                for key in ("feature", "benefit", "quote", "policy", "complete")
            },
            "concurrent_worst_fold_p95_ms": {
                str(w): max(
                    row["warm"]["concurrency"][str(w)]["submission"]["p95_ms"] for row in rows
                )
                for w in plan.profile_workers
            },
            "queue_worst_fold_p95_ms": {
                str(w): max(
                    row["warm"]["concurrency"][str(w)]["time_before_worker"]["p95_ms"]
                    for row in rows
                )
                for w in plan.profile_workers
            },
            "max_peak_rss_bytes": max(row["warm"]["peak_rss_bytes"] for row in rows),
            "max_artifact_bytes": max(row["artifact_bytes"] for row in rows),
            "cold_max_first_complete_ms": max(row["cold"]["first_complete_ms"] for row in rows),
            "cold_max_subprocess_ms": max(row["cold"]["process_round_trip_ms"] for row in rows),
            "max_cpu_ms_per_request_16": max(
                row["warm"]["concurrency"]["16"]["cpu_ms_per_request"] for row in rows
            ),
        }
    rng = np.random.default_rng(plan.seed)
    scaling = {}
    for n in (128, 512, 2048, 8192):
        values, tail = rng.uniform(-1, 1, n), rng.uniform(0.01, 1, (n, 2))
        frame = []
        for _ in range(8):
            started = perf_counter_ns()
            fractional(values, tail, n * 0.55)
            frame.append(perf_counter_ns() - started)
        scaling[str(n)] = summarize_ns(frame)
    primary = results["scenarios"]["(1, 1)"]["policies"]
    subset = {
        name: {
            "quality": primary[name]["grid"][4]["quality"],
            "estimated_cost": primary[name]["grid"][4]["estimated_usd_per_1000"],
            "local_16_p95_ms": sums[name]["concurrent_worst_fold_p95_ms"]["16"],
            "max_peak_rss_bytes": sums[name]["max_peak_rss_bytes"],
            "artifact_bytes": sums[name]["max_artifact_bytes"],
            "bootstrap_ridge_quality_unreachable_fraction": (
                primary[name]["vs_ridge"]["cost_infeasible_draws"]
                / (
                    primary[name]["vs_ridge"]["cost_feasible_draws"]
                    + primary[name]["vs_ridge"]["cost_infeasible_draws"]
                )
            ),
        }
        for name in ("ridge", "constant", "request_cost")
    }
    for name, keep in zip(
        subset,
        nondominated(
            np.array(
                [
                    [
                        -row["quality"],
                        row["estimated_cost"],
                        row["local_16_p95_ms"],
                        row["max_peak_rss_bytes"],
                        row["artifact_bytes"],
                        row["bootstrap_ridge_quality_unreachable_fraction"],
                    ]
                    for row in subset.values()
                ]
            )
        ),
        strict=True,
    ):
        subset[name]["nondominated"] = bool(keep)
    return {
        "run_id": results["run_id"],
        "scope": "local router CPU microbenchmark",
        "platform": platform.platform(),
        "numerical_thread_settings": settings,
        "numerical_threadpools": [
            {key: row[key] for key in ("internal_api", "num_threads", "version") if key in row}
            for row in threadpool_info()
        ],
        "logical_cpus": os.cpu_count(),
        "summary": sums,
        "per_fold": records,
        "fractional_scaling": scaling,
        "multiobjective_primary": subset,
    }


def main() -> None:
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--dataset", type=Path)
    cli.add_argument("--evidence", type=Path)
    cli.add_argument("--output", type=Path)
    cli.add_argument("--worker", action="store_true")
    cli.add_argument("--cold-only", action="store_true")
    args = cli.parse_args()
    if args.worker:
        data = sys.stdin.buffer.read(2_000_001)
        if len(data) > 2_000_000:
            raise ValueError("Oversized profile request.")
        print(json.dumps(worker(json.loads(data), cold_only=args.cold_only), allow_nan=False))
    elif (
        args.dataset is None or args.evidence is None or args.output is None or args.output.exists()
    ):
        cli.error("Provide a dataset, evidence folder and fresh output.")
    else:
        publish_json(args.output, measure(args.dataset, args.evidence))


if __name__ == "__main__":
    main()
