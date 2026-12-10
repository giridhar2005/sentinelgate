"""Run the registered sparse and bounded dense representation comparisons."""

from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import os
import platform
import resource
from importlib.metadata import version
from pathlib import Path
from time import perf_counter
from typing import Any

import numpy as np

from research.routing.benefit_experiment import canonical, envelope, publish_same
from research.routing.benefit_model import signed_labels
from research.routing.dataset import file_sha256
from research.routing.feature_cache import EmbeddingCache
from research.routing.feature_signal import score_signal
from research.routing.features import embedding_matrix
from research.routing.representation_fit import fit_ridge, nested_fit
from research.routing.representation_metrics import evaluate
from research.routing.representation_plan import (
    HISTORICAL,
    PLAN,
    RepresentationPlan,
    Study,
    development,
    group_subset,
    outcomes,
    registered,
)
from research.routing.representations import Encoding, Raw, design, prepare_raw
from research.routing.research_io import publish_bytes
from research.routing.train import read_prompts


class WarmEmbeddingCache(EmbeddingCache):
    def read(self, texts: list[str]) -> np.ndarray:
        vectors = super().read(texts)
        if vectors is None:
            raise ValueError(
                "A cached batch is missing or invalid. Run representation_dense first."
            )
        return vectors


def fold_checkpoint(
    path: Path, run_id: str, requests: list[str], names: tuple[str, ...]
) -> dict[str, Any]:
    with gzip.open(path, "rb") as stream:
        data = stream.read(16 * 1024**2 + 1)
    if len(data) > 16 * 1024**2:
        raise ValueError("Representation fold checkpoint exceeds the registered size bound.")
    record = json.loads(data)
    payload = record["payload"]
    if (
        record["run"] != run_id
        or record["sha256"] != hashlib.sha256(canonical(payload)).hexdigest()
        or payload["requests"] != requests
        or set(payload["predictions"]) != set(names)
    ):
        raise ValueError("Representation fold checkpoint provenance differs.")
    return payload


def stress(
    raw: Raw, subjects: np.ndarray, paired: np.ndarray, plan: RepresentationPlan
) -> dict[str, Any]:
    report = {}
    target = signed_labels(paired)
    for subject in plan.stress_subjects:
        test = np.flatnonzero(subjects == subject)
        groups = raw.groups[test]
        train = np.flatnonzero(~np.isin(raw.groups, groups))
        if not len(test) or not len(train):
            raise ValueError("A registered subject-disjoint stress slice is empty.")
        encoding = Encoding.fit(raw, train, plan)
        blocks, _ = encoding.blocks(raw, np.r_[train, test])
        family = {}
        for name in ("engineered", "structural", "lex_struct"):
            matrix = design(name, blocks, plan.max_sparse_nnz)
            model = fit_ridge(matrix[: len(train)], target[train], plan.signed_ridge_penalty)
            score = model.score(matrix[len(train) :])
            family[name] = {
                "benefit_mse": float(np.mean((score - target[test]) ** 2)),
                **score_signal(paired[test], score),
            }
        report[subject] = {
            "fit_rows": len(train),
            "stress_rows": len(test),
            "stress_groups": len(set(groups)),
            "model": family,
        }
    return report


def pool(
    study: Study,
    checkpoints: list[dict[str, Any]],
    names: tuple[str, ...],
    shares: tuple[float, ...],
) -> tuple[dict[str, dict[str, np.ndarray]], np.ndarray]:
    n = len(study.rows)
    values = {
        name: {
            "score": np.empty(n),
            "calibrated": np.empty(n),
            "bins": np.empty(n, dtype=int),
            "actions": np.empty((n, len(shares))),
        }
        for name in names
    }
    fold_ids = np.empty(n, dtype=int)
    for fold, checkpoint in zip(study.folds, checkpoints, strict=True):
        fold_ids[fold.outer] = fold.index
        for name in names:
            prediction = checkpoint["predictions"][name]
            raw = np.asarray(prediction["benefit"])
            calibrated = np.asarray(prediction["calibrated"])
            probability = np.asarray(prediction["strong_probability"])
            if (
                raw.shape != (len(fold.outer),)
                or calibrated.shape != raw.shape
                or probability.shape != (len(fold.outer), len(shares))
                or not np.isfinite(raw).all()
                or not np.isfinite(calibrated).all()
                or not np.isfinite(probability).all()
                or np.any((probability < 0) | (probability > 1))
            ):
                raise ValueError("Malformed outer prediction archive.")
            values[name]["score"][fold.outer] = raw
            values[name]["calibrated"][fold.outer] = calibrated
            values[name]["bins"][fold.outer] = np.searchsorted(
                prediction["inner_score_edges"], raw, side="right"
            )
            values[name]["actions"][fold.outer] = probability
    return values, fold_ids


def verify_reference(study: Study, archives: list[dict[str, Any]]) -> dict[str, object]:
    archived = json.loads(gzip.decompress((HISTORICAL / "oof.json.gz").read_bytes()))["folds"]
    max_score_delta = 0.0
    for fold, prior, current in zip(study.folds, archived, archives, strict=True):
        if prior["requests"] != [study.rows[i].request_id for i in fold.outer]:
            raise ValueError("Engineered comparison no longer shares frozen reference membership.")
        original = prior["predictions"]["ridge"]
        representation = current["predictions"]["engineered"]
        delta = float(np.max(np.abs(np.asarray(original["benefit"]) - representation["benefit"])))
        max_score_delta = max(delta, max_score_delta)
        if delta > 1e-12 or original["strong_probability"] != representation["strong_probability"]:
            raise ValueError(
                "R.2 engineered reference changed frozen R.1 decisions or exceeded score tolerance."
            )
    return {
        "same_requests": len(study.rows),
        "all_action_probabilities_exact": True,
        "max_abs_benefit_score_delta": max_score_delta,
    }


def run(dataset: Path, output: Path, scope: str, cache_dir: Path | None) -> None:
    plan, reference = registered()
    study = development(dataset)
    names = plan.full
    if scope == "dense":
        study = group_subset(study, plan.group_seed, plan.dense_groups_per_outer)
        names = plan.dense_subset
    shares = tuple(reference["registered_cheap_shares"])
    paired, ns = outcomes(study)
    signed = signed_labels(paired)
    prompts = read_prompts(study.rows)

    dense = None
    dense_wall = None
    if scope == "dense":
        if cache_dir is None:
            raise ValueError(
                "Provide the cache from the verified representation_dense preparation."
            )
        started = perf_counter()
        dense = embedding_matrix(
            prompts,
            batch_size=plan.embedding_batch_size,
            workers=plan.embedding_workers,
            cache=WarmEmbeddingCache(cache_dir, plan.representation_schema),
        )
        dense_wall = perf_counter() - started

    keys = ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "VECLIB_MAXIMUM_THREADS", "MKL_NUM_THREADS")
    threads = {key: os.environ.get(key) for key in keys}
    if any(value != "1" for value in threads.values()):
        raise ValueError("Set the four registered numerical thread limits to 1.")
    start = perf_counter()
    raw = prepare_raw(prompts, np.asarray(study.groups), plan, dense)
    extraction_wall = perf_counter() - start
    code_files = tuple(
        Path(__file__).with_name(name)
        for name in (
            "representation_experiment.py",
            "representation_fit.py",
            "representation_metrics.py",
            "representation_plan.py",
            "representations.py",
            "features.py",
            "benefit_model.py",
            "benefit_policy.py",
            "benefit_evaluation.py",
            "benefit_folds.py",
            "feature_cache.py",
            "feature_signal.py",
            "paired_math.py",
        )
    )
    registration = {
        "schema_version": 1,
        "scope": scope,
        "plan_sha256": file_sha256(PLAN),
        "reference_sha256": plan.reference_sha256,
        "implementation": {path.name: file_sha256(path) for path in code_files},
        "engineered_matrix_sha256": hashlib.sha256(
            raw.base.astype("<f8", copy=False).tobytes()
        ).hexdigest(),
        "eligibility_digest": hashlib.sha256(
            canonical([row.request_id for row in study.rows])
        ).hexdigest(),
        "dense_raw_sha256": hashlib.sha256(dense.astype("<f8", copy=False).tobytes()).hexdigest()
        if dense is not None
        else None,
        "environment": {
            "python": platform.python_version(),
            "numpy": np.__version__,
            "scipy": version("scipy"),
            "machine": platform.machine(),
            "threads": threads,
        },
    }
    run_id = hashlib.sha256(canonical(registration)).hexdigest()
    output.mkdir(parents=True, exist_ok=True)
    publish_same(output / "registration.json", canonical({"run_id": run_id, **registration}))
    archives = []
    for fold in study.folds:
        path = output / f"fold-{fold.index}.json.gz"
        requests = [study.rows[i].request_id for i in fold.outer]
        if path.exists():
            entry = fold_checkpoint(path, run_id, requests, names)
        else:
            fit = np.concatenate(fold.inner_validation)
            predictions, measurements = nested_fit(
                raw,
                prompts,
                fold.inner_validation,
                fold.calibration,
                fold.outer,
                signed[fit],
                ns[fit],
                signed[fold.calibration],
                names,
                plan,
                shares,
            )
            entry = {
                "fold": fold.index,
                "requests": requests,
                "predictions": predictions,
                "measurement": measurements,
            }
            publish_bytes(path, envelope(run_id, entry))
        archives.append(entry)
        print(f"{scope} fold {fold.index}: {len(fold.outer)} rows", flush=True)
    matrices, fold_ids = pool(study, archives, names, shares)
    subjects = np.asarray([row.subject for row in study.rows])
    lengths = np.asarray(
        [len(prompt.question) + sum(map(len, prompt.options)) for prompt in prompts]
    )
    measures = [entry["measurement"] for entry in archives]
    result = evaluate(
        paired, ns, study.groups, subjects, lengths, fold_ids, matrices, measures, plan, shares
    )
    novelty = {}
    for diagnostic in measures[0]["outer_lexical_novelty"]:
        values = np.empty(len(paired))
        for fold, measure in zip(study.folds, measures, strict=True):
            values[fold.outer] = measure["outer_lexical_novelty"][diagnostic]
        high = values >= np.quantile(values, 0.75)
        novelty[diagnostic] = {
            "quantiles_p50_p75_p95": np.quantile(values, [0.5, 0.75, 0.95]).tolist(),
            "top_quartile_including_ties_rows": int(high.sum()),
            "benefit_mse_in_high_novelty": {
                name: float(np.mean((data["score"][high] - signed[high]) ** 2))
                for name, data in matrices.items()
            },
        }
    for comparison in result["comparison"].values():
        comparison.pop("profile")
    result.update(
        {
            "schema_version": 1,
            "source_scope": scope,
            "run_id": run_id,
            "novelty": novelty,
            "reference_parity": verify_reference(study, archives) if scope == "full" else None,
            "subject_disjoint_stress": stress(raw, subjects, paired, plan)
            if scope == "full"
            else None,
            "fold_sizes": [
                {
                    "outer": len(fold.outer),
                    "calibration": len(fold.calibration),
                    "inner": list(map(len, fold.inner_validation)),
                }
                for fold in study.folds
            ],
        }
    )
    public_folds = [
        {"fold": entry["fold"], "requests": entry["requests"], "models": entry["predictions"]}
        for entry in archives
    ]
    publish_same(
        output / "results.json",
        (json.dumps(result, indent=2, sort_keys=True, allow_nan=False) + "\n").encode(),
    )
    publish_same(
        output / "forecasts.json.gz",
        gzip.compress(canonical({"run_id": run_id, "folds": public_folds}), mtime=0),
    )
    resource_path = output / "resources.json"
    if not resource_path.exists():
        multiplier = 1 if platform.system() == "Darwin" else 1024
        resource_report = {
            "run_id": run_id,
            "platform": platform.platform(),
            "peak_process_bytes": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss * multiplier,
            "cached_dense_feature_load_s": dense_wall,
            "raw_lexical_and_structural_extraction_s": extraction_wall,
            "per_fold_shared_transform_wall_s": [
                entry["shared_transform_s_by_stage"] for entry in measures
            ],
            "profiles": result_profiles(measures, names),
        }
        publish_bytes(
            resource_path,
            (
                json.dumps(resource_report, indent=2, sort_keys=True, allow_nan=False) + "\n"
            ).encode(),
        )


def result_profiles(measures: list[dict[str, Any]], names: tuple[str, ...]) -> dict[str, Any]:
    from research.routing.representation_metrics import profile_summary

    return {name: profile_summary(measures, name) for name in names}


def main() -> None:
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--dataset", type=Path, required=True)
    cli.add_argument("--output", type=Path, required=True)
    cli.add_argument("--scope", choices=("full", "dense"), required=True)
    cli.add_argument("--cache", type=Path)
    args = cli.parse_args()
    run(args.dataset, args.output, args.scope, args.cache)


if __name__ == "__main__":
    main()
