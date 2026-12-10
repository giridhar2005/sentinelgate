"""Sequential replay with one decision and one observed charge per step."""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Literal

import numpy as np

from research.routing.allocation import NS_PER_UNIT, Controller, Dual, Ledger
from research.routing.paired_math import oracle_frontier

Mode = Literal["static", "fixed", "adaptive", "pacing", "hard"]


@dataclass(frozen=True)
class Stream:
    benefit: np.ndarray
    estimates: np.ndarray
    static_strong: np.ndarray
    order: np.ndarray
    draws: np.ndarray


@dataclass(frozen=True)
class Recorded:
    quality: np.ndarray
    charge: np.ndarray


def replay(
    live: Stream,
    recorded: Recorded,
    *,
    baseline: Dual,
    target_ns: int,
    mode: Mode,
    cap: float,
    eta: float = 0,
) -> dict[str, float | int | None]:
    """Use outcomes strictly after selection. Hard mode simulates enforceable quotes."""
    n = len(live.benefit)
    if (
        n == 0
        or recorded.charge.shape != (n, 2)
        or recorded.quality.shape != (n, 2)
        or live.estimates.shape != (n, 2)
        or live.static_strong.shape != (n,)
        or live.draws.shape != (n,)
        or not np.array_equal(np.sort(live.order), np.arange(n))
        or not np.isin(recorded.quality, (0, 1)).all()
        or (recorded.charge < 0).any()
        or recorded.charge.dtype.kind not in "iu"
        or not np.isfinite(live.estimates).all()
        or (live.estimates < 0).any()
        or (live.estimates > 10**12).any()
    ):
        raise ValueError("Invalid sequential replay matrices or order.")
    controller = Controller(min(baseline.penalty, cap), target_ns, n, eta, mode == "pacing", cap)
    ledger = Ledger(target_ns * n) if mode == "hard" else None
    accepted = abstained = truncated = strong = excursions = upper_hits = 0
    spent = worst = 0
    penalty_path = []
    for step, i in enumerate(live.order, start=1):
        cheap_ns, strong_ns = map(float, live.estimates[i])
        prices = (cheap_ns / NS_PER_UNIT, strong_ns / NS_PER_UNIT)
        benefit, draw = float(live.benefit[i]), float(live.draws[i])
        current = baseline
        if mode in ("adaptive", "pacing") and controller.penalty != baseline.penalty:
            current = Dual(controller.penalty, baseline.upgrade_at_tie)
        eligible = (True, True)
        if ledger is not None:
            quotes = (math.ceil(1.5 * cheap_ns), math.ceil(1.5 * strong_ns))
            eligible = (ledger.admits(quotes[0]), ledger.admits(quotes[1]))
        action = (
            int(draw < live.static_strong[i])
            if mode == "static"
            else current.choose(benefit, prices, draw, eligible)
        )
        charge = 0
        if action is None:
            abstained += 1
        else:
            if ledger is not None:
                ledger.reserve(quotes[action])
            actual = int(recorded.charge[i, action])
            quality = int(recorded.quality[i, action])
            if ledger is not None and actual > quotes[action]:
                truncated += 1
                charge = quotes[action]
            else:
                accepted += quality
                charge = actual
            if ledger is not None:
                ledger.settle(charge)
            strong += action == 1
        spent += charge
        excess = spent - step * target_ns
        worst = max(worst, excess)
        excursions += excess > 0
        if mode in ("adaptive", "pacing"):
            controller.observe(charge)
            penalty_path.append(controller.penalty)
            upper_hits += controller.penalty == cap
    oracle_gap = None
    if ledger is None:
        base, costs = oracle_frontier(recorded.quality, recorded.charge)
        optimum = base + int(np.searchsorted(costs, spent, side="right")) - 1
        oracle_gap = (optimum - accepted) / n
    elif ledger.spent != spent or ledger.held is not None or spent > ledger.ceiling:
        raise ArithmeticError("Strict replay ledger conservation failed.")
    return {
        "requests": n,
        "strong": strong,
        "accepted": accepted,
        "quality": accepted / n,
        "cost_ns": spent,
        "estimated_usd_per_1000": spent / (n * NS_PER_UNIT),
        "budget_ns": target_ns * n,
        "terminal_excess_ns": spent - target_ns * n,
        "worst_prefix_excess_ns": worst,
        "prefix_violation_fraction": excursions / n,
        "oracle_quality_gap_at_realized_spend": oracle_gap,
        "mean_abs_penalty_step": float(np.mean(np.abs(np.diff([baseline.penalty, *penalty_path]))))
        if penalty_path
        else None,
        "maximum_penalty": max(penalty_path, default=baseline.penalty),
        "upper_cap_hits": upper_hits,
        "abstained": abstained,
        "capped_attempts": truncated,
    }
