"""Paired metrics and retrospective operating-point comparisons."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

import numpy as np

from research.routing.benefit_model import Forecast, signed_labels
from research.routing.feature_signal import score_signal
from research.routing.logistic import log_loss
from research.routing.paired_math import expected_mixture, grouped_mean_draws, oracle_frontier
from research.routing.phase4ar import matched_interval, matched_probability


def expected_choices(
    paired: np.ndarray, costs: np.ndarray, strong_probability: np.ndarray
) -> tuple[np.ndarray, np.ndarray]:
    cheap_probability = 1 - strong_probability
    return (
        expected_mixture(paired, cheap_probability)[0],
        expected_mixture(costs, cheap_probability)[0],
    )


def summarize_actions(paired: np.ndarray, costs: np.ndarray, strong: np.ndarray) -> dict[str, Any]:
    quality, spent = expected_choices(paired, costs, strong)
    benefit = signed_labels(paired)
    strong_share = float(strong.mean())
    harmful_downgrade = float(np.mean((1 - strong) * (benefit == 1)))
    false_escalation = float(np.mean(strong * (benefit <= 0)))
    q = float(quality.mean())
    c = float(spent.mean())
    return {
        "requests": len(benefit),
        "quality": q,
        "estimated_usd_per_1000": c,
        "estimated_usd_per_accepted": c / 1000 / q if q else None,
        "strong_share": strong_share,
        "false_escalation_all_requests": false_escalation,
        "false_escalation_given_strong": false_escalation / strong_share if strong_share else None,
        "harmful_escalation_all_requests": float(np.mean(strong * (benefit < 0))),
        "harmful_downgrade_all_requests": harmful_downgrade,
        "harmful_downgrade_given_cheap": (
            harmful_downgrade / (1 - strong_share) if strong_share < 1 else None
        ),
        "quality_difference_vs_strong": float((quality - paired[:, 1]).mean()),
    }


def forecast_metrics(
    paired: np.ndarray, forecast: Forecast, calibrated: np.ndarray
) -> dict[str, Any]:
    signed = signed_labels(paired)
    raw = forecast.benefit
    if raw.shape != signed.shape or calibrated.shape != signed.shape:
        raise ValueError("Forecast and paired rows do not align.")
    class_forecast = forecast.distribution
    marginal_forecast = forecast.marginals
    bin_edges = np.linspace(-1, 1, 21)[1:-1]
    ids = np.searchsorted(bin_edges, calibrated, side="right")
    bins = []
    for index in np.unique(ids):
        included = ids == index
        bins.append(
            {
                "count": int(included.sum()),
                "mean_forecast": float(calibrated[included].mean()),
                "mean_observed": float(signed[included].mean()),
            }
        )
    multiclass = None
    if class_forecast is not None:
        onehot = np.eye(3)[signed + 1]
        true_class_prob = class_forecast[np.arange(len(signed)), signed + 1]
        multiclass = {
            "log_loss": float(-np.log(true_class_prob.clip(1e-15, 1)).mean()),
            "brier_sum_over_classes": float(
                np.mean(np.sum((onehot - class_forecast) ** 2, axis=1))
            ),
        }
    marginals = None
    if marginal_forecast is not None:
        marginals = {
            model: {"log_loss": log_loss(y, p), "brier": float(np.mean((p - y) ** 2))}
            for model, y, p in zip(("cheap", "strong"), paired.T, marginal_forecast.T, strict=True)
        }
    different = signed != 0
    return {
        "raw_mse": float(np.mean((signed - raw) ** 2)),
        "raw_mae": float(np.mean(np.abs(signed - raw))),
        "calibrated_mse": float(np.mean((signed - calibrated) ** 2)),
        "mean_raw": float(raw.mean()),
        "mean_calibrated": float(calibrated.mean()),
        "mean_observed": float(signed.mean()),
        "calibrated_bins": bins,
        "disagreement_count": int(different.sum()),
        "disagreement_direction_accuracy": (
            float(np.mean(np.sign(raw[different]) == signed[different]))
            if different.any()
            else None
        ),
        "disagreement_mse": float(np.mean((signed[different] - raw[different]) ** 2))
        if different.any()
        else None,
        "rank": score_signal(paired, raw),
        "multiclass": multiclass,
        "marginals": marginals,
    }


def quality_at_grid_cost(cost: np.ndarray, quality: np.ndarray, target: np.ndarray) -> np.ndarray:
    """Interpolate neighboring cost-ordered registered points, without quality selection."""
    order = np.argsort(cost, axis=1, kind="stable")
    x = np.take_along_axis(cost, order, axis=1)
    y = np.take_along_axis(quality, order, axis=1)
    feasible = (target >= x[:, 0] - 1e-12) & (target <= x[:, -1] + 1e-12)
    right = np.count_nonzero(x < target[:, None], axis=1).clip(1, x.shape[1] - 1)
    row = np.arange(len(target))
    low, high = x[row, right - 1], x[row, right]
    fraction = np.divide(target - low, high - low, out=np.zeros(len(row)), where=high != low).clip(
        0, 1
    )
    match = y[row, right - 1] + fraction * (y[row, right] - y[row, right - 1])
    return np.where(feasible, match, np.nan)


def interval(values: np.ndarray) -> list[float] | None:
    valid = values[np.isfinite(values)]
    return np.quantile(valid, [0.025, 0.975]).tolist() if len(valid) else None


def matched_reference(
    policy_q: float,
    policy_cost: float,
    baseline_q: np.ndarray,
    baseline_cost: np.ndarray,
    draws: np.ndarray,
    *,
    at_cost: bool,
) -> dict[str, object] | None:
    target = policy_cost if at_cost else policy_q
    endpoints = baseline_cost if at_cost else baseline_q
    share = matched_probability(target, float(endpoints[0]), float(endpoints[1]))
    if share is None:
        return None
    observed = policy_q if at_cost else policy_cost
    other = baseline_q if at_cost else baseline_cost
    match = float(share * other[0] + (1 - share) * other[1])
    return {
        "reference_cheap_share": share,
        "reference_value": match,
        "difference": observed - match,
        **matched_interval(draws, match_cost=at_cost),
    }


def primary_statistics(
    paired: np.ndarray,
    costs: np.ndarray,
    groups: Sequence[str],
    subjects: np.ndarray,
    outer: np.ndarray,
    primary: Mapping[str, np.ndarray],
    subject_frontier: np.ndarray,
    seed: int,
    replications: int,
) -> dict[str, object]:
    subject_grid_quality = []
    subject_grid_cost = []
    for strong in subject_frontier.T:
        q, c = expected_choices(paired, costs, strong)
        subject_grid_quality.append(q)
        subject_grid_cost.append(c)
    columns = [paired[:, 0], paired[:, 1], costs[:, 0], costs[:, 1]]
    for strong in primary.values():
        columns.extend(expected_choices(paired, costs, strong))
    offset = len(columns)
    columns.extend(subject_grid_cost + subject_grid_quality)
    means = grouped_mean_draws(groups, np.column_stack(columns), seed=seed, draws=replications)
    baseline_q = paired.mean(axis=0)
    baseline_cost = costs.mean(axis=0)
    baseline_draws = means[:, :4]
    width = subject_frontier.shape[1]
    grid_cost = means[:, offset : offset + width]
    grid_quality = means[:, offset + width :]
    results: dict[str, object] = {}
    for i, (name, strong) in enumerate(primary.items()):
        metrics = summarize_actions(paired, costs, strong)
        quality_draw = means[:, 4 + 2 * i]
        cost_draw = means[:, 5 + 2 * i]
        matched_draws = np.column_stack((quality_draw, cost_draw, baseline_draws))
        q = metrics["quality"]
        c = metrics["estimated_usd_per_1000"]
        baseline_subject_at_cost = quality_at_grid_cost(
            np.asarray(subject_grid_cost).mean(axis=1)[None, :],
            np.asarray(subject_grid_quality).mean(axis=1)[None, :],
            np.array([c]),
        )[0]
        subject_difference = quality_draw - quality_at_grid_cost(grid_cost, grid_quality, cost_draw)
        results[name] = {
            **metrics,
            "quality_95": interval(quality_draw),
            "estimated_usd_per_1000_95": interval(cost_draw),
            "quality_delta_vs_always_strong_95": interval(quality_draw - baseline_draws[:, 1]),
            "quality_delta_vs_fixed_25_95": interval(
                quality_draw - (0.25 * baseline_draws[:, 0] + 0.75 * baseline_draws[:, 1])
            ),
            "matched_cost_mixture": matched_reference(
                q, c, baseline_q, baseline_cost, matched_draws, at_cost=True
            ),
            "matched_quality_mixture": matched_reference(
                q, c, baseline_q, baseline_cost, matched_draws, at_cost=False
            ),
            "matched_cost_privileged_subject": {
                "reference_quality": float(baseline_subject_at_cost),
                "quality_delta": float(q - baseline_subject_at_cost),
                "quality_delta_95_if_feasible": interval(subject_difference),
                "feasible_draws": int(np.isfinite(subject_difference).sum()),
            }
            if np.isfinite(baseline_subject_at_cost)
            else None,
            "per_subject": {
                subject: summarize_actions(paired[mask], costs[mask], strong[mask])
                for subject in map(str, np.unique(subjects))
                if (mask := subjects == subject).any()
            },
            "per_outer_fold": [
                summarize_actions(paired[mask], costs[mask], strong[mask])
                for fold in np.unique(outer)
                if (mask := outer == fold).any()
            ],
        }
    return results


def oracle_summary(
    paired: np.ndarray, ns: np.ndarray, budget_cost_usd_per_1000: float
) -> dict[str, object]:
    minimum_successes, totals = oracle_frontier(paired, ns)
    points = np.asarray(totals, dtype=float) / len(paired) / 1e6
    quality = (minimum_successes + np.arange(len(points))) / len(paired)
    # The oracle can randomize between adjacent integer optima when the
    # budget falls between two points. All learning policies are excluded.
    affordable = (
        float(np.interp(budget_cost_usd_per_1000, points, quality))
        if budget_cost_usd_per_1000 >= points[0] - 1e-12
        else None
    )
    return {
        "first_accepted": minimum_successes,
        "cost_ns_total_by_successive_accepted": totals,
        "max_quality": float(quality[-1]),
        "estimated_usd_per_1000_at_max_quality": float(points[-1]),
        "expected_quality_at_fixed_25_cost": affordable,
    }
