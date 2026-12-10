"""Paired replay, representation signal and cost comparisons."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

import numpy as np

from research.routing.benefit_evaluation import interval, quality_at_grid_cost, summarize_actions
from research.routing.benefit_model import signed_labels
from research.routing.feature_signal import correlation, information_bits, score_signal
from research.routing.paired_math import grouped_mean_draws
from research.routing.representation_plan import RepresentationPlan


def conditional_information(candidate: np.ndarray, signed: np.ndarray, strata: np.ndarray) -> float:
    """Empirical conditional MI averaged over occupied score/fold strata."""
    total = 0.0
    for key in np.unique(strata):
        mask = strata == key
        total += float(mask.mean()) * information_bits(candidate[mask], signed[mask])
    return total


def information_control(
    candidate: np.ndarray, signed: np.ndarray, strata: np.ndarray, permutations: int, seed: int
) -> dict[str, float | int]:
    observed = conditional_information(candidate, signed, strata)
    buckets = [np.flatnonzero(strata == key) for key in np.unique(strata)]
    rng = np.random.default_rng(seed)
    randomized = signed.copy()
    null = []
    for _ in range(permutations):
        for indices in buckets:
            randomized[indices] = rng.permutation(signed[indices])
        null.append(conditional_information(candidate, randomized, strata))
    return {
        "representative_requests": len(signed),
        "draws": permutations,
        "conditional_bits": observed,
        "null_mean_bits": float(np.mean(null)),
        "null_p95_bits": float(np.quantile(null, 0.95)),
        "centered_bits": observed - float(np.mean(null)),
    }


def interpolate_comparison(
    paired: np.ndarray,
    costs: np.ndarray,
    groups: Sequence[str],
    candidate: np.ndarray,
    reference: np.ndarray,
    anchor: int,
    plan: RepresentationPlan,
) -> dict[str, Any]:
    """Report two retrospective interpolations on the same paired cohort."""
    quality_grid = paired[:, :1] + candidate * (paired[:, 1:] - paired[:, :1])
    cost_grid = costs[:, :1] + candidate * (costs[:, 1:] - costs[:, :1])
    ref_quality = paired[:, :1] + reference * (paired[:, 1:] - paired[:, :1])
    ref_cost = costs[:, :1] + reference * (costs[:, 1:] - costs[:, :1])
    width = candidate.shape[1]
    data = np.column_stack((quality_grid, cost_grid, ref_quality, ref_cost))
    means = data.mean(axis=0, keepdims=True)
    draws = grouped_mean_draws(groups, data, seed=plan.group_seed, draws=plan.bootstrap_draws)

    def differences(batch: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        q, c, rq, rc = np.split(batch, [width, 2 * width, 3 * width], axis=1)
        same_cost = q[:, anchor] - quality_at_grid_cost(rc, rq, c[:, anchor])
        same_quality = quality_at_grid_cost(q, c, rq[:, anchor]) - rc[:, anchor]
        return same_cost, same_quality

    point_q, point_c = differences(means)
    q_draws, c_draws = differences(draws)
    return {
        "quality_delta_at_candidate_cost": float(point_q[0]) if np.isfinite(point_q[0]) else None,
        "quality_delta_paired_95": interval(q_draws),
        "quality_feasible_draws": int(np.isfinite(q_draws).sum()),
        "cost_usd_per_1000_delta_at_reference_quality": float(point_c[0])
        if np.isfinite(point_c[0])
        else None,
        "cost_delta_paired_95": interval(c_draws),
        "cost_feasible_draws": int(np.isfinite(c_draws).sum()),
    }


def profile_summary(profiles: list[dict[str, Any]], model: str) -> dict[str, Any]:
    per_fold = [profile["models"][model] for profile in profiles]
    result: dict[str, Any] = {
        "fit_wall_s_total_excludes_shared_transform": float(
            sum(data["final_fit_wall_s"] + sum(data["inner_fits_wall_s"]) for data in per_fold)
        )
    }
    for name in (
        "feature_ms",
        "score_and_cutoff_ms",
        "feature_plus_score_excludes_online_encoder_ms",
        "safe_boundary_padding_abs_score_delta",
        "safe_boundary_padding_changed_probability",
    ):
        values = [value for data in per_fold for value in data.get(name, [])]
        if values:
            result[name] = (
                {"samples": len(values), "rate": float(np.mean(values))}
                if name.endswith("_changed_probability")
                else {
                    "samples": len(values),
                    "mean": float(np.mean(values)),
                    "p50_p95": np.quantile(values, [0.5, 0.95]).tolist(),
                }
            )
    return result


def evaluate(
    paired: np.ndarray,
    ns: np.ndarray,
    groups: tuple[str, ...],
    subjects: np.ndarray,
    lengths: np.ndarray,
    fold_ids: np.ndarray,
    pooled: dict[str, dict[str, np.ndarray]],
    profiles: list[dict[str, Any]],
    plan: RepresentationPlan,
    shares: tuple[float, ...],
) -> dict[str, Any]:
    target = signed_labels(paired)
    costs = ns / 1e6
    anchor = shares.index(0.25)
    reference = pooled["engineered"]
    expected_mixture = np.broadcast_to(1 - np.asarray(shares), (len(target), len(shares)))
    full: dict[str, Any] = {}
    unique_groups = np.unique(np.asarray(groups), return_index=True)[1]
    reference_strata = fold_ids[unique_groups] * 3 + reference["bins"][unique_groups]
    for name, data in pooled.items():
        actions = data["actions"]
        match = interpolate_comparison(
            paired, costs, groups, actions, reference["actions"], anchor, plan
        )
        baseline = interpolate_comparison(
            paired, costs, groups, actions, expected_mixture, anchor, plan
        )
        scores = data["score"]
        model_report: dict[str, Any] = {
            "registered_primary": summarize_actions(paired, costs, actions[:, anchor]),
            "vs_same_cohort_engineered": match,
            "vs_expected_mixture": baseline,
            "grid": [
                {**summarize_actions(paired, costs, actions[:, i]), "reference_cheap_share": share}
                for i, share in enumerate(shares)
            ],
            "benefit_mse": float(np.mean((scores - target) ** 2)),
            "calibrated_mse": float(np.mean((data["calibrated"] - target) ** 2)),
            "rank": score_signal(paired, scores),
            "rank_by_fold": {
                str(i): score_signal(paired[fold_ids == i], scores[fold_ids == i])
                for i in np.unique(fold_ids)
            },
            "score_correlation_with_engineered": correlation(scores, reference["score"]),
            "information_beyond_engineered_score_bin": information_control(
                data["bins"][unique_groups],
                target[unique_groups],
                reference_strata,
                plan.permutation_draws,
                plan.group_seed,
            ),
            "profile": profile_summary(profiles, name),
            "by_subject": {
                str(subject): summarize_actions(paired[mask], costs[mask], actions[mask, anchor])
                for subject in np.unique(subjects)
                if (mask := subjects == subject).any()
            },
            "by_prompt_length_chars": {
                label: summarize_actions(paired[mask], costs[mask], actions[mask, anchor])
                for label, mask in (
                    ("up_to_128", lengths <= 128),
                    ("129_to_512", (lengths > 128) & (lengths <= 512)),
                    ("above_512", lengths > 512),
                )
                if mask.any()
            },
        }
        if name == "hybrid":
            sparse_bins = fold_ids[unique_groups] * 3 + pooled["lex_struct"]["bins"][unique_groups]
            model_report["information_beyond_sparse_structural_score_bin"] = information_control(
                data["bins"][unique_groups],
                target[unique_groups],
                sparse_bins,
                plan.permutation_draws,
                plan.group_seed,
            )
        full[name] = model_report
    return {
        "eligible_requests": len(target),
        "eligible_groups": len(set(groups)),
        "bootstrap_draws": plan.bootstrap_draws,
        "seed": plan.group_seed,
        "registered_primary_reference_cheap_share": 0.25,
        "expected_mixture": summarize_actions(paired, costs, expected_mixture[:, anchor]),
        "comparison": full,
    }
