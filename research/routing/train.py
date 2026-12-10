"""Fit research routing predictors on frozen development splits."""

from __future__ import annotations

import argparse
import hashlib
import json
import platform
import resource
import time
from pathlib import Path
from typing import Any

import numpy as np

from research.routing.baselines import paired, policies, replay
from research.routing.dataset import Example, SourceManifest, file_sha256
from research.routing.feature_cache import EmbeddingCache
from research.routing.features import MODES, SCHEMA, Mode, RoutingPrompt, matrices
from research.routing.logistic import fit, log_loss
from research.routing.prepare import SOURCE
from sentinelgate.services.embeddings import BGE_CONTRACT

PINNED = Path(__file__).parent / "manifests" / "mmlu-prox-en-v1" / "dataset_manifest.json"
REGULARIZATION = (0.001, 0.01, 0.1)
DEVELOPMENT = ("train", "validation")


def load_split(dataset: Path, manifest: dict[str, Any], split: str) -> list[Example]:
    name = f"{split}.jsonl"
    path = dataset / name
    if file_sha256(path) != manifest["files"][name]:
        raise ValueError(f"Prepared split checksum mismatch for {split}.")
    with path.open(encoding="utf-8") as stream:
        rows = [Example.model_validate_json(line) for line in stream]
    if (
        not rows
        or any(row.split != split for row in rows)
        or len({row.request_id for row in rows}) != len(rows)
    ):
        raise ValueError(f"Invalid split identities for {split}.")
    return rows


def validate_prepared(dataset: Path) -> dict[str, Any]:
    if file_sha256(dataset / "dataset_manifest.json") != file_sha256(PINNED):
        raise ValueError("The dataset does not match the registered corpus.")
    manifest = json.loads(PINNED.read_text())
    if manifest["source_manifest_sha256"] != file_sha256(SOURCE):
        raise ValueError("The registered corpus references a different source manifest.")
    return manifest


def training_targets(rows: list[Example], model: str) -> tuple[np.ndarray, np.ndarray]:
    valid = np.asarray([row.outcomes.get(model) is not None for row in rows])
    values = np.asarray(
        [outcome.score for row in rows if (outcome := row.outcomes.get(model)) is not None]
    )
    return valid, values


def read_prompts(rows: list[Example]) -> list[RoutingPrompt]:
    return [RoutingPrompt(row.question, tuple(row.options)) for row in rows]


def measure_features(
    prompts: list[RoutingPrompt], modes: tuple[Mode, ...]
) -> dict[Mode, dict[str, float]]:
    result = {}
    for mode in modes:
        matrices(prompts[:1], (mode,))
        timings = []
        for prompt in prompts[:24]:
            started = time.perf_counter_ns()
            matrices([prompt], (mode,))
            timings.append((time.perf_counter_ns() - started) / 1e6)
        result[mode] = {
            "samples": len(timings),
            "p50_ms": float(np.median(timings)),
            "p95_ms": float(np.percentile(timings, 95)),
        }
    return result


def choose_groups(rows: list[Example], limit: int | None, seed: int) -> list[Example]:
    if limit is None:
        return rows
    if limit < 1:
        raise ValueError("Development group limit must be positive.")
    groups = sorted(
        {row.group_id for row in rows},
        key=lambda group: hashlib.sha256(
            f"development-feature-pilot-v1:{seed}:{group}".encode()
        ).digest(),
    )
    selected = set(groups[:limit])
    return [row for row in rows if row.group_id in selected]


def train(
    dataset: Path,
    output: Path,
    modes: tuple[Mode, ...],
    *,
    train_groups: int | None = None,
    validation_groups: int | None = None,
    embedding_workers: int = 1,
    feature_cache: Path | None = None,
) -> dict[str, Any]:
    if output.exists():
        raise FileExistsError("Use a new training output directory.")
    manifest = validate_prepared(dataset)
    source = SourceManifest.model_validate_json(SOURCE.read_bytes())
    train_rows, validation_rows = (load_split(dataset, manifest, split) for split in DEVELOPMENT)
    if {row.group_id for row in train_rows} & {row.group_id for row in validation_rows}:
        raise ValueError("Training and validation groups overlap.")

    train_rows = choose_groups(train_rows, train_groups, source.partition.seed)
    validation_rows = choose_groups(validation_rows, validation_groups, source.partition.seed)
    train_prompts, validation_prompts = map(read_prompts, (train_rows, validation_rows))
    started = time.perf_counter()
    cache = EmbeddingCache(feature_cache, SCHEMA) if feature_cache is not None else None
    x_train = matrices(
        train_prompts, modes, embedding_workers=embedding_workers, feature_cache=cache
    )
    x_valid = matrices(
        validation_prompts, modes, embedding_workers=embedding_workers, feature_cache=cache
    )
    feature_wall = time.perf_counter() - started

    models: dict[str, Any] = {}
    validation: dict[str, Any] = {}
    fitting_started = time.perf_counter()
    for mode in modes:
        models[mode] = {}
        validation[mode] = {}
        for candidate in source.models:
            observed, y = training_targets(train_rows, candidate)
            observed_validation, y_validation = training_targets(validation_rows, candidate)
            training_features = x_train[mode][observed]
            validation_features = x_valid[mode][observed_validation]
            if not len(y_validation):
                raise ValueError("Validation has no observed outcome for a candidate.")
            trials = []
            for l2 in REGULARIZATION:
                fitted = fit(training_features, y, l2)
                loss = log_loss(y_validation, fitted.probability(validation_features))
                trials.append((loss, l2, fitted))
            loss, l2, best = min(trials, key=lambda trial: (trial[0], trial[1]))
            models[mode][candidate] = {
                "mean": best.mean.tolist(),
                "scale": best.scale.tolist(),
                "weights": best.weights.tolist(),
                "intercept": best.intercept,
                "regularization": l2,
                "iterations": best.iterations,
            }
            probability = best.probability(validation_features)
            validation[mode][candidate] = {
                "training_rows": len(y),
                "training_positive_rate": float(y.mean()),
                "validation_rows": len(y_validation),
                "validation_log_loss": loss,
                "validation_brier": float(np.mean((probability - y_validation) ** 2)),
                "grid": [
                    {"l2": value, "validation_log_loss": objective}
                    for objective, value, _ in trials
                ],
            }
    fit_wall = time.perf_counter() - fitting_started

    comparable = paired(validation_rows, source.roles)
    model_picks = policies(
        comparable, source.roles, seed=source.partition.seed, mixture_cheap_share=0.25
    )
    baselines = {name: replay(comparable, picks) for name, picks in model_picks.items()}
    measured_features = measure_features(train_prompts, modes)
    peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss * (
        1 if platform.system() == "Darwin" else 1024
    )
    artifact = {
        "schema_version": 1,
        "feature_schema": SCHEMA,
        "embedding_space": BGE_CONTRACT.identity
        if any(mode != "engineered" for mode in modes)
        else None,
        "dataset_manifest_sha256": file_sha256(PINNED),
        "model_roles": source.roles.model_dump(),
        "versions": {"python": platform.python_version(), "numpy": np.__version__},
        "training": {
            "splits": list(DEVELOPMENT),
            "regularization_grid": REGULARIZATION,
            "selection": "validation_log_loss",
            "solver": "damped_newton_l2_v1",
            "train_group_limit": train_groups,
            "validation_group_limit": validation_groups,
            "embedding_workers": embedding_workers,
        },
        "models": models,
    }
    report = {
        "scope": "development_only",
        "validation_rows": len(validation_rows),
        "paired_validation_rows": len(comparable),
        "predictors": validation,
        "validation_baselines": baselines,
        "mixture_cheap_share": 0.25,
        "seed": source.partition.seed,
        "feature_batch_seconds": feature_wall,
        "persistent_feature_cache": feature_cache is not None,
        "fitting_seconds": fit_wall,
        "feature_latency": measured_features,
        "process_peak_rss_bytes": peak,
        "host": platform.platform(),
    }
    output.mkdir(parents=True, exist_ok=False)
    for name, item in (("weights.json", artifact), ("development.json", report)):
        (output / name).write_text(
            json.dumps(item, sort_keys=True, indent=2, allow_nan=False) + "\n"
        )
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--features", nargs="+", choices=MODES, default=MODES)
    parser.add_argument("--train-groups", type=int)
    parser.add_argument("--validation-groups", type=int)
    parser.add_argument("--embedding-workers", type=int, choices=range(1, 5), default=1)
    parser.add_argument("--feature-cache", type=Path)
    args = parser.parse_args()
    report = train(
        args.dataset,
        args.output,
        tuple(dict.fromkeys(args.features)),
        train_groups=args.train_groups,
        validation_groups=args.validation_groups,
        embedding_workers=args.embedding_workers,
        feature_cache=args.feature_cache,
    )
    print(
        json.dumps(
            {"training_scope": report["scope"], "validation_rows": report["validation_rows"]}
        )
    )


if __name__ == "__main__":
    main()
