"""Freeze policy using development partitions, then evaluate the immutable plan."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

import numpy as np

from research.routing.baselines import paired, policies, replay, stable_draw
from research.routing.calibration import calibrated, quality_diagnostics
from research.routing.dataset import Example, Roles, SourceManifest, file_sha256
from research.routing.features import SCHEMA, feature_width, matrices
from research.routing.logistic import LogisticFit, fit, log_loss, sigmoid
from research.routing.prepare import SOURCE
from research.routing.train import (
    PINNED,
    choose_groups,
    load_split,
    read_prompts,
    training_targets,
    validate_prepared,
)

ARTIFACT = Path(__file__).parent / "artifacts" / "mmlu-prox-en-v1" / "primary" / "weights.json"
THRESHOLDS = tuple(i / 50 for i in range(51))
BOOTSTRAP_REPLICATES = 2_000


def predictors() -> dict[str, LogisticFit]:
    raw = json.loads(ARTIFACT.read_text())
    if raw["feature_schema"] != SCHEMA or raw["dataset_manifest_sha256"] != file_sha256(PINNED):
        raise ValueError(
            "Training artifact does not match the registered feature and data contracts."
        )
    models = {}
    for model, weights in raw["models"]["engineered"].items():
        mean, scale, coefficients = (
            np.asarray(weights[key], dtype=np.float64) for key in ("mean", "scale", "weights")
        )
        if (
            any(
                arr.shape != (feature_width("engineered"),) or not np.isfinite(arr).all()
                for arr in (mean, scale, coefficients)
            )
            or np.any(scale <= 0)
            or not np.isfinite(weights["intercept"])
        ):
            raise ValueError("Invalid numerical model parameters.")
        models[model] = LogisticFit(
            mean, scale, coefficients, weights["intercept"], weights["iterations"]
        )
    return models


def logits(
    rows: list[Example], models: dict[str, LogisticFit]
) -> tuple[np.ndarray, dict[str, np.ndarray]]:
    features = matrices(read_prompts(rows), ("engineered",))["engineered"]
    return features, {model: fit.logits(features) for model, fit in models.items()}


def pick(
    probabilities: dict[str, np.ndarray],
    ordered: list[str],
    threshold: float,
    strong: str,
    *,
    abstain: bool = False,
) -> tuple[list[str | None], int]:
    decisions = []
    overrides = 0
    for values in zip(*(probabilities[model] for model in ordered), strict=True):
        chosen = next(
            (
                model
                for model, confidence in zip(ordered, values, strict=True)
                if confidence >= threshold
            ),
            None,
        )
        if chosen is None and not abstain:
            chosen = strong
            overrides += 1
        decisions.append(chosen)
    return decisions, overrides


def curve(rows, probabilities, ordered, strong):
    points = []
    for threshold in THRESHOLDS:
        decisions, overrides = pick(probabilities, ordered, threshold, strong)
        strict, _ = pick(probabilities, ordered, threshold, strong, abstain=True)
        point = replay(rows, decisions)
        points.append(
            {
                **point,
                "threshold": threshold,
                "escalation_rate": overrides / len(rows),
                "unmet_probability_floor_rate": replay(rows, strict)["abstention_rate"],
            }
        )
    return points


def freeze(dataset: Path) -> dict[str, Any]:
    manifest = validate_prepared(dataset)
    source = SourceManifest.model_validate_json(SOURCE.read_bytes())
    roles = source.roles
    models = predictors()
    train, validation, calibration = (
        paired(load_split(dataset, manifest, name), roles)
        for name in ("train", "validation", "calibration")
    )
    groups = [{row.group_id for row in rows} for rows in (train, validation, calibration)]
    if sum(map(len, groups)) != len(set.union(*groups)):
        raise ValueError("Development groups cross partitions.")
    x_valid, validation_logits = logits(validation, models)
    _, calibration_logits = logits(calibration, models)

    maps = {}
    variants: dict[str, dict[str, np.ndarray]] = {"raw": {}, "calibrated": {}}
    for model in models:
        _, labels = training_targets(calibration, model)
        fitted = fit(calibration_logits[model][:, None], labels, 1e-6)
        slope = float(fitted.weights[0] / fitted.scale[0])
        intercept = float(fitted.intercept - slope * fitted.mean[0])
        maps[model] = {"slope": slope, "intercept": intercept}
        variants["raw"][model] = sigmoid(validation_logits[model])
        variants["calibrated"][model] = calibrated(validation_logits[model], **maps[model])

    cheap = replay(validation, [roles.cheap] * len(validation))
    strong = replay(validation, [roles.strong] * len(validation))
    q_strong = strong["quality"]
    floor = max(q_strong - 0.02, q_strong * 0.97)
    costs = {
        model: replay(train, [model] * len(train))["estimated_cost_usd_per_request"]
        for model in models
    }
    ordered = sorted(costs, key=lambda model: (costs[model], model))
    frontiers = {
        name: curve(validation, values, ordered, roles.strong) for name, values in variants.items()
    }
    selected = {
        name: min(
            (point for point in points if point["quality"] >= floor),
            key=lambda point: (
                point["estimated_cost_usd_per_request"],
                -point["quality"],
                point["escalation_rate"],
                point["threshold"],
            ),
        )
        for name, points in frontiers.items()
    }
    margin = strong["estimated_cost_usd_per_request"] - cheap["estimated_cost_usd_per_request"]
    if margin <= 0:
        raise ValueError("The price scenario does not support the registered cheap/strong roles.")
    mixture = float(
        np.clip(
            (
                strong["estimated_cost_usd_per_request"]
                - selected["calibrated"]["estimated_cost_usd_per_request"]
            )
            / margin,
            0,
            1,
        )
    )

    full_x, _ = logits(train, models)
    learning_curves = []
    for fraction in (0.25, 0.5, 1.0):
        sized = choose_groups(train, int(len(groups[0]) * fraction), source.partition.seed)
        ids = {row.request_id for row in sized}
        mask = np.array([row.request_id in ids for row in train])
        losses = {}
        for model in models:
            _, y_train = training_targets(train, model)
            _, y_valid = training_targets(validation, model)
            l2 = json.loads(ARTIFACT.read_text())["models"]["engineered"][model]["regularization"]
            fitted = fit(full_x[mask], y_train[mask], l2)
            losses[model] = log_loss(y_valid, fitted.probability(x_valid))
        learning_curves.append(
            {"group_fraction": fraction, "train_rows": len(sized), "validation_log_loss": losses}
        )

    return {
        "schema_version": 1,
        "weights_sha256": file_sha256(ARTIFACT),
        "dataset_manifest_sha256": file_sha256(PINNED),
        "feature_schema": SCHEMA,
        "roles": roles.model_dump(),
        "seed": source.partition.seed,
        "calibrators": maps,
        "calibration_rows": len(calibration),
        "validation_rows": len(validation),
        "expected_cost_order": ordered,
        "training_expected_cost_usd": costs,
        "validation_quality_floor": floor,
        "threshold_grid": list(THRESHOLDS),
        "calibration_method": "platt_l2_1e-6",
        "operating_points": selected,
        "matched_cost_mixture_cheap_share": mixture,
        "validation_frontiers": frontiers,
        "learning_curve": learning_curves,
    }


def outcomes(rows: list[Example], decisions: list[str | None]) -> tuple[np.ndarray, np.ndarray]:
    labels, costs = [], []
    for row, model in zip(rows, decisions, strict=True):
        observation = row.outcomes.get(model) if model is not None else None
        if model is not None and observation is None:
            raise ValueError("Missing outcome in complete-case analysis.")
        labels.append(observation.score if observation else 0)
        costs.append(observation.estimated_cost_ns / 1e9 if observation else 0)
    return np.asarray(labels), np.asarray(costs)


def intervals(rows, decisions, comparator, *, seed, repetitions=BOOTSTRAP_REPLICATES, tail=0.05):
    a, c_a = outcomes(rows, decisions)
    b, c_b = outcomes(rows, comparator)
    ordered_groups = {group: i for i, group in enumerate(sorted({row.group_id for row in rows}))}
    aggregate = np.zeros((len(ordered_groups), 5))
    np.add.at(
        aggregate,
        [ordered_groups[row.group_id] for row in rows],
        np.column_stack((np.ones(len(rows)), a, b, c_a, c_b)),
    )
    random = np.random.default_rng(seed)
    totals = np.empty((repetitions, 5))
    for start in range(0, repetitions, 128):
        stop = min(start + 128, repetitions)
        draws = random.integers(len(aggregate), size=(stop - start, len(aggregate)))
        totals[start:stop] = aggregate[draws].sum(axis=1)
    n, qa, qb, ca, cb = totals.T
    results = {
        "quality_difference": (qa - qb) / n,
        "quality_retention": np.divide(qa, qb, out=np.full_like(qa, np.nan), where=qb > 0),
        "cost_difference_usd": (ca - cb) / n,
        "cost_ratio": np.divide(ca, cb, out=np.full_like(ca, np.nan), where=cb > 0),
    }
    intervals = {}
    for name, samples in results.items():
        finite = samples[np.isfinite(samples)]
        intervals[name] = {
            "two_sided_95": np.quantile(finite, [0.025, 0.975]).tolist() if len(finite) else None,
            "one_sided_lower": float(np.quantile(finite, tail)) if len(finite) else None,
            "one_sided_upper": float(np.quantile(finite, 1 - tail)) if len(finite) else None,
            "finite_replicates": len(finite),
        }
    return intervals


def evaluate(dataset: Path, plan: dict[str, Any]) -> dict[str, Any]:
    if (
        plan["weights_sha256"] != file_sha256(ARTIFACT)
        or plan["dataset_manifest_sha256"] != file_sha256(PINNED)
        or plan["feature_schema"] != SCHEMA
    ):
        raise ValueError("Frozen plan does not match the training artifact or corpus.")
    manifest = validate_prepared(dataset)
    roles = Roles.model_validate(plan["roles"])
    models = predictors()
    results = {}
    for name in ("test", "shift"):
        all_rows = load_split(dataset, manifest, name)
        rows = paired(all_rows, roles)
        _, pre = logits(rows, models)
        variants = {
            "raw": {model: sigmoid(values) for model, values in pre.items()},
            "calibrated": {
                model: calibrated(values, **plan["calibrators"][model])
                for model, values in pre.items()
            },
        }
        choices = policies(
            rows,
            roles,
            seed=plan["seed"],
            mixture_cheap_share=plan["matched_cost_mixture_cheap_share"],
        )
        choices["fixed_25"] = [
            roles.cheap if stable_draw(plan["seed"], row.request_id) < 0.25 else roles.strong
            for row in rows
        ]
        observed = {policy: replay(rows, action) for policy, action in choices.items()}
        diagnostics = {}
        frontiers = {}
        for variant, probabilities in variants.items():
            act, overrides = pick(
                probabilities,
                plan["expected_cost_order"],
                plan["operating_points"][variant]["threshold"],
                roles.strong,
            )
            choices[variant] = act
            observed[variant] = {**replay(rows, act), "escalation_rate": overrides / len(rows)}
            diagnostics[variant] = {
                model: quality_diagnostics(training_targets(rows, model)[1], values)
                for model, values in probabilities.items()
            }
            frontiers[variant] = curve(
                rows, probabilities, plan["expected_cost_order"], roles.strong
            )

        comparisons = {
            reference: intervals(rows, choices["calibrated"], choices[reference], seed=plan["seed"])
            for reference in ("always_strong", "mixture", "fixed_25", "heuristic")
        }
        subsets = {
            subject: [i for i, row in enumerate(rows) if row.subject == subject]
            for subject in sorted({row.subject for row in rows})
        }
        supported = {
            subject
            for subject, indices in subsets.items()
            if len({rows[i].group_id for i in indices}) >= 100
        }
        slices = {}
        for subject, subset in subsets.items():
            local = [rows[i] for i in subset]
            actions = [choices["calibrated"][i] for i in subset]
            baseline = [roles.strong] * len(local)
            result = replay(local, actions)
            lower = (
                intervals(local, actions, baseline, seed=plan["seed"], tail=0.05 / len(supported))[
                    "quality_difference"
                ]["one_sided_lower"]
                if subject in supported
                else None
            )
            slices[subject] = {
                **result,
                "groups": len({row.group_id for row in local}),
                "strong_quality": replay(local, baseline)["quality"],
                "simultaneous_quality_difference_lower": lower,
            }

        relative = comparisons["always_strong"]
        cost_ratio = (
            observed["calibrated"]["estimated_cost_usd_per_request"]
            / observed["always_strong"]["estimated_cost_usd_per_request"]
        )
        gates = {
            "absolute_quality": relative["quality_difference"]["one_sided_lower"] >= -0.02,
            "relative_quality": relative["quality_retention"]["one_sided_lower"] >= 0.97,
            "cost": cost_ratio <= 0.90 and relative["cost_ratio"]["one_sided_upper"] < 1,
            "supported_slices": all(
                slices[s]["simultaneous_quality_difference_lower"] >= -0.05 for s in supported
            ),
        }
        results[name] = {
            "all_rows": len(all_rows),
            "paired_rows": len(rows),
            "missing_excluded": len(all_rows) - len(rows),
            "observed": observed,
            "diagnostics": diagnostics,
            "frontiers": frontiers,
            "paired_group_bootstrap": comparisons,
            "slices": slices,
            "gates": gates,
        }
    return {
        "schema_version": 1,
        "seed": plan["seed"],
        "bootstrap_replicates": BOOTSTRAP_REPLICATES,
        "weights_sha256": plan["weights_sha256"],
        "results": results,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=("freeze", "heldout"))
    parser.add_argument("--dataset", type=Path, required=True)
    parser.add_argument("--plan", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.output.exists():
        parser.error("Use a new output path.")
    if args.stage == "freeze":
        report = freeze(args.dataset)
    else:
        if args.plan is None:
            parser.error("The held-out run requires a frozen plan.")
        report = evaluate(args.dataset, json.loads(args.plan.read_text()))
        report["frozen_plan_sha256"] = file_sha256(args.plan)
    with args.output.open("x", encoding="utf-8") as stream:
        json.dump(report, stream, indent=2, sort_keys=True, allow_nan=False)
        stream.write("\n")


if __name__ == "__main__":
    main()
