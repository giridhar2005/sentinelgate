"""Binary calibration diagnostics used by the held-out routing study."""

from __future__ import annotations

import numpy as np

from research.routing.logistic import log_loss, sigmoid


def calibrated(logits: np.ndarray, slope: float, intercept: float) -> np.ndarray:
    return sigmoid(slope * logits + intercept)


def quality_diagnostics(labels: np.ndarray, probability: np.ndarray) -> dict:
    if (
        probability.shape != labels.shape
        or labels.ndim != 1
        or not len(labels)
        or not np.isfinite(probability).all()
        or np.any((probability < 0) | (probability > 1))
        or not np.isin(labels, (0, 1)).all()
    ):
        raise ValueError("Expected aligned binary outcomes and finite probabilities.")
    bins = np.minimum((probability * 10).astype(int), 9)
    reliability = []
    ece = 0.0
    for i in range(10):
        present = bins == i
        count = int(present.sum())
        forecast = float(probability[present].mean()) if count else None
        observed = float(labels[present].mean()) if count else None
        if forecast is not None and observed is not None:
            ece += count / len(labels) * abs(forecast - observed)
        reliability.append(
            {
                "low": i / 10,
                "high": (i + 1) / 10,
                "count": count,
                "predicted": forecast,
                "observed": observed,
            }
        )

    ranked = np.argsort(-probability, kind="stable")
    scores = probability[ranked]
    ends = np.r_[np.flatnonzero(scores[:-1] != scores[1:]), len(scores) - 1]
    tp = np.cumsum(labels[ranked])[ends]
    support = ends + 1
    positives = int(labels.sum())
    negatives = len(labels) - positives
    recall = tp / positives if positives else None
    precision = tp / support
    auc = (
        float(np.trapezoid(np.r_[0, recall], np.r_[0, (support - tp) / negatives]))
        if recall is not None and negatives
        else None
    )
    average_precision = (
        float(np.sum(np.diff(np.r_[0, recall]) * precision)) if recall is not None else None
    )
    accepted = probability >= 0.5
    true_accepted = int(labels[accepted].sum())
    return {
        "brier": float(np.mean((probability - labels) ** 2)),
        "log_loss": log_loss(labels, probability),
        "ece": ece,
        "auroc": auc,
        "auprc_average_precision": average_precision,
        "precision_at_half": true_accepted / int(accepted.sum()) if accepted.any() else None,
        "recall_at_half": true_accepted / positives if positives else None,
        "reliability": reliability,
        "risk_coverage": [
            {"coverage": float(count / len(labels)), "risk": float((count - good) / count)}
            for count, good in zip(support, tp, strict=True)
        ],
    }
