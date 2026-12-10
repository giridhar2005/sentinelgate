"""Offline finite-support two-action LP with explicit aggregate and eligibility constraints."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

import numpy as np


@dataclass(frozen=True)
class Limits:
    spend: float | None = None
    quality: float | None = None
    tail: float | None = None
    resource: float | None = None


@dataclass(frozen=True)
class Values:
    quality: np.ndarray
    spend: np.ndarray
    tail: np.ndarray
    resource: np.ndarray
    eligible: np.ndarray


@dataclass(frozen=True)
class Optimum:
    strong: np.ndarray
    expectations: dict[str, float]
    slacks: dict[str, float]
    shadow_prices: dict[str, float]


def solve(data: Values, limits: Limits, objective: Literal["quality", "spend"]) -> Optimum | None:
    from scipy.optimize import linprog

    n = len(data.quality)
    quantities = {
        "quality": data.quality,
        "spend": data.spend,
        "tail": data.tail,
        "resource": data.resource,
    }
    if not 1 <= n <= 100_000 or data.eligible.shape != (n, 2) or data.eligible.dtype != bool:
        raise ValueError("Expected a bounded Boolean eligibility mask.")
    for name, matrix in quantities.items():
        if (
            matrix.shape != (n, 2)
            or not np.isfinite(matrix).all()
            or (matrix < 0).any()
            or (matrix > 1e12).any()
        ):
            raise ValueError("Invalid finite-support action values.")
        if name in ("quality", "tail") and (matrix > 1).any():
            raise ValueError("Quality and exceedance must be probabilities.")
    if not data.eligible.any(axis=1).all():
        return None
    base = {name: float(matrix[:, 0].mean()) for name, matrix in quantities.items()}
    contrasts = {name: matrix[:, 1] - matrix[:, 0] for name, matrix in quantities.items()}
    rows, bounds, names = [], [], []
    for name in quantities:
        limit = getattr(limits, name)
        if limit is None:
            continue
        if not np.isfinite(limit) or not 0 <= limit <= (1 if name in ("quality", "tail") else 1e12):
            raise ValueError("Invalid aggregate limit.")
        sign = -1 if name == "quality" else 1
        rows.append(sign * contrasts[name])
        bounds.append(sign * ((limit - base[name]) * n))
        names.append(name)
    objective_sign = -1 if objective == "quality" else 1
    solution = linprog(
        objective_sign * contrasts[objective],
        A_ub=rows or None,
        b_ub=bounds or None,
        bounds=[(int(not cheap), int(strong)) for cheap, strong in data.eligible],
        method="highs",
        options={"primal_feasibility_tolerance": 1e-9, "dual_feasibility_tolerance": 1e-9},
    )
    if solution.status == 2:
        return None
    if not solution.success:
        raise ArithmeticError(f"Finite policy LP failed with status {solution.status}.")
    return Optimum(
        solution.x,
        {name: base[name] + float(diff @ solution.x) / n for name, diff in contrasts.items()},
        dict(zip(names, map(float, solution.ineqlin.residual / n), strict=True)),
        dict(zip(names, map(float, -solution.ineqlin.marginals), strict=True)),
    )


def certificate() -> dict[str, object]:
    data = Values(
        quality=np.array([[0.6, 0.8], [0.4, 0.9]]),
        spend=np.array([[1.0, 3.0], [1.0, 5.0]]),
        tail=np.array([[0.0, 0.1], [0.0, 0.4]]),
        resource=np.array([[0.0, 1.0], [0.0, 1.0]]),
        eligible=np.ones((2, 2), dtype=bool),
    )
    limits = Limits(spend=2, quality=0.61, tail=0.08, resource=0.4)
    results: dict[str, object] = {}
    for objective in ("quality", "spend"):
        opt = solve(data, limits, objective)
        if opt is None:
            raise ArithmeticError("The hand-solvable reference problem is feasible.")
        results[objective] = {
            "strong": opt.strong.tolist(),
            "expectations": opt.expectations,
            "slacks": opt.slacks,
            "shadow_prices": opt.shadow_prices,
        }
    impossible = solve(data, Limits(spend=1, quality=0.9, tail=0.08, resource=0.4), "quality")
    if impossible is not None:
        raise ArithmeticError("An impossible reference target was treated as feasible.")
    return {
        "synthetic_exogenous_cost_tail_resource": True,
        "optima": results,
        "impossible_target_rejected": True,
    }
