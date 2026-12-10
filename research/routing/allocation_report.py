"""Paired cost-quality and feasibility analysis on frozen routing decisions."""

from __future__ import annotations

from typing import Any

import numpy as np

from research.routing.allocation import NS_PER_UNIT
from research.routing.benefit_evaluation import interval, summarize_actions
from research.routing.nonlinear_evaluation import matched, operating_grid
from research.routing.paired_math import grouped_mean_draws, oracle_frontier
from research.routing.representation_tradeoffs import efficient_provider_points, maximum_at_budget


def feasibility(values: np.ndarray, samples: np.ndarray) -> dict[str, Any]:
    available = np.isfinite(samples)
    return {
        "point": float(values[0]) if np.isfinite(values[0]) else None,
        "interval_descriptive_conditional_95": interval(samples),
        "feasible_draws": int(available.sum()),
        "infeasible_draws": int((~available).sum()),
        "total_draws": len(samples),
        "feasible_rate": float(available.mean()),
        "reachable_in_at_least_95pct_draws": bool(available.mean() >= 0.95),
    }


def summarize(
    paired: np.ndarray,
    ns: np.ndarray,
    groups: tuple[str, ...],
    subjects: np.ndarray,
    decisions: dict[str, np.ndarray],
    shares: tuple[float, ...],
    anchor: int,
    floors: tuple[float, ...],
    seed: int,
    draws: int,
    *,
    slice_report: bool,
) -> dict[str, Any]:
    price = ns / NS_PER_UNIT
    n, width = len(paired), len(shares)
    entries = {name: operating_grid(paired, price, grid) for name, grid in decisions.items()}
    all_values = np.column_stack(tuple(entries.values()))
    points = dict(
        zip(
            entries,
            np.split(all_values.mean(axis=0, keepdims=True), len(entries), axis=1),
            strict=True,
        )
    )
    bootstrap = dict(
        zip(
            entries,
            np.split(
                grouped_mean_draws(groups, all_values, seed=seed, draws=draws), len(entries), axis=1
            ),
            strict=True,
        )
    )
    shown = {}
    for name, actions in decisions.items():
        q, c = np.split(points[name], 2, axis=1)
        qs, cs = np.split(bootstrap[name], 2, axis=1)

        def floor_grid(ep: dict[str, np.ndarray]) -> dict[str, np.ndarray]:
            strong = ep["mixture"][:, width - 1]
            ridge = ep["ridge"][:, anchor]
            return {
                "strong_minus_2pp": strong - 0.02,
                "strong_relative_97pct": 0.97 * strong,
                "always_strong": strong,
                "ridge": ridge,
                "ridge_plus_1pp": ridge + 0.01,
                **{f"absolute_{t:.2f}": np.full(len(strong), t) for t in floors},
            }

        point_floors, sample_floors = floor_grid(points), floor_grid(bootstrap)
        quality_targets = {
            key: feasibility(
                -maximum_at_budget(-q, -c, -val), -maximum_at_budget(-qs, -cs, -sample_floors[key])
            )
            for key, val in point_floors.items()
        }
        ref_match: dict[str, Any] = matched(
            points[name], bootstrap[name], points["ridge"], bootstrap["ridge"], width, anchor
        )
        ref_match["quality_infeasible_draws"] = draws - int(ref_match["quality_feasible_draws"])
        ref_match["cost_infeasible_draws"] = draws - int(ref_match["cost_feasible_draws"])
        mix = matched(
            points[name], bootstrap[name], points["mixture"], bootstrap["mixture"], width, anchor
        )
        reported: dict[str, Any] = {
            "grid": [
                {
                    **summarize_actions(paired, price, actions[:, index]),
                    "reference_cheap_share": 1 - share,
                }
                for index, share in enumerate(shares)
            ],
            "at_quality_floor_usd_per_1000": quality_targets,
            "vs_ridge": ref_match,
            "vs_mixture": mix,
            "max_quality_at_ridge_cost": feasibility(
                maximum_at_budget(c, q, points["ridge"][:, width + anchor]),
                maximum_at_budget(cs, qs, bootstrap["ridge"][:, width + anchor]),
            ),
        }
        # Ratios and absolute/relative margins for the predeclared primary operating point.
        quality, spending = bootstrap[name][:, anchor], bootstrap[name][:, width + anchor]
        q_strong, c_strong = bootstrap["mixture"][:, width - 1], bootstrap["mixture"][:, -1]
        q_mix, c_mix = bootstrap["mixture"][:, anchor], bootstrap["mixture"][:, width + anchor]
        reported["descriptive_primary_gates"] = {
            "absolute_quality_lower": float(np.quantile(quality - q_strong, 0.05)),
            "relative_quality_lower": float(np.quantile(quality - 0.97 * q_strong, 0.05)),
            "cost_ratio_to_strong": float(c[0, anchor] / points["mixture"][0, -1]),
            "cost_ratio_to_strong_upper": float(np.quantile(spending / c_strong, 0.95)),
            "quality_delta_vs_mixture_lower": float(np.quantile(quality - q_mix, 0.05)),
            "cost_ratio_to_mixture_upper": float(np.quantile(spending / c_mix, 0.95)),
        }
        if slice_report:
            details = {}
            for subject in np.unique(subjects):
                mask = subjects == subject
                detail = summarize_actions(paired[mask], price[mask], actions[mask, anchor])
                group = tuple(np.asarray(groups)[mask])
                diff = (1 - actions[mask, anchor]) * (paired[mask, 0] - paired[mask, 1])
                detail["groups"] = len(set(group))
                detail["paired_delta_vs_strong_95"] = interval(
                    grouped_mean_draws(group, diff, seed=seed, draws=draws)
                )
                details[str(subject)] = detail
            reported["by_subject"] = details
        shown[name] = reported

    first, total = oracle_frontier(paired, ns)
    oracle_quality = (first + np.arange(len(total))) / n
    oracle_cost = np.asarray(total) / (n * NS_PER_UNIT)
    budget = points["ridge"][0, width + anchor]
    count = int(np.searchsorted(oracle_cost, budget, side="right")) - 1
    return {
        "policies": shown,
        "fixed_grid_pareto": efficient_provider_points(
            {name: value["grid"] for name, value in shown.items()}
        ),
        "ridge_anchor_cost": float(budget),
        "ridge_anchor_quality": float(points["ridge"][0, anchor]),
        "oracle": {
            "non_deployable": True,
            "minimum_quality_at_cheapest_assignment": float(oracle_quality[0]),
            "maximum_quality": float(oracle_quality[-1]),
            "min_cost_usd_per_1000_by_integer_quality": oracle_cost.tolist(),
            "quality_at_ridge_cost_discrete": float(oracle_quality[count]) if count >= 0 else None,
            "quality_at_ridge_cost_fractional": float(
                np.interp(budget, oracle_cost, oracle_quality)
            )
            if count >= 0
            else None,
            "minimum_cost_at_requested_quality": {
                key: (
                    float(oracle_cost[index])
                    if (index := int(np.searchsorted(oracle_quality, val[0], side="left")))
                    < len(oracle_cost)
                    else None
                )
                for key, val in floor_grid(points).items()
            },
        },
    }
