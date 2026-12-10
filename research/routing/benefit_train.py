"""Fit inner cross-validated benefit models without access to outer outcomes."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from time import perf_counter

import numpy as np

from research.routing.benefit_model import (
    AffineCalibration,
    BenefitModel,
    Family,
    Forecast,
    fit_benefit,
    signed_labels,
)
from research.routing.benefit_policy import Cutoff, budget_cutoffs


@dataclass(frozen=True)
class Predictors:
    features: np.ndarray
    subjects: np.ndarray

    def subset(self, indices: np.ndarray) -> Predictors:
        return Predictors(self.features[indices], self.subjects[indices])


@dataclass(frozen=True)
class Labeled:
    predictors: Predictors
    paired_quality: np.ndarray


@dataclass(frozen=True)
class InnerFold:
    labeled: Labeled
    inner_cells: tuple[np.ndarray, ...]  # indices local to these development rows
    costs: np.ndarray


@dataclass(frozen=True)
class FitResult:
    model: BenefitModel
    calibration: AffineCalibration
    cutoffs: tuple[Cutoff, ...]
    selected: float
    inner_scores: tuple[tuple[float, float], ...]
    optimizer_iterations: tuple[tuple[float, tuple[tuple[int, ...], ...]], ...]
    fit_wall_s: float

    def predict(self, inputs: Predictors) -> tuple[Forecast, np.ndarray, np.ndarray]:
        forecast = self.model.predict(inputs.features, inputs.subjects)
        calibrated = self.calibration.apply(forecast.benefit)
        actions = np.column_stack(
            [cutoff.strong_probability(forecast.benefit) for cutoff in self.cutoffs]
        )
        return forecast, calibrated, actions

    def record(self) -> dict[str, object]:
        return {
            **self.model.record(),
            "selected_penalty": self.selected,
            "inner_oof_mse_by_penalty": self.inner_scores,
            "inner_optimizer_iterations_by_penalty": self.optimizer_iterations,
            "calibration": asdict(self.calibration),
            "cutoffs": [asdict(cutoff) for cutoff in self.cutoffs],
        }


def fit_nested(
    family: Family,
    penalties: tuple[float, ...],
    inner: InnerFold,
    calibration: Labeled,
    cheap_shares: tuple[float, ...],
) -> FitResult:
    """Tune on the three inner cells and reserve calibration for diagnostics."""
    start = perf_counter()
    labels = inner.labeled.paired_quality
    x = inner.labeled.predictors
    n = len(labels)
    combined = np.concatenate(inner.inner_cells)
    if len(inner.inner_cells) != 3 or not np.array_equal(np.sort(combined), np.arange(n)):
        raise ValueError("Inner folds must partition exactly the fit pool.")
    target = signed_labels(labels)
    best: tuple[float, float, np.ndarray] | None = None
    scores = []
    all_iterations = []
    for penalty in penalties:
        oof = np.empty(n)
        iterations = []
        for validation in inner.inner_cells:
            selection = np.ones(n, dtype=bool)
            selection[validation] = False
            model = fit_benefit(
                family, x.features[selection], x.subjects[selection], labels[selection], penalty
            )
            iterations.append(model.iterations)
            oof[validation] = model.predict(x.features[validation], x.subjects[validation]).benefit
        error = float(np.mean((oof - target) ** 2))
        scores.append((penalty, error))
        all_iterations.append((penalty, tuple(iterations)))
        result = (error, -penalty, oof)
        if best is None or result[:2] < best[:2]:
            best = result
    if best is None:
        raise ValueError("No hyperparameter values were registered.")
    selected = -best[1]
    model = fit_benefit(family, x.features, x.subjects, labels, selected)
    if np.ptp(model.predict(x.features, x.subjects).benefit) == 0:
        # Between-fold intercept fluctuation does not create request-level information.
        cutoffs = tuple(Cutoff(None, 1 - share) for share in cheap_shares)
    else:
        cutoffs = budget_cutoffs(best[2], inner.costs, cheap_shares)
    cal = calibration.predictors
    predicted = model.predict(cal.features, cal.subjects).benefit
    affine = AffineCalibration.fit(predicted, signed_labels(calibration.paired_quality))
    return FitResult(
        model,
        affine,
        cutoffs,
        selected,
        tuple(scores),
        tuple(all_iterations),
        perf_counter() - start,
    )
