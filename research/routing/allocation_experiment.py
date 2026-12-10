"""Run the preregistered constrained-routing study on historical development groups."""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import platform
from dataclasses import asdict
from importlib.metadata import version
from pathlib import Path
from typing import Annotated, Any, Literal

import numpy as np
from pydantic import Field

from research.routing.allocation import NS_PER_UNIT, fractional, strong_probabilities
from research.routing.allocation_cost import (
    CostFit,
    fit_nested,
    price_scenario,
    price_vector,
    quote,
)
from research.routing.allocation_lp import Limits, Values, certificate, solve
from research.routing.allocation_replay import Mode, Recorded, Stream, replay
from research.routing.allocation_report import summarize
from research.routing.benefit_experiment import canonical, publish_same
from research.routing.benefit_folds import ARTIFACTS
from research.routing.benefit_policy import budget_cutoffs
from research.routing.dataset import SourceManifest, StrictRecord, file_sha256
from research.routing.features import engineered
from research.routing.nonlinear_experiment import controls, linear, partition, read_fold
from research.routing.nonlinear_model import Cut
from research.routing.nonlinear_plan import Plan as NonlinearPlan
from research.routing.paired_math import observed_pairs
from research.routing.prepare import SOURCE
from research.routing.representation_plan import Study, development, registered
from research.routing.train import read_prompts

HERE = Path(__file__).parent
EVIDENCE = ARTIFACTS / "phase4br4"
CANDIDATES = ARTIFACTS / "phase4br3"
REPO = HERE.parents[1]
PRE = Annotated[float, Field(ge=0, le=1, allow_inf_nan=False)]


class Plan(StrictRecord):
    schema_version: Literal[1]
    checkpoint: Literal["8b4aeaf"]
    strong_shares: tuple[PRE, ...] = Field(min_length=7, max_length=7)
    primary_share: PRE
    price_ratios: tuple[tuple[int, int], tuple[int, int], tuple[int, int]]
    cost_penalties: tuple[float, float]
    benefit_stress_penalty: PRE
    residual_quantile: PRE
    seed: int
    bootstrap_draws: Annotated[int, Field(ge=1, le=2000)]
    stream_seeds: tuple[int, int, int]
    dual_steps: tuple[float, float, float]
    maximum_online_penalty: Annotated[float, Field(gt=0, le=64)]
    quality_stress_floors: tuple[PRE, PRE]
    profile_workers: tuple[Literal[1], Literal[4], Literal[16]]
    profile_rows_per_fold: Annotated[int, Field(ge=1, le=16)]
    profile_repeats: Annotated[int, Field(ge=1, le=8)]
    latency_budget_ms: Literal[2]


def load_plan() -> Plan:
    return Plan.model_validate_json((EVIDENCE / "plan.json").read_bytes())


def previous() -> dict[str, Any]:
    for line in (CANDIDATES / "SHA256SUMS").read_text().splitlines():
        digest, name = line.split()
        if file_sha256(CANDIDATES / name) != digest:
            raise ValueError(f"R.3 evidence digest changed: {name}.")
    p, r, res, repeat = (
        json.loads((CANDIDATES / name).read_bytes())
        for name in ("results.json", "review.json", "resources.json", "resources-repeat.json")
    )
    m = p["policies"]["exact"]["matched_to_ridge"]
    return {
        "run_id": p["run_id"],
        "replayed_decisions": r["independently_verified_scalar_actions"],
        "verified_frontier_comparisons": r["independently_verified_matched_pairs"],
        "ridge_quality": p["policies"]["ridge"]["grid"][2]["quality"],
        "exact_quality": p["policies"]["exact"]["grid"][2]["quality"],
        "exact_matched_quality_delta": m["quality_delta_at_common_cost"],
        "exact_matched_95": m["quality_delta_paired_95"],
        "conditional_cost_delta": m["cost_delta_at_common_quality"],
        "conditional_cost_feasible": m["cost_feasible_draws"],
        "conditional_cost_infeasible": p["bootstrap_draws"] - m["cost_feasible_draws"],
        "ridge_mse": p["policies"]["ridge"]["benefit_mse"],
        "exact_mse": p["policies"]["exact"]["benefit_mse"],
        "exact_serial_p95": res["summary"]["exact"]["warm_serial_max_fold_stage_p95_ms"][
            "complete"
        ],
        "concurrent_p95": {
            name: [
                a["summary"][name]["warm_max_fold_submission_to_decision_p95_ms"]["16"]
                for a in (res, repeat)
            ]
            for name in ("ridge", "exact")
        },
        "oracle_quality": p["oracle"]["max_quality"],
    }


def freeze_candidate(
    study: Study,
    x: np.ndarray,
    paired: np.ndarray,
    ns: np.ndarray,
    frozen: list[dict[str, Any]],
    plan: Plan,
    path: Path,
) -> None:
    oof = np.empty(len(x))
    for fold, source in zip(study.folds, frozen, strict=True):
        oof[fold.outer] = source["frozen"]["benefit"]
    fit = linear(x, paired, NonlinearPlan.verified())
    cut = budget_cutoffs(oof, ns, (1 - plan.primary_share,))[0]
    artifact = fit.artifact.model_copy(update={"cutoffs": (Cut(**asdict(cut)),)})
    data = {
        "scope": "fresh_evaluation_only",
        "ridge_fit_rows": len(x),
        "ridge_fit_groups": len(set(study.groups)),
        "ridge_penalty": 0.1,
        "artifact": artifact.model_dump(),
        "artifact_sha256": hashlib.sha256(canonical(artifact.model_dump())).hexdigest(),
        "analytic_mixture_strong_probability": plan.primary_share,
        "seeds": plan.stream_seeds,
        "cohort_sha256": hashlib.sha256(
            canonical([row.request_id for row in study.rows])
        ).hexdigest(),
        "fresh_protocol_sha256": file_sha256(REPO / "docs/research/FRESH_PAIRED_EVALUATION.md"),
        "feature_source_sha256": file_sha256(HERE / "features.py"),
        "routing_heuristic_source_sha256": file_sha256(
            REPO / "sentinelgate/services/router/routing.py"
        ),
        "training_data_sha256": file_sha256(SOURCE),
    }
    publish_same(path, canonical(data))


def compute_costs(
    x: np.ndarray,
    obs: np.ndarray,
    fit: CostFit,
    price: np.ndarray,
    rule: str,
    quantile: float,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    if rule == "constant":
        return quote(fit.constant_oof, price), quote(fit.mean.predict(x), price), np.zeros(2)
    hist = quote(fit.selected_oof, price)
    out = quote(fit.selected.predict(x), price)
    widths = np.quantile(np.abs(quote(obs, price) - hist), quantile, axis=0)
    return hist, out, widths


def conservative(cost: np.ndarray, widths: np.ndarray) -> np.ndarray:
    return np.column_stack(((cost[:, 0] - widths[0]).clip(0), cost[:, 1] + widths[1]))


def validate_fractional(
    benefit: np.ndarray, costs: np.ndarray, budget: float, strong: np.ndarray
) -> float:
    quality = np.column_stack(((1 - benefit) / 2, (1 + benefit) / 2))
    zeros = np.zeros_like(quality)
    result = solve(
        Values(quality, costs, zeros, zeros, np.ones_like(quality, dtype=bool)),
        Limits(spend=budget / len(costs)),
        "quality",
    )
    if result is None:
        raise ArithmeticError("Independent allocation LP returned infeasible.")
    difference = float(abs(np.dot(strong - result.strong, benefit)))
    if difference > 1e-7:
        raise ArithmeticError("Fractional allocation and independent LP disagree.")
    return difference


def archive_columns(
    strong_shares: tuple[float, ...], cheap_shares: tuple[float, ...]
) -> np.ndarray:
    # R.1 and R.3 archive columns are ordered by cheap share. Align by
    # meaning, including the endpoints, before comparing common targets.
    match = np.isclose(np.asarray(strong_shares)[:, None] + cheap_shares, 1, rtol=0, atol=1e-12)
    if not (np.all(match.sum(axis=0) == 1) and np.all(match.sum(axis=1) == 1)):
        raise ValueError("Registered strong shares and archived cheap shares disagree.")
    return match.argmax(axis=1)


def folds(
    study: Study,
    x: np.ndarray,
    paired: np.ndarray,
    tokens: np.ndarray,
    prices: np.ndarray,
    frozen: list[dict[str, Any]],
    predecessor: dict[str, Any],
    plan: Plan,
    cheap_shares: tuple[float, ...],
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    groups = np.asarray(study.groups)
    shares = plan.strong_shares
    n, width, anchor = len(x), len(shares), shares.index(plan.primary_share)
    controls = ("ridge", "exact_boosting", "mixture", "constant", "request_cost", "pessimistic")
    predictions = {
        str(ratio): {name: np.empty((n, width)) for name in controls} for ratio in plan.price_ratios
    }
    forecasts = {
        "mean": np.empty_like(tokens, dtype=float),
        "request_cost": np.empty_like(tokens, dtype=float),
    }
    np_shares = np.asarray(shares)
    columns = archive_columns(shares, cheap_shares)
    nonlinear = NonlinearPlan.verified()
    models = []
    streams = []
    target_reports = []
    maximum_lp_gap = 0.0
    for fold, saved in zip(study.folds, frozen, strict=True):
        ii, cells = partition(fold, groups)
        out = fold.outer
        ridge = saved["ridge"]
        benefit = np.asarray(saved["frozen"]["benefit"])
        old_grid = np.asarray(saved["frozen"]["strong_probability"])[:, columns]
        old_exact = read_fold(
            CANDIDATES / f"fold-{fold.index}.json.gz",
            predecessor["run_id"],
            [study.rows[i].request_id for i in out],
        )["models"]["exact"]["actions"]
        inner = np.empty(len(ii))
        for v in cells:
            m = np.ones(len(ii), dtype=bool)
            m[v] = False
            inner[v] = linear(x[ii[m]], paired[ii[m]], nonlinear).predict(x[ii[v]])[0]
        fit = fit_nested(x[ii], tokens[ii], cells, prices, plan.cost_penalties)
        forecasts["mean"][out] = fit.mean.predict(x[out])
        forecasts["request_cost"][out] = fit.selected.predict(x[out])
        fold_record: dict[str, Any] = {
            "fold": fold.index,
            "penalty": fit.penalty,
            "inner_incremental_cost_mse_ns_squared": fit.errors,
            "ridge": ridge.artifact.model_dump(),
            "cost_models": {
                name: {k: v.tolist() for k, v in asdict(model).items()}
                for name, model in (("constant", fit.mean), ("request_cost", fit.selected))
            },
        }
        for ratio in plan.price_ratios:
            key = str(ratio)
            reported = predictions[key]
            reported["ridge"][out] = old_grid
            reported["exact_boosting"][out] = np.asarray(old_exact)[:, columns]
            reported["mixture"][out] = np_shares
            price = price_scenario(prices, ratio)
            nominal = quote(fit.selected_oof, price) / NS_PER_UNIT
            # Use the same inner nominal spend target for both cost models and the stress case.
            budgets = [
                math.fsum(nominal[:, 0] * (1 - share) + nominal[:, 1] * share) for share in shares
            ]
            for rule in ("constant", "request_cost", "pessimistic"):
                hist, prediction, widths = compute_costs(
                    x[out], tokens[ii], fit, price, rule, plan.residual_quantile
                )
                bi, bo = inner, benefit
                if rule == "pessimistic":
                    hist, prediction = conservative(hist, widths), conservative(prediction, widths)
                    bi, bo = (
                        (inner - plan.benefit_stress_penalty).clip(-1, 1),
                        (benefit - plan.benefit_stress_penalty).clip(-1, 1),
                    )
                for index, budget in enumerate(budgets):
                    result = fractional(bi, hist / NS_PER_UNIT, budget)
                    if result.dual is None:
                        a = (prediction[:, 1] < prediction[:, 0]).astype(float)
                    else:
                        a = strong_probabilities(result.dual, bo, prediction / NS_PER_UNIT)
                    reported[rule][out, index] = a
                    target_reports.append(
                        {
                            "fold": fold.index,
                            "price_ratio": ratio,
                            "policy": rule,
                            "share": shares[index],
                            "inner_total_budget": budget,
                            "min_inner_spend": result.minimum_spend,
                            "inner_expected_spend": result.spend,
                            "dual": asdict(result.dual) if result.dual else None,
                            "mean_outer_expected_spend": float(
                                np.mean(prediction[:, 0] * (1 - a) + prediction[:, 1] * a)
                                / NS_PER_UNIT
                            ),
                        }
                    )
                    if ratio == (1, 1) and index == anchor and rule == "constant":
                        fold_record["constant_dual"] = asdict(result.dual) if result.dual else None
                    if ratio == (1, 1) and index == anchor and rule == "request_cost":
                        if result.dual is None or result.strong is None:
                            raise ValueError(
                                "Registered nominal streaming target is infeasible in the training model."
                            )
                        maximum_lp_gap = max(
                            maximum_lp_gap,
                            validate_fractional(bi, hist / NS_PER_UNIT, budget, result.strong),
                        )
                        target_ns = round(budget * NS_PER_UNIT / len(ii))
                        fold_record.update(
                            {"target_ns": target_ns, "initial_dual": asdict(result.dual)}
                        )
                        stream_modes: list[tuple[Mode, float]] = [
                            ("static", 0),
                            ("fixed", 0),
                            ("pacing", 1),
                            ("hard", 0),
                            *(("adaptive", step) for step in plan.dual_steps),
                        ]
                        for seed in plan.stream_seeds:
                            rng = np.random.default_rng(seed + fold.index * 100)
                            draws = rng.random(len(out))
                            for shift in (
                                (False, True) if seed == plan.stream_seeds[0] else (False,)
                            ):
                                order = (
                                    np.argsort(x[out, 2], kind="stable")
                                    if shift
                                    else rng.permutation(len(out))
                                )
                                stream = Stream(
                                    benefit, prediction, old_grid[:, anchor], order, draws
                                )
                                for mode, eta in stream_modes:
                                    replayed = replay(
                                        stream,
                                        Recorded(paired[out], quote(tokens[out], price)),
                                        baseline=result.dual,
                                        target_ns=target_ns,
                                        mode=mode,
                                        cap=plan.maximum_online_penalty,
                                        eta=eta,
                                    )
                                    streams.append(
                                        {
                                            "fold": fold.index,
                                            "seed": seed,
                                            "short_first": shift,
                                            "policy": mode,
                                            "eta": eta,
                                            **replayed,
                                        }
                                    )
        models.append(fold_record)
        print(f"Completed allocation fold {fold.index}.", flush=True)
    cost_metrics = {}
    historical = quote(tokens, prices)
    for name, vals in forecasts.items():
        error = quote(vals, prices) - historical
        cost_metrics[name] = {
            "per_action_mae_usd_per_1000": (np.abs(error).mean(axis=0) / NS_PER_UNIT).tolist(),
            "per_action_bias_usd_per_1000": (error.mean(axis=0) / NS_PER_UNIT).tolist(),
            "increment_mae_usd_per_1000": float(np.abs(np.diff(error)).mean() / NS_PER_UNIT),
            "increment_rmse_usd_per_1000": float(
                np.sqrt(np.mean(np.diff(error) ** 2)) / NS_PER_UNIT
            ),
            "increment_absolute_p90_usd_per_1000": float(
                np.quantile(np.abs(np.diff(error)), 0.9) / NS_PER_UNIT
            ),
            "token_mae": np.abs(vals - tokens).mean(axis=0).tolist(),
        }
    return {
        "predictions": predictions,
        "targets": target_reports,
        "streams": streams,
        "cost_metrics": cost_metrics,
        "maximum_fractional_LP_objective_gap": maximum_lp_gap,
    }, models


def run(dataset: Path, output: Path, freeze_only: bool = False) -> None:
    plan = load_plan()
    prior = previous()
    _, rhs = registered()
    frozen = controls(study := development(dataset), tuple(rhs["registered_cheap_shares"]))
    source = SourceManifest.model_validate_json(SOURCE.read_bytes())
    records, missing = observed_pairs(study.rows, source.roles)
    if any(missing.values()) or len(records) != rhs["requests"]:
        raise ValueError("The experiment needs identical complete paired development outcomes.")
    x = np.asarray([engineered(p) for p in read_prompts(study.rows)])
    tokens = np.array(
        [
            [p.input_tokens[0], p.output_tokens[0], p.input_tokens[1], p.output_tokens[1]]
            for p in records
        ],
        dtype=np.int64,
    )
    paired = np.asarray([p.quality for p in records])
    ns = np.asarray([p.cost_ns for p in records], dtype=np.int64)
    prices = price_vector(source)
    if not np.array_equal(quote(tokens, prices), ns):
        raise ValueError("Historical price provenance does not reproduce its estimates.")
    output.mkdir(parents=True, exist_ok=True)
    freeze_candidate(study, x, paired, ns, frozen, plan, output / "candidate.json")
    if freeze_only:
        return
    subjects = np.asarray([r.subject for r in study.rows])
    anchor = plan.strong_shares.index(plan.primary_share)
    result, models = folds(
        study, x, paired, tokens, prices, frozen, prior, plan, tuple(rhs["registered_cheap_shares"])
    )
    scenarios = {
        str(ratio): summarize(
            paired,
            quote(tokens, price_scenario(prices, ratio)),
            study.groups,
            subjects,
            result["predictions"][str(ratio)],
            plan.strong_shares,
            anchor,
            plan.quality_stress_floors,
            plan.seed,
            plan.bootstrap_draws,
            slice_report=(ratio == (1, 1)),
        )
        for ratio in plan.price_ratios
    }
    del result["predictions"]
    run_metadata = {
        "plan_sha256": file_sha256(EVIDENCE / "plan.json"),
        "candidate_sha256": file_sha256(output / "candidate.json"),
        "source_sha256": {
            p.name: file_sha256(p)
            for p in sorted(HERE.glob("allocation*.py"))
            if p.stem
            in (
                "allocation",
                "allocation_cost",
                "allocation_experiment",
                "allocation_replay",
                "allocation_report",
                "allocation_lp",
            )
        },
        "source_manifest_sha256": file_sha256(SOURCE),
        "python": platform.python_version(),
        "machine": platform.machine(),
        "numpy": np.__version__,
        "scipy": version("scipy"),
        "project_lock_sha256": file_sha256(REPO / "uv.lock"),
        "research_lock_sha256": file_sha256(HERE / "requirements-nonlinear.txt"),
    }
    run_id = hashlib.sha256(canonical(run_metadata)).hexdigest()
    publish_same(output / "fold_models.json", canonical({"run_id": run_id, "folds": models}))
    publish_same(
        output / "results.json",
        canonical(
            {
                "scope": "quarantined_historical_development_exploratory_only",
                "run_id": run_id,
                "registration": run_metadata,
                "requests": len(x),
                "groups": len(set(study.groups)),
                "previous": prior,
                "price_ns_per_token": prices.tolist(),
                "price_scenario": source.price_scenario.model_dump(),
                "scenarios": scenarios,
                "finite_multi_constraint_certificate": certificate(),
                **result,
            }
        ),
    )


def main() -> None:
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--dataset", required=True, type=Path)
    cli.add_argument("--output", required=True, type=Path)
    cli.add_argument("--freeze-only", action="store_true")
    args = cli.parse_args()
    run(args.dataset, args.output, args.freeze_only)


if __name__ == "__main__":
    main()
