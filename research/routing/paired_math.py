"""Exact paired replay arithmetic and request-group uncertainty."""

from __future__ import annotations

from collections.abc import Sequence
from typing import NamedTuple

import numpy as np

from research.routing.dataset import Example, Roles


class Pair(NamedTuple):
    row: Example
    quality: tuple[int, int]  # cheap, strong
    input_tokens: tuple[int, int]
    output_tokens: tuple[int, int]
    cost_ns: tuple[int, int]


def observed_pairs(rows: Sequence[Example], roles: Roles) -> tuple[list[Pair], dict[str, int]]:
    missing = {"cheap_only": 0, "strong_only": 0, "neither": 0}
    pairs = []
    for row in rows:
        cheap = row.outcomes.get(roles.cheap)
        strong = row.outcomes.get(roles.strong)
        if cheap is None and strong is None:
            missing["neither"] += 1
        elif cheap is None:
            missing["strong_only"] += 1
        elif strong is None:
            missing["cheap_only"] += 1
        else:
            pairs.append(
                Pair(
                    row,
                    (cheap.score, strong.score),
                    (cheap.estimated_input_tokens, strong.estimated_input_tokens),
                    (cheap.estimated_output_tokens, strong.estimated_output_tokens),
                    (cheap.estimated_cost_ns, strong.estimated_cost_ns),
                )
            )
    return pairs, missing


def oracle_frontier(quality: np.ndarray, cost: np.ndarray) -> tuple[int, list[int]]:
    """Minimum total integer cost for each attainable lower bound on accepted answers."""
    if (
        quality.ndim != 2
        or quality.shape[1] != 2
        or not len(quality)
        or cost.shape != quality.shape
        or not np.isin(quality, (0, 1)).all()
        or cost.dtype.kind not in "iu"
        or np.any(cost < 0)
    ):
        raise ValueError("Oracle needs nonempty paired binary outcomes and integer costs.")
    cheaper = (cost[:, 0] < cost[:, 1]) | (
        (cost[:, 0] == cost[:, 1]) & (quality[:, 0] >= quality[:, 1])
    )
    row = np.arange(len(quality))
    base = (~cheaper).astype(int)
    accepted = quality[row, base]
    unit_cost = cost[row, base]
    can_upgrade = quality[row, 1 - base] > accepted
    extra = sorted(
        int(other) - int(initial)
        for other, initial in zip(
            cost[row, 1 - base][can_upgrade], unit_cost[can_upgrade], strict=True
        )
    )
    minimum = [sum(map(int, unit_cost))]
    for increment in extra:
        minimum.append(minimum[-1] + increment)
    return sum(map(int, accepted)), minimum


def expected_mixture(
    values: np.ndarray, cheap_probability: float | np.ndarray
) -> tuple[np.ndarray, float]:
    """Per-row expectation and seed-only standard deviation of the mean."""
    probability = np.asarray(cheap_probability, dtype=float)
    if (
        not np.isfinite(probability).all()
        or np.any((probability < 0) | (probability > 1))
        or values.ndim != 2
        or values.shape[1] != 2
        or not len(values)
        or not np.isfinite(values).all()
        or probability.shape not in ((), (len(values),))
    ):
        raise ValueError("Expected finite paired values and valid cheap-model probabilities.")
    contrast = values[:, 0].astype(float) - values[:, 1]
    mean = values[:, 1] + probability * contrast
    variance = np.sum(probability * (1 - probability) * contrast**2) / len(values) ** 2
    return mean, float(np.sqrt(variance))


def grouped_mean_draws(
    groups: Sequence[str], values: np.ndarray, *, seed: int, draws: int = 2000
) -> np.ndarray:
    """Resample whole groups and recompute the request-weighted estimator."""
    if (
        values.ndim not in (1, 2)
        or len(groups) != len(values)
        or not groups
        or draws < 1
        or not np.isfinite(values).all()
    ):
        raise ValueError("Group bootstrap requires aligned finite observations.")
    group_order = {name: i for i, name in enumerate(sorted(set(groups)))}
    keys = np.fromiter((group_order[g] for g in groups), dtype=int, count=len(groups))
    counts = np.bincount(keys)
    columns = values.reshape(len(values), -1)
    totals = np.column_stack([np.bincount(keys, weights=column) for column in columns.T])
    generator = np.random.default_rng(seed)
    output = np.empty((draws, columns.shape[1]))
    # Bound the number of intermediate indices even for large cohorts.
    batch_size = max(1, min(128, 100_000 // len(counts)))
    for start in range(0, draws, batch_size):
        stop = min(draws, start + batch_size)
        take = generator.integers(len(counts), size=(stop - start, len(counts)))
        output[start:stop] = totals[take].sum(axis=1) / counts[take].sum(axis=1, keepdims=True)
    return output[:, 0] if values.ndim == 1 else output


def paired_interval(groups: Sequence[str], difference: np.ndarray, *, seed: int) -> list[float]:
    return np.quantile(grouped_mean_draws(groups, difference, seed=seed), [0.025, 0.975]).tolist()
