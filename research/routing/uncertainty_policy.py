"""Fit constrained selection rules off path and replay complete fallback costs."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

import numpy as np

from research.routing.uncertainty_calibration import probabilities

Guard = Literal["uncalibrated_joint", "probability", "conformal", "parameter", "ood", "cost_stress"]
GUARDS: tuple[Guard, ...] = (
    "uncalibrated_joint",
    "probability",
    "conformal",
    "parameter",
    "ood",
    "cost_stress",
)


@dataclass(frozen=True)
class Inputs:
    joint: np.ndarray
    raw_joint: np.ndarray
    ridge: np.ndarray
    parameter_sd: np.ndarray
    signed_set: np.ndarray
    unfamiliar: np.ndarray
    costs: np.ndarray
    fallback: np.ndarray

    def subset(self, where: np.ndarray) -> Inputs:
        return Inputs(*(value[where] for value in vars(self).values()))


@dataclass(frozen=True)
class Rule:
    guard: Guard
    penalty: float
    maximum_harm: float
    feasible: bool = True


@dataclass(frozen=True)
class Decisions:
    strong: np.ndarray
    selected: np.ndarray


def decide_scalar(
    rule: Rule,
    p: np.ndarray,
    ridge: float,
    sd: float,
    conformal: tuple[bool, bool, bool],
    unfamiliar: bool,
    delta: float,
    fallback: int,
    z: float,
    stress: float,
    eligible: tuple[bool, bool] = (True, True),
) -> tuple[int | None, bool]:
    """Single-request kernel. Scope and eligibility checks precede all forecasts."""
    if fallback not in (0, 1):
        raise ValueError("Expected an enumerated fallback action.")
    if not eligible[fallback]:
        fallback = 1 - fallback
    if not eligible[fallback]:
        return None, False
    if (
        not rule.feasible
        or p.shape != (4,)
        or not np.isfinite(p).all()
        or (p < 0).any()
        or (not np.isclose(p.sum(), 1, atol=1e-12, rtol=0))
        or not np.isfinite([ridge, sd, delta]).all()
        or sd < 0
    ):
        return fallback, False
    benefit = ridge if rule.guard == "parameter" else p[1] - p[2]
    threshold = rule.penalty * delta * (stress if rule.guard == "cost_stress" else 1)
    strong = bool(benefit > threshold or (benefit == threshold and delta < 0))
    selected = rule.guard == "uncalibrated_joint" or p[2 if strong else 1] <= rule.maximum_harm
    if rule.guard == "parameter":
        selected = selected and abs(benefit - threshold) > z * sd
    if rule.guard == "conformal":
        selected = selected and any(conformal) and not conformal[0 if strong else 2]
    if rule.guard == "ood":
        selected = selected and not unfamiliar
    if selected and eligible[int(strong)]:
        return int(strong), True
    return fallback, False


def decide(rule: Rule, rows: Inputs, z: float, stress: float) -> Decisions:
    if not rule.feasible:
        return Decisions(rows.fallback.copy(), np.zeros(len(rows.fallback), dtype=bool))
    p = rows.raw_joint if rule.guard == "uncalibrated_joint" else rows.joint
    probabilities(p, 4)
    diff = rows.costs[:, 1] - rows.costs[:, 0]
    benefit = rows.ridge if rule.guard == "parameter" else p[:, 1] - p[:, 2]
    threshold = rule.penalty * diff * (stress if rule.guard == "cost_stress" else 1)
    strong = (benefit > threshold) | ((benefit == threshold) & (diff < 0))
    selected = (
        np.ones(len(strong), dtype=bool)
        if rule.guard == "uncalibrated_joint"
        else np.where(strong, p[:, 2], p[:, 1]) <= rule.maximum_harm
    )
    if rule.guard == "parameter":
        selected &= np.abs(benefit - threshold) > z * rows.parameter_sd
    if rule.guard == "conformal":
        harmful = np.where(strong, rows.signed_set[:, 0], rows.signed_set[:, 2])
        selected &= rows.signed_set.any(axis=1) & ~harmful
    if rule.guard == "ood":
        selected &= ~rows.unfamiliar
    return Decisions(np.where(selected, strong, rows.fallback).astype(int), selected)


def values(actions: np.ndarray, paired: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    if actions.shape != (len(paired),) or not np.isin(actions, (0, 1)).all():
        raise ValueError("Expected one fallback-complete action per paired outcome.")
    selected = paired[np.arange(len(paired)), actions]
    missed = paired[np.arange(len(paired)), 1 - actions] > selected
    return selected, missed & (actions == 0), missed & (actions == 1)


def choose_rules(
    family: Guard,
    rows: Inputs,
    paired: np.ndarray,
    shares: tuple[float, ...],
    penalties: tuple[float, ...],
    harms: tuple[float, ...],
    risk_cap: float,
    minimum: int,
    z: float,
    stress: float,
) -> tuple[list[Rule], list[dict[str, float | int | bool | None]]]:
    policies = []
    p = rows.raw_joint if family == "uncalibrated_joint" else rows.joint
    expected = np.column_stack((p[:, 2] + p[:, 3], p[:, 1] + p[:, 3]))
    index = np.arange(len(p))
    for penalty in penalties:
        for limit in (1.0,) if family == "uncalibrated_joint" else harms:
            rule = Rule(family, penalty, limit)
            action = decide(rule, rows, z, stress)
            common = int(action.selected.sum())
            _, low, high = values(action.strong, paired)
            risk = float((low | high)[action.selected].mean()) if common else None
            estimated_cost = float(rows.costs[index, action.strong].mean())
            estimated_quality = float(expected[index, action.strong].mean())
            if family == "uncalibrated_joint" or (
                common >= minimum and risk is not None and risk <= risk_cap
            ):
                policies.append((rule, estimated_cost, estimated_quality, common, risk))
    selected, audit = [], []
    cost: float | None
    quality: float | None
    for share in shares:
        ceiling = float((rows.costs[:, 0] * (1 - share) + rows.costs[:, 1] * share).mean())
        feasible = [row for row in policies if row[1] <= ceiling + 1e-12]
        if feasible:
            rule, cost, quality, common, risk = max(
                feasible, key=lambda row: (row[2], row[3], -row[1])
            )
        else:
            rule, cost, quality, common, risk = Rule(family, 0, 0, False), None, None, 0, None
        selected.append(rule)
        audit.append(
            {
                "share": share,
                "eligible_configurations": len(feasible),
                "deployed_guard": rule.feasible,
                "predicted_cost": cost,
                "predicted_quality": quality,
                "selected_requests": common,
                "empirical_selected_risk": risk,
                "budget": ceiling,
            }
        )
    return selected, audit
