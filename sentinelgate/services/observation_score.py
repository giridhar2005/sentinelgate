"""CPU scorer for the frozen signed-benefit policy."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from numpy.typing import NDArray

from sentinelgate.services.observation_artifact import PRECISION, WIDTH, Artifact, Cutoff

Vector = NDArray[np.float64]


def _immutable(values: tuple[float, ...]) -> Vector:
    # A bytes-backed array cannot be switched back to writable.
    return np.frombuffer(np.asarray(values, dtype=PRECISION).tobytes(), dtype=PRECISION)


@dataclass(frozen=True, slots=True)
class SignedRidge:
    mean: Vector
    scale: Vector
    slopes: Vector
    intercept: float
    cutoff: Cutoff

    @classmethod
    def compile(cls, artifact: Artifact) -> SignedRidge:
        model = artifact.model
        return cls(
            _immutable(model.mean),
            _immutable(model.scale),
            _immutable(model.coefficients[1:]),
            model.coefficients[0],
            artifact.cutoffs[0],
        )

    def score(self, features: Vector) -> float:
        if features.shape != (WIDTH,) or not np.isfinite(features).all():
            raise ValueError("Invalid observation features.")
        standardized = (features - self.mean) / self.scale
        response = self.intercept + float((standardized[None, :] @ self.slopes)[0])
        if not np.isfinite(response):
            raise ValueError("Nonfinite observation score.")
        return max(-1.0, min(1.0, response))
