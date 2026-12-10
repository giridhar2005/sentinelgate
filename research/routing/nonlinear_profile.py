"""Profile numerical routing in isolated processes with bounded concurrency."""

from __future__ import annotations

import argparse
import cProfile
import hashlib
import json
import os
import platform
import resource
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter_ns, process_time_ns
from types import CodeType
from typing import Any

import numpy as np

from research.routing.benefit_experiment import canonical
from research.routing.dataset import file_sha256
from research.routing.features import RoutingPrompt, engineered
from research.routing.nonlinear_experiment import read_fold, registration
from research.routing.nonlinear_model import MAX_ARTIFACT_BYTES, Scorer
from research.routing.nonlinear_plan import Plan
from research.routing.representation_plan import Study, development
from research.routing.research_io import publish_json
from research.routing.train import read_prompts


def rss_bytes() -> int:
    peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return peak if sys.platform == "darwin" else peak * 1024


def summarize_ns(values: list[int]) -> dict[str, float | int]:
    median, tail, upper = np.percentile(values, [50, 95, 99]) / 1e6
    return {
        "samples": len(values),
        "mean_ms": float(np.mean(values) / 1e6),
        "p50_ms": float(median),
        "p95_ms": float(tail),
        "p99_ms": float(upper),
    }


def measured_stages(
    scorer: Scorer, prompts: list[RoutingPrompt], anchor: int
) -> dict[str, list[int]]:
    metrics: dict[str, list[int]] = {key: [] for key in ("feature", "score", "policy", "complete")}
    cutoff = scorer.artifact.cutoffs[anchor]
    for prompt in prompts:
        start = perf_counter_ns()
        x = engineered(prompt)
        featurized = perf_counter_ns()
        result = scorer.predict(x[None, :])[0]
        scored = perf_counter_ns()
        cutoff.decide(float(result[0]))
        decided = perf_counter_ns()
        metrics["feature"].append(featurized - start)
        metrics["score"].append(scored - featurized)
        metrics["policy"].append(decided - scored)
        start = perf_counter_ns()
        scorer.route(prompt, anchor)
        metrics["complete"].append(perf_counter_ns() - start)
    return metrics


def concurrency(
    scorer: Scorer, prompts: list[RoutingPrompt], anchor: int, workers: int
) -> dict[str, Any]:
    def request(prompt: RoutingPrompt, submitted: int) -> tuple[int, int]:
        start = perf_counter_ns()
        scorer.route(prompt, anchor)
        end = perf_counter_ns()
        return end - start, end - submitted

    latencies: list[tuple[int, int]] = []
    with ThreadPoolExecutor(max_workers=workers) as executor:
        # Prime the pool outside the measured window. Bound every wave to workers.
        list(executor.map(lambda p: scorer.route(p, anchor), prompts[:workers]))
        wall, cpu = perf_counter_ns(), process_time_ns()
        for i in range(0, len(prompts), workers):
            futures = [
                executor.submit(request, prompt, perf_counter_ns())
                for prompt in prompts[i : i + workers]
            ]
            latencies.extend(future.result() for future in futures)
        elapsed_cpu, elapsed_wall = process_time_ns() - cpu, perf_counter_ns() - wall
    service, response = zip(*latencies, strict=True)
    return {
        "execution": summarize_ns(list(service)),
        "submission_to_decision": summarize_ns(list(response)),
        "cpu_ms_per_request": elapsed_cpu / len(prompts) / 1e6,
        "cpu_core_equivalents": elapsed_cpu / elapsed_wall,
        "requests_per_second": len(prompts) / elapsed_wall * 1e9,
    }


def worker(input_path: Path, cold_only: bool) -> dict[str, Any]:
    with input_path.open("rb") as stream:
        raw = stream.read(2_000_001)
    if len(raw) > 2_000_000:
        raise ValueError("Oversized profile input.")
    row = json.loads(raw)
    prompts = [RoutingPrompt(p["question"], tuple(p["options"])) for p in row["prompts"]]
    if not prompts or len(prompts) > 16:
        raise ValueError("Unexpected profiling sample size.")
    artifact = canonical(row["artifact"])
    if len(artifact) > MAX_ARTIFACT_BYTES:
        raise ValueError("Oversized profile model.")
    before = rss_bytes()
    start = perf_counter_ns()
    scorer = Scorer.load(artifact, row["sha256"])
    loaded = perf_counter_ns()
    anchor = row["anchor"]
    first = scorer.route(prompts[0], anchor)
    decided = perf_counter_ns()
    state: dict[str, Any] = {
        "artifact_load_ms": (loaded - start) / 1e6,
        "first_complete_ms": (decided - loaded) / 1e6,
        "baseline_process_peak_rss_bytes": before,
        "after_first_peak_rss_bytes": rss_bytes(),
        "artifact_bytes": len(artifact),
        "parameter_count": scorer.parameter_count,
    }
    if first != row["actions"][0]:
        raise ValueError("First request differs from its archived policy decision.")
    if cold_only:
        return state
    for prompt, action in zip(prompts, row["actions"], strict=True):
        if scorer.route(prompt, anchor) != action:
            raise ValueError("Profiled single-request decisions differ from archived replay.")
    plan = Plan.verified()
    repeated = prompts * plan.profile_repetitions
    state["stages"] = {
        name: summarize_ns(values)
        for name, values in measured_stages(scorer, repeated, anchor).items()
    }
    state["concurrency"] = {
        str(workers): concurrency(scorer, repeated, anchor, workers)
        for workers in plan.profile_concurrency
    }
    state["peak_process_rss_bytes"] = rss_bytes()

    # Keep profiling overhead out of timings, utilization and peak RSS above.
    profiler = cProfile.Profile()
    profiler.enable()
    for prompt in repeated:
        scorer.route(prompt, anchor)
    profiler.disable()
    ranked = sorted(profiler.getstats(), key=lambda entry: entry.inlinetime, reverse=True)[:8]
    state["profile_top_self_wall"] = [
        {
            "function": entry.code.co_name if isinstance(entry.code, CodeType) else entry.code,
            "file": Path(entry.code.co_filename).name if isinstance(entry.code, CodeType) else None,
            "calls": entry.callcount,
            "self_wall_s": entry.inlinetime,
        }
        for entry in ranked
    ]
    return state


def sample(study: Study, outer: np.ndarray, plan: Plan) -> list[int]:
    # The workload is label-blind and identical for each model.
    return sorted(
        map(int, outer),
        key=lambda i: hashlib.sha256(
            f"{plan.seed}:profile:{study.rows[i].request_id}".encode()
        ).digest(),
    )[: plan.diagnostic_sample_per_outer]


def profile(dataset: Path, evidence: Path) -> dict[str, Any]:
    study = development(dataset)
    plan = Plan.verified()
    prompts = read_prompts(study.rows)
    audit = registration(study, np.asarray([engineered(prompt) for prompt in prompts]))
    if audit != json.loads((evidence / "registration.json").read_bytes()):
        raise ValueError("Benchmark source or environment differs from the training registration.")
    report: dict[str, Any] = {}
    sample_ids: list[str] = []
    with TemporaryDirectory(prefix="sentinelgate-r3-profile-") as tmp:
        input_path = Path(tmp) / "input.json"
        for fold in study.folds:
            requests = [study.rows[i].request_id for i in fold.outer]
            row = read_fold(evidence / f"fold-{fold.index}.json.gz", audit["run_id"], requests)
            indices = sample(study, fold.outer, plan)
            sample_ids.extend(study.rows[i].request_id for i in indices)
            local = {i: j for j, i in enumerate(fold.outer)}
            for name, model in row["models"].items():
                input_path.write_bytes(
                    canonical(
                        {
                            "artifact": model["artifact"],
                            "sha256": model["artifact_sha256"],
                            "anchor": 2,
                            "prompts": [
                                {"question": prompts[i].question, "options": prompts[i].options}
                                for i in indices
                            ],
                            "actions": [model["actions"][local[i]][2] for i in indices],
                        }
                    )
                )
                command = [
                    sys.executable,
                    "-m",
                    "research.routing.nonlinear_profile",
                    "--worker",
                    str(input_path),
                ]
                start = perf_counter_ns()
                raw = subprocess.check_output([*command, "--cold-only"], timeout=30)
                cold = json.loads(raw)
                cold["subprocess_start_to_exit_ms"] = (perf_counter_ns() - start) / 1e6
                warm = json.loads(subprocess.check_output(command, timeout=30))
                report.setdefault(name, []).append({"fold": fold.index, "cold": cold, "warm": warm})
            print(f"Profiled outer fold {fold.index}.", flush=True)
    summary = {}
    for name, folds in report.items():
        worst = {
            str(w): max(
                f["warm"]["concurrency"][str(w)]["submission_to_decision"]["p95_ms"] for f in folds
            )
            for w in plan.profile_concurrency
        }
        summary[name] = {
            "warm_serial_max_fold_stage_p95_ms": {
                key: max(f["warm"]["stages"][key]["p95_ms"] for f in folds)
                for key in ("feature", "score", "policy", "complete")
            },
            "warm_max_fold_submission_to_decision_p95_ms": worst,
            "warm_local_screen_passed": max(worst.values()) <= plan.latency_budget_ms,
            "cold_max_first_complete_ms": max(f["cold"]["first_complete_ms"] for f in folds),
            "cold_max_artifact_load_ms": max(f["cold"]["artifact_load_ms"] for f in folds),
            "cold_max_start_to_exit_ms": max(
                f["cold"]["subprocess_start_to_exit_ms"] for f in folds
            ),
            "max_artifact_bytes": max(f["cold"]["artifact_bytes"] for f in folds),
            "max_process_peak_rss_bytes": max(f["warm"]["peak_process_rss_bytes"] for f in folds),
            "max_16_worker_cpu_ms_per_request": max(
                f["warm"]["concurrency"]["16"]["cpu_ms_per_request"] for f in folds
            ),
            "max_16_worker_cpu_core_equivalents": max(
                f["warm"]["concurrency"]["16"]["cpu_core_equivalents"] for f in folds
            ),
        }
    return {
        "run_id": audit["run_id"],
        "benchmark_source_sha256": file_sha256(Path(__file__)),
        "workload": "isolated CPU, bounded thread-pool waves, no provider",
        "machine": platform.machine(),
        "platform": platform.platform(),
        "logical_cpus": os.cpu_count(),
        "plan_latency_budget_ms": plan.latency_budget_ms,
        "sample_request_ids": sample_ids,
        "summary": summary,
        "per_fold": report,
    }


def main() -> None:
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--worker", type=Path)
    cli.add_argument("--cold-only", action="store_true")
    cli.add_argument("--dataset", type=Path)
    cli.add_argument("--evidence", type=Path)
    cli.add_argument("--output", type=Path)
    args = cli.parse_args()
    if args.worker:
        print(json.dumps(worker(args.worker, args.cold_only), allow_nan=False))
        return
    if args.dataset is None or args.evidence is None or args.output is None or args.output.exists():
        cli.error("Provide a dataset, existing evidence and fresh output.")
    publish_json(args.output, profile(args.dataset, args.evidence))


if __name__ == "__main__":
    main()
