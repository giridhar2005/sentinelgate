"""Coherent paired probability maps and separate signed-moment calibration."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from research.routing.benefit_model import signed_labels, softmax
from research.routing.logistic import LogisticFit, fit

EPS = 1e-15


def joint_class(paired: np.ndarray) -> np.ndarray:
    signed_labels(paired)
    return (2 * paired[:, 0] + paired[:, 1]).astype(int)


def probabilities(p: np.ndarray, classes: int) -> np.ndarray:
    p = np.asarray(p, dtype=float)
    if (
        p.ndim != 2
        or p.shape[1] != classes
        or not len(p)
        or not np.isfinite(p).all()
        or (p < 0).any()
        or (p > 1).any()
        or not np.allclose(p.sum(axis=1), 1, rtol=0, atol=1e-12)
    ):
        raise ValueError("Expected normalized finite categorical probabilities.")
    return p


def signed_distribution(joint: np.ndarray) -> np.ndarray:
    p = probabilities(joint, 4)
    return np.column_stack((p[:, 2], p[:, 0] + p[:, 3], p[:, 1]))


def marginals(joint: np.ndarray) -> np.ndarray:
    p = probabilities(joint, 4)
    return np.column_stack((p[:, 2] + p[:, 3], p[:, 1] + p[:, 3]))


def conditional_sd(p: np.ndarray) -> np.ndarray:
    sign = signed_distribution(p)
    var = sign[:, 0] + sign[:, 2] - (sign[:, 2] - sign[:, 0]) ** 2
    return np.sqrt(var.clip(0))


@dataclass(frozen=True)
class Isotonic:
    knots: np.ndarray
    levels: np.ndarray

    @classmethod
    def fit(cls, score: np.ndarray, target: np.ndarray) -> Isotonic:
        if (
            score.ndim != 1
            or score.shape != target.shape
            or not len(score)
            or (not np.isfinite(score).all() or not np.isin(target, (-1, 0, 1)).all())
        ):
            raise ValueError("Invalid signed isotonic fit data.")
        knots, group = np.unique(score, return_inverse=True)
        weights = np.bincount(group)
        total = np.bincount(group, weights=target)
        stack: list[tuple[int, float, int]] = []
        for n, (b, s) in enumerate(zip(weights, total, strict=True)):
            stack.append((n, float(s), int(b)))
            while len(stack) >= 2:
                pos, current, cw = stack[-1]
                prev, old, ow = stack[-2]
                if old * cw <= current * ow:
                    break
                stack[-2:] = [(prev, old + current, ow + cw)]
        levels = np.empty(len(knots))
        for (left, sum_y, count), right in zip(
            stack, [i for i, _, _ in stack[1:]] + [len(knots)], strict=True
        ):
            levels[left:right] = sum_y / count
        return cls(knots, levels)

    def apply(self, score: np.ndarray) -> np.ndarray:
        return np.interp(score, self.knots, self.levels)


def proper_losses(p: np.ndarray, classes: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    if p.ndim != 2 or not 2 <= p.shape[1] <= 4:
        raise ValueError("Expected a binary, signed or joint probability matrix.")
    p = probabilities(p, p.shape[1])
    if (
        classes.shape != (len(p),)
        or classes.dtype.kind not in "iu"
        or not np.isin(classes, range(p.shape[1])).all()
    ):
        raise ValueError("Invalid class label array.")
    true = p[np.arange(len(p)), classes]
    residual = p - np.eye(p.shape[1])[classes]
    return -np.log(true.clip(EPS, 1)), np.sum(residual**2, axis=1)


def factor_probabilities(a: np.ndarray, b: np.ndarray, g: np.ndarray) -> np.ndarray:
    if a.shape != b.shape or b.shape != g.shape or a.ndim != 1:
        raise ValueError("Invalid factor probabilities.")
    components = np.column_stack((a, b, g))
    if not np.isfinite(components).all() or (components < 0).any() or (components > 1).any():
        raise ValueError("Invalid factor probabilities.")
    return np.column_stack(((1 - a) * (1 - g), a * b, a * (1 - b), (1 - a) * g))


def fit_factorized(
    features: np.ndarray, paired: np.ndarray, penalty: float
) -> tuple[LogisticFit, ...]:
    signed = signed_labels(paired)
    differ = signed != 0

    def binary(x: np.ndarray, y: np.ndarray) -> LogisticFit:
        if len(np.unique(y)) < 2:
            p = (float(y.sum()) + 0.5) / (len(y) + 1)
            return LogisticFit(
                np.zeros(x.shape[1]),
                np.ones(x.shape[1]),
                np.zeros(x.shape[1]),
                float(np.log(p / (1 - p))),
                0,
            )
        return fit(x, y, penalty)

    return (
        binary(features, differ.astype(int)),
        binary(features[differ], (signed[differ] > 0).astype(int)),
        binary(features[~differ], paired[~differ, 0]),
    )


def apply_factorized(models: tuple[LogisticFit, ...], features: np.ndarray) -> np.ndarray:
    a, b, g = (model.probability(features) for model in models)
    return factor_probabilities(a, b, g)


def temperature_map(joint: np.ndarray, temperature: float) -> np.ndarray:
    if not np.isfinite(temperature) or temperature <= 0:
        raise ValueError("Temperature must be positive and finite.")
    p = probabilities(joint, 4)
    return softmax(np.log(p.clip(EPS, 1)) / temperature)[0]


def fit_temperature(joint: np.ndarray, labels: np.ndarray, candidates: tuple[float, ...]) -> float:
    def loss(temp: float) -> float:
        return float(proper_losses(temperature_map(joint, temp), labels)[0].mean())

    return min(candidates, key=lambda temp: (loss(temp), abs(temp - 1), temp))


def bias_loss(
    bias: np.ndarray, logits: np.ndarray, labels: np.ndarray, penalty: float
) -> tuple[float, np.ndarray]:
    p, log_p = softmax(logits + bias)
    rows = np.arange(len(labels))
    loss = -log_p[rows, labels].mean() + 0.5 * penalty * (bias @ bias)
    p[rows, labels] -= 1
    return float(loss), p.mean(axis=0) + penalty * bias


def fit_bias(p: np.ndarray, labels: np.ndarray, penalty: float) -> np.ndarray:
    from scipy.optimize import minimize

    logits = np.log(probabilities(p, 4).clip(EPS, 1))
    proper_losses(p, labels)
    answer = minimize(
        bias_loss,
        np.zeros(4),
        args=(logits, labels, penalty),
        jac=True,
        method="L-BFGS-B",
        options={"maxiter": 100, "gtol": 1e-9, "ftol": 1e-13},
    )
    if not answer.success or not np.isfinite(answer.x).all():
        raise ArithmeticError("Class-bias calibration did not converge.")
    return np.asarray(answer.x)


def apply_bias(p: np.ndarray, bias: np.ndarray) -> np.ndarray:
    return softmax(np.log(probabilities(p, 4).clip(EPS, 1)) + bias)[0]


def logit(p: np.ndarray) -> np.ndarray:
    bounded = p.clip(EPS, 1 - EPS)
    return np.log(bounded) - np.log1p(-bounded)


def fast_temperature(p: np.ndarray, temperature: float) -> np.ndarray:
    """Single validated scorer output; use the same softmax map as batch inference."""
    logits = np.log(p.clip(EPS, 1)) / temperature
    shifted = logits - np.max(logits)
    return np.exp(shifted - np.log(np.exp(shifted).sum()))
