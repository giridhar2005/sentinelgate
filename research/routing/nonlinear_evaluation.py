"""Paired cost-quality analysis and group-aware diagnostics."""

from __future__ import annotations

from typing import Any

import numpy as np

from research.routing.benefit_evaluation import interval, oracle_summary, summarize_actions
from research.routing.benefit_model import signed_labels
from research.routing.feature_signal import score_signal
from research.routing.paired_math import grouped_mean_draws
from research.routing.representation_plan import Study
from research.routing.representation_tradeoffs import (
    efficient_provider_points,
    envelope_deltas,
    maximum_at_budget,
)


def operating_grid(paired: np.ndarray, costs: np.ndarray, actions: np.ndarray) -> np.ndarray:
    quality = paired[:, :1] + actions * (paired[:, 1:] - paired[:, :1])
    spent = costs[:, :1] + actions * (costs[:, 1:] - costs[:, :1])
    return np.column_stack((quality, spent))


def matched(
    point: np.ndarray,
    draws: np.ndarray,
    reference_point: np.ndarray,
    reference_draws: np.ndarray,
    width: int,
    anchor: int,
) -> dict[str, object]:
    q, c = envelope_deltas(np.column_stack((point, reference_point)), width, anchor)
    qd, cd = envelope_deltas(np.column_stack((draws, reference_draws)), width, anchor)
    return {
        "quality_delta_at_common_cost": float(q[0]) if np.isfinite(q[0]) else None,
        "quality_delta_paired_95": interval(qd),
        "quality_feasible_draws": int(np.isfinite(qd).sum()),
        "cost_delta_at_common_quality": float(c[0]) if np.isfinite(c[0]) else None,
        "cost_delta_paired_95": interval(cd),
        "cost_feasible_draws": int(np.isfinite(cd).sum()),
    }


def probability_metrics(paired: np.ndarray, probability: np.ndarray) -> dict[str, float]:
    signed = signed_labels(paired) + 1
    if probability.shape not in ((len(paired), 3), (len(paired), 4)) or (
        not np.isfinite(probability).all()
        or (probability < 0).any()
        or not np.allclose(probability.sum(axis=1), 1, rtol=0, atol=1e-12)
    ):
        raise ValueError("Expected aligned normalized signed or joint probabilities.")
    signed_p = probability
    report = {}
    rows = np.arange(len(paired))
    if probability.shape[1] == 4:
        joint = (2 * paired[:, 0] + paired[:, 1]).astype(int)
        report["joint_log_loss"] = float(-np.log(probability[rows, joint].clip(1e-15, 1)).mean())
        report["joint_brier"] = float(np.square(probability - np.eye(4)[joint]).sum(axis=1).mean())
        signed_p = np.column_stack(
            (probability[:, 2], probability[:, 0] + probability[:, 3], probability[:, 1])
        )
    report["signed_log_loss"] = float(-np.log(signed_p[rows, signed].clip(1e-15, 1)).mean())
    report["signed_brier"] = float(np.square(signed_p - np.eye(3)[signed]).sum(axis=1).mean())
    return report


def evaluate(
    study: Study,
    paired: np.ndarray,
    ns: np.ndarray,
    fold_records: list[dict[str, Any]],
    shares: tuple[float, ...],
    heuristic: np.ndarray,
    seed: int,
    draws: int,
) -> dict[str, object]:
    n, width, anchor = len(paired), len(shares), shares.index(0.25)
    costs = ns / 1e6
    names = tuple(fold_records[0]["models"])
    actions = {name: np.empty((n, width)) for name in (*names, "subject")}
    scores = {name: np.empty(n) for name in actions}
    probability: dict[str, np.ndarray] = {}
    for fold, record in zip(study.folds, fold_records, strict=True):
        for name, row in {**record["models"], "subject": record["subject"]}.items():
            scores[name][fold.outer] = row["score"]
            actions[name][fold.outer] = row["actions"]
            if row["probability"] is not None:
                p = np.asarray(row["probability"])
                probability.setdefault(name, np.empty((n, p.shape[1])))[fold.outer] = p
    actions["expected_mixture"] = np.broadcast_to(1 - np.asarray(shares), (n, width))
    for name, action in (
        ("heuristic", heuristic),
        ("always_cheap", np.zeros(n)),
        ("always_strong", np.ones(n)),
    ):
        actions[name] = np.broadcast_to(action[:, None], (n, width))

    tables = {name: operating_grid(paired, costs, a) for name, a in actions.items()}
    all_values = np.column_stack(tuple(tables.values()))
    all_points = all_values.mean(axis=0, keepdims=True)
    all_draws = grouped_mean_draws(study.groups, all_values, seed=seed, draws=draws)
    points = dict(zip(actions, np.split(all_points, len(actions), axis=1), strict=True))
    samples = dict(zip(actions, np.split(all_draws, len(actions), axis=1), strict=True))
    subjects = np.asarray([row.subject for row in study.rows])
    delta = signed_labels(paired)
    disagreement = delta != 0
    result: dict[str, Any] = {}
    for name, action in actions.items():
        report: dict[str, Any] = {
            "grid": [
                {**summarize_actions(paired, costs, action[:, i]), "reference_cheap_share": share}
                for i, share in enumerate(shares)
            ],
            "matched_to_ridge": matched(
                points[name], samples[name], points["ridge"], samples["ridge"], width, anchor
            ),
            "matched_to_mixture": matched(
                points[name],
                samples[name],
                points["expected_mixture"],
                samples["expected_mixture"],
                width,
                anchor,
            ),
            "disagreement_subset": summarize_actions(
                paired[disagreement], costs[disagreement], action[disagreement, anchor]
            ),
        }
        by_subject = {}
        for subject in np.unique(subjects):
            mask = subjects == subject
            slice_row = summarize_actions(paired[mask], costs[mask], action[mask, anchor])
            slice_row["quality_delta_vs_ridge_at_registered_share"] = float(
                np.mean((action[mask, anchor] - actions["ridge"][mask, anchor]) * delta[mask])
            )
            slice_row["groups"] = len(set(np.asarray(study.groups)[mask]))
            by_subject[str(subject)] = slice_row
        report["by_subject"] = by_subject
        report["by_outer_fold"] = {
            str(fold.index): summarize_actions(
                paired[fold.outer], costs[fold.outer], action[fold.outer, anchor]
            )
            for fold in study.folds
        }
        if name in scores:
            error = (scores[name] - delta) ** 2
            diff = error - (scores["ridge"] - delta) ** 2
            report["benefit_mse"] = float(error.mean())
            report["mse_delta_vs_ridge_paired_95"] = interval(
                grouped_mean_draws(study.groups, diff[:, None], seed=seed, draws=draws)[:, 0]
            )
            report["rank"] = score_signal(paired, scores[name])
            report["per_fold_mse"] = [float(error[fold.outer].mean()) for fold in study.folds]
        if name in probability:
            report["probability"] = probability_metrics(paired, probability[name])
        result[name] = report

    # Fixed single-action controls do not describe a budget sweep.
    flexible = {
        name: row["grid"]
        for name, row in result.items()
        if name not in ("heuristic", "always_cheap", "always_strong")
    }
    reference_cost = float(points["ridge"][0, width + anchor])
    feasible_heuristic = maximum_at_budget(
        points["heuristic"][:, width:], points["heuristic"][:, :width], np.array([reference_cost])
    )
    return {
        "requests": n,
        "groups": len(set(study.groups)),
        "disagreement_requests": int(disagreement.sum()),
        "primary_cheap_share": shares[anchor],
        "bootstrap_draws": draws,
        "policies": result,
        "heuristic_feasible_at_ridge_cost": bool(np.isfinite(feasible_heuristic[0])),
        "oracle": oracle_summary(paired, ns, reference_cost),
        "nondominated_fixed_points_including_privileged": efficient_provider_points(
            flexible | {"heuristic": result["heuristic"]["grid"][:1]}
        ),
        "nondominated_deployable_input_fixed_points": efficient_provider_points(
            {name: grid for name, grid in flexible.items() if name != "subject"}
            | {"heuristic": result["heuristic"]["grid"][:1]}
        ),
    }
