"""Descriptive pre-decision signal, fit-free on the development partitions."""

from __future__ import annotations

import numpy as np

from research.routing.calibration import quality_diagnostics
from research.routing.features import ENGINEERED_FIELDS


def correlation(a: np.ndarray, b: np.ndarray) -> float | None:
    if not len(a) or not np.ptp(a) or not np.ptp(b):
        return None
    return float(np.corrcoef(a, b)[0, 1])


def information_bits(bins: np.ndarray, labels: np.ndarray) -> float:
    """Empirical mutual information in bits for a fixed discrete partition."""
    _, x = np.unique(bins, return_inverse=True)
    _, y = np.unique(labels, return_inverse=True)
    table = np.zeros((int(np.max(x)) + 1, int(np.max(y)) + 1))
    np.add.at(table, (x, y), 1)
    table /= len(x)
    independent = table.sum(axis=1, keepdims=True) * table.sum(axis=0, keepdims=True)
    common = table > 0
    return float(np.sum(table[common] * np.log2(table[common] / independent[common])))


def score_signal(quality: np.ndarray, scores: np.ndarray) -> dict[str, float | None]:
    difference = quality[:, 1] - quality[:, 0]
    discordant = difference != 0
    # The common scaling does not alter sorting or tie handling for rank metrics.
    scores = (scores - scores.min()) / max(1e-15, float(np.ptp(scores)))
    positive = quality_diagnostics((difference == 1).astype(int), scores)
    direction = (
        quality_diagnostics((difference[discordant] == 1).astype(int), scores[discordant])
        if discordant.any()
        else None
    )
    return {
        "strong_only_prevalence": float((difference == 1).mean()),
        "strong_only_average_precision": positive["auprc_average_precision"],
        "strong_only_auroc": positive["auroc"],
        "direction_auroc_on_disagreements": direction["auroc"] if direction else None,
    }


def distribution(
    train: np.ndarray,
    validation: np.ndarray,
    quality: np.ndarray,
    train_subjects: np.ndarray,
    validation_subjects: np.ndarray,
) -> dict[str, object]:
    targets = {
        "cheap_pass": quality[:, 0],
        "strong_pass": quality[:, 1],
        "net_benefit": quality[:, 1] - quality[:, 0],
    }
    fields = {}
    for index, name in enumerate(ENGINEERED_FIELDS):
        train_column, valid_column = train[:, index], validation[:, index]
        interior = np.unique(np.quantile(train_column, [0.2, 0.4, 0.6, 0.8]))
        bins = np.searchsorted(interior, valid_column, side="right")
        deviation = float(np.std(train_column))
        shift = {}
        for subject in np.unique(validation_subjects):
            other = train_column[train_subjects != subject]
            local = valid_column[validation_subjects == subject]
            spread = float(other.std()) if len(other) else 0
            shift[subject] = float((local.mean() - other.mean()) / spread) if spread else None
        fields[name] = {
            "train_quantiles_05_50_95": np.quantile(train_column, [0.05, 0.5, 0.95]).tolist(),
            "validation_quantiles_05_50_95": np.quantile(valid_column, [0.05, 0.5, 0.95]).tolist(),
            "standardized_train_validation_mean_shift": (
                float((valid_column.mean() - train_column.mean()) / deviation)
                if deviation
                else None
            ),
            "validation_information_bits": {
                label: information_bits(bins, y) for label, y in targets.items()
            },
            "validation_pearson": {
                label: correlation(valid_column, y) for label, y in targets.items()
            },
            "validation_subject_pearson_with_benefit": {
                str(subject): correlation(
                    valid_column[validation_subjects == subject],
                    targets["net_benefit"][validation_subjects == subject],
                )
                for subject in np.unique(validation_subjects)
            },
            "validation_subject_standardized_shift_vs_other_training_subjects": shift,
        }

    redundancy = []
    for i, field in enumerate(ENGINEERED_FIELDS):
        for j, other in enumerate(ENGINEERED_FIELDS[:i]):
            value = correlation(train[:, i], train[:, j])
            if value is not None and abs(value) >= 0.6:
                redundancy.append({"field": field, "other": other, "train_pearson": value})
    _, key, counts = np.unique(validation, axis=0, return_inverse=True, return_counts=True)
    ambiguous = 0
    for k in np.flatnonzero(counts > 1):
        if np.ptp(targets["net_benefit"][key == k]) > 0:
            ambiguous += int(counts[k])
    buffer = train - train.mean(axis=0)
    standardized = buffer / np.where(train.std(axis=0) > 0, train.std(axis=0), 1)
    return {
        "features": fields,
        "train_feature_pairs_abs_pearson_at_least_0_6": redundancy,
        "train_standardized_matrix_rank": int(np.linalg.matrix_rank(standardized)),
        "validation_rows_in_repeated_feature_vectors": int(counts[counts > 1].sum()),
        "validation_rows_in_ties_with_disagreeing_benefit": ambiguous,
    }
