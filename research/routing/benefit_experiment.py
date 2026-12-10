"""Run the registered development-only Phase 4B-R.1 experiment."""

from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import os
import platform
import resource
from collections.abc import Mapping
from importlib.metadata import version
from pathlib import Path
from time import perf_counter, perf_counter_ns
from typing import Any, Literal

import numpy as np

from research.routing import (
    benefit_evaluation,
    benefit_folds,
    benefit_model,
    benefit_policy,
    benefit_train,
)
from research.routing.benefit_evaluation import (
    forecast_metrics,
    oracle_summary,
    primary_statistics,
    summarize_actions,
)
from research.routing.benefit_folds import NESTED, QUARANTINE, Fold, load_folds
from research.routing.benefit_model import FAMILIES, Family, Forecast, softmax
from research.routing.benefit_train import FitResult, InnerFold, Labeled, Predictors, fit_nested
from research.routing.dataset import Digest, SourceManifest, StrictRecord, file_sha256
from research.routing.feature_signal import score_signal
from research.routing.features import ENGINEERED_FIELDS, SCHEMA, RoutingPrompt, engineered
from research.routing.logistic import sigmoid
from research.routing.paired_math import observed_pairs
from research.routing.phase4ar import cohort, outcome_summary
from research.routing.prepare import SOURCE
from research.routing.research_io import publish_bytes
from research.routing.train import PINNED, read_prompts

PLAN = QUARANTINE.with_name("plan.json")
MAX_CHECKPOINT_BYTES = 32 * 1024**2


class Plan(StrictRecord):
    schema_version: Literal[1]
    feature_schema: str
    dataset_manifest_sha256: Digest
    nested_manifest_sha256: Digest
    quarantine_sha256: Digest
    grid: dict[Family, tuple[float, ...]]
    cheap_shares: tuple[float, ...]
    primary_cheap_share: float
    bootstrap_seed: int
    bootstrap_replicates: Literal[4000]
    inference_measurement_rows: Literal[256]
    inference_repetitions: Literal[3]

    @classmethod
    def verified(cls) -> Plan:
        plan = cls.model_validate_json(PLAN.read_bytes())
        if (
            plan.feature_schema != SCHEMA
            or plan.dataset_manifest_sha256 != file_sha256(PINNED)
            or plan.nested_manifest_sha256 != file_sha256(NESTED)
            or plan.quarantine_sha256 != file_sha256(QUARANTINE)
            or tuple(sorted(plan.grid)) != tuple(sorted(FAMILIES))
            or not all(
                values and all(p > 0 and np.isfinite(p) for p in values)
                for values in plan.grid.values()
            )
            or plan.cheap_shares != (0, 0.10, 0.25, 0.50, 0.75, 0.90, 1)
            or plan.primary_cheap_share != 0.25
        ):
            raise ValueError(
                "The registered experiment configuration differs from its data contracts."
            )
        return plan


def canonical(record: object) -> bytes:
    return (
        json.dumps(record, sort_keys=True, separators=(",", ":"), allow_nan=False) + "\n"
    ).encode()


def publish_same(path: Path, data: bytes) -> None:
    if path.exists():
        if path.read_bytes() != data:
            raise ValueError(f"Existing experiment artifact differs at {path.name}.")
    else:
        publish_bytes(path, data)


def envelope(run_id: str, payload: Mapping[str, Any]) -> bytes:
    return gzip.compress(
        canonical(
            {
                "run": run_id,
                "sha256": hashlib.sha256(canonical(payload)).hexdigest(),
                "payload": payload,
            }
        ),
        mtime=0,
    )


def read_checkpoint(path: Path, run_id: str, requests: list[str]) -> dict[str, Any]:
    with gzip.open(path, "rb") as payload:
        data = payload.read(MAX_CHECKPOINT_BYTES + 1)
    if len(data) > MAX_CHECKPOINT_BYTES:
        raise ValueError("Fold checkpoint exceeds the allowed size.")
    record = json.loads(data)
    content = record["payload"]
    if (
        record["run"] != run_id
        or record["sha256"] != hashlib.sha256(canonical(content)).hexdigest()
        or content["requests"] != requests
        or set(content["predictions"]) != set(FAMILIES)
        or set(content["model_records"]) != set(FAMILIES)
    ):
        raise ValueError("Fold checkpoint identity or checksum mismatch.")
    return content


def benchmark(
    result: FitResult, prompts: list[RoutingPrompt], inputs: Predictors, anchor: int, plan: Plan
) -> dict[str, object]:
    indices = np.linspace(
        0, len(prompts) - 1, min(len(prompts), plan.inference_measurement_rows), dtype=int
    )
    feature_ns = []
    policy_ns = []
    output = result.cutoffs[anchor]
    for _ in range(plan.inference_repetitions):
        for i in indices:
            start = perf_counter_ns()
            vector = engineered(prompts[i])[None, :]
            extracted = perf_counter_ns()
            signal = result.model.predict(vector, inputs.subjects[i : i + 1]).benefit
            output.strong_probability(signal)
            finished = perf_counter_ns()
            feature_ns.append(extracted - start)
            policy_ns.append(finished - extracted)
    cost = np.asarray(feature_ns) + policy_ns
    return {
        "samples": len(cost),
        "feature_ms_p50_p95_p99": (np.quantile(feature_ns, [0.5, 0.95, 0.99]) / 1e6).tolist(),
        "scoring_and_action_ms_p50_p95_p99": (
            np.quantile(policy_ns, [0.5, 0.95, 0.99]) / 1e6
        ).tolist(),
        "full_ms_p50_p95_p99": (np.quantile(cost, [0.5, 0.95, 0.99]) / 1e6).tolist(),
    }


def execute_fold(
    fold: Fold,
    inputs: Predictors,
    paired: np.ndarray,
    costs: np.ndarray,
    prompts: list[RoutingPrompt],
    requests: list[str],
    plan: Plan,
) -> dict[str, Any]:
    # After making the splits, only the three fit cells and the fourth
    # calibration cell pass labels or replay costs into the trainer.
    fit_idx = np.concatenate(fold.inner_validation)
    ends = np.cumsum([0, *map(len, fold.inner_validation)])
    cells = tuple(np.arange(start, end) for start, end in zip(ends[:-1], ends[1:], strict=True))
    inner = InnerFold(Labeled(inputs.subset(fit_idx), paired[fit_idx]), cells, costs[fit_idx])
    calibration = Labeled(inputs.subset(fold.calibration), paired[fold.calibration])
    outer_inputs = inputs.subset(fold.outer)
    outer_prompts = [prompts[i] for i in fold.outer]
    primary_index = plan.cheap_shares.index(plan.primary_cheap_share)
    models = {}
    predictions = {}
    timings = {}
    for family in FAMILIES:
        fitted = fit_nested(family, plan.grid[family], inner, calibration, plan.cheap_shares)
        start = perf_counter()
        forecast, calibrated, actions = fitted.predict(outer_inputs)
        elapsed = perf_counter() - start
        models[family] = fitted.record()
        predictions[family] = {
            "benefit": forecast.benefit.tolist(),
            "calibrated": calibrated.tolist(),
            "distribution": forecast.distribution.tolist()
            if forecast.distribution is not None
            else None,
            "marginals": forecast.marginals.tolist() if forecast.marginals is not None else None,
            "strong_probability": actions.tolist(),
        }
        timings[family] = {
            "fit_wall_s": fitted.fit_wall_s,
            "outer_batch_score_wall_s": elapsed,
            "single_request": benchmark(fitted, outer_prompts, outer_inputs, primary_index, plan),
        }
    return {
        "outer_fold": fold.index,
        "requests": requests,
        "fit_rows": len(fit_idx),
        "calibration_rows": len(fold.calibration),
        "inner_cells": list(map(len, cells)),
        "model_records": models,
        "predictions": predictions,
        "timings": timings,
    }


def combine(folds: list[Fold], sealed: list[dict[str, Any]], n: int) -> dict[str, dict[str, Any]]:
    forecasts: dict[str, dict[str, Any]] = {}
    dimensions = {"benefit": None, "calibrated": None, "distribution": 3, "marginals": 2}
    for family in FAMILIES:
        fields: dict[str, Any] = {}
        for field in (*dimensions, "strong_probability"):
            first = sealed[0]["predictions"][family][field]
            width = dimensions.get(field)
            if field == "strong_probability":
                width = len(first[0])
            if first is None:
                if any(data["predictions"][family][field] is not None for data in sealed):
                    raise ValueError("Inconsistent fold prediction contract.")
                fields[field] = None
                continue
            target = np.empty(n if width is None else (n, width))
            for fold, data in zip(folds, sealed, strict=True):
                series = np.asarray(data["predictions"][family][field], dtype=float)
                if series.shape != target[fold.outer].shape or not np.isfinite(series).all():
                    raise ValueError("Fold checkpoint prediction shape or values differ.")
                target[fold.outer] = series
            fields[field] = target
        forecasts[family] = fields
    return forecasts


def coefficient_summary(sealed: list[dict[str, Any]]) -> dict[str, object]:
    signals: dict[str, list[np.ndarray]] = {
        name: []
        for name in (
            "ridge_signed",
            "multinomial_positive",
            "multinomial_negative",
            "multinomial_signed",
            "marginal_signed",
            "marginal_mean_correctness",
            "ridge_with_subject_signed",
        )
    }
    n = len(ENGINEERED_FIELDS)
    for outer in sealed:
        models = outer["model_records"]
        ridge = np.asarray(models["ridge"]["coefficients_intercept_first"])
        privileged = np.asarray(models["ridge_subject"]["coefficients_intercept_first"])
        multi = np.asarray(models["multinomial"]["coefficients_intercept_first"])
        marginal = np.asarray(models["marginals"]["coefficients_intercept_first"])
        probs = softmax(multi[:1])[0][0]
        derivatives = probs * (multi[1:] - (multi[1:] @ probs)[:, None])
        binary_p = sigmoid(marginal[0])
        binary_d = marginal[1:] * binary_p * (1 - binary_p)
        for name, values in (
            ("ridge_signed", ridge[1 : n + 1]),
            ("ridge_with_subject_signed", privileged[1 : n + 1]),
            ("multinomial_positive", derivatives[:, 2]),
            ("multinomial_negative", derivatives[:, 0]),
            ("multinomial_signed", derivatives[:, 2] - derivatives[:, 0]),
            ("marginal_signed", binary_d[:, 1] - binary_d[:, 0]),
            ("marginal_mean_correctness", binary_d.mean(axis=1)),
        ):
            signals[name].append(values)
    return {
        name: {
            field: {
                "median": float(np.median(values)),
                "min": float(min(values)),
                "max": float(max(values)),
                "positive_folds": int(np.count_nonzero(values > 1e-10)),
                "negative_folds": int(np.count_nonzero(values < -1e-10)),
            }
            for field, values in zip(ENGINEERED_FIELDS, np.asarray(pool).T, strict=True)
        }
        for name, pool in signals.items()
    }


def report(
    sealed: list[dict[str, Any]],
    folds: list[Fold],
    groups: list[str],
    inputs: Predictors,
    paired: np.ndarray,
    ns: np.ndarray,
    heuristic: np.ndarray,
    arrays: dict[str, dict[str, Any]],
    run_id: str,
    plan: Plan,
) -> dict[str, object]:
    n = len(paired)
    costs = ns / 1e6
    anchor = plan.cheap_shares.index(plan.primary_cheap_share)
    frontier = {family: data["strong_probability"] for family, data in arrays.items()}
    frontier["expected_mixture"] = np.broadcast_to(
        1 - np.asarray(plan.cheap_shares), (n, len(plan.cheap_shares))
    )
    primary = {name: policies[:, anchor] for name, policies in frontier.items()}
    primary.update(always_cheap=np.zeros(n), always_strong=np.ones(n), heuristic=heuristic)
    outer = np.empty(n, dtype=int)
    for fold in folds:
        outer[fold.outer] = fold.index
    aggregate = primary_statistics(
        paired,
        costs,
        groups,
        inputs.subjects,
        outer,
        primary,
        frontier["subject"],
        plan.bootstrap_seed,
        plan.bootstrap_replicates,
    )
    curves = {
        name: [
            {**summarize_actions(paired, costs, policies[:, i]), "reference_cheap_share": share}
            for i, share in enumerate(plan.cheap_shares)
        ]
        for name, policies in frontier.items()
    }
    metrics = {
        name: {
            **forecast_metrics(
                paired,
                Forecast(data["benefit"], data["distribution"], data["marginals"]),
                data["calibrated"],
            ),
            "within_outer_fold_ranks": [
                score_signal(paired[fold.outer], data["benefit"][fold.outer]) for fold in folds
            ],
        }
        for name, data in arrays.items()
    }
    return {
        "schema_version": 1,
        "run_id": run_id,
        "source_scope": "quarantined_historical_development",
        "dataset_manifest_sha256": plan.dataset_manifest_sha256,
        "nested_manifest_sha256": plan.nested_manifest_sha256,
        "feature_schema": plan.feature_schema,
        "quarantine_sha256": plan.quarantine_sha256,
        "eligible_requests": n,
        "eligible_groups": len(set(groups)),
        "outcomes": outcome_summary(paired),
        "primary_reference_cheap_share": plan.primary_cheap_share,
        "bootstrap_seed": plan.bootstrap_seed,
        "bootstrap_replicates": plan.bootstrap_replicates,
        "primary_policies": aggregate,
        "cost_quality_frontiers": curves,
        "predictive": metrics,
        "feature_effects": coefficient_summary(sealed),
        "oracle": oracle_summary(
            paired, ns, float(curves["expected_mixture"][anchor]["estimated_usd_per_1000"])
        ),
    }


def run(dataset: Path, output: Path) -> None:
    plan = Plan.verified()
    source = SourceManifest.model_validate_json(SOURCE.read_bytes())
    train, validation = cohort(dataset)
    rows, groups, folds = load_folds(train + validation)
    pairs, missing = observed_pairs(rows, source.roles)
    if any(missing.values()):
        raise ValueError("Registered cohort requires complete pairs across all comparisons.")
    prompts = read_prompts(rows)
    started = perf_counter()
    features = np.asarray([engineered(prompt) for prompt in prompts])
    feature_wall = perf_counter() - started
    inputs = Predictors(features, np.asarray([row.subject for row in rows]))
    paired = np.asarray([pair.quality for pair in pairs], dtype=int)
    costs = np.asarray([pair.cost_ns for pair in pairs], dtype=np.int64)
    heuristic = np.asarray([prompt.heuristic()[1] != "simple" for prompt in prompts], dtype=float)

    thread_limits = {
        key: os.environ.get(key)
        for key in (
            "OMP_NUM_THREADS",
            "OPENBLAS_NUM_THREADS",
            "VECLIB_MAXIMUM_THREADS",
            "MKL_NUM_THREADS",
        )
    }
    if any(value != "1" for value in thread_limits.values()):
        raise ValueError("Set all registered numerical thread limits to 1.")
    dependencies = {
        "numpy": np.__version__,
        "scipy": version("scipy"),
        "python": platform.python_version(),
        "machine": platform.machine(),
        "threads": thread_limits,
    }
    algorithm = {}
    for module in (benefit_evaluation, benefit_folds, benefit_model, benefit_policy, benefit_train):
        if module.__file__ is None:
            raise ValueError("Experiment implementation must have a verifiable source file.")
        path = Path(module.__file__)
        algorithm[path.name] = file_sha256(path)
    for neighbor in (
        "calibration.py",
        "dataset.py",
        "feature_signal.py",
        "features.py",
        "logistic.py",
        "paired_math.py",
        "partition.py",
        "phase4ar.py",
        "prepare.py",
        "research_io.py",
        "train.py",
    ):
        algorithm[neighbor] = file_sha256(Path(__file__).with_name(neighbor))
    algorithm[Path(__file__).name] = file_sha256(Path(__file__))
    routing = Path(__file__).parents[2] / "sentinelgate/services/router/routing.py"
    algorithm["sentinelgate/services/router/routing.py"] = file_sha256(routing)
    # Verify the materialized input even when an indirect dependency behaves differently.
    design_hash = hashlib.sha256(features.astype("<f8", copy=False).tobytes())
    design_hash.update(heuristic.astype("u1").tobytes())
    registration = {
        "plan_sha256": file_sha256(PLAN),
        "environment": dependencies,
        "implementation_sha256": algorithm,
        "eligibility_digest": hashlib.sha256(
            canonical([row.request_id for row in rows])
        ).hexdigest(),
        "feature_matrix_sha256": design_hash.hexdigest(),
    }
    run_id = hashlib.sha256(canonical(registration)).hexdigest()
    output.mkdir(parents=True, exist_ok=True)
    publish_same(output / "registration.json", canonical({"run_id": run_id, **registration}))
    sealed = []
    peak_before = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    for fold in folds:
        checkpoint = output / f"fold-{fold.index}.json.gz"
        requests = [rows[i].request_id for i in fold.outer]
        if checkpoint.exists():
            data = read_checkpoint(checkpoint, run_id, requests)
        else:
            data = execute_fold(fold, inputs, paired, costs, prompts, requests, plan)
            publish_bytes(checkpoint, envelope(run_id, data))
        print(f"outer fold {fold.index}: {len(requests)} rows", flush=True)
        sealed.append(data)
    arrays = combine(folds, sealed, len(rows))
    results = report(sealed, folds, groups, inputs, paired, costs, heuristic, arrays, run_id, plan)
    definitions = [
        {
            key: data[key]
            for key in (
                "outer_fold",
                "fit_rows",
                "calibration_rows",
                "inner_cells",
                "model_records",
            )
        }
        for data in sealed
    ]
    evidence = {"run_id": run_id, "outer_folds": definitions}
    predictions = [
        {
            "fold": fold.index,
            "requests": data["requests"],
            "groups": [groups[i] for i in fold.outer],
            "predictions": data["predictions"],
        }
        for fold, data in zip(folds, sealed, strict=True)
    ]
    pretty = (json.dumps(results, indent=2, sort_keys=True, allow_nan=False) + "\n").encode()
    publish_same(output / "results.json", pretty)
    publish_same(output / "models.json.gz", gzip.compress(canonical(evidence), mtime=0))
    publish_same(
        output / "oof.json.gz",
        gzip.compress(
            canonical(
                {
                    "run_id": run_id,
                    "strong_probability_grid": plan.cheap_shares,
                    "folds": predictions,
                }
            ),
            mtime=0,
        ),
    )
    resource_path = output / "resources.json"
    if not resource_path.exists():
        multiplier = 1 if platform.system() == "Darwin" else 1024
        resources = {
            "run_id": run_id,
            "platform": platform.platform(),
            "cpu_cores_visible": os.cpu_count(),
            "peak_bytes_before_fit": peak_before * multiplier,
            "peak_bytes_end_to_end": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
            * multiplier,
            "feature_matrix_rows": len(rows),
            "feature_matrix_bytes": features.nbytes,
            "batch_feature_extraction_wall_s": feature_wall,
            "per_outer_fold": [row["timings"] for row in sealed],
        }
        publish_bytes(
            resource_path,
            (json.dumps(resources, indent=2, sort_keys=True, allow_nan=False) + "\n").encode(),
        )


def main() -> None:
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument(
        "--dataset",
        type=Path,
        required=True,
        help="Directory containing train and validation only.",
    )
    cli.add_argument(
        "--output", type=Path, required=True, help="Fresh or same-identity resume directory."
    )
    args = cli.parse_args()
    run(args.dataset, args.output)


if __name__ == "__main__":
    main()
