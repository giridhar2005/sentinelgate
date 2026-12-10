"""Registered bounds and group selection for the nonlinear study."""

from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Annotated, Literal

import numpy as np
from pydantic import Field

from research.routing.benefit_folds import ARTIFACTS
from research.routing.dataset import Digest, StrictRecord, file_sha256
from research.routing.representation_plan import REFERENCE

EVIDENCE = ARTIFACTS / "phase4br3"
PLAN = EVIDENCE / "plan.json"
LOCK = Path(__file__).with_name("requirements-nonlinear.txt")
THREAD_LIMITS = (
    "OMP_NUM_THREADS",
    "OPENBLAS_NUM_THREADS",
    "VECLIB_MAXIMUM_THREADS",
    "MKL_NUM_THREADS",
)
Family = Literal["polynomial", "exact", "histogram", "regression", "signed", "joint", "auxiliary"]
Objective = Literal["regression", "signed", "joint", "auxiliary"]
FAMILIES: tuple[Family, ...] = (
    "polynomial",
    "exact",
    "histogram",
    "regression",
    "signed",
    "joint",
    "auxiliary",
)
Positive = Annotated[float, Field(gt=0, le=10, allow_inf_nan=False)]


class Plan(StrictRecord):
    schema_version: Literal[1]
    reference_sha256: Digest
    seed: Annotated[int, Field(ge=0, le=2**32 - 1)]
    bootstrap_draws: Annotated[int, Field(ge=1, le=2000)]
    clip_standardized_features: Positive
    ridge_penalties: tuple[Positive, Positive]
    tree_depths: tuple[Literal[1], Literal[2]]
    tree_iterations: Annotated[int, Field(ge=1, le=64)]
    tree_learning_rate: Positive
    tree_min_samples_leaf: Annotated[int, Field(ge=2, le=100)]
    hist_max_bins: Annotated[int, Field(ge=2, le=64)]
    hist_l2: Positive
    neural_hidden_widths: tuple[Literal[8], Literal[16]]
    neural_weight_decay: Positive
    neural_batch_size: Annotated[int, Field(ge=32, le=256)]
    neural_learning_rate: Positive
    neural_max_epochs: Annotated[int, Field(ge=1, le=60)]
    neural_patience: Annotated[int, Field(ge=1, le=8)]
    neural_min_delta: Positive
    neural_stop_group_fraction: Annotated[float, Field(gt=0, lt=0.5)]
    auxiliary_weight: Positive
    learning_fractions: tuple[Positive, Positive, Positive]
    diagnostic_sample_per_outer: Annotated[int, Field(ge=1, le=16)]
    profile_concurrency: tuple[Literal[1], Literal[4], Literal[16]]
    profile_repetitions: Annotated[int, Field(ge=1, le=8)]
    minimum_gain: Positive
    latency_budget_ms: Positive
    stress_subjects: tuple[Literal["law"], Literal["physics"]]

    @classmethod
    def verified(cls) -> Plan:
        plan = cls.model_validate_json(PLAN.read_bytes())
        if plan.learning_fractions != (0.25, 0.5, 1.0):
            raise ValueError("Unexpected registered learning-curve fractions.")
        if file_sha256(REFERENCE) != plan.reference_sha256:
            raise ValueError("The frozen E0 reference digest changed.")
        return plan

    def configurations(self, family: Family) -> tuple[float, ...]:
        if family == "polynomial":
            return tuple(sorted(self.ridge_penalties, reverse=True))
        if family in ("exact", "histogram"):
            return self.tree_depths
        return self.neural_hidden_widths


def group_prefix(groups: np.ndarray, fraction: float, seed: int, purpose: str) -> np.ndarray:
    """Select a nested label-blind prefix, keeping all requests in each selected group."""
    unique, inverse = np.unique(groups, return_inverse=True)
    if groups.ndim != 1 or len(unique) < 2 or not 0 < fraction <= 1:
        raise ValueError("Group selection requires at least two groups and a valid fraction.")
    ranked = sorted(
        range(len(unique)),
        key=lambda i: hashlib.sha256(f"phase4br3:{seed}:{purpose}:{unique[i]}".encode()).digest(),
    )
    size = max(1, int(len(unique) * fraction))
    selected = np.zeros(len(unique), dtype=bool)
    selected[ranked[:size]] = True
    return selected[inverse]
