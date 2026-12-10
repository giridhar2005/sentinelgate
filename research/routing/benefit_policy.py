"""Cost-penalized decisions and expected budget operating points."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np


def choose_strong(benefit: np.ndarray, incremental_cost: np.ndarray, penalty: float) -> np.ndarray:
    """Apply a separable expected-utility rule with cost-aware tie breaking."""
    tau, cost = np.broadcast_arrays(benefit, incremental_cost)
    if (
        not np.isfinite(penalty)
        or penalty < 0
        or not np.isfinite(tau).all()
        or not np.isfinite(cost).all()
    ):
        raise ValueError("Expected finite benefit and costs and a nonnegative penalty.")
    with np.errstate(over="ignore"):
        cost_threshold = penalty * cost
    return (tau > cost_threshold) | ((tau == cost_threshold) & (cost < 0))


@dataclass(frozen=True)
class Cutoff:
    score: float | None
    strong_at_tie: float

    def strong_probability(self, benefit: np.ndarray) -> np.ndarray:
        if benefit.ndim != 1 or not np.isfinite(benefit).all():
            raise ValueError("Expected a finite one-dimensional routing score.")
        if self.score is None:
            return np.full(len(benefit), self.strong_at_tie)
        return np.where(
            benefit == self.score, self.strong_at_tie, (benefit > self.score).astype(float)
        )


def budget_cutoffs(
    scores: np.ndarray, cost: np.ndarray, cheap_shares: tuple[float, ...]
) -> tuple[Cutoff, ...]:
    """Use inner replay costs to choose cutoffs; tie randomization is evaluated analytically."""
    if (
        scores.ndim != 1
        or not len(scores)
        or cost.shape != (len(scores), 2)
        or not np.isfinite(scores).all()
        or not np.isfinite(cost).all()
        or np.any(cost < 0)
        or any(not np.isfinite(share) or not 0 <= share <= 1 for share in cheap_shares)
    ):
        raise ValueError("Invalid cost or score inputs for budget cutoffs.")
    order = np.argsort(-scores, kind="stable")
    ranked = scores[order]
    starts = np.r_[0, np.flatnonzero(ranked[:-1] != ranked[1:]) + 1]
    increments = np.add.reduceat((cost[:, 1].astype(float) - cost[:, 0])[order], starts)
    cumulative = np.r_[0.0, np.cumsum(increments)]
    if cumulative[-1] == 0:
        # A flat endpoint pair does not identify a price-matched rank cutoff.
        return tuple(Cutoff(None, 1 - share) for share in cheap_shares)
    direction = np.sign(cumulative[-1])
    levels = cumulative * direction
    anchors = []
    for share in cheap_shares:
        if share in (0.0, 1.0):
            anchors.append(Cutoff(None, 1 - share))
            continue
        goal = (1 - share) * levels[-1]
        first = int(np.flatnonzero(levels[1:] >= goal)[0])
        fraction = (goal - levels[first]) / (levels[first + 1] - levels[first])
        anchors.append(Cutoff(float(ranked[starts[first]]), float(np.clip(fraction, 0, 1))))
    return tuple(anchors)
