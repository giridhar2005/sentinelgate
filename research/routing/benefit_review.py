"""Verify published OOF policy actions and compare cost at the mixture quality."""

from __future__ import annotations

import argparse
import gzip
import json
import math
from pathlib import Path
from typing import Any

import numpy as np

from research.routing.benefit_evaluation import interval, quality_at_grid_cost
from research.routing.benefit_experiment import PLAN, Plan
from research.routing.benefit_folds import load_folds
from research.routing.benefit_model import FAMILIES, marginal_benefit, probability_benefit
from research.routing.dataset import SourceManifest, file_sha256
from research.routing.paired_math import grouped_mean_draws, observed_pairs
from research.routing.phase4ar import cohort
from research.routing.prepare import SOURCE
from research.routing.research_io import publish_json


def matched_quality(
    groups: list[str], paired: np.ndarray, cost: np.ndarray, actions: np.ndarray, plan: Plan
) -> dict[str, object]:
    strong_reference = 1 - plan.primary_cheap_share
    quality_ref = paired[:, 0] + strong_reference * (paired[:, 1] - paired[:, 0])
    cost_ref = cost[:, 0] + strong_reference * (cost[:, 1] - cost[:, 0])
    quality_grid = paired[:, :1] + actions * (paired[:, 1:] - paired[:, :1])
    cost_grid = cost[:, :1] + actions * (cost[:, 1:] - cost[:, :1])
    cost_at_quality = quality_at_grid_cost(
        quality_grid.mean(axis=0, keepdims=True),
        cost_grid.mean(axis=0, keepdims=True),
        np.array([quality_ref.mean()]),
    )[0]
    draws = grouped_mean_draws(
        groups,
        np.column_stack((quality_ref, cost_ref, quality_grid, cost_grid)),
        seed=plan.bootstrap_seed,
        draws=plan.bootstrap_replicates,
    )
    count = actions.shape[1]
    sampled = (
        quality_at_grid_cost(draws[:, 2 : 2 + count], draws[:, 2 + count :], draws[:, 0])
        - draws[:, 1]
    )
    return {
        "target_quality": float(quality_ref.mean()),
        "comparison_cost_usd_per_1000": float(cost_ref.mean()),
        "cost_usd_per_1000_at_target": float(cost_at_quality)
        if np.isfinite(cost_at_quality)
        else None,
        "cost_difference_usd_per_1000": float(cost_at_quality - cost_ref.mean())
        if np.isfinite(cost_at_quality)
        else None,
        "paired_group_95_if_feasible": interval(sampled),
        "feasible_draws": int(np.isfinite(sampled).sum()),
    }


def review(dataset: Path, evidence: Path) -> dict[str, Any]:
    plan = Plan.verified()
    roles = SourceManifest.model_validate_json(SOURCE.read_bytes()).roles
    train, validation = cohort(dataset)
    rows, groups, folds = load_folds(train + validation)
    pairs, missing = observed_pairs(rows, roles)
    if any(missing.values()):
        raise ValueError("Review requires the same complete-pair denominator.")
    paired = np.asarray([pair.quality for pair in pairs], dtype=int)
    ns = np.asarray([pair.cost_ns for pair in pairs], dtype=np.int64)
    oof_path = evidence / "oof.json.gz"
    results_path = evidence / "results.json"
    params = json.loads(gzip.decompress((evidence / "models.json.gz").read_bytes()))
    oof = json.loads(gzip.decompress(oof_path.read_bytes()))
    results = json.loads(results_path.read_bytes())
    registration = json.loads((evidence / "registration.json").read_bytes())
    if not (
        params["run_id"] == oof["run_id"] == results["run_id"] == registration["run_id"]
        and registration["plan_sha256"] == file_sha256(PLAN)
        and tuple(oof["strong_probability_grid"]) == plan.cheap_shares
        and results["eligible_requests"] == len(rows)
    ):
        raise ValueError("Evidence does not match the registered run.")

    width = len(plan.cheap_shares)
    decisions = {name: np.empty((len(rows), width)) for name in FAMILIES}
    for fold, serialized, fitted in zip(folds, oof["folds"], params["outer_folds"], strict=True):
        if (
            fold.index != serialized["fold"]
            or fold.index != fitted["outer_fold"]
            or serialized["requests"] != [rows[i].request_id for i in fold.outer]
            or serialized["groups"] != [groups[i] for i in fold.outer]
            or fitted["calibration_rows"] != len(fold.calibration)
            or fitted["fit_rows"] != sum(map(len, fold.inner_validation))
        ):
            raise ValueError("OOF rows or model provenance differ from the registered folds.")
        for family in FAMILIES:
            data = serialized["predictions"][family]
            forecast = np.asarray(data["benefit"])
            if forecast.shape != (len(fold.outer),) or not np.isfinite(forecast).all():
                raise ValueError("Malformed signed-benefit forecast.")
            for field, reconstruct in (
                ("distribution", probability_benefit),
                ("marginals", marginal_benefit),
            ):
                if data[field] is not None and not np.array_equal(
                    forecast, reconstruct(np.asarray(data[field]))
                ):
                    raise ValueError("Expected benefit differs from the archived probabilities.")
            boundaries = fitted["model_records"][family]["cutoffs"]
            if len(boundaries) != width or np.asarray(data["strong_probability"]).shape != (
                len(fold.outer),
                width,
            ):
                raise ValueError("Archived policy grid has an invalid shape.")
            for anchor, cutoff in enumerate(boundaries):
                limit, tie = cutoff["score"], cutoff["strong_at_tie"]
                expected = [
                    tie if limit is None or value == limit else float(value > limit)
                    for value in forecast
                ]
                stored = [action[anchor] for action in data["strong_probability"]]
                if stored != expected or not 0 <= tie <= 1:
                    raise ValueError("Archived actions differ from scalar cutoff replay.")
                decisions[family][fold.outer, anchor] = stored

    reference = plan.cheap_shares.index(plan.primary_cheap_share)
    scalar = {}
    for name in FAMILIES:
        strong = decisions[name][:, reference]
        q = math.fsum(
            (1 - weight) * int(c) + weight * int(s)
            for weight, (c, s) in zip(strong, paired, strict=True)
        ) / len(paired)
        cost = (
            math.fsum(
                (1 - weight) * int(c) + weight * int(s)
                for weight, (c, s) in zip(strong, ns, strict=True)
            )
            / len(paired)
            / 1e6
        )
        reported = results["primary_policies"][name]
        if not math.isclose(q, reported["quality"], abs_tol=1e-12, rel_tol=0) or not math.isclose(
            cost, reported["estimated_usd_per_1000"], abs_tol=1e-12, rel_tol=0
        ):
            raise ValueError("Scalar cost/quality replay and grouped report differ.")
        scalar[name] = {"quality": q, "estimated_usd_per_1000": cost}

    cap = int(np.maximum(paired[:, 0], paired[:, 1]).sum()) / len(paired)
    if not math.isclose(cap, results["oracle"]["max_quality"], abs_tol=1e-12, rel_tol=0):
        raise ValueError("Published oracle did not match the per-pair correctness bound.")
    return {
        "schema_version": 1,
        "scope": "independent_arithmetic_and_archived_action_review",
        "run_id": results["run_id"],
        "oof_sha256": file_sha256(oof_path),
        "results_sha256": file_sha256(results_path),
        "requests": len(rows),
        "oracle_quality_bound": cap,
        "verified_actions": len(rows) * width * len(FAMILIES),
        "scalar_primary": scalar,
        "at_matched_expected_25pct_mixture_quality": {
            family: matched_quality(groups, paired, ns / 1e6, action, plan)
            for family, action in decisions.items()
        },
    }


def main() -> None:
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--dataset", type=Path, required=True)
    cli.add_argument("--evidence", type=Path, required=True)
    cli.add_argument("--output", type=Path, required=True)
    args = cli.parse_args()
    if args.output.exists():
        cli.error("Use a fresh review output.")
    publish_json(args.output, review(args.dataset, args.evidence))


if __name__ == "__main__":
    main()
