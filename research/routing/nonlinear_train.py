"""Training and validation isolated from the nonlinear artifact's inference path."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from research.routing.benefit_model import Design, ridge_coefficients, signed_labels, softmax
from research.routing.feature_signal import score_signal
from research.routing.logistic import sigmoid
from research.routing.nonlinear_model import (
    OUTPUTS,
    WIDTH,
    Artifact,
    Cut,
    Ensemble,
    Linear,
    Network,
    Scorer,
    Tree,
    activation,
    normalize,
    quadratic,
)
from research.routing.nonlinear_plan import Family, Objective, Plan, group_prefix


@dataclass(frozen=True)
class Fit:
    scorer: Scorer
    diagnostics: dict[str, object]


def initial_weights(width: int, output: int, rng: np.random.Generator) -> tuple[np.ndarray, ...]:
    first = np.sqrt(6 / (WIDTH + width))
    second = np.sqrt(6 / (width + output))
    return (
        rng.uniform(-first, first, (WIDTH, width)),
        np.zeros(width),
        rng.uniform(-second, second, (width, output)),
        np.zeros(output),
    )


def output_loss(
    objective: Objective, logits: np.ndarray, paired: np.ndarray, auxiliary_weight: float
) -> tuple[float, np.ndarray]:
    """Mean data loss and derivative w.r.t. each row of logits."""
    signed = paired[:, 1] - paired[:, 0]
    n = len(paired)
    if objective == "regression":
        error = logits - signed[:, None]
        return float(0.5 * np.mean(error**2)), error / n
    columns = 3 if objective == "signed" else 4
    targets = (signed + 1 if objective == "signed" else 2 * paired[:, 0] + paired[:, 1]).astype(int)
    p, log_p = softmax(logits[:, :columns])
    row = np.arange(n)
    loss = -float(log_p[row, targets].mean())
    p[row, targets] -= 1
    gradient = p / n
    if objective == "auxiliary":
        aux = logits[:, 4:]
        loss += auxiliary_weight * float(np.mean(np.logaddexp(0, np.where(paired == 1, -aux, aux))))
        gradient = np.column_stack((gradient, auxiliary_weight * (sigmoid(aux) - paired) / (2 * n)))
    return loss, gradient


def objective_gradient(
    x: np.ndarray,
    paired: np.ndarray,
    params: tuple[np.ndarray, ...],
    objective: Objective,
    l2: float,
    auxiliary_weight: float,
) -> tuple[float, tuple[np.ndarray, ...]]:
    hidden, logits = activation(x, params)
    loss, output_gradient = output_loss(objective, logits, paired, auxiliary_weight)
    w1, _, w2, _ = params
    delta = (output_gradient @ w2.T) * (1 - hidden**2)
    penalty = 0.5 * l2 * (np.sum(w1**2) + np.sum(w2**2))
    gradient = (
        x.T @ delta + l2 * w1,
        delta.sum(axis=0),
        hidden.T @ output_gradient + l2 * w2,
        output_gradient.sum(axis=0),
    )
    return float(loss + penalty), gradient


def optimize(
    x: np.ndarray,
    paired: np.ndarray,
    width: int,
    objective: Objective,
    plan: Plan,
    seed: int,
    epochs: int,
    validation: tuple[np.ndarray, np.ndarray] | None,
) -> tuple[tuple[np.ndarray, ...], int, list[dict[str, float]]]:
    rng = np.random.default_rng(seed)
    weights = initial_weights(width, OUTPUTS[objective], rng)
    first_moment = [np.zeros_like(w) for w in weights]
    second_moment = [np.zeros_like(w) for w in weights]
    curve: list[dict[str, float]] = []
    step = best_epoch = 0
    best = np.inf
    for epoch in range(1, epochs + 1):
        order = rng.permutation(len(x))
        for start in range(0, len(x), plan.neural_batch_size):
            idx = order[start : start + plan.neural_batch_size]
            _, gradients = objective_gradient(
                x[idx],
                paired[idx],
                weights,
                objective,
                plan.neural_weight_decay,
                plan.auxiliary_weight,
            )
            step += 1
            for weight, gradient, first, second in zip(
                weights, gradients, first_moment, second_moment, strict=True
            ):
                first *= 0.9
                first += 0.1 * gradient
                second *= 0.999
                second += 0.001 * gradient**2
                weight -= (
                    plan.neural_learning_rate
                    * (first / (1 - 0.9**step))
                    / (np.sqrt(second / (1 - 0.999**step)) + 1e-8)
                )
        fit_loss, _ = output_loss(
            objective, activation(x, weights)[1], paired, plan.auxiliary_weight
        )
        if not np.isfinite(fit_loss):
            raise ValueError("Neural training did not remain finite.")
        row = {"fit_data_loss": fit_loss}
        curve.append(row)
        if validation is not None:
            vx, vy = validation
            monitor, _ = output_loss(
                objective, activation(vx, weights)[1], vy, plan.auxiliary_weight
            )
            if not np.isfinite(monitor):
                raise ValueError("Neural early-stop loss did not remain finite.")
            row["stop_data_loss"] = monitor
            if monitor < best - plan.neural_min_delta:
                best, best_epoch = monitor, epoch
            if epoch - best_epoch >= plan.neural_patience:
                break
    return weights, best_epoch if validation is not None else epochs, curve


def fit_network(
    x: np.ndarray,
    paired: np.ndarray,
    groups: np.ndarray,
    width: int,
    objective: Objective,
    plan: Plan,
    seed: int,
) -> tuple[Network, dict[str, object]]:
    stop = group_prefix(groups, plan.neural_stop_group_fraction, seed, "early-stop")
    selection_design = Design.fit(x[~stop])
    selection = normalize(
        x, selection_design.mean, selection_design.scale, plan.clip_standardized_features
    )
    _, best_epoch, selection_curve = optimize(
        selection[~stop],
        paired[~stop],
        width,
        objective,
        plan,
        seed,
        plan.neural_max_epochs,
        (selection[stop], paired[stop]),
    )
    design = Design.fit(x)
    full = normalize(x, design.mean, design.scale, plan.clip_standardized_features)
    weights, _, refit_curve = optimize(full, paired, width, objective, plan, seed, best_epoch, None)
    w1, b1, w2, b2 = weights
    model = Network(
        kind="network",
        objective=objective,
        mean=tuple(design.mean),
        scale=tuple(design.scale),
        hidden_weights=tuple(map(tuple, w1)),
        hidden_bias=tuple(b1),
        head_weights=tuple(map(tuple, w2)),
        head_bias=tuple(b2),
    )
    return model, {
        "epochs": best_epoch,
        "stop_requests": int(stop.sum()),
        "stop_groups": len(set(groups[stop])),
        "selection_curve": selection_curve,
        "refit_curve": refit_curve,
    }


def pack_tree(
    feature: np.ndarray,
    threshold: np.ndarray,
    left: np.ndarray,
    right: np.ndarray,
    leaf: np.ndarray,
    value: np.ndarray,
) -> Tree:
    def visit(i: int) -> Tree:
        if leaf[i]:
            return ((float(value[i]),),)
        return ((int(feature[i]), float(threshold[i])), *visit(int(left[i])), *visit(int(right[i])))

    return visit(0)


def fit_ensemble(
    x: np.ndarray,
    y: np.ndarray,
    family: Family,
    depth: int,
    plan: Plan,
    seed: int,
) -> tuple[Ensemble, np.ndarray]:
    from sklearn.ensemble import GradientBoostingRegressor, HistGradientBoostingRegressor

    common = {
        "max_depth": depth,
        "min_samples_leaf": plan.tree_min_samples_leaf,
        "learning_rate": plan.tree_learning_rate,
        "random_state": seed,
        "loss": "squared_error",
    }
    if family == "exact":
        exact = GradientBoostingRegressor(n_estimators=plan.tree_iterations, **common).fit(x, y)
        intercept = float(exact.init_.constant_[0, 0])
        packed = []
        for estimator in exact.estimators_[:, 0]:
            t = estimator.tree_
            packed.append(
                pack_tree(
                    t.feature,
                    t.threshold,
                    t.children_left,
                    t.children_right,
                    t.children_left == -1,
                    plan.tree_learning_rate * t.value[:, 0, 0],
                )
            )
        return Ensemble(kind="exact", intercept=intercept, trees=tuple(packed)), exact.predict(x)
    hist = HistGradientBoostingRegressor(
        max_iter=plan.tree_iterations,
        max_bins=plan.hist_max_bins,
        l2_regularization=plan.hist_l2,
        early_stopping=False,
        **common,
    ).fit(x, y)
    # The pinned sklearn predictor exposes its numeric nodes here. Validate parity on every fit.
    intercept = float(hist._baseline_prediction[0, 0])
    packed = []
    for (predictor,) in hist._predictors:
        n = predictor.nodes
        if n["is_categorical"].any():
            raise ValueError("The numeric research scorer cannot export categorical splits.")
        packed.append(
            pack_tree(
                n["feature_idx"],
                n["num_threshold"],
                n["left"],
                n["right"],
                n["is_leaf"],
                n["value"],
            )
        )
    return Ensemble(kind="histogram", intercept=intercept, trees=tuple(packed)), hist.predict(x)


def fit_model(
    family: Family,
    setting: float,
    x: np.ndarray,
    paired: np.ndarray,
    groups: np.ndarray,
    plan: Plan,
    seed: int,
) -> Fit:
    if (
        x.shape != (len(groups), WIDTH)
        or len(x) != len(paired)
        or not len(x)
        or not np.isfinite(x).all()
    ):
        raise ValueError("Expected aligned finite training rows.")
    if setting not in plan.configurations(family):
        raise ValueError("Configuration is outside the registered search budget.")
    y = signed_labels(paired)
    exact_reference = None
    diagnostics: dict[str, object] = {}
    model: Linear | Network | Ensemble
    if family == "polynomial":
        design = Design.fit(x)
        basis = quadratic(normalize(x, design.mean, design.scale, plan.clip_standardized_features))
        coefficients = ridge_coefficients(basis, y, setting)
        model = Linear(
            kind="polynomial",
            mean=tuple(design.mean),
            scale=tuple(design.scale),
            coefficients=tuple(coefficients),
        )
    elif family == "exact" or family == "histogram":
        model, exact_reference = fit_ensemble(x, y, family, int(setting), plan, seed)
    else:
        model, diagnostics = fit_network(
            x, paired.astype(np.float64), groups, int(setting), family, plan, seed
        )
    scorer = Scorer.compile(
        Artifact(
            clip=plan.clip_standardized_features,
            model=model,
            cutoffs=(Cut(score=None, strong_at_tie=0.5),),
        )
    )
    if exact_reference is not None:
        gap = float(np.max(np.abs(exact_reference.clip(-1, 1) - scorer.predict(x)[0])))
        if gap > 2e-12:
            raise ValueError("Portable tree predictions exceeded the sklearn parity tolerance.")
        diagnostics["max_sklearn_fit_score_delta"] = gap
    diagnostics["fitted_score_signal"] = score_signal(paired, scorer.predict(x)[0])
    return Fit(scorer, diagnostics)
