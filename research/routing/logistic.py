"""Transparent, deterministic L2 logistic regression with a damped Newton solver."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np


def sigmoid(values: np.ndarray) -> np.ndarray:
    return np.exp(-np.logaddexp(0.0, -values))


def log_loss(labels: np.ndarray, predictions: np.ndarray) -> float:
    bounded = np.clip(predictions, 1e-12, 1.0 - 1e-12)
    return float(np.mean(-labels * np.log(bounded) - (1 - labels) * np.log1p(-bounded)))


@dataclass(frozen=True)
class LogisticFit:
    mean: np.ndarray
    scale: np.ndarray
    weights: np.ndarray
    intercept: float
    iterations: int

    def logits(self, features: np.ndarray) -> np.ndarray:
        return ((features - self.mean) / self.scale) @ self.weights + self.intercept

    def probability(self, features: np.ndarray) -> np.ndarray:
        return sigmoid(self.logits(features))


def fit(features: np.ndarray, labels: np.ndarray, regularization: float) -> LogisticFit:
    if (
        features.ndim != 2
        or labels.shape != (len(features),)
        or not np.isfinite(features).all()
        or set(np.unique(labels)) != {0, 1}
        or not np.isfinite(regularization)
        or regularization <= 0
    ):
        raise ValueError("Logistic fitting requires finite features, both classes and positive L2.")
    mean = features.mean(axis=0)
    deviation = features.std(axis=0)
    scale = np.where(deviation > 1e-12, deviation, 1.0)
    x = np.column_stack((np.ones(len(features)), (features - mean) / scale))
    coef = np.zeros(x.shape[1], dtype=np.float64)
    penalty = np.full(len(coef), regularization)
    penalty[0] = 0.0
    n = len(features)

    def objective(weights: np.ndarray) -> float:
        logits = x @ weights
        return float(
            np.mean(np.logaddexp(0, logits) - labels * logits) + 0.5 * (penalty * weights) @ weights
        )

    for iteration in range(1, 41):
        p = sigmoid(x @ coef)
        gradient = x.T @ (p - labels) / n + penalty * coef
        if np.max(np.abs(gradient)) <= 1e-7:
            return LogisticFit(mean, scale, coef[1:], float(coef[0]), iteration)
        variance = p * (1 - p)
        hessian = (x.T * variance) @ x / n + np.diag(penalty)
        step = np.linalg.solve(hessian, gradient)
        old = objective(coef)
        rate = 1.0
        for _ in range(25):
            candidate = coef - rate * step
            if objective(candidate) <= old - 1e-4 * rate * float(gradient @ step):
                coef = candidate
                break
            rate *= 0.5
        else:
            raise ArithmeticError("Logistic line search failed.")
    raise ArithmeticError("Logistic optimizer did not converge.")
