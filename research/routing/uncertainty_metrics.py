"""Proper scores, grouped reliability, conformal and complete-policy evaluation."""

from __future__ import annotations

from typing import Any

import numpy as np

from research.routing.allocation import NS_PER_UNIT
from research.routing.benefit_evaluation import interval, oracle_summary, summarize_actions
from research.routing.benefit_model import signed_labels
from research.routing.calibration import quality_diagnostics
from research.routing.logistic import fit
from research.routing.nonlinear_evaluation import matched, operating_grid
from research.routing.paired_math import grouped_mean_draws
from research.routing.uncertainty_calibration import (
    joint_class,
    logit,
    marginals,
    proper_losses,
    signed_distribution,
)
from research.routing.uncertainty_math import group_maximum
from research.routing.uncertainty_plan import Plan


def reliability(
    forecast: np.ndarray,
    observed: np.ndarray,
    groups: np.ndarray,
    bins: int,
    plan: Plan,
    *,
    low: float = 0.0,
    high: float = 1.0,
    detailed: bool = False,
) -> dict[str, Any]:
    if (
        len(forecast) == 0
        or forecast.shape != observed.shape
        or forecast.ndim != 1
        or not np.isfinite(forecast).all()
        or not np.isfinite(observed).all()
        or (forecast < low - 1e-12).any()
        or (forecast > high + 1e-12).any()
    ):
        raise ValueError("Invalid reliability samples.")
    edges = np.linspace(low, high, bins + 1)
    membership = np.searchsorted(edges[1:-1], forecast, side="right")
    ece = 0.0
    table = []
    for code in range(bins):
        mask = membership == code
        count = int(mask.sum())
        if count:
            y, p = observed[mask], forecast[mask]
            ece += count / len(forecast) * abs(float(y.mean() - p.mean()))
        if detailed:
            group = tuple(groups[mask])
            row: dict[str, Any] = {
                "left": float(edges[code]),
                "right": float(edges[code + 1]),
                "rows": count,
                "groups": len(set(group)),
                "predicted": float(p.mean()) if count else None,
                "observed": float(y.mean()) if count else None,
                "group_bootstrap_95": None,
            }
            if len(set(group)) > 1:
                row["group_bootstrap_95"] = interval(
                    grouped_mean_draws(group, y, seed=plan.seed, draws=plan.reliability_draws)
                )
            table.append(row)
    return {"ece": ece, "bins": table} if detailed else {"ece": ece}


def signed_report(
    score: np.ndarray, y: np.ndarray, groups: np.ndarray, plan: Plan
) -> dict[str, Any]:
    centered = score - score.mean()
    slope = (
        float(centered @ (y - y.mean()) / (centered @ centered)) if np.ptp(score) > 1e-10 else None
    )
    return {
        "mse": float(np.mean((score - y) ** 2)),
        "slope": slope,
        "calibration_in_large": float((y - score).mean()),
        "intercept": float(y.mean() - slope * score.mean()) if slope is not None else None,
        "reliability": {
            str(b): reliability(score, y, groups, b, plan, low=-1, high=1, detailed=b == 10)
            for b in plan.calibration_bins
        },
    }


def joint_report(
    p: np.ndarray,
    paired: np.ndarray,
    group: np.ndarray,
    plan: Plan,
    reference: np.ndarray | None = None,
    detailed: bool = False,
) -> dict[str, Any]:
    labels, signed = joint_class(paired), signed_labels(paired)
    nll, brier = proper_losses(p, labels)
    ps = signed_distribution(p)
    snll, sbrier = proper_losses(ps, signed + 1)
    target = np.eye(4)[labels]
    m = marginals(p)
    marg_report = {}
    for i, role in enumerate(("cheap", "strong")):
        binary = np.column_stack((1 - m[:, i], m[:, i]))
        bnll, _ = proper_losses(binary, paired[:, i])
        logit_score = logit(m[:, i])
        mapped = (
            fit(logit_score[:, None], paired[:, i], 1e-6)
            if np.ptp(logit_score) > 1e-10 and np.ptp(paired[:, i])
            else None
        )
        slope = float(mapped.weights[0] / mapped.scale[0]) if mapped is not None else None
        marg_report[role] = {
            "brier": float(np.mean((m[:, i] - paired[:, i]) ** 2)),
            "nll": float(bnll.mean()),
            "slope": slope,
            "intercept": float(mapped.intercept - slope * mapped.mean[0])
            if mapped is not None and slope is not None
            else None,
            "ece_sensitivity": {
                str(b): reliability(m[:, i], paired[:, i], group, b, plan)["ece"]
                for b in plan.calibration_bins
            },
        }
    report: dict[str, Any] = {
        "joint_nll": float(nll.mean()),
        "joint_brier": float(brier.mean()),
        "signed_nll": float(snll.mean()),
        "signed_brier": float(sbrier.mean()),
        "signed_mse": float(np.mean((ps[:, 2] - ps[:, 0] - signed) ** 2)),
        "marginals": marg_report,
        "top_label_ece": {
            str(b): reliability(
                p.max(axis=1), (p.argmax(axis=1) == labels).astype(int), group, b, plan
            )["ece"]
            for b in plan.calibration_bins
        },
        "classes": {
            str(c): {
                "rows": int(target[:, c].sum()),
                "observed": float(target[:, c].mean()),
                "mean_probability": float(p[:, c].mean()),
                "reliability": {
                    str(b): reliability(
                        p[:, c], target[:, c], group, b, plan, detailed=detailed and b == 10
                    )
                    for b in plan.calibration_bins
                },
            }
            for c in range(4)
        },
    }
    if reference is not None:
        rnll, rbrier = proper_losses(reference, labels)
        boot = grouped_mean_draws(
            tuple(group),
            np.column_stack((nll - rnll, brier - rbrier)),
            seed=plan.seed,
            draws=plan.bootstrap_draws,
        )
        report["joint_nll_delta_vs_uncalibrated_95"] = interval(boot[:, 0])
        report["joint_brier_delta_vs_uncalibrated_95"] = interval(boot[:, 1])
    disagree = signed != 0
    if disagree.any():
        cond = np.divide(
            p[disagree, 1],
            p[disagree, 1] + p[disagree, 2],
            out=np.full(disagree.sum(), 0.5),
            where=(p[disagree, 1] + p[disagree, 2]) > 0,
        )
        d = quality_diagnostics((signed[disagree] > 0).astype(int), cond)
        report["disagreement_strong_win"] = {k: d[k] for k in ("brier", "log_loss", "ece", "auroc")}
    return report


def conformal_report(
    included: np.ndarray, signed: np.ndarray, groups: np.ndarray, plan: Plan
) -> dict[str, Any]:
    size = included.sum(axis=1)
    hit = included[np.arange(len(signed)), signed.astype(int) + 1]
    group_hits = 1 - group_maximum(1 - hit, groups)
    unique = tuple(np.unique(groups))
    return {
        "requests": len(signed),
        "groups": len(unique),
        "request_coverage": float(hit.mean()),
        "simultaneous_group_coverage": float(group_hits.mean()),
        "simultaneous_group_coverage_descriptive_95": interval(
            grouped_mean_draws(unique, group_hits, seed=plan.seed, draws=plan.reliability_draws)
        ),
        "mean_size": float(size.mean()),
        "sizes": np.bincount(size, minlength=4).tolist(),
        "class_coverage": {
            str(k): float(hit[signed == k].mean()) if (signed == k).any() else None
            for k in (-1, 0, 1)
        },
    }


def selected_report(
    paired: np.ndarray,
    costs: np.ndarray,
    strong: np.ndarray,
    selection: np.ndarray,
    groups: np.ndarray,
    plan: Plan,
) -> dict[str, Any]:
    quality = paired[:, 0] + strong * (paired[:, 1] - paired[:, 0])
    cost = costs[:, 0] + strong * (costs[:, 1] - costs[:, 0])
    down = (1 - strong) * (paired[:, 0] < paired[:, 1])
    up = strong * (paired[:, 0] > paired[:, 1])
    draw = grouped_mean_draws(
        tuple(groups),
        np.column_stack((selection, selection * (down + up))),
        seed=plan.seed,
        draws=plan.bootstrap_draws,
    )
    ratio = np.divide(draw[:, 1], draw[:, 0], out=np.full(len(draw), np.nan), where=draw[:, 0] > 0)
    result: dict[str, Any] = {
        **summarize_actions(paired, costs, strong),
        "selection_coverage": float(selection.mean()),
        "selected_requests": int(selection.sum()),
        "selective_risk": float((down + up)[selection].mean()) if selection.any() else None,
        "selective_risk_upper_95": float(np.quantile(ratio[np.isfinite(ratio)], 0.95))
        if np.isfinite(ratio).any()
        else None,
        "selected_bootstrap_feasible_draws": int(np.isfinite(ratio).sum()),
        "selected_quality": float(quality[selection].mean()) if selection.any() else None,
        "selected_estimated_usd_per_1000": float(cost[selection].mean())
        if selection.any()
        else None,
        "fallback_requests": int((~selection).sum()),
        "fallback_quality": float(quality[~selection].mean()) if (~selection).any() else None,
        "fallback_estimated_usd_per_1000": float(cost[~selection].mean())
        if (~selection).any()
        else None,
        "selected_harmful_downgrade_rate": float(down[selection].mean())
        if selection.any()
        else None,
        "selected_harmful_escalation_rate": float(up[selection].mean())
        if selection.any()
        else None,
    }
    return result


def matched_selection_risk(coverage: np.ndarray, harm: np.ndarray, goal: float) -> np.ndarray:
    """Minimum harm per selected row at exact coverage over mixtures of measured policies."""
    best = np.min(np.where(np.abs(coverage - goal) <= 1e-12, harm, np.inf), axis=1)
    for i in range(coverage.shape[1]):
        for j in range(i):
            diff = coverage[:, i] - coverage[:, j]
            fraction = np.divide(
                goal - coverage[:, j], diff, out=np.zeros_like(diff), where=diff != 0
            )
            feasible = (diff != 0) & (fraction >= 0) & (fraction <= 1)
            value = harm[:, j] + fraction.clip(0, 1) * (harm[:, i] - harm[:, j])
            best = np.minimum(best, np.where(feasible, value, np.inf))
    return np.where(np.isfinite(best), best / goal, np.nan)


def coverage_curve(
    paired: np.ndarray,
    costs: np.ndarray,
    acts: np.ndarray,
    selected: np.ndarray,
    group: np.ndarray,
    plan: Plan,
) -> dict[str, Any]:
    diff = signed_labels(paired)
    harms = selected * ((1 - acts) * (diff[:, None] > 0) + acts * (diff[:, None] < 0))
    points = np.column_stack((selected, harms))
    sample = grouped_mean_draws(tuple(group), points, seed=plan.seed, draws=plan.bootstrap_draws)
    goal = plan.matched_selection_coverage

    def compute(v: np.ndarray) -> np.ndarray:
        cov, harm = np.split(v, 2, axis=1)
        return matched_selection_risk(cov, harm, goal)

    p = compute(points.mean(axis=0, keepdims=True))[0]
    d = compute(sample)
    return {
        "fixed_penalty_grid": [
            {
                "threshold": t,
                **selected_report(paired, costs, acts[:, i], selected[:, i], group, plan),
            }
            for i, t in enumerate(plan.risk_cutoffs)
        ],
        "matched_coverage": goal,
        "matched_risk": float(p) if np.isfinite(p) else None,
        "matched_risk_descriptive_95": interval(d),
        "coverage_feasible_draws": int(np.isfinite(d).sum()),
        "coverage_infeasible_draws": int((~np.isfinite(d)).sum()),
    }


def policy_report(
    paired: np.ndarray,
    ns: np.ndarray,
    groups: np.ndarray,
    subjects: np.ndarray,
    actions: dict[str, np.ndarray],
    selected: dict[str, np.ndarray],
    plan: Plan,
) -> dict[str, Any]:
    costs = ns / NS_PER_UNIT
    width = len(plan.strong_shares)
    anchor = plan.strong_shares.index(plan.primary_share)
    matrix = np.column_stack([operating_grid(paired, costs, v) for v in actions.values()])
    points = dict(
        zip(
            actions, np.split(matrix.mean(axis=0, keepdims=True), len(actions), axis=1), strict=True
        )
    )
    draws = dict(
        zip(
            actions,
            np.split(
                grouped_mean_draws(
                    tuple(groups), matrix, seed=plan.seed, draws=plan.bootstrap_draws
                ),
                len(actions),
                axis=1,
            ),
            strict=True,
        )
    )
    result = {}
    for name, a in actions.items():
        row: dict[str, Any] = matched(
            points[name], draws[name], points["ridge"], draws["ridge"], width, anchor
        )
        row["cost_infeasible_draws"] = plan.bootstrap_draws - int(row["cost_feasible_draws"])
        row["quality_infeasible_draws"] = plan.bootstrap_draws - int(row["quality_feasible_draws"])
        slices = {}
        for domain in np.unique(subjects):
            m = subjects == domain
            rows = summarize_actions(paired[m], costs[m], a[m, anchor])
            rows["groups"] = len(set(groups[m]))
            rows["selection_coverage"] = float(selected[name][m, anchor].mean())
            slices[str(domain)] = rows
        result[name] = {
            "primary": selected_report(
                paired, costs, a[:, anchor], selected[name][:, anchor], groups, plan
            ),
            "grid": [
                {"strong_reference_share": share, **summarize_actions(paired, costs, a[:, i])}
                for i, share in enumerate(plan.strong_shares)
            ],
            "vs_ridge": row,
            "by_subject": slices,
        }
    return {
        "policies": result,
        "oracle": oracle_summary(paired, ns, float(points["ridge"][0, width + anchor])),
    }
