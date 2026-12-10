"""Signed ridge with centered sparse products and nested cost-policy fitting."""

from __future__ import annotations

import hashlib
from dataclasses import asdict, dataclass
from time import perf_counter, perf_counter_ns
from typing import Any

import numpy as np
from scipy import sparse
from scipy.sparse.linalg import LinearOperator, cg

from research.routing.benefit_model import AffineCalibration, ridge_coefficients
from research.routing.benefit_policy import Cutoff, budget_cutoffs
from research.routing.features import RoutingPrompt, engineered
from research.routing.representation_plan import RepresentationPlan
from research.routing.representations import (
    Channel,
    Encoding,
    Matrix,
    Raw,
    check_prompt,
    design,
    lexical,
    structure,
)


@dataclass(frozen=True)
class Ridge:
    coefficients: np.ndarray
    iterations: int

    def score(self, x: Matrix) -> np.ndarray:
        values = x @ self.coefficients[1:] + self.coefficients[0]
        if not np.isfinite(values).all():
            raise ValueError("Nonfinite signed-benefit prediction.")
        return np.asarray(values).clip(-1, 1)


def fit_ridge(x: Matrix, delta: np.ndarray, penalty: float) -> Ridge:
    if (
        x.ndim != 2
        or not len(delta)
        or x.shape[0] != len(delta)
        or delta.ndim != 1
        or not np.isin(delta, (-1, 0, 1)).all()
        or not np.isfinite(penalty)
        or penalty <= 0
    ):
        raise ValueError("Ridge requires aligned signed labels and positive regularization.")
    if isinstance(x, np.ndarray):
        if not np.isfinite(x).all():
            raise ValueError("Nonfinite dense design.")
        return Ridge(ridge_coefficients(x, delta, penalty), 0)
    if not sparse.isspmatrix_csr(x) or not np.isfinite(x.data).all():
        raise ValueError("Ridge requires a finite dense or CSR feature matrix.")
    n, d = x.shape
    if not d:
        return Ridge(np.array([delta.mean()]), 0)
    rhs = x.T @ (delta - delta.mean()) / n

    def matvec(weights: np.ndarray) -> np.ndarray:
        fitted = x @ weights
        return np.asarray(x.T @ (fitted - fitted.mean()) / n + penalty * weights)

    iterations = 0

    def count_iteration(_: np.ndarray) -> None:
        nonlocal iterations
        iterations += 1

    operator = LinearOperator((d, d), matvec=matvec, dtype=float)
    coefficients, status = cg(
        operator, rhs, rtol=1e-9, atol=1e-12, maxiter=300, callback=count_iteration
    )
    if status != 0 or not np.isfinite(coefficients).all():
        raise ArithmeticError(f"Sparse signed ridge did not converge: {status}.")
    intercept = delta.mean() - np.asarray(x.mean(axis=0)).ravel() @ coefficients
    return Ridge(np.r_[intercept, coefficients], iterations)


def encode_request(
    name: str,
    prompt: RoutingPrompt,
    feature_fit: Encoding,
    plan: RepresentationPlan,
    dense_vector: np.ndarray | None = None,
) -> Matrix:
    """Transform one request with an already fitted, frozen training transform."""
    check_prompt(prompt, plan.max_prompt_chars)
    blocks: dict[str, Matrix] = {}
    if name in ("engineered", "structural", "lex_struct", "hybrid"):
        base = engineered(prompt)
        if name == "engineered":
            blocks["engineered"] = feature_fit.base.apply(base[None, :], np.array([""]))
        else:
            ready = feature_fit.structure_scale.apply(
                structure(prompt, base)[None, :], np.array([""])
            )
            blocks["structural"] = ready * np.sqrt(12 / ready.shape[1])
    if name.startswith("word") or name in ("char", "lex_struct", "hybrid"):
        channels: tuple[Channel, ...] = (
            ("word", "char")
            if name in ("lex_struct", "hybrid")
            else ("char",)
            if name == "char"
            else ("word",)
        )
        terms = lexical(prompt, plan.max_lexical_chars, channels)
        for channel in channels:
            transformer = feature_fit.word if channel == "word" else feature_fit.char
            blocks[channel] = transformer.encode([terms[channel]])[0]
    if name in ("dense", "dense_pca", "dense_neighborhood", "hybrid"):
        if dense_vector is None:
            raise ValueError("Dense representation needs a pinned embedding.")
        if name == "dense_pca" and feature_fit.reduced is not None:
            blocks["dense_pca"] = feature_fit.reduced.apply(dense_vector[None, :])
        elif name != "dense_neighborhood" and feature_fit.dense is not None:
            blocks["dense"] = feature_fit.dense.apply(dense_vector[None, :])
        else:
            blocks.update(feature_fit.dense_blocks(dense_vector[None, :], np.array([""])))
    return design(name, blocks, plan.max_sparse_nnz)


def matrix_profile(x: Matrix) -> dict[str, int | float]:
    if isinstance(x, np.ndarray):
        count = int(np.count_nonzero(x))
        memory = x.nbytes
        energy = np.mean(x**2, axis=0)
    else:
        count = x.nnz
        memory = x.data.nbytes + x.indices.nbytes + x.indptr.nbytes
        energy = np.asarray(x.power(2).mean(axis=0)).ravel()
    squared = float(energy @ energy)
    return {
        "rows": x.shape[0],
        "width": x.shape[1],
        "nnz": count,
        "materialized_bytes": memory,
        "density": count / max(1, x.shape[0] * x.shape[1]),
        "coordinate_energy_participation": float(energy.sum() ** 2 / squared) if squared else 0.0,
    }


def penalty(name: str, plan: RepresentationPlan) -> float:
    if name.startswith("word_l2_"):
        value = float(name.removeprefix("word_l2_"))
        if value not in plan.word_penalty_sensitivity:
            raise ValueError("Unregistered word penalty sensitivity.")
        return value
    return plan.signed_ridge_penalty


def elapsed_ms(start: int) -> float:
    return (perf_counter_ns() - start) / 1e6


def profile_queries(
    name: str,
    fitted: Ridge,
    encoded: Encoding,
    raw: Raw,
    prompts: list[RoutingPrompt],
    held: np.ndarray,
    plan: RepresentationPlan,
    cutoff: Cutoff,
) -> dict[str, Any]:
    sample = held[
        np.linspace(0, len(held) - 1, min(plan.compute_sample_per_outer, len(held)), dtype=int)
    ]
    feature_ms = []
    score_ms = []
    padded_difference = []
    action_changes = []
    for i in sample:
        vector = raw.dense[i] if raw.dense is not None else None
        start = perf_counter_ns()
        features = encode_request(name, prompts[i], encoded, plan, vector)
        feature_ms.append(elapsed_ms(start))
        start = perf_counter_ns()
        score = fitted.score(features)
        action = cutoff.strong_probability(score)
        score_ms.append(elapsed_ms(start))
        if name in ("engineered", "structural", "word", "char", "lex_struct"):
            original = prompts[i]
            padded = RoutingPrompt(
                "\n" + original.question + "\n  ",
                tuple("\n" + item + "\n  " for item in original.options),
            )
            transformed = encode_request(name, padded, encoded, plan)
            revised = fitted.score(transformed)
            padded_difference.append(float(abs(score[0] - revised[0])))
            action_changes.append(int(cutoff.strong_probability(revised)[0] != action[0]))
    return {
        "samples": len(sample),
        "feature_ms": feature_ms,
        "score_and_cutoff_ms": score_ms,
        "feature_plus_score_excludes_online_encoder_ms": (
            np.asarray(feature_ms) + score_ms
        ).tolist(),
        "safe_boundary_padding_abs_score_delta": padded_difference,
        "safe_boundary_padding_changed_probability": action_changes,
    }


def nested_fit(
    raw: Raw,
    prompts: list[RoutingPrompt],
    cells: tuple[np.ndarray, ...],
    calibration: np.ndarray,
    outer: np.ndarray,
    delta_fit: np.ndarray,
    cost_fit: np.ndarray,
    delta_calibration: np.ndarray,
    names: tuple[str, ...],
    plan: RepresentationPlan,
    shares: tuple[float, ...],
) -> tuple[dict[str, Any], dict[str, Any]]:
    fit = np.concatenate(cells)
    if (
        len(cells) != 3
        or len(set(fit)) != len(fit)
        or np.intersect1d(fit, np.r_[calibration, outer]).size
        or np.intersect1d(calibration, outer).size
        or len({raw.groups[i] for i in fit} & {raw.groups[i] for i in np.r_[calibration, outer]})
        or len({raw.groups[i] for i in calibration} & {raw.groups[i] for i in outer})
        or len({raw.groups[i] for i in fit})
        != sum(len({raw.groups[i] for i in cell}) for cell in cells)
        or len(delta_fit) != len(fit)
        or len(cost_fit) != len(fit)
    ):
        raise ValueError(
            "Overlapping fitting, calibration or evaluation groups in nested representation study."
        )
    cursor = np.r_[0, np.cumsum(list(map(len, cells)))]
    oof = {name: np.empty(len(fit)) for name in names}
    measurements: dict[str, dict[str, Any]] = {
        name: {"inner_fits_wall_s": [], "inner_iterations": []} for name in names
    }
    shared = []
    for i, cell in enumerate(cells):
        local = np.ones(len(fit), dtype=bool)
        local[cursor[i] : cursor[i + 1]] = False
        train = fit[local]
        start = perf_counter()
        encoding = Encoding.fit(raw, train, plan)
        blocks, _ = encoding.blocks(raw, np.r_[train, cell])
        shared.append(perf_counter() - start)
        for name in names:
            t0 = perf_counter()
            matrix = design(name, blocks, plan.max_sparse_nnz)
            model = fit_ridge(matrix[: len(train)], delta_fit[local], penalty(name, plan))
            measurements[name]["inner_fits_wall_s"].append(perf_counter() - t0)
            measurements[name]["inner_iterations"].append(model.iterations)
            oof[name][cursor[i] : cursor[i + 1]] = model.score(matrix[len(train) :])

    start = perf_counter()
    encoding = Encoding.fit(raw, fit, plan)
    blocks, diagnostics = encoding.blocks(raw, np.r_[fit, calibration, outer])
    shared.append(perf_counter() - start)
    output = {}
    anchor = shares.index(0.25)
    for name in names:
        t0 = perf_counter()
        matrix = design(name, blocks, plan.max_sparse_nnz)
        fit_matrix = matrix[: len(fit)]
        model = fit_ridge(fit_matrix, delta_fit, penalty(name, plan))
        elapsed = perf_counter() - t0
        cal_end = len(fit) + len(calibration)
        scores = model.score(matrix[cal_end:])
        calibrator = AffineCalibration.fit(
            model.score(matrix[len(fit) : cal_end]), delta_calibration
        )
        boundary = (
            budget_cutoffs(oof[name], cost_fit, shares)
            if np.ptp(model.score(fit_matrix))
            else tuple(Cutoff(None, 1 - share) for share in shares)
        )
        actions = np.column_stack([threshold.strong_probability(scores) for threshold in boundary])
        quantiles = np.unique(np.quantile(oof[name], [1 / 3, 2 / 3]))
        output[name] = {
            "benefit": scores.tolist(),
            "calibrated": calibrator.apply(scores).tolist(),
            "strong_probability": actions.tolist(),
            "inner_score_edges": quantiles.tolist(),
            "cutoffs": [asdict(cutoff) for cutoff in boundary],
            "calibration": asdict(calibrator),
            "coefficient_float64_sha256": hashlib.sha256(
                model.coefficients.astype("<f8", copy=False).tobytes()
            ).hexdigest(),
            "penalty": penalty(name, plan),
            "matrix": matrix_profile(fit_matrix),
            "final_iterations": model.iterations,
            "pca_retained_train_energy": (
                encoding.reduced.retained_energy
                if name == "dense_pca" and encoding.reduced is not None
                else None
            ),
        }
        measurements[name].update(final_fit_wall_s=elapsed)
        if not name.startswith("word_l2"):
            measurements[name].update(
                profile_queries(name, model, encoding, raw, prompts, outer, plan, boundary[anchor])
            )
    return output, {
        "shared_transform_s_by_stage": shared,
        "models": measurements,
        "outer_lexical_novelty": {
            key: val[-len(outer) :].tolist() for key, val in diagnostics.items()
        },
    }
