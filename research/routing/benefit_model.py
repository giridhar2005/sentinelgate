"""Small paired-outcome models for the offline signed-benefit experiment."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

import numpy as np

from research.routing.logistic import fit, sigmoid

Family = Literal["ridge", "multinomial", "marginals", "subject", "ridge_subject", "intercept"]
FAMILIES: tuple[Family, ...] = (
    "ridge",
    "multinomial",
    "marginals",
    "subject",
    "ridge_subject",
    "intercept",
)


def signed_labels(paired: np.ndarray) -> np.ndarray:
    if paired.ndim != 2 or paired.shape[1] != 2 or not np.isin(paired, (0, 1)).all():
        raise ValueError("Expected an array of paired binary outcomes.")
    return paired[:, 1].astype(int) - paired[:, 0]


def probability_benefit(probability: np.ndarray) -> np.ndarray:
    if (
        probability.ndim != 2
        or probability.shape[1] != 3
        or not np.isfinite(probability).all()
        or np.any(probability < 0)
        or not np.allclose(probability.sum(axis=1), 1, atol=1e-12, rtol=0)
    ):
        raise ValueError("Expected normalized probabilities in [-1, 0, +1] class order.")
    return probability[:, 2] - probability[:, 0]


def marginal_benefit(probability: np.ndarray) -> np.ndarray:
    if (
        probability.ndim != 2
        or probability.shape[1] != 2
        or not np.isfinite(probability).all()
        or np.any((probability < 0) | (probability > 1))
    ):
        raise ValueError("Expected two finite correctness probabilities.")
    return probability[:, 1] - probability[:, 0]


def softmax(logits: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    if logits.ndim != 2 or not np.isfinite(logits).all():
        raise ValueError("Softmax requires a finite logit matrix.")
    with np.errstate(over="ignore"):
        shifted = np.maximum(logits - logits.max(axis=1, keepdims=True), -np.finfo(float).max)
    log_probability = shifted - np.log(np.exp(shifted).sum(axis=1, keepdims=True))
    return np.exp(log_probability), log_probability


def softmax_objective(
    flattened: np.ndarray, design: np.ndarray, target: np.ndarray, weight: np.ndarray, l2: float
) -> tuple[float, np.ndarray]:
    params = flattened.reshape(design.shape[1], 3)
    likelihood, log_likelihood = softmax(design @ params)
    weight = weight / weight.sum()
    loss = -np.sum(weight[:, None] * target * log_likelihood) + 0.5 * l2 * np.sum(params[1:] ** 2)
    gradient = design.T @ (weight[:, None] * (likelihood - target))
    gradient[1:] += l2 * params[1:]
    return float(loss), gradient.ravel()


def ridge_coefficients(design: np.ndarray, target: np.ndarray, l2: float) -> np.ndarray:
    center = design.mean(axis=0)
    x = design - center
    mean = target.mean()
    covariance = x.T @ x / len(x) + l2 * np.eye(x.shape[1])
    slopes = np.linalg.solve(covariance, x.T @ (target - mean) / len(x))
    return np.r_[mean - center @ slopes, slopes]


@dataclass(frozen=True)
class Design:
    mean: np.ndarray
    scale: np.ndarray
    levels: tuple[str, ...] = ()

    @classmethod
    def fit(cls, x: np.ndarray, levels: tuple[str, ...] = ()) -> Design:
        spread = x.std(axis=0)
        return cls(x.mean(axis=0), np.where(spread > 1e-12, spread, 1), levels)

    def apply(self, x: np.ndarray, subjects: np.ndarray) -> np.ndarray:
        base = (x - self.mean) / self.scale
        if self.levels:
            indicators = subjects[:, None] == np.asarray(self.levels)
            base = np.column_stack((base, indicators))
        return base


@dataclass(frozen=True)
class SubjectPrior:
    global_probability: np.ndarray
    levels: tuple[str, ...]
    estimates: np.ndarray

    @classmethod
    def fit(cls, subjects: np.ndarray, signed: np.ndarray, strength: float) -> SubjectPrior:
        if not len(signed) or len(subjects) != len(signed) or not np.isin(signed, (-1, 0, 1)).all():
            raise ValueError("Subject prior needs aligned signed labels.")
        if not np.isfinite(strength) or strength <= 0:
            raise ValueError("Subject prior needs positive shrinkage.")
        labels = signed.astype(int) + 1
        global_counts = np.bincount(labels, minlength=3) + 0.5
        base = global_counts / global_counts.sum()
        levels, index = np.unique(subjects, return_inverse=True)
        local = np.zeros((len(levels), 3))
        np.add.at(local, (index, labels), 1.0)
        estimates = (local + strength * base) / (local.sum(axis=1, keepdims=True) + strength)
        return cls(base, tuple(map(str, levels)), estimates)

    def predict(self, subjects: np.ndarray) -> np.ndarray:
        output = np.broadcast_to(self.global_probability, (len(subjects), 3)).copy()
        for level, estimate in zip(self.levels, self.estimates, strict=True):
            output[subjects == level] = estimate
        return output


@dataclass(frozen=True)
class Forecast:
    benefit: np.ndarray
    distribution: np.ndarray | None = None
    marginals: np.ndarray | None = None


@dataclass(frozen=True)
class BenefitModel:
    family: Family
    design: Design
    coefficients: np.ndarray
    iterations: tuple[int, ...]
    prior: SubjectPrior | None = None

    def predict(self, x: np.ndarray, subjects: np.ndarray) -> Forecast:
        if x.ndim != 2 or subjects.shape != (len(x),) or not np.isfinite(x).all():
            raise ValueError("Invalid prediction feature matrix.")
        if self.prior is not None:
            probabilities = self.prior.predict(subjects)
            return Forecast(probability_benefit(probabilities), distribution=probabilities)
        columns = x[:, :0] if self.family == "intercept" else x
        if columns.shape[1] != len(self.design.mean):
            raise ValueError("Unexpected feature width.")
        scaled = self.design.apply(columns, subjects)
        logits = self.coefficients[0] + scaled @ self.coefficients[1:]
        if self.family == "multinomial":
            probabilities, _ = softmax(logits)
            return Forecast(probability_benefit(probabilities), distribution=probabilities)
        if self.family == "marginals":
            marginals = sigmoid(logits)
            return Forecast(marginal_benefit(marginals), marginals=marginals)
        if not np.isfinite(logits).all():
            raise ValueError("Non-finite benefit prediction.")
        return Forecast(logits.clip(-1, 1))

    def record(self) -> dict[str, object]:
        return {
            "family": self.family,
            "mean": self.design.mean.tolist(),
            "scale": self.design.scale.tolist(),
            "subject_levels": self.design.levels,
            "coefficients_intercept_first": self.coefficients.tolist(),
            "iterations": self.iterations,
            "converged": True,
            "prior": (
                {
                    "global_probability": self.prior.global_probability.tolist(),
                    "subjects": self.prior.levels,
                    "subject_probabilities": self.prior.estimates.tolist(),
                }
                if self.prior
                else None
            ),
        }


def _fit_multinomial(x: np.ndarray, signed: np.ndarray, l2: float) -> tuple[np.ndarray, int]:
    from scipy.optimize import minimize

    # Half an observation per class at the centroid keeps absent-class
    # intercepts identifiable without weighting the real classes.
    features = np.vstack((x, np.zeros((3, x.shape[1]))))
    design = np.column_stack((np.ones(len(features)), features))
    target = np.eye(3)[np.r_[signed + 1, np.arange(3)]]
    weight = np.r_[np.ones(len(x)), np.full(3, 0.5)]
    result = minimize(
        softmax_objective,
        np.zeros(design.shape[1] * 3),
        args=(design, target, weight, l2),
        jac=True,
        method="L-BFGS-B",
        options={"maxiter": 300, "gtol": 1e-8, "ftol": 1e-13},
    )
    if not result.success or not np.isfinite(result.fun) or not np.isfinite(result.x).all():
        raise ArithmeticError(f"Multinomial optimization failed: {result.message}")
    params = result.x.reshape(design.shape[1], 3)
    return params - params.mean(axis=1, keepdims=True), int(result.nit)


def _fit_binary_pairs(
    x: np.ndarray, paired: np.ndarray, l2: float
) -> tuple[np.ndarray, tuple[int, ...]]:
    parameters = []
    iterations = []
    for labels in paired.T:
        if np.ptp(labels) == 0:
            probability = (labels.sum() + 0.5) / (len(labels) + 1)
            parameters.append(np.r_[np.log(probability / (1 - probability)), np.zeros(x.shape[1])])
            iterations.append(0)
        else:
            model = fit(x, labels, l2)
            parameters.append(np.r_[model.intercept, model.weights])
            iterations.append(model.iterations)
    return np.column_stack(parameters), tuple(iterations)


def fit_benefit(
    family: Family, x: np.ndarray, subjects: np.ndarray, paired: np.ndarray, penalty: float
) -> BenefitModel:
    signed = signed_labels(paired)
    if (
        family not in FAMILIES
        or not len(signed)
        or x.ndim != 2
        or len(x) != len(signed)
        or subjects.shape != (len(x),)
        or not np.isfinite(x).all()
        or not np.isfinite(penalty)
        or penalty <= 0
    ):
        raise ValueError("Benefit fitting needs finite aligned inputs and positive regularization.")
    if family in ("intercept", "subject"):
        x = x[:, :0]
    levels = tuple(map(str, np.unique(subjects))) if family == "ridge_subject" else ()
    scaling = Design.fit(x, levels)
    features = scaling.apply(x, subjects)
    if family == "subject":
        return BenefitModel(
            family, scaling, np.empty(0), (), SubjectPrior.fit(subjects, signed, penalty)
        )
    if family == "multinomial":
        coefficients, iterations = _fit_multinomial(features, signed, penalty)
        return BenefitModel(family, scaling, coefficients, (iterations,))
    if family == "marginals":
        # The binary solver uses the same training means and scales as Design.
        coefficients, binary_iterations = _fit_binary_pairs(x, paired, penalty)
        return BenefitModel(family, scaling, coefficients, binary_iterations)
    return BenefitModel(family, scaling, ridge_coefficients(features, signed, penalty), ())


@dataclass(frozen=True)
class AffineCalibration:
    intercept: float
    slope: float

    @classmethod
    def fit(cls, benefit: np.ndarray, signed: np.ndarray) -> AffineCalibration:
        if (
            benefit.ndim != 1
            or benefit.shape != signed.shape
            or not len(benefit)
            or not np.isfinite(benefit).all()
            or not np.isin(signed, (-1, 0, 1)).all()
        ):
            raise ValueError("Invalid benefit calibration inputs.")
        centered = benefit - benefit.mean()
        square = float(centered @ centered)
        slope = (
            max(0.0, float(centered @ (signed - signed.mean())) / square) if square > 1e-12 else 0.0
        )
        return cls(float(signed.mean() - slope * benefit.mean()), slope)

    def apply(self, benefit: np.ndarray) -> np.ndarray:
        return np.clip(self.intercept + self.slope * benefit, -1, 1)
