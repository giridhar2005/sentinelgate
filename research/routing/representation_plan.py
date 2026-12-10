"""Frozen representation configuration and label-blind cohort selection."""

from __future__ import annotations

import gzip
import hashlib
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

import numpy as np
from pydantic import Field

from research.routing.benefit_experiment import canonical
from research.routing.benefit_folds import ARTIFACTS, Fold, load_folds
from research.routing.dataset import Digest, Example, SourceManifest, StrictRecord, file_sha256
from research.routing.paired_math import observed_pairs
from research.routing.phase4ar import cohort
from research.routing.prepare import SOURCE

EVIDENCE = ARTIFACTS / "phase4br2"
HISTORICAL = ARTIFACTS / "phase4br1"
PLAN = EVIDENCE / "plan.json"
REFERENCE = EVIDENCE / "reference.json"


class RepresentationPlan(StrictRecord):
    schema_version: Literal[1]
    reference_sha256: Digest
    representation_schema: Literal["mcq-signed-representations-v1"]
    word_vocab: int = Field(ge=1, le=4096)
    char_vocab: int = Field(ge=1, le=4096)
    min_df: int = Field(ge=1)
    max_lexical_chars: int = Field(ge=1, le=4096)
    max_prompt_chars: int = Field(ge=1, le=16384)
    max_vocab_training_terms: int = Field(ge=1, le=500_000)
    max_sparse_nnz: int = Field(ge=1, le=8_000_000)
    signed_ridge_penalty: float = Field(gt=0, le=1)
    word_penalty_sensitivity: tuple[float, ...]
    dense_groups_per_outer: int = Field(ge=1, le=96)
    group_seed: int
    embedding_workers: int = Field(ge=1, le=4)
    embedding_batch_size: int = Field(ge=1, le=8)
    pca_components: int = Field(ge=1, le=32)
    bootstrap_draws: int = Field(ge=1, le=2000)
    permutation_draws: int = Field(ge=1, le=199)
    compute_sample_per_outer: int = Field(ge=1, le=16)
    stress_subjects: tuple[str, ...]
    full: tuple[str, ...]
    dense_subset: tuple[str, ...]


def registered() -> tuple[RepresentationPlan, dict[str, Any]]:
    plan = RepresentationPlan.model_validate_json(PLAN.read_bytes())
    if plan.reference_sha256 != file_sha256(REFERENCE):
        raise ValueError("Frozen representation reference has a mismatched checksum.")
    reference = json.loads(REFERENCE.read_bytes())
    for name, digest in reference["evidence_sha256"].items():
        if file_sha256(HISTORICAL / name) != digest:
            raise ValueError(f"Historical reference artifact changed: {name}.")
    compressed = (HISTORICAL / "models.json.gz").read_bytes()
    folds = json.loads(gzip.decompress(compressed))["outer_folds"]
    ridge = [fold["model_records"]["ridge"] for fold in folds]
    digest = hashlib.sha256(canonical(ridge).rstrip(b"\n")).hexdigest()
    if digest != reference["ridge_fold_parameters_sha256"]:
        raise ValueError("Frozen scaler, ridge parameters, or cost cutoffs changed.")
    return plan, reference


@dataclass(frozen=True)
class Study:
    rows: list[Example]
    groups: tuple[str, ...]
    folds: list[Fold]


def development(path: Path) -> Study:
    train, validation = cohort(path)
    rows, groups, folds = load_folds(train + validation)
    return Study(rows, tuple(groups), folds)


def group_subset(study: Study, seed: int, per_outer: int) -> Study:
    included: set[str] = set()
    for fold in study.folds:
        groups = {study.groups[i] for i in fold.outer}
        ranked = sorted(
            groups,
            key=lambda group: (
                hashlib.sha256(f"phase4br2-dense:{seed}:{group}".encode()).digest(),
                group,
            ),
        )
        included.update(ranked[:per_outer])

    positions = np.full(len(study.rows), -1, dtype=int)
    indices = [i for i, group in enumerate(study.groups) if group in included]
    positions[indices] = np.arange(len(indices))

    def remap(subset: np.ndarray) -> np.ndarray:
        nested = positions[subset]
        return nested[nested >= 0]

    folds = [
        Fold(
            fold.index,
            remap(fold.outer),
            remap(fold.calibration),
            tuple(remap(cell) for cell in fold.inner_validation),
        )
        for fold in study.folds
    ]
    if any(not len(cell) for f in folds for cell in (f.outer, f.calibration, *f.inner_validation)):
        raise ValueError("Label-blind dense selection left an empty study fold.")
    return Study([study.rows[i] for i in indices], tuple(study.groups[i] for i in indices), folds)


def outcomes(study: Study) -> tuple[np.ndarray, np.ndarray]:
    roles = SourceManifest.model_validate_json(SOURCE.read_bytes()).roles
    pairs, missing = observed_pairs(study.rows, roles)
    if any(missing.values()):
        raise ValueError("The representation comparison requires aligned complete outcomes.")
    return (
        np.asarray([pair.quality for pair in pairs], dtype=int),
        np.asarray([pair.cost_ns for pair in pairs], dtype=np.int64),
    )
