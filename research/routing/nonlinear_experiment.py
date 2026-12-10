"""Reproducible development-only nested training and immutable fold replay."""

from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import os
import platform
from dataclasses import asdict, dataclass
from importlib.metadata import version
from itertools import combinations
from pathlib import Path
from typing import Any

import numpy as np

from research.routing.benefit_experiment import canonical, envelope, publish_same
from research.routing.benefit_folds import Fold
from research.routing.benefit_model import Design, ridge_coefficients, signed_labels
from research.routing.benefit_policy import Cutoff, budget_cutoffs
from research.routing.dataset import file_sha256
from research.routing.features import ENGINEERED_FIELDS, engineered
from research.routing.nonlinear_evaluation import evaluate
from research.routing.nonlinear_model import Artifact, Cut, Linear, Scorer
from research.routing.nonlinear_plan import (
    FAMILIES,
    LOCK,
    PLAN,
    THREAD_LIMITS,
    Family,
    Plan,
    group_prefix,
)
from research.routing.nonlinear_train import Fit, fit_model
from research.routing.representation_plan import (
    HISTORICAL,
    Study,
    development,
    outcomes,
    registered,
)
from research.routing.train import read_prompts

MAX_FOLD_BYTES = 12 * 1024**2


@dataclass(frozen=True)
class Inner:
    features: np.ndarray
    paired: np.ndarray
    costs: np.ndarray
    groups: np.ndarray
    cells: tuple[np.ndarray, ...]


def partition(fold: Fold, groups: np.ndarray) -> tuple[np.ndarray, tuple[np.ndarray, ...]]:
    combined = (fold.outer, fold.calibration, *fold.inner_validation)
    if len(fold.inner_validation) != 3 or not np.array_equal(
        np.sort(np.concatenate(combined)), np.arange(len(groups))
    ):
        raise ValueError("Fold cells must partition all requests.")
    if sum(len(set(groups[c])) for c in combined) != len(set(groups)):
        raise ValueError("Duplicate group crossed a fold boundary.")
    inner = np.concatenate(fold.inner_validation)
    edges = np.cumsum([len(cell) for cell in fold.inner_validation])
    return inner, tuple(np.split(np.arange(len(inner)), edges[:-1]))


def fitted_cutoffs(
    fit: Fit, inner: Inner, oof: np.ndarray, shares: tuple[float, ...]
) -> tuple[Cut, ...]:
    if np.ptp(fit.scorer.predict(inner.features)[0]) == 0:
        cuts = tuple(Cutoff(None, 1 - share) for share in shares)
    else:
        cuts = budget_cutoffs(oof, inner.costs, shares)
    return tuple(Cut(**asdict(cut)) for cut in cuts)


def nested(
    family: Family,
    inner: Inner,
    shares: tuple[float, ...],
    plan: Plan,
    seed: int,
) -> tuple[Fit, float, list[dict[str, Any]]]:
    best = None
    records = []
    target = signed_labels(inner.paired)
    for setting in plan.configurations(family):
        oof = np.empty(len(target))
        diagnostics = []
        for cell, validation in enumerate(inner.cells):
            mask = np.ones(len(target), dtype=bool)
            mask[validation] = False
            model = fit_model(
                family,
                setting,
                inner.features[mask],
                inner.paired[mask],
                inner.groups[mask],
                plan,
                seed + cell,
            )
            oof[validation] = model.scorer.predict(inner.features[validation])[0]
            diagnostics.append(model.diagnostics)
        loss = float(np.mean((oof - target) ** 2))
        records.append({"setting": setting, "oof_mse": loss, "inner_fit_diagnostics": diagnostics})
        if best is None or loss < best[0]:
            best = (loss, setting, oof)
    assert best is not None
    _, selected, oof = best
    fit = fit_model(family, selected, inner.features, inner.paired, inner.groups, plan, seed + 3)
    artifact = fit.scorer.artifact.model_copy(
        update={"cutoffs": fitted_cutoffs(fit, inner, oof, shares)}
    )
    return Fit(Scorer.compile(artifact), fit.diagnostics), selected, records


def linear(fit_x: np.ndarray, paired: np.ndarray, plan: Plan) -> Scorer:
    design = Design.fit(fit_x)
    slopes = ridge_coefficients((fit_x - design.mean) / design.scale, signed_labels(paired), 0.1)
    model = Linear(
        kind="ridge", mean=tuple(design.mean), scale=tuple(design.scale), coefficients=tuple(slopes)
    )
    return Scorer.compile(
        Artifact(
            clip=plan.clip_standardized_features,
            model=model,
            cutoffs=(Cut(score=None, strong_at_tie=0.5),),
        )
    )


def interactions(scorer: Scorer, fit_x: np.ndarray) -> dict[str, float]:
    low, middle, high = np.quantile(fit_x, [0.25, 0.5, 0.75], axis=0)
    pairs = [
        (a, b)
        for a, b in combinations(range(len(middle)), 2)
        if low[a] < high[a] and low[b] < high[b]
    ]
    if not pairs:
        return {}
    x = np.repeat(middle[None, :], 4 * len(pairs), axis=0)
    for i, (a, b) in enumerate(pairs):
        x[4 * i : 4 * i + 4, a] = [high[a], high[a], low[a], low[a]]
        x[4 * i : 4 * i + 4, b] = [high[b], low[b], high[b], low[b]]
    contrast = scorer.predict(x)[0].reshape(-1, 4) @ np.array([1, -1, -1, 1])
    return {
        f"{ENGINEERED_FIELDS[a]} × {ENGINEERED_FIELDS[b]}": float(val)
        for (a, b), val in zip(pairs, contrast, strict=True)
    }


def describe(scorer: Scorer, x: np.ndarray) -> dict[str, Any]:
    data = canonical(scorer.artifact.model_dump())
    digest = hashlib.sha256(data).hexdigest()
    restored = Scorer.load(data, digest)
    scores, probability = restored.predict(x)
    original_scores, original_probability = scorer.predict(x)
    if not np.array_equal(scores, original_scores) or not np.array_equal(
        probability, original_probability
    ):
        raise ValueError("Artifact round-trip changed predictions.")
    return {
        "artifact": scorer.artifact.model_dump(),
        "artifact_bytes": len(data),
        "artifact_sha256": digest,
        "parameter_count": scorer.parameter_count,
        "score": scores.tolist(),
        "probability": None if probability is None else probability.tolist(),
        "actions": np.column_stack(
            [
                Cutoff(c.score, c.strong_at_tie).strong_probability(scores)
                for c in scorer.artifact.cutoffs
            ]
        ).tolist(),
    }


def diagnostics(
    family: Family | None,
    setting: float,
    scorer: Scorer,
    inner: Inner,
    outer_x: np.ndarray,
    stress_masks: dict[str, np.ndarray],
    plan: Plan,
    seed: int,
) -> dict[str, object]:
    curve = []
    for fraction in plan.learning_fractions:
        subset = group_prefix(inner.groups, fraction, seed, "learning-curve")
        current = scorer
        if fraction < 1:
            current = (
                linear(inner.features[subset], inner.paired[subset], plan)
                if family is None
                else fit_model(
                    family,
                    setting,
                    inner.features[subset],
                    inner.paired[subset],
                    inner.groups[subset],
                    plan,
                    seed + 3,
                ).scorer
            )
        fit_score = current.predict(inner.features[subset])[0]
        curve.append(
            {
                "fraction": fraction,
                "fit_groups": len(set(inner.groups[subset])),
                "fit_requests": int(subset.sum()),
                "fit_mse": float(np.mean((fit_score - signed_labels(inner.paired[subset])) ** 2)),
                "score": current.predict(outer_x)[0].tolist(),
            }
        )
    stress = {}
    for domain, mask in stress_masks.items():
        x, y, groups = inner.features[mask], inner.paired[mask], inner.groups[mask]
        stress_scorer = (
            linear(x, y, plan)
            if family is None
            else fit_model(
                family, plan.configurations(family)[0], x, y, groups, plan, seed + 3
            ).scorer
        )
        stress[domain] = {
            "fit_groups": len(set(groups)),
            "score": stress_scorer.predict(outer_x)[0].tolist(),
        }
    return {
        "learning_curve": curve,
        "stress": stress,
        "interaction": interactions(scorer, inner.features),
    }


def controls(study: Study, shares: tuple[float, ...]) -> list[dict[str, Any]]:
    def read(name: str) -> Any:
        with gzip.open(HISTORICAL / name, "rb") as stream:
            return json.load(stream)

    saved, models = read("oof.json.gz"), read("models.json.gz")
    if tuple(saved["strong_probability_grid"]) != shares or saved["run_id"] != models["run_id"]:
        raise ValueError("Frozen reference operating points or run identity changed.")
    result = []
    for fold, r, m in zip(study.folds, saved["folds"], models["outer_folds"], strict=True):
        if (
            fold.index != r["fold"]
            or fold.index != m["outer_fold"]
            or r["requests"] != [study.rows[i].request_id for i in fold.outer]
            or r["groups"] != [study.groups[i] for i in fold.outer]
        ):
            raise ValueError("Frozen E0 reference no longer aligns with the analysis cohort.")
        ridge = m["model_records"]["ridge"]
        artifact = Artifact(
            clip=8,
            model=Linear(
                kind="ridge",
                mean=tuple(ridge["mean"]),
                scale=tuple(ridge["scale"]),
                coefficients=tuple(ridge["coefficients_intercept_first"]),
            ),
            cutoffs=tuple(Cut(**cut) for cut in ridge["cutoffs"]),
        )
        result.append(
            {
                "ridge": Scorer.compile(artifact),
                "frozen": r["predictions"]["ridge"],
                "subject": r["predictions"]["subject"],
            }
        )
    return result


def execute(
    inner: Inner,
    outer_x: np.ndarray,
    control: dict[str, Any],
    shares: tuple[float, ...],
    stress_masks: dict[str, np.ndarray],
    plan: Plan,
    seed: int,
) -> dict[str, Any]:
    reference = control["ridge"]
    ridge = describe(reference, outer_x)
    original = control["frozen"]
    gap = float(np.max(np.abs(np.asarray(ridge["score"]) - original["benefit"])))
    if gap > 1e-12 or ridge["actions"] != original["strong_probability"]:
        raise ValueError("Frozen E0 prediction parity failed.")
    ridge["score"] = original["benefit"]
    ridge["diagnostics"] = diagnostics(
        None, 0.1, reference, inner, outer_x, stress_masks, plan, seed
    )
    models = {"ridge": ridge}
    for family in FAMILIES:
        fit, selected, search = nested(family, inner, shares, plan, seed)
        row = describe(fit.scorer, outer_x)
        row.update(
            {
                "setting": selected,
                "search": search,
                "fit": fit.diagnostics,
                "diagnostics": diagnostics(
                    family, selected, fit.scorer, inner, outer_x, stress_masks, plan, seed
                ),
            }
        )
        models[family] = row
    subject = control["subject"]
    return {
        "models": models,
        "reference_max_abs_gap": gap,
        "subject": {
            "score": subject["benefit"],
            "actions": subject["strong_probability"],
            "probability": subject["distribution"],
        },
    }


def read_fold(path: Path, run_id: str, requests: list[str]) -> dict[str, Any]:
    with gzip.open(path, "rb") as stream:
        data = stream.read(MAX_FOLD_BYTES + 1)
    if len(data) > MAX_FOLD_BYTES:
        raise ValueError("Oversized nonlinear fold artifact.")
    record = json.loads(data)
    payload = record["payload"]
    if (
        record["run"] != run_id
        or record["sha256"] != hashlib.sha256(canonical(payload)).hexdigest()
        or payload["requests"] != requests
        or set(payload["models"]) != {"ridge", *FAMILIES}
    ):
        raise ValueError("Nonlinear fold identity or checksum mismatch.")
    for row in payload["models"].values():
        Scorer.load(canonical(row["artifact"]), row["artifact_sha256"])
    return payload


def registration(study: Study, x: np.ndarray) -> dict[str, Any]:
    threads = {key: os.environ.get(key) for key in THREAD_LIMITS}
    if any(value != "1" for value in threads.values()):
        raise ValueError("Set all numerical thread limits to 1 before importing NumPy.")
    locked_packages = dict(
        line.split()[0].split("==", 1)
        for line in LOCK.read_text().splitlines()
        if line and line[0].isalpha() and "==" in line
    )
    installed = {name: version(name) for name in locked_packages}
    if installed != locked_packages:
        raise ValueError("Installed research dependencies differ from the hash lock.")
    sources = (
        "features",
        "benefit_model",
        "benefit_policy",
        "benefit_folds",
        "nonlinear_plan",
        "nonlinear_model",
        "nonlinear_train",
        "nonlinear_evaluation",
        "nonlinear_experiment",
        "representation_plan",
        "representation_tradeoffs",
        "paired_math",
        "benefit_evaluation",
        "feature_signal",
        "logistic",
        "train",
        "phase4ar",
        "prepare",
        "dataset",
    )
    record = {
        "scope": "historical_development_exploratory",
        "plan_sha256": file_sha256(PLAN),
        "research_lock_sha256": file_sha256(LOCK),
        "project_lock_sha256": file_sha256(Path(__file__).parents[2] / "uv.lock"),
        "heuristic_sha256": file_sha256(
            Path(__file__).parents[2] / "sentinelgate/services/router/routing.py"
        ),
        "environment": {
            "python": platform.python_version(),
            "machine": platform.machine(),
            "threads": threads,
            "research_packages": installed,
        },
        "source_sha256": {
            name: file_sha256(Path(__file__).with_name(f"{name}.py")) for name in sources
        },
        "request_ids_sha256": hashlib.sha256(
            canonical([row.request_id for row in study.rows])
        ).hexdigest(),
        "features_sha256": hashlib.sha256(x.astype("<f8", copy=False).tobytes()).hexdigest(),
    }
    return {"run_id": hashlib.sha256(canonical(record)).hexdigest(), **record}


def run(dataset: Path, output: Path) -> None:
    from threadpoolctl import threadpool_limits

    plan = Plan.verified()
    _, reference = registered()
    shares = tuple(reference["registered_cheap_shares"])
    study = development(dataset)
    if (len(study.rows), len(set(study.groups))) != (reference["requests"], reference["groups"]):
        raise ValueError("Expected the registered analysis cohort.")
    prompts = read_prompts(study.rows)
    x = np.asarray([engineered(prompt) for prompt in prompts])
    group = np.asarray(study.groups)
    paired, ns = outcomes(study)
    audit = registration(study, x)
    run_id = audit["run_id"]
    output.mkdir(parents=True, exist_ok=True)
    publish_same(output / "registration.json", canonical(audit))
    subjects = np.asarray([row.subject for row in study.rows])
    stress_exclusions: dict[str, np.ndarray] = {
        domain: np.unique(group[subjects == domain]) for domain in plan.stress_subjects
    }
    records = []
    with threadpool_limits(limits=1):
        for fold, control in zip(study.folds, controls(study, shares), strict=True):
            idx, inner_cells = partition(fold, group)
            requests = [study.rows[i].request_id for i in fold.outer]
            path = output / f"fold-{fold.index}.json.gz"
            if not path.exists():
                inner = Inner(x[idx], paired[idx], ns[idx], group[idx], inner_cells)
                masks = {
                    domain: ~np.isin(group[idx], excluded)
                    for domain, excluded in stress_exclusions.items()
                }
                row = execute(
                    inner, x[fold.outer], control, shares, masks, plan, plan.seed + 100 * fold.index
                )
                publish_same(path, envelope(run_id, {"requests": requests, **row}))
            records.append(read_fold(path, run_id, requests))
            print(f"Verified outer fold {fold.index}.", flush=True)
        report = evaluate(
            study,
            paired,
            ns,
            records,
            shares,
            np.asarray([prompt.heuristic()[1] != "simple" for prompt in prompts], dtype=float),
            plan.seed,
            plan.bootstrap_draws,
        )
    publish_same(output / "results.json", canonical({"run_id": run_id, **report}))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    run(args.dataset, args.output)


if __name__ == "__main__":
    main()
