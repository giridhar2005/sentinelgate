"""Audit artifact parity and profile local uncertainty routing with explicit queue time."""

from __future__ import annotations

import argparse
import cProfile
import hashlib
import json
import os
import platform
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from time import perf_counter_ns, process_time_ns
from types import CodeType
from typing import Any, Literal

import numpy as np

from research.routing.allocation import Dual, nondominated
from research.routing.allocation_experiment import EVIDENCE as R4
from research.routing.benefit_experiment import canonical
from research.routing.dataset import file_sha256
from research.routing.features import RoutingPrompt
from research.routing.nonlinear_plan import THREAD_LIMITS
from research.routing.nonlinear_profile import rss_bytes, summarize_ns
from research.routing.representation_plan import development
from research.routing.research_io import publish_json
from research.routing.train import read_prompts
from research.routing.uncertainty_experiment import read_evidence
from research.routing.uncertainty_plan import load_plan
from research.routing.uncertainty_policy import GUARDS, Guard
from research.routing.uncertainty_runtime import Runtime

NAMES: tuple[Literal["ridge", "request_cost"] | Guard, ...] = ("ridge", "request_cost", *GUARDS)
STAGES = (
    "features",
    "base_scoring",
    "calibration",
    "uncertainty_cost",
    "decision_fallback",
    "complete",
)


def verify_action(
    got: tuple[float | None, bool],
    expected: tuple[float, bool],
) -> None:
    if got[0] is None or abs(got[0] - expected[0]) > 1e-12 or got[1] != expected[1]:
        raise ValueError(
            f"Singleton routing disagrees with the saved batch decision ({got} vs {expected})."
        )


def worker(data: dict[str, Any], cold: bool) -> dict[str, Any]:
    plan = load_plan()
    anchor = plan.strong_shares.index(plan.primary_share)
    prompts = [RoutingPrompt(p["question"], tuple(p["options"])) for p in data["prompts"]]
    if not 1 <= len(prompts) <= plan.profile_rows_per_fold:
        raise ValueError("Invalid local profile workload.")
    start = perf_counter_ns()
    runtime = Runtime.load(canonical(data["artifact"]), data["digest"])
    load_ns = perf_counter_ns() - start
    family = data["family"]
    dual = Dual(**data["dual"])

    def one(prompt: RoutingPrompt) -> tuple[tuple[float | None, bool], tuple[int, ...]]:
        return runtime.route(
            prompt, family, anchor, plan.parameter_guard_z, plan.cost_increment_multiplier, dual
        )

    action, elapsed = one(prompts[0])
    verify_action(action, tuple(data["expected"][0]))
    result: dict[str, Any] = {
        "first_complete_ms": elapsed[-1] / 1e6,
        "artifact_load_ms": load_ns / 1e6,
        "peak_rss_bytes": rss_bytes(),
    }
    if cold:
        return result
    for prompt, expected in zip(prompts, data["expected"], strict=True):
        verify_action(one(prompt)[0], tuple(expected))
    repeats = prompts * plan.profile_repeats
    stages = [one(p)[1] for p in repeats]
    result["serial"] = {
        name: summarize_ns(list(v))
        for name, v in zip(STAGES, zip(*stages, strict=True), strict=True)
    }
    concurrency = {}
    for workers in plan.profile_workers:

        def timed(prompt: RoutingPrompt, queued: int) -> tuple[int, int, int]:
            started = perf_counter_ns()
            elapsed = one(prompt)[1][-1]
            return elapsed, started - queued, perf_counter_ns() - queued

        with ThreadPoolExecutor(max_workers=workers) as pool:
            list(pool.map(one, repeats[:workers]))
            samples: list[tuple[int, int, int]] = []
            cpu, start = process_time_ns(), perf_counter_ns()
            for j in range(0, len(repeats), workers):
                futures = [
                    pool.submit(timed, p, perf_counter_ns()) for p in repeats[j : j + workers]
                ]
                samples.extend(f.result() for f in futures)
            cpu, wall = process_time_ns() - cpu, perf_counter_ns() - start
        concurrency[str(workers)] = {
            **{
                key: summarize_ns(list(v))
                for key, v in zip(
                    ("execution", "before_worker", "total"), zip(*samples, strict=True), strict=True
                )
            },
            "cpu_ms_per_request": cpu / len(samples) / 1e6,
            "cpu_core_equivalents": cpu / wall,
            "throughput_rps": len(samples) * 1e9 / wall,
        }
    result["concurrency"] = concurrency
    result["peak_rss_bytes"] = rss_bytes()
    profiler = cProfile.Profile()
    profiler.enable()
    for prompt in repeats:
        one(prompt)
    profiler.disable()
    result["hot_self_time"] = [
        {
            "function": row.code.co_name if isinstance(row.code, CodeType) else row.code,
            "calls": row.callcount,
            "seconds": row.inlinetime,
        }
        for row in sorted(profiler.getstats(), key=lambda entry: entry.inlinetime, reverse=True)[:8]
    ]
    return result


def verify_or_profile(dataset: Path, evidence: Path, verify_only: bool) -> dict[str, Any]:
    settings = {k: os.environ.get(k) for k in THREAD_LIMITS}
    if any(v != "1" for v in settings.values()):
        raise ValueError("Set all of the registered numerical thread limits.")
    from threadpoolctl import threadpool_info

    result = json.loads((evidence / "results.json").read_bytes())
    input_rows = json.loads((R4 / "fold_models.json").read_bytes())["folds"]
    study = development(dataset)
    prompts = read_prompts(study.rows)
    plan = load_plan()
    anchor = plan.strong_shares.index(plan.primary_share)
    records: dict[str, list[Any]] = {name: [] for name in NAMES}
    verified = 0
    for fold, fit in zip(study.folds, input_rows, strict=True):
        ids = [study.rows[i].request_id for i in fold.outer]
        archived = read_evidence(evidence / f"fold-{fold.index}.json.gz", result["run_id"], ids)
        artifact = canonical(archived["runtime"])
        digest = hashlib.sha256(artifact).hexdigest()
        runtime = Runtime.load(artifact, digest)
        dual = Dual(**fit["initial_dual"])
        sample = sorted(
            range(len(ids)),
            key=lambda i: hashlib.sha256(f"{plan.seed}:r5-profile:{ids[i]}".encode()).digest(),
        )[: plan.profile_rows_per_fold]
        for family in NAMES:
            expected = [
                (a[anchor], bool(s[anchor]))
                for a, s in zip(
                    archived["actions"][family], archived["selected"][family], strict=True
                )
            ]
            if verify_only:
                for i, outcome in zip(fold.outer, expected, strict=True):
                    action, _ = runtime.route(
                        prompts[i],
                        family,
                        anchor,
                        plan.parameter_guard_z,
                        plan.cost_increment_multiplier,
                        dual,
                    )
                    verify_action(action, outcome)
                    verified += 1
                continue
            workload = {
                **{
                    "artifact": archived["runtime"],
                    "digest": digest,
                    "dual": fit["initial_dual"],
                    "family": family,
                },
                "prompts": [
                    {
                        "question": prompts[fold.outer[i]].question,
                        "options": prompts[fold.outer[i]].options,
                    }
                    for i in sample
                ],
                "expected": [expected[i] for i in sample],
            }
            command = [sys.executable, "-m", "research.routing.uncertainty_profile", "--worker"]
            raw = canonical(workload)
            start = perf_counter_ns()
            cold = json.loads(
                subprocess.check_output([*command, "--cold-only"], input=raw, timeout=30)
            )
            cold["process_round_trip_ms"] = (perf_counter_ns() - start) / 1e6
            warm = json.loads(subprocess.check_output(command, input=raw, timeout=30))
            records[family].append(
                {
                    "cold": cold,
                    "warm": warm,
                    "artifact_bytes": len(artifact),
                    "fold": fold.index,
                    "requests": [ids[i] for i in sample],
                }
            )
        print(
            f"Verified {'scalar replay' if verify_only else 'profile'} fold {fold.index}.",
            flush=True,
        )
    if verify_only:
        return {"run_id": result["run_id"], "verified_scalar_primary_decisions": verified}
    summary = {}
    for family in NAMES:
        rows = records[family]
        stage = {key: max(r["warm"]["serial"][key]["p95_ms"] for r in rows) for key in STAGES}
        concurrent = {
            str(w): max(r["warm"]["concurrency"][str(w)]["total"]["p95_ms"] for r in rows)
            for w in plan.profile_workers
        }
        summary[family] = {
            "serial_max_fold_p95_ms": stage,
            "concurrent_max_fold_p95_ms": concurrent,
            "preworker_16_max_fold_p95_ms": max(
                r["warm"]["concurrency"]["16"]["before_worker"]["p95_ms"] for r in rows
            ),
            "concurrent_16_max_fold_p99_ms": max(
                r["warm"]["concurrency"]["16"]["total"]["p99_ms"] for r in rows
            ),
            "warm_serial_p50_ms_max": max(r["warm"]["serial"]["complete"]["p50_ms"] for r in rows),
            "warm_serial_p99_ms_max": max(r["warm"]["serial"]["complete"]["p99_ms"] for r in rows),
            "peak_rss_bytes": max(r["warm"]["peak_rss_bytes"] for r in rows),
            "artifact_bytes_shared": max(r["artifact_bytes"] for r in rows),
            "cold_complete_ms_max": max(r["cold"]["first_complete_ms"] for r in rows),
            "cold_artifact_load_ms_max": max(r["cold"]["artifact_load_ms"] for r in rows),
            "cold_process_ms_max": max(r["cold"]["process_round_trip_ms"] for r in rows),
            "max_16_worker_cpu_ms_per_request": max(
                r["warm"]["concurrency"]["16"]["cpu_ms_per_request"] for r in rows
            ),
            "passes_local_latency": bool(max(concurrent.values()) <= plan.latency_budget_ms),
        }
    pareto = {}
    objectives = []
    for name in GUARDS:
        row = result["policies"][name]["primary"]
        resource = summary[name]
        nll = result["joint_calibration"][
            "joint_raw" if name == "uncalibrated_joint" else "joint_temperature"
        ]["joint_nll"]
        risk = row["selective_risk"]
        pareto[name] = {
            "quality": row["quality"],
            "price": row["estimated_usd_per_1000"],
            "coverage": row["selection_coverage"],
            "selected_harm": risk,
            "base_joint_nll": nll,
            "local_16_p95_ms": resource["concurrent_max_fold_p95_ms"]["16"],
            "rss": resource["peak_rss_bytes"],
            "shared_artifact_bytes": resource["artifact_bytes_shared"],
        }
        if risk is not None:
            objectives.append(name)
    keep: np.ndarray | list[bool] = (
        nondominated(
            np.asarray(
                [
                    [
                        -r["quality"],
                        r["price"],
                        -r["coverage"],
                        r["selected_harm"],
                        r["base_joint_nll"],
                        r["local_16_p95_ms"],
                        r["rss"],
                        r["shared_artifact_bytes"],
                    ]
                    for n in objectives
                    for r in (pareto[n],)
                ]
            )
        )
        if objectives
        else []
    )
    for n, qualified in zip(objectives, keep, strict=True):
        pareto[n]["nondominated"] = bool(qualified)
    gates = {}
    for name in GUARDS:
        row = result["policies"][name]
        q = row["vs_ridge"]["quality_delta_at_common_cost"]
        ci = row["vs_ridge"]["quality_delta_paired_95"]
        c = row["vs_ridge"]["cost_delta_at_common_quality"]
        upper = row["primary"]["selective_risk_upper_95"]
        checks = {
            "point_gain": q is not None and q >= plan.minimum_quality_gain,
            "positive_lower_bound": ci is not None and ci[0] > 0,
            "matched_quality_cost": c is not None and c <= 0,
            "selective_risk": upper is not None and upper <= plan.risk_cap,
            "local_latency": summary[name]["passes_local_latency"],
        }
        gates[name] = {"gates": checks, "all": all(checks.values())}
    return {
        "run_id": result["run_id"],
        "source_sha256": file_sha256(Path(__file__)),
        "platform": platform.platform(),
        "logical_cpus": os.cpu_count(),
        "numerical_thread_settings": settings,
        "numerical_pools": [
            {k: r[k] for k in ("internal_api", "num_threads", "version") if k in r}
            for r in threadpool_info()
        ],
        "summary": summary,
        "per_fold": records,
        "probabilistic_pareto": pareto,
        "selection_gates": gates,
    }


def main() -> None:
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--dataset", type=Path)
    cli.add_argument("--evidence", type=Path)
    cli.add_argument("--output", type=Path)
    cli.add_argument("--worker", action="store_true")
    cli.add_argument("--cold-only", action="store_true")
    cli.add_argument("--verify-only", action="store_true")
    args = cli.parse_args()
    if args.worker:
        data = sys.stdin.buffer.read(2_000_001)
        if len(data) > 2_000_000:
            raise ValueError("Oversized profiling workload.")
        print(json.dumps(worker(json.loads(data), args.cold_only), allow_nan=False))
    elif (
        args.dataset is None or args.evidence is None or args.output is None or args.output.exists()
    ):
        cli.error("Provide a dataset, registered evidence and a fresh output.")
    else:
        publish_json(args.output, verify_or_profile(args.dataset, args.evidence, args.verify_only))


if __name__ == "__main__":
    main()
