"""Audit feasible cost-quality envelopes and representation resource trade-offs."""

from __future__ import annotations

import argparse
import gzip
import json
from pathlib import Path
from typing import Any

import numpy as np

from research.routing.benefit_evaluation import interval
from research.routing.paired_math import grouped_mean_draws
from research.routing.representation_plan import development, group_subset, outcomes, registered
from research.routing.research_io import publish_json


def maximum_at_budget(cost: np.ndarray, value: np.ndarray, limit: np.ndarray) -> np.ndarray:
    """Maximum expected value given a budget and mixtures of fixed operating points."""
    if (
        cost.ndim != 2
        or not cost.shape[1]
        or cost.shape != value.shape
        or limit.shape != (len(cost),)
        or not np.isfinite(cost).all()
        or not np.isfinite(value).all()
        or not np.isfinite(limit).all()
    ):
        raise ValueError("A finite aligned representation frontier is required.")
    best = np.max(np.where(cost <= limit[:, None] + 1e-12, value, -np.inf), axis=1)
    for i in range(cost.shape[1]):
        for j in range(i):
            before, after = cost[:, j], cost[:, i]
            guess = np.divide(
                limit - before, after - before, out=np.zeros_like(limit), where=before != after
            )
            feasible = (before != after) & (guess >= 0) & (guess <= 1)
            mixed = value[:, j] + guess.clip(0, 1) * (value[:, i] - value[:, j])
            best = np.maximum(best, np.where(feasible, mixed, -np.inf))
    return np.where(np.isfinite(best), best, np.nan)


def envelope_deltas(grid: np.ndarray, width: int, anchor: int) -> tuple[np.ndarray, np.ndarray]:
    q, c, rq, rc = np.split(grid, [width, 2 * width, 3 * width], axis=1)
    desired_cost = rc[:, anchor]
    desired_quality = rq[:, anchor]
    extra_quality = maximum_at_budget(c, q, desired_cost) - maximum_at_budget(rc, rq, desired_cost)
    extra_cost = maximum_at_budget(-rq, -rc, -desired_quality) - maximum_at_budget(
        -q, -c, -desired_quality
    )
    return extra_quality, extra_cost


def efficient_provider_points(grids: dict[str, Any]) -> list[dict[str, Any]]:
    """Return the non-dominated fixed grid points before compute costs."""
    ordered = sorted(
        (point["estimated_usd_per_1000"], -point["quality"], name, point["reference_cheap_share"])
        for name, points in grids.items()
        for point in points
    )
    prior_quality = -np.inf
    result = []
    for cost, neg_quality, name, share in ordered:
        if -neg_quality > prior_quality + 1e-12:
            prior_quality = -neg_quality
            result.append(
                {
                    "representation": name,
                    "reference_cheap_share": share,
                    "estimated_usd_per_1000": cost,
                    "quality": prior_quality,
                }
            )
    return result


def tradeoffs(dataset: Path, evidence: Path, encoder_profile: Path | None) -> dict[str, Any]:
    from research.routing.representation_experiment import pool

    plan, historical = registered()
    study = development(dataset)
    results = json.loads((evidence / "results.json").read_bytes())
    if results["source_scope"] == "dense":
        if encoder_profile is None:
            raise ValueError("Dense trade-offs require the measured online encoder profile.")
        encoder = json.loads(encoder_profile.read_bytes())
        study = group_subset(study, plan.group_seed, plan.dense_groups_per_outer)
        if encoder["request_ids"] != [row.request_id for row in study.rows]:
            raise ValueError("Embedding timings belong to a different subset.")
        names = plan.dense_subset
    elif results["source_scope"] == "full":
        names = plan.full
        encoder = None
    else:
        raise ValueError("Unrecognized representation cohort.")

    with gzip.open(evidence / "forecasts.json.gz", "rb") as stream:
        data = stream.read(32 * 1024**2 + 1)
    if len(data) > 32 * 1024**2:
        raise ValueError("Oversized forecast artifact.")
    forecasts = json.loads(data)
    resources = json.loads((evidence / "resources.json").read_bytes())
    if not (results["run_id"] == forecasts["run_id"] == resources["run_id"]):
        raise ValueError("Mixed representation evidence.")
    for fold, record in zip(study.folds, forecasts["folds"], strict=True):
        if record["requests"] != [study.rows[i].request_id for i in fold.outer]:
            raise ValueError("Forecast identity differs from the registered cohort.")
    shares = tuple(historical["registered_cheap_shares"])
    archive = [{"predictions": row["models"]} for row in forecasts["folds"]]
    matrices, _ = pool(study, archive, names, shares)
    paired, integer_cost = outcomes(study)
    cost = integer_cost / 1e6
    ref = matrices["engineered"]["actions"]
    target = shares.index(0.25)
    ref_quality = paired[:, :1] + ref * (paired[:, 1:] - paired[:, :1])
    ref_cost = cost[:, :1] + ref * (cost[:, 1:] - cost[:, :1])
    engineered_compute = resources["profiles"]["engineered"][
        "feature_plus_score_excludes_online_encoder_ms"
    ]
    summaries = {}
    for name in names:
        routing = matrices[name]["actions"]
        candidate_q = paired[:, :1] + routing * (paired[:, 1:] - paired[:, :1])
        candidate_c = cost[:, :1] + routing * (cost[:, 1:] - cost[:, :1])
        cols = np.column_stack((candidate_q, candidate_c, ref_quality, ref_cost))
        q, c = envelope_deltas(cols.mean(axis=0, keepdims=True), len(shares), target)
        q_samples, c_samples = envelope_deltas(
            grouped_mean_draws(
                study.groups, cols, seed=plan.group_seed, draws=plan.bootstrap_draws
            ),
            len(shares),
            target,
        )
        source = resources["profiles"][name].get("feature_plus_score_excludes_online_encoder_ms")
        is_dense = name.startswith("dense") or name == "hybrid"
        if source is None:
            latency = None
        else:
            mean_extra = source["mean"] - engineered_compute["mean"]
            encoder_mean = encoder["single_online_encoder_mean_ms"] if is_dense else 0.0
            encoder_p95 = encoder["single_online_encoder_ms_p50_p95"][1] if is_dense else 0.0
            extra_seconds_per_1000 = mean_extra + encoder_mean
            savings = -float(c[0])
            latency = {
                "local_numeric_p95_ms": source["p50_p95"][1],
                "encoder_standalone_p95_ms": encoder_p95,
                "local_online_path_passes_2ms_component_screen": max(
                    source["p50_p95"][1], encoder_p95
                )
                <= 2,
                "incremental_local_ms_per_request_in_mean_cost_scenario": extra_seconds_per_1000,
                "estimated_extra_usd_per_1000_at_1usd_per_cpu_hour": extra_seconds_per_1000 / 3600,
                "provider_savings_break_even_usd_per_cpu_hour": (
                    savings * 3600 / extra_seconds_per_1000
                    if savings > 0 and extra_seconds_per_1000 > 0
                    else None
                ),
            }
        summaries[name] = {
            "quality_gain_at_e0_primary_cost": float(q[0]),
            "quality_difference_paired_95": interval(q_samples),
            "cost_usd_per_1000_delta_at_e0_primary_quality": float(c[0]),
            "cost_difference_paired_95": interval(c_samples),
            "maximum_fit_matrix_bytes": max(
                fold["models"][name]["matrix"]["materialized_bytes"] for fold in forecasts["folds"]
            ),
            "resource_screen": latency,
        }
    return {
        "schema_version": 1,
        "run_id": results["run_id"],
        "scope": results["source_scope"],
        "method": "maximum_frontier_over_convex_mixtures_of_frozen_grid_points",
        "paired_bootstrap_draws": plan.bootstrap_draws,
        "provider_only_nondominated_fixed_points": efficient_provider_points(
            {name: row["grid"] for name, row in results["comparison"].items()}
        ),
        "profiles": summaries,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset", type=Path, required=True)
    parser.add_argument("--evidence", type=Path, required=True)
    parser.add_argument("--embedding-profile", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.output.exists():
        parser.error("Use a fresh trade-off output.")
    publish_json(args.output, tradeoffs(args.dataset, args.evidence, args.embedding_profile))


if __name__ == "__main__":
    main()
