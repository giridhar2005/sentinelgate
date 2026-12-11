"""Aggregate paired Phase 5E gateway benchmark trials without retaining prompts."""

from __future__ import annotations

import argparse
import gzip
import json
from collections import Counter
from pathlib import Path
from statistics import median
from typing import Any

METRICS = (
    "latency_ms",
    "pipeline_latency_ms",
    "http_minus_pipeline_ms",
    "event_loop_lag_ms",
    "cache_key_ms",
    "lookup_ms",
    "authentication_ms",
    "pipeline_execute_ms",
    "embedding_or_memo_access_ms",
)


def read(path: Path) -> dict[str, Any]:
    with gzip.open(path, "rt", encoding="utf-8") as stream:
        value = json.load(stream)
    if not isinstance(value, dict) or not isinstance(value.get("trials"), list):
        raise ValueError(f"Invalid runtime-lab artifact: {path}")
    if any(not isinstance(trial, dict) for trial in value["trials"]):
        raise ValueError(f"Invalid trial record in: {path}")
    return value


def percentile_medians(trials: list[dict[str, Any]], key: str) -> dict[str, float] | None:
    values = [trial.get(key) for trial in trials]
    available = [value for value in values if isinstance(value, dict)]
    if not available:
        return None
    return {
        percentile: float(median(float(value[percentile]) for value in available))
        for percentile in ("p50", "p95", "p99")
    }


def finite_median(values: list[Any]) -> float | None:
    finite = [float(value) for value in values if isinstance(value, (int, float))]
    if len(finite) != len(values) or not finite:
        return None
    return float(median(finite))


def summarize_trials(trials: list[dict[str, Any]]) -> dict[str, Any]:
    summary: dict[str, Any] = {}
    for metric in ("latency_ms", "pipeline_latency_ms", "event_loop_lag_ms"):
        summary[metric] = percentile_medians(trials, metric)
    summary["http_minus_pipeline_ms"] = percentile_medians(trials, "http_minus_pipeline_ms")
    for stage in METRICS[4:]:
        summary[stage] = percentile_medians(
            [trial.get("cache_call_profile", {}) for trial in trials], stage
        )
    summary["runtime_stage_profile"] = {}
    stages = {stage for trial in trials for stage in trial.get("runtime_stages", {})}
    for stage in sorted(stages):
        stage_trials = [
            trial["runtime_stages"][stage]
            for trial in trials
            if stage in trial.get("runtime_stages", {})
        ]
        counts = [
            sum(row["bucket_counts"][i] for row in stage_trials)
            for i in range(len(stage_trials[0]["bucket_counts"]))
        ]
        total = sum(counts)
        bounds = stage_trials[0]["bucket_upper_bounds_ms"]
        aggregate = {
            "count": total,
            "sum_ms": sum(row["sum_ms"] for row in stage_trials),
            "median_trial_p95_upper_bound_ms": finite_median(
                [row["p95_upper_bound_ms"] for row in stage_trials]
            ),
            "p95_overflow_trials": sum(row["p95_upper_bound_ms"] is None for row in stage_trials),
        }
        for name, q in (
            ("p50_upper_bound_ms", 0.50),
            ("p95_upper_bound_ms", 0.95),
            ("p99_upper_bound_ms", 0.99),
        ):
            target = max(1, int(total * q + 0.999999))
            cumulative = 0
            for upper, amount in zip(bounds, counts, strict=True):
                cumulative += amount
                if cumulative >= target:
                    aggregate[name] = upper
                    break
        summary["runtime_stage_profile"][stage] = aggregate
    for metric in ("throughput_rps", "process_cpu_pct", "process_peak_rss_bytes"):
        observed = [float(trial[metric]) for trial in trials if metric in trial]
        summary[metric] = float(median(observed)) if observed else None
    summary["process_peak_rss_bytes_scope"] = "whole-process cumulative high-water mark"
    summary["errors"] = sum(
        int(count)
        for trial in trials
        for status, count in trial.get("statuses", {}).items()
        if not str(status).startswith("2")
    )
    summary["trials_with_timeout"] = sum(int(trial.get("timeout_rate", 0) > 0) for trial in trials)
    summary["encoder_outputs"] = sum(
        int(trial.get("cache_call_profile", {}).get("embedding_output_count", 0))
        for trial in trials
    )
    summary["embedding_memo_hits"] = sum(
        int(trial.get("cache_call_profile", {}).get("memo_hits", 0)) for trial in trials
    )
    summary["upstream_attempts"] = sum(
        sum(int(count) for count in trial.get("upstream_attempts", {}).values()) for trial in trials
    )
    summary["cache_classes"] = dict(
        sum((Counter(trial.get("cache_classes", {})) for trial in trials), Counter())
    )
    return summary


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--before", type=Path, action="append", required=True)
    parser.add_argument("--after", type=Path, action="append", required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    before_runs = [read(path) for path in args.before]
    after_runs = [read(path) for path in args.after]
    before = before_runs[0]
    after = after_runs[0]
    if len(before_runs) != len(after_runs):
        raise ValueError("Before and after arms must contain the same number of paired seeds.")
    for key in ("platform", "processor", "cpu_count", "hardware_model", "python", "provider"):
        if before.get(key) != after.get(key):
            raise ValueError(f"Benchmark environment mismatch for {key}.")

    all_before = [trial for run in before_runs for trial in run["trials"]]
    all_after = [trial for run in after_runs for trial in run["trials"]]
    rows: list[dict[str, Any]] = []
    for workload, concurrency in sorted(
        {(str(trial["workload"]), int(trial["concurrency"])) for trial in all_before + all_after}
    ):
        cells = {}
        matching: dict[tuple[str, int, int], dict[str, dict[str, Any]]] = {}
        for arm, runs in (("before", before_runs), ("after", after_runs)):
            trials = []
            for run in runs:
                selected = [
                    trial
                    for trial in run["trials"]
                    if trial.get("workload") == workload
                    and int(trial.get("concurrency", -1)) == concurrency
                ]
                trials.extend(selected)
                for trial in selected:
                    identity = (str(run["seed"]), concurrency, int(trial["trial"]))
                    matching.setdefault(identity, {})[arm] = trial
            cells[arm] = summarize_trials(trials)
        pairs = [pair for pair in matching.values() if set(pair) == {"before", "after"}]
        rows.append(
            {
                "workload": workload,
                "concurrency": concurrency,
                **cells,
                "paired_trials": len(pairs),
                "paired_status_match_trials": sum(
                    pair["before"].get("statuses") == pair["after"].get("statuses")
                    for pair in pairs
                ),
                "paired_cache_class_match_trials": sum(
                    pair["before"].get("cache_classes") == pair["after"].get("cache_classes")
                    for pair in pairs
                ),
                "paired_upstream_attempt_match_trials": sum(
                    pair["before"].get("upstream_attempts")
                    == pair["after"].get("upstream_attempts")
                    for pair in pairs
                ),
            }
        )
    result = {
        "schema": 1,
        "evidence_type": "local_mocked_gateway_descriptive_comparison",
        "baseline_commit": before["commit"],
        "candidate_commit": after["commit"],
        "seeds": sorted({int(run["seed"]) for run in before_runs}),
        "trials_per_workload_concurrency_per_seed": 3,
        "metric_aggregation": "median of trial-level percentiles and scalar summaries",
        "limitations": [
            "Descriptive local mocked HTTP evidence; not a live-provider or production-traffic benchmark.",
            "Request order and concurrent semantic cache publication can vary across executions.",
            "Whole-process RSS includes model and runtime initialization and is not attributable to the change.",
            "Cache-class/provider mismatches are reported, not hidden or treated as correctness proof.",
        ],
        "rows": rows,
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
