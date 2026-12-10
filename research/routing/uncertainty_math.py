"""Deterministic group partitioning, parameter covariance and conformal sets."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass

import numpy as np

from research.routing.benefit_model import Design
from research.routing.uncertainty_calibration import probabilities


def group_cells(indices: np.ndarray, groups: np.ndarray, seed: int) -> tuple[np.ndarray, ...]:
    ordered = sorted(
        set(groups[indices]),
        key=lambda group: hashlib.sha256(f"phase4br5:{seed}:rotation:{group}".encode()).digest(),
    )
    if len(ordered) < 3 or len(np.unique(indices)) != len(indices):
        raise ValueError("Disjoint calibration roles require at least three unique groups.")
    return tuple(indices[np.isin(groups[indices], ordered[i::3])] for i in range(3))


def group_keys(groups: np.ndarray, seed: int) -> list[str]:
    return sorted(
        set(groups), key=lambda g: hashlib.sha256(f"phase4br5:{seed}:small:{g}".encode()).digest()
    )


def split_quantile(values: np.ndarray, alpha_percent: int) -> float:
    values = np.asarray(values, dtype=float)
    if (
        values.ndim != 1
        or not len(values)
        or not 0 < alpha_percent < 100
        or (not np.isfinite(values).all() or (values < 0).any() or (values > 1).any())
    ):
        raise ValueError("Invalid bounded conformal scores or alpha.")
    rank = ((len(values) + 1) * (100 - alpha_percent) + 99) // 100
    if rank > len(values):
        return 1.0
    return float(np.partition(values, rank - 1)[rank - 1])


def group_maximum(values: np.ndarray, groups: np.ndarray) -> np.ndarray:
    if (
        values.shape != groups.shape
        or values.ndim != 1
        or not len(values)
        or not np.isfinite(values).all()
    ):
        raise ValueError("Expected aligned one-dimensional group scores.")
    unique, keys = np.unique(groups, return_inverse=True)
    maxima = np.full(len(unique), -np.inf)
    np.maximum.at(maxima, keys, values)
    return maxima


def nonconformity(p: np.ndarray, target: np.ndarray) -> np.ndarray:
    p = probabilities(p, 3)
    if target.shape != (len(p),) or not np.isin(target, (-1, 0, 1)).all():
        raise ValueError("Invalid signed conformal targets.")
    return 1 - p[np.arange(len(p)), target.astype(int) + 1]


def sets(p: np.ndarray, q: float) -> np.ndarray:
    if not 0 <= q <= 1:
        raise ValueError("Invalid conformal threshold.")
    return (1 - probabilities(p, 3)) <= q


def design_columns(x: np.ndarray, mean: np.ndarray, scale: np.ndarray) -> np.ndarray:
    return np.column_stack((np.ones(len(x)), (x - mean) / scale))


def sd_of_mean(z: np.ndarray, covariance: np.ndarray) -> np.ndarray:
    variance = np.sum((z @ covariance) * z, axis=1)
    if not np.isfinite(variance).all() or (variance < -1e-10).any():
        raise ValueError("Invalid predictive variance.")
    return np.sqrt(variance.clip(0))


def posterior_covariance(
    z: np.ndarray, target: np.ndarray, beta: np.ndarray, penalty: float
) -> tuple[np.ndarray, float]:
    residual = float(np.mean((target - z @ beta) ** 2))
    regularization = np.diag(np.r_[0.0, np.full(z.shape[1] - 1, len(z) * penalty)])
    inverse = np.linalg.solve(z.T @ z + regularization, np.eye(z.shape[1]))
    return residual * (inverse + inverse.T) / 2, residual


def bootstrap_covariance(
    z: np.ndarray,
    target: np.ndarray,
    groups: np.ndarray,
    penalty: float,
    draws: int,
    seed: int,
) -> np.ndarray:
    names, labels = np.unique(groups, return_inverse=True)
    if len(names) < 2 or len(z) != len(target) or len(z) != len(groups) or not 2 <= draws <= 64:
        raise ValueError("Group bootstrap needs bounded draws and at least two groups.")
    reg = np.diag(np.r_[0.0, np.full(z.shape[1] - 1, penalty)])
    rng = np.random.default_rng(seed)
    beta = []
    for _ in range(draws):
        weights = np.bincount(rng.integers(len(names), size=len(names)), minlength=len(names))[
            labels
        ]
        weighted = z.T * weights
        beta.append(np.linalg.solve(weighted @ z + weights.sum() * reg, weighted @ target))
    return np.cov(np.asarray(beta), rowvar=False)


@dataclass(frozen=True)
class OOD:
    mean: np.ndarray
    scale: np.ndarray
    inverse: np.ndarray
    low: np.ndarray
    high: np.ndarray
    distance: float

    @classmethod
    def fit(cls, x: np.ndarray, regularization: float, quantile: float, tail: float) -> OOD:
        d = Design.fit(x)
        z = (x - d.mean) / d.scale
        cov = z.T @ z / len(x) + regularization * np.eye(x.shape[1])
        inverse = np.linalg.solve(cov, np.eye(x.shape[1]))
        low, high = np.quantile(x, [tail, 1 - tail], axis=0)
        distance = float(np.quantile(np.sum((z @ inverse) * z, axis=1), quantile))
        return cls(d.mean, d.scale, inverse, low, high, distance)

    def score(self, x: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        z = (x - self.mean) / self.scale
        return np.sum((z @ self.inverse) * z, axis=1), ((x < self.low) | (x > self.high)).sum(
            axis=1
        )
