"""Plan independent paired sample sizes from development group influence."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from statistics import NormalDist
from typing import Any

import numpy as np

from research.routing.allocation import NS_PER_UNIT
from research.routing.dataset import file_sha256
from research.routing.nonlinear_experiment import controls
from research.routing.representation_plan import development, outcomes, registered
from research.routing.research_io import publish_json

SLICES = ("biology", "computer science", "economics", "health", "law", "physics")
FLOORS = (5000, 7500, 10000, 15000, 25000, 50000)
SUBJECT_FLOORS = (200, 400, 800, 1200, 1600, 2400, 3200, 5000)


def group_covariance(values: np.ndarray, groups: np.ndarray) -> np.ndarray:
    """Ratio-of-means influence for a request-weighted estimate under group sampling."""
    if values.ndim != 2 or len(values) != len(groups) or not np.isfinite(values).all():
        raise ValueError("Expected aligned group residuals.")
    unique, cell = np.unique(groups, return_inverse=True)
    if len(unique) < 2:
        raise ValueError("Power planning requires at least two independent groups.")
    residual = values - values.mean(axis=0)
    totals = np.column_stack([np.bincount(cell, weights=col) for col in residual.T])
    return np.atleast_2d(np.cov(totals, rowvar=False)) / (len(values) / len(totals)) ** 2


def planning(dataset: Path, evidence: Path) -> dict[str, object]:
    candidate = json.loads((evidence / "candidate.json").read_bytes())
    study = development(dataset)
    paired, ns = outcomes(study)
    costs = ns / NS_PER_UNIT
    _, reference = registered()
    shares = tuple(reference["registered_cheap_shares"])
    archive = controls(study, shares)
    strong = np.empty(len(paired))
    for fold, record in zip(study.folds, archive, strict=True):
        strong[fold.outer] = np.asarray(record["frozen"]["strong_probability"])[
            :, shares.index(0.25)
        ]
    y_cheap, y_strong = paired.T
    y_policy = y_cheap + strong * (y_strong - y_cheap)
    c_cheap, c_strong = costs.T
    c_policy = c_cheap + strong * (c_strong - c_cheap)
    m = candidate["analytic_mixture_strong_probability"]
    y_mix = y_cheap + m * (y_strong - y_cheap)
    c_mix = c_cheap + m * (c_strong - c_cheap)
    # The released power design assumes declared alternative means, while
    # estimating covariance only from archived OOF pairs.
    contrasts = np.column_stack(
        (
            y_policy - y_strong + 0.02,
            y_policy - 0.97 * y_strong,
            0.90 * c_strong - c_policy,
            c_strong - c_policy,
            y_policy - y_mix - 0.01,
            y_policy - y_mix,
            1.02 * c_mix - c_policy,
        )
    )
    alternative = np.array(
        [
            0.015,
            0.03 * y_strong.mean() - 0.005,
            0.08 * c_strong.mean(),
            0.18 * c_strong.mean(),
            0.005,
            0.015,
            0.03 * c_mix.mean(),
        ]
    )
    groups = np.asarray(study.groups)
    covariance = group_covariance(contrasts, groups)
    z = NormalDist().inv_cdf(0.95)
    multipliers = np.array([z, z, 0, z, 0, z, z])
    rng = np.random.default_rng(20261230)
    errors = rng.multivariate_normal(np.zeros(len(alternative)), covariance, size=20_000)
    curve = {
        str(n): float(
            np.mean(
                np.all(
                    alternative + errors / np.sqrt(n)
                    > multipliers * np.sqrt(np.diag(covariance) / n),
                    axis=1,
                )
            )
        )
        for n in FLOORS
    }
    subjects = np.asarray([row.subject for row in study.rows])
    subject_trials: dict[str, dict[str, Any]] = {}
    for subject in SLICES:
        selected = subjects == subject
        delta = (y_policy - y_strong)[selected, None]
        v = float(group_covariance(delta, groups[selected])[0, 0])
        normal = NormalDist()
        critical = normal.inv_cdf(1 - 0.05 / len(SLICES))
        point = {
            str(n): (normal.cdf(0.04 * np.sqrt(n / v) - critical) if v > 0 else 1.0)
            for n in SUBJECT_FLOORS
        }
        required = next((int(n) for n, p in point.items() if p >= 0.995), None)
        subject_trials[subject] = {
            "development_groups": len(set(groups[selected])),
            "group_influence_variance": v,
            "power_curve": point,
            "provisional_min_groups": required,
        }
    union_loss = 0.0
    minimum_combined_slice_count = 0
    for row in subject_trials.values():
        recommended = row["provisional_min_groups"]
        minimum_combined_slice_count += recommended or 0
        union_loss += 1 - (row["power_curve"][str(recommended)] if recommended is not None else 0.0)
    suggested_total = next(
        (
            int(n)
            for n, p in curve.items()
            if p - union_loss >= 0.90 and int(n) >= minimum_combined_slice_count
        ),
        None,
    )
    return {
        "status": "planning_only_no_fresh_cohort",
        "candidate_sha256": file_sha256(evidence / "candidate.json"),
        "method": "cluster influence covariance with Gaussian joint simulation and slice union bound",
        "draws": len(errors),
        "seed": 20261230,
        "target_joint_power": 0.90,
        "alternative_contrast_means": alternative.tolist(),
        "aggregate_power_curve": curve,
        "subjects": subject_trials,
        "pessimistic_union_slice_failure_probability": union_loss,
        "provisional_min_total_groups": suggested_total,
        "population_caveat": "Confirm anticipated group-size distribution, domain mix and covariance before opening fresh outcomes.",
    }


def main() -> None:
    cli = argparse.ArgumentParser(description=__doc__)
    for name in ("dataset", "evidence", "output"):
        cli.add_argument(f"--{name}", type=Path, required=True)
    args = cli.parse_args()
    if args.output.exists():
        cli.error("Use a fresh planning output.")
    publish_json(args.output, planning(args.dataset, args.evidence))


if __name__ == "__main__":
    main()
