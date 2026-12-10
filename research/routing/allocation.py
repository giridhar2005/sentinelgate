"""Bounded two-action allocation and sequential budget mechanics for research."""

from __future__ import annotations

import math
from dataclasses import dataclass
from enum import IntEnum

import numpy as np

NS_PER_UNIT = 1_000_000  # nanodollars/request per USD/1,000 requests
MAX_MONEY = 10**18


class Action(IntEnum):
    CHEAP = 0
    STRONG = 1


def _money(value: int) -> None:
    if type(value) is not int or not 0 <= value <= MAX_MONEY:
        raise ValueError("Expected bounded nonnegative integer nanodollars.")


def utility(
    quality: float,
    cost: float,
    resource: float,
    tail: float,
    *,
    spend_weight: float,
    quality_weight: float,
    resource_weight: float,
    tail_weight: float,
) -> float:
    weights = (spend_weight, quality_weight, resource_weight, tail_weight)
    if not all(math.isfinite(x) and x >= 0 for x in (*weights, cost, resource)):
        raise ValueError("Costs, resources and dual multipliers must be finite and nonnegative.")
    if not 0 <= tail <= 1 or not 0 <= quality <= 1:
        raise ValueError("Expected probabilities for quality and tail exceedance.")
    value = (
        (1 + quality_weight) * quality
        - spend_weight * cost
        - resource_weight * resource
        - tail_weight * tail
    )
    if not math.isfinite(value):
        raise ValueError("Nonfinite Lagrangian utility.")
    return value


@dataclass(frozen=True)
class Dual:
    penalty: float
    upgrade_at_tie: float = 0.0

    def __post_init__(self) -> None:
        if not math.isfinite(self.penalty) or self.penalty < 0 or not 0 <= self.upgrade_at_tie <= 1:
            raise ValueError("Invalid dual multiplier or tie probability.")

    def probability(self, benefit: float, cheap: float, strong: float) -> float:
        """Strong probability with a common lottery over expensive boundary upgrades."""
        diff = strong - cheap
        if diff == 0:
            return float(benefit > 0)
        base = float(diff < 0)
        gain = -benefit if base else benefit
        if gain <= 0:
            return base
        if self.penalty == 0:
            return 1 - base
        ratio = gain / abs(diff)
        probability = self.upgrade_at_tie if ratio == self.penalty else float(ratio > self.penalty)
        return (1 - probability) if base else probability

    def choose(
        self,
        benefit: float,
        cost: tuple[float | None, float | None],
        draw: float,
        eligible: tuple[bool, bool] = (True, True),
    ) -> Action | None:
        """Choose among admitted actions. Absent estimates use the eligible deterministic fallback."""
        if not 0 <= draw < 1:
            raise ValueError("Expected a uniform draw in [0,1).")
        if not eligible[0]:
            return Action.STRONG if eligible[1] else None
        cheap, strong = cost
        if (
            not eligible[1]
            or cheap is None
            or strong is None
            or not math.isfinite(benefit)
            or not math.isfinite(cheap)
            or not math.isfinite(strong)
            or min(cheap, strong) < 0
        ):
            return Action.CHEAP
        return Action.STRONG if draw < self.probability(benefit, cheap, strong) else Action.CHEAP


def strong_probabilities(dual: Dual, benefit: np.ndarray, costs: np.ndarray) -> np.ndarray:
    diff = costs[:, 1] - costs[:, 0]
    base = diff < 0
    positive = np.where(base, -benefit, benefit)
    ratio = np.divide(positive, np.abs(diff), out=np.zeros_like(benefit), where=diff != 0)
    if dual.penalty == 0:
        upgrade = (positive > 0).astype(float)
    else:
        upgrade = np.where(ratio == dual.penalty, dual.upgrade_at_tie, ratio > dual.penalty)
    return np.where(diff == 0, benefit > 0, np.where(base, 1 - upgrade, upgrade))


@dataclass(frozen=True)
class Fractional:
    dual: Dual | None
    strong: np.ndarray | None
    spend: float | None
    minimum_spend: float


def fractional(benefit: np.ndarray, costs: np.ndarray, budget: float) -> Fractional:
    """Maximize predicted signed gain under a total expected spend ceiling."""
    benefit = np.asarray(benefit, dtype=float)
    costs = np.asarray(costs, dtype=float)
    if (
        benefit.ndim != 1
        or not 0 < len(benefit) <= 100_000
        or costs.shape != (len(benefit), 2)
        or not np.isfinite(benefit).all()
        or (np.abs(benefit) > 1).any()
        or not np.isfinite(costs).all()
        or (costs < 0).any()
        or (costs > 1e9).any()
        or not math.isfinite(budget)
        or budget < 0
    ):
        raise ValueError("Invalid bounded fractional problem.")
    minimum = math.fsum(costs.min(axis=1))
    if budget < minimum:
        return Fractional(None, None, None, minimum)
    diff = costs[:, 1] - costs[:, 0]
    gain = np.where(diff < 0, -benefit, benefit)
    upgrades = (diff != 0) & (gain > 0)
    price = np.abs(diff[upgrades])
    with np.errstate(over="raise"):
        ratios = gain[upgrades] / price
    room = budget - minimum
    dual = Dual(0)
    if len(price) and room < math.fsum(price):
        order = np.argsort(-ratios, kind="stable")
        ordered = ratios[order]
        blocks = np.r_[0, np.flatnonzero(ordered[1:] != ordered[:-1]) + 1]
        block_costs = np.add.reduceat(price[order], blocks)
        cumulative = np.cumsum(block_costs)
        crossing = min(int(np.searchsorted(cumulative, room, side="right")), len(blocks) - 1)
        before = float(cumulative[crossing - 1]) if crossing else 0.0
        take = min(max((room - before) / block_costs[crossing], 0.0), 1.0)
        dual = Dual(float(ordered[blocks[crossing]]), float(take))
    strong = strong_probabilities(dual, benefit, costs)
    spend = math.fsum(costs[:, 0] * (1 - strong) + costs[:, 1] * strong)
    if spend > budget + max(1e-10, 1e-12 * budget):
        raise ArithmeticError("Computed fractional spending exceeded budget.")
    return Fractional(dual, strong, spend, minimum)


def knapsack(items: tuple[tuple[int, int], ...], capacity: int) -> int:
    """Exact 0/1 gain with integer weights, O(nB) time and O(B) memory."""
    _money(capacity)
    if (capacity + 1) * max(1, len(items)) > 2_000_000:
        raise ValueError("Knapsack exceeds the verification work limit.")
    table = [0] * (capacity + 1)
    for weight, gain in items:
        _money(weight)
        if type(gain) is not int:
            raise ValueError("Knapsack gains must be integers.")
        for remaining in range(capacity, weight - 1, -1):
            table[remaining] = max(table[remaining], table[remaining - weight] + gain)
    return table[capacity]


def nondominated(values: np.ndarray) -> np.ndarray:
    """Keep nondominated rows in a finite objective matrix where smaller is better."""
    if values.ndim != 2 or values.shape[0] > 256 or not np.isfinite(values).all():
        raise ValueError("Expected a finite bounded objective matrix.")
    return np.asarray(
        [
            not np.any(np.all(values <= row, axis=1) & np.any(values < row, axis=1))
            for row in values
        ],
        dtype=bool,
    )


@dataclass
class Ledger:
    """Exact single-in-flight research reservation ledger."""

    ceiling: int
    spent: int = 0
    held: int | None = None

    def __post_init__(self) -> None:
        _money(self.ceiling)
        if self.spent != 0 or self.held is not None:
            raise ValueError("A new ledger starts empty.")

    def admits(self, quote: int | None) -> bool:
        if quote is None:
            return False
        _money(quote)
        return self.held is None and quote <= self.ceiling - self.spent

    def reserve(self, quote: int) -> None:
        if not self.admits(quote):
            raise ValueError("The quote cannot be reserved.")
        self.held = quote

    def settle(self, charge: int) -> None:
        _money(charge)
        if self.held is None or charge > self.held:
            raise ValueError("Settlement must be covered by a reservation.")
        self.spent += charge
        self.held = None


@dataclass
class Controller:
    penalty: float
    target_ns: int
    horizon: int
    eta: float
    pacing: bool
    cap: float
    spent: int = 0
    step: int = 0

    def __post_init__(self) -> None:
        _money(self.target_ns)
        if not 1 <= self.horizon <= 100_000 or not 0 <= self.eta <= 4 or not 0 < self.cap <= 64:
            raise ValueError("Invalid horizon or controller settings.")
        if not 0 <= self.penalty <= self.cap or self.spent or self.step:
            raise ValueError("Invalid starting controller state.")

    def observe(self, charge_ns: int) -> None:
        _money(charge_ns)
        if self.step >= self.horizon or self.spent + charge_ns > MAX_MONEY:
            raise ValueError("Controller horizon or money limit exceeded.")
        target = self.target_ns
        if self.pacing:
            remaining = self.target_ns * self.horizon - self.spent
            target = min(2 * self.target_ns, max(0, remaining // (self.horizon - self.step)))
        self.penalty = min(
            self.cap, max(0.0, self.penalty + self.eta * ((charge_ns - target) / NS_PER_UNIT))
        )
        self.spent += charge_ns
        self.step += 1
