"""Independently replay routing, solve frontier constraints and summarize diagnostics."""

from __future__ import annotations

import argparse
import json
import math
from collections import defaultdict
from pathlib import Path
from typing import Any

import numpy as np

from research.routing.benefit_experiment import canonical
from research.routing.dataset import file_sha256
from research.routing.features import engineered
from research.routing.nonlinear_experiment import read_fold, registration
from research.routing.nonlinear_model import Scorer
from research.routing.nonlinear_plan import FAMILIES, Plan
from research.routing.representation_plan import development, outcomes
from research.routing.research_io import publish_json
from research.routing.train import read_prompts


def linear_program(points: np.ndarray, budget: float) -> float | None:
    from scipy.optimize import linprog

    # Each optimization variable is a mixture weight on a frozen operating point.
    solution = linprog(
        -points[:, 1],
        A_ub=[points[:, 0]],
        b_ub=[budget],
        A_eq=[np.ones(len(points))],
        b_eq=[1.0],
        bounds=(0, 1),
        method="highs",
    )
    if solution.status == 2:
        return None
    if not solution.success:
        raise ValueError(f"Independent frontier LP failed with status {solution.status}.")
    return float(-solution.fun)


def compare(a: float | None, b: float | None, tolerance: float = 1e-11) -> None:
    if a is None or b is None:
        if a is not b:
            raise ValueError("Independent computation changed feasibility.")
    elif abs(a - b) > tolerance:
        raise ValueError(f"Independent computation changed an estimate: {a} vs {b}.")


def independent_bootstrap(
    groups: tuple[str, ...], values: np.ndarray, seed: int, draws: int
) -> np.ndarray:
    positions: dict[str, list[int]] = defaultdict(list)
    for i, group in enumerate(groups):
        positions[group].append(i)
    ordered = [positions[key] for key in sorted(positions)]
    counts = np.asarray([len(indices) for indices in ordered])
    totals = np.asarray([values[indices].sum(axis=0) for indices in ordered])
    rng = np.random.default_rng(seed)
    sampled = []
    for _ in range(draws):
        weights = np.bincount(rng.integers(len(ordered), size=len(ordered)), minlength=len(ordered))
        sampled.append((weights @ totals) / (weights @ counts))
    return np.asarray(sampled)


def scalar_optimum(cost: np.ndarray, benefit: np.ndarray, budget: float) -> float:
    best = max(
        (v for c, v in zip(cost, benefit, strict=True) if c <= budget + 1e-12), default=np.nan
    )
    for i in range(len(cost)):
        for j in range(len(cost)):
            if cost[i] < budget < cost[j]:
                w = (budget - cost[i]) / (cost[j] - cost[i])
                mixed = (1 - w) * benefit[i] + w * benefit[j]
                if np.isnan(best) or mixed > best:
                    best = mixed
    return float(best)


def distribution(draws: np.ndarray) -> dict[str, Any]:
    finite = draws[np.isfinite(draws)]
    return {
        "bounds": np.quantile(finite, [0.025, 0.975]).tolist() if len(finite) else None,
        "feasible_draws": len(finite),
    }


def resampling_check(
    values: np.ndarray, groups: tuple[str, ...], seed: int, draws: int
) -> dict[str, Any]:
    sample = independent_bootstrap(groups, values, seed, draws)
    q, c = [], []
    for row in sample:
        cq, cc, rq, rc = np.split(row, 4)
        q.append(scalar_optimum(cc, cq, rc[2]) - scalar_optimum(rc, rq, rc[2]))
        c.append(scalar_optimum(-rq, -rc, -rq[2]) - scalar_optimum(-cq, -cc, -rq[2]))
    return {
        "seed": seed,
        "quality": distribution(np.asarray(q)),
        "cost": distribution(np.asarray(c)),
    }


def selected(result: dict[str, Any], resources: dict[str, Any], plan: Plan) -> dict[str, Any]:
    rows = {}
    for name in FAMILIES:
        quality = result["policies"][name]["matched_to_ridge"]
        checks = {
            "minimum_quality_gain": quality["quality_delta_at_common_cost"] is not None
            and quality["quality_delta_at_common_cost"] >= plan.minimum_gain,
            "positive_lower_bound": bool(
                quality["quality_delta_paired_95"] and quality["quality_delta_paired_95"][0] > 0
            ),
            "cost_at_matched_quality": quality["cost_delta_at_common_quality"] is not None
            and quality["cost_delta_at_common_quality"] <= 0,
            "local_latency_screen": resources["summary"][name]["warm_local_screen_passed"],
        }
        rows[name] = {"gates": checks, "eligible_for_further_research": all(checks.values())}
    return {
        "reference": "ridge",
        "any_eligible_research_challenger": any(
            r["eligible_for_further_research"] for r in rows.values()
        ),
        "candidate_gates": rows,
    }


def review(dataset: Path, evidence: Path, resources_path: Path) -> dict[str, Any]:
    study = development(dataset)
    plan = Plan.verified()
    paired, ns = outcomes(study)
    target = paired[:, 1] - paired[:, 0]
    prompts = read_prompts(study.rows)
    x = np.asarray([engineered(prompt) for prompt in prompts])
    subjects = np.asarray([row.subject for row in study.rows])
    audit = registration(study, x)
    result = json.loads((evidence / "results.json").read_bytes())
    resources = json.loads(resources_path.read_bytes())
    if result["run_id"] != audit["run_id"] or resources["run_id"] != audit["run_id"]:
        raise ValueError("Review evidence mixes experiment registrations.")

    actions = {name: np.empty((len(x), 7)) for name in result["policies"]}
    actions["always_cheap"][:] = 0
    actions["always_strong"][:] = 1
    actions["expected_mixture"][:] = [1, 0.9, 0.75, 0.5, 0.25, 0.1, 0]
    actions["heuristic"][:] = np.asarray([p.heuristic()[1] != "simple" for p in prompts])[:, None]
    diagnostics: dict[str, list[Any]] = defaultdict(list)
    verified_actions = 0
    max_score_delta = 0.0
    for fold in study.folds:
        requests = [study.rows[i].request_id for i in fold.outer]
        data = read_fold(evidence / f"fold-{fold.index}.json.gz", audit["run_id"], requests)
        actions["subject"][fold.outer] = data["subject"]["actions"]
        for name, row in data["models"].items():
            model = Scorer.load(canonical(row["artifact"]), row["artifact_sha256"])
            for local, i in enumerate(fold.outer):
                output, _ = model.predict(x[i : i + 1])
                score = float(output[0])
                max_score_delta = max(max_score_delta, abs(score - row["score"][local]))
                for j, cut in enumerate(model.artifact.cutoffs):
                    expected = (
                        cut.strong_at_tie
                        if cut.score is None or score == cut.score
                        else float(score > cut.score)
                    )
                    compare(expected, row["actions"][local][j], 0)
                    actions[name][i, j] = expected
                    verified_actions += 1
            diag = row["diagnostics"]
            curves = [
                {
                    **{key: value for key, value in point.items() if key != "score"},
                    "outer_mse": float(
                        np.mean((np.asarray(point["score"]) - target[fold.outer]) ** 2)
                    ),
                }
                for point in diag["learning_curve"]
            ]
            stress = {}
            for domain, point in diag["stress"].items():
                mask = subjects[fold.outer] == domain
                masked_target = target[fold.outer][mask]
                normal = np.asarray(row["score"])[mask]
                held = np.asarray(point["score"])[mask]
                if mask.any():
                    stress[domain] = {
                        "fit_groups": point["fit_groups"],
                        "outer_requests": int(mask.sum()),
                        "seen_domain_mse": float(np.mean((normal - masked_target) ** 2)),
                        "excluded_domain_mse": float(np.mean((held - masked_target) ** 2)),
                    }
            fit = row.get("fit", {})
            diagnostics[name].append(
                {
                    "fold": fold.index,
                    "setting": row.get("setting"),
                    "parameters": row["parameter_count"],
                    "interaction": diag["interaction"],
                    "learning_curve": curves,
                    "stress": stress,
                    "epochs": fit.get("epochs"),
                    "selection_curve": fit.get("selection_curve"),
                    "refit_curve": fit.get("refit_curve"),
                    "training_library_parity": fit.get("max_sklearn_fit_score_delta"),
                }
            )
    if max_score_delta > 1e-12:
        raise ValueError("Singleton inference does not match archived batch scores.")

    value: dict[str, np.ndarray] = {}
    points: dict[str, np.ndarray] = {}
    for name, a in actions.items():
        values = np.column_stack(
            (
                paired[:, :1] * (1 - a) + paired[:, 1:] * a,
                (ns[:, :1] * (1 - a) + ns[:, 1:] * a) / 1e6,
            )
        )
        value[name] = values
        quality_grid, cost_grid = np.split(
            np.asarray([math.fsum(col) / len(x) for col in values.T]), 2
        )
        points[name] = np.column_stack((cost_grid, quality_grid))
        for i, row in enumerate(result["policies"][name]["grid"]):
            compare(float(quality_grid[i]), row["quality"])
            compare(float(cost_grid[i]), row["estimated_usd_per_1000"])

    checked = 0
    for name, candidate in points.items():
        for reference in ("ridge", "expected_mixture"):
            base = points[reference]
            cost, quality = base[2]
            q, rq = linear_program(candidate, cost), linear_program(base, cost)
            c, rc = (
                linear_program(-candidate[:, ::-1], -quality),
                linear_program(-base[:, ::-1], -quality),
            )
            assert rq is not None and rc is not None
            reported = result["policies"][name][
                "matched_to_" + ("mixture" if reference == "expected_mixture" else reference)
            ]
            compare(None if q is None else q - rq, reported["quality_delta_at_common_cost"])
            compare(None if c is None else rc - c, reported["cost_delta_at_common_quality"])
            checked += 1
    values = np.column_stack((value["exact"], value["ridge"]))
    checking = [
        resampling_check(values, study.groups, seed, plan.bootstrap_draws)
        for seed in (plan.seed, plan.seed + 1)
    ]
    original = result["policies"]["exact"]["matched_to_ridge"]
    for kind in ("quality", "cost"):
        delta = checking[0][kind]
        if delta["feasible_draws"] != original[f"{kind}_feasible_draws"]:
            raise ValueError("Independent bootstrap changed feasibility counts.")
        for ours, theirs in zip(delta["bounds"], original[f"{kind}_delta_paired_95"], strict=True):
            compare(float(ours), float(theirs))

    group = np.asarray(study.groups)
    disagreement = target != 0
    difference = np.column_stack(
        [(actions[name][:, 2] - actions["ridge"][:, 2]) * target for name in FAMILIES]
    )
    deltas = independent_bootstrap(
        tuple(group[disagreement]), difference[disagreement], plan.seed, plan.bootstrap_draws
    )
    return {
        "run_id": audit["run_id"],
        "review_source_sha256": file_sha256(Path(__file__)),
        "independently_verified_scalar_actions": verified_actions,
        "maximum_singleton_batch_score_delta": max_score_delta,
        "independently_verified_matched_pairs": checked,
        "exact_vs_ridge_bootstrap_seed_check": checking,
        "fixed_share_disagreement_quality_delta_paired_95": {
            name: distribution(deltas[:, i]) for i, name in enumerate(FAMILIES)
        },
        "diagnostics": diagnostics,
        "selection": selected(result, resources, plan),
    }


def main() -> None:
    cli = argparse.ArgumentParser(description=__doc__)
    for name in ("dataset", "evidence", "resources", "output"):
        cli.add_argument(f"--{name}", type=Path, required=True)
    args = cli.parse_args()
    if args.output.exists():
        cli.error("Use a fresh review output.")
    publish_json(args.output, review(args.dataset, args.evidence, args.resources))


if __name__ == "__main__":
    main()
