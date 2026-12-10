"""Consolidate completed routing studies while preserving their comparison scopes."""

from __future__ import annotations

import argparse
from collections.abc import Sequence
from pathlib import Path
from typing import Annotated, Any, Literal

import numpy as np
from pydantic import Field

from research.routing.allocation import nondominated
from research.routing.benefit_experiment import canonical, publish_same
from research.routing.consolidation import (
    ARTIFACTS,
    EVIDENCE,
    KNOWN_ARCHIVES,
    ROOT,
    plan,
    protect_frozen,
    read_json,
    verify_manifest,
)
from research.routing.dataset import Digest, StrictRecord, file_sha256
from research.routing.prepare import SOURCE

Status = Literal[
    "supported_development_evidence",
    "inconclusive",
    "negative_result",
    "computationally_infeasible",
    "awaiting_independent_validation",
]
Unit = Annotated[float, Field(ge=0, le=1, allow_inf_nan=False)]
Price = Annotated[float, Field(ge=0, allow_inf_nan=False)]


class Source(StrictRecord):
    path: str
    sha256: Digest


class Claim(StrictRecord):
    experiment_id: str
    dataset_revision: str
    cohort: str
    requests: int | None
    groups: int | None
    representation: str
    model_configuration: dict[str, Any]
    objective: str
    quality: Unit | None
    estimated_usd_per_1000: Price | None
    effect: dict[str, Any]
    computation: dict[str, Any]
    reproducibility: str
    limitations: tuple[str, ...]
    status: Status
    promotion_eligible: Literal[False] = False
    evidence: tuple[Source, ...] = Field(min_length=1)


class Ledger(StrictRecord):
    schema_version: Literal[1]
    prices: str
    historical_frozen_sha256: dict[str, Digest]
    cohort_contracts: dict[str, Any]
    claims: tuple[Claim, ...] = Field(min_length=1)
    descriptive_matched_benchmark_pareto: dict[str, Any]


def source(path: Path, root: Path = ROOT) -> Source:
    target = path.resolve()
    if not target.is_relative_to(root.resolve()):
        raise ValueError("Evidence must resolve within this repository.")
    return Source(path=target.relative_to(root.resolve()).as_posix(), sha256=file_sha256(target))


def verify_ledger(ledger: Ledger, root: Path = ROOT) -> None:
    seen = set()
    for item in ledger.claims:
        if item.experiment_id in seen:
            raise ValueError("Duplicate experiment ID.")
        seen.add(item.experiment_id)
        for ref in item.evidence:
            if source(root / ref.path, root) != ref:
                raise ValueError("Evidence artifact checksum or path mismatch.")


class Builder:
    """Carry explicit cohort identities and consistent source attribution into each row."""

    def __init__(self, revision: str, diagnosis: dict[str, Any]) -> None:
        self.revision = revision
        self.cohorts = diagnosis["cohorts"]
        self.rows: list[Claim] = []

    def add(
        self,
        name: str,
        cohort: str,
        representation: str,
        objective: str,
        settings: dict[str, Any],
        evidence: tuple[Path, ...],
        status: Status,
        *,
        value: dict[str, Any] | None = None,
        effect: dict[str, Any] | None = None,
        computation: dict[str, Any] | None = None,
        limit: str,
        reproduced: str = "Archived checksummed run and recorded verification.",
        rows: int | None = None,
        groups: int | None = None,
        revision: str | None = None,
    ) -> None:
        if cohort in self.cohorts:
            rows = self.cohorts[cohort]["requests"]
            groups = self.cohorts[cohort]["groups"]
        point = value or {}
        self.rows.append(
            Claim(
                experiment_id=name,
                dataset_revision=revision or self.revision,
                cohort=cohort,
                requests=rows,
                groups=groups,
                representation=representation,
                model_configuration=settings,
                objective=objective,
                quality=point.get("quality"),
                estimated_usd_per_1000=point.get("estimated_usd_per_1000"),
                effect=effect or {},
                computation=computation or {},
                reproducibility=reproduced,
                limitations=(limit,),
                status=status,
                evidence=tuple(source(p) for p in evidence),
            )
        )


def statistics(row: dict[str, Any]) -> dict[str, Any]:
    return {
        key: value
        for key, value in row.items()
        if key not in ("resource_screen", "maximum_fit_matrix_bytes")
    }


def initial(builder: Builder) -> None:
    phase = ARTIFACTS / "mmlu-prox-en-v1"
    arc = ARTIFACTS / "phase4ar"
    audit = read_json(arc / "data-audit.json")
    builder.add(
        "4A/paired-corpus",
        "historical_source_forensics",
        "historical prompt inventory",
        "Verify source and paired records",
        {"paired_rows": audit["paired_rows"]},
        (arc / "data-audit.json",),
        "supported_development_evidence",
        effect={"duplicate_sensitivity": audit["duplicate_sensitivity"]},
        rows=audit["paired_rows"],
        limit="Corpus provenance and label checks do not establish production representativeness.",
    )
    for label in ("primary", "feature-pilot"):
        path = phase / label / "development.json"
        d = read_json(path)
        for features, metric in d["predictors"].items():
            builder.add(
                f"4B/{label}/{features}",
                f"original_validation_{label}",
                features,
                "L2 binary logistic correctness",
                {"candidate_models": list(metric)},
                (path,),
                "inconclusive",
                effect={"per_model_validation_metrics": metric},
                rows=d["paired_validation_rows"],
                computation={
                    "measurement_id": f"original-validation-{label}",
                    "feature": d["feature_latency"][features],
                    "archive_fit_seconds": d["fitting_seconds"],
                    "peak_process_rss_bytes": d["process_peak_rss_bytes"],
                },
                limit="Original validation training diagnostic. Cohorts and downstream objectives differ from the quarantined signed-benefit studies.",
            )
    replay = read_json(arc / "historical-replay.json")
    builder.add(
        "4C/retired-calibrated-router",
        "retired_historical_test_summary",
        "engineered",
        "Calibrated model correctness and frozen cost-aware rule",
        {"calibrator": "Platt", "comparison": "always strong and fixed 25% cheap"},
        (arc / "historical-replay.json", phase / "evaluation/frozen-plan.json"),
        "negative_result",
        value=replay["historical_replay"]["calibrated"],
        effect={
            "quality_delta_95_vs_always_strong": replay["calibrated_minus_always_strong_95pct"],
            "comparators": {
                k: v for k, v in replay["historical_replay"].items() if k != "calibrated"
            },
        },
        rows=replay["test_rows"],
        groups=replay["test_groups"],
        limit="Failed frozen historical evaluation. The retired historical cohort is excluded from training and threshold selection.",
    )
    v = phase / "policy/verification.json"
    verification = read_json(v)
    builder.add(
        "4D/artifact-verification",
        "original_validation_primary",
        "engineered",
        "Artifact and action parity",
        {"decision_mismatches": verification["decision_mismatches"]},
        (v, phase / "policy/SHA256SUMS"),
        "supported_development_evidence",
        rows=verification["rows"],
        computation={
            "measurement_id": "original-validation-policy-parity",
            "in_process_trials": verification["single_request_in_process_trials"],
        },
        limit="Execution parity does not repair the retired model's quality result.",
    )
    path = arc / "development.json"
    d = read_json(path)
    builder.add(
        "4A-R/learnability",
        "original_validation_primary",
        "frozen feature scores and archived paired outcomes",
        "Measure signed benefit and hindsight headroom",
        {"new_model_fit": False, "analysis": "validation replay and grouped source forensics"},
        (path, arc / "data-audit.json"),
        "supported_development_evidence",
        effect={
            "outcomes": d["outcomes"]["validation"],
            "missing_status": d["counts"]["validation_missing"],
        },
        rows=d["counts"]["validation"],
        groups=d["counts"]["validation_groups"],
        limit="Development-only study of an academic source and a single model pair.",
    )


def signed_and_representations(builder: Builder) -> None:
    phase = ARTIFACTS / "phase4br1"
    r = read_json(phase / "results.json")
    plan1 = read_json(phase / "plan.json")
    perf = read_json(phase / "resources.json")
    objectives = {
        "ridge": "signed squared loss",
        "intercept": "constant signed squared loss",
        "multinomial": "joint signed-class cross-entropy",
        "marginals": "separate Bernoulli losses",
        "subject": "privileged shrinkage prior",
        "ridge_subject": "signed squared loss with privileged subject",
    }
    for name, objective in objectives.items():
        row = r["primary_policies"][name]
        trials = [f[name] for f in perf["per_outer_fold"]]
        builder.add(
            f"4B-R.1/{name}",
            "full",
            "engineered" if name not in ("subject", "intercept", "ridge_subject") else name,
            objective,
            {"penalty_or_shrinkage_grid": plan1["grid"][name]},
            (phase / "results.json", phase / "resources.json", phase / "plan.json"),
            "supported_development_evidence"
            if name in ("ridge", "subject")
            else ("negative_result" if name == "intercept" else "inconclusive"),
            value=row,
            effect={
                "at_candidate_cost_vs_mixture": row["matched_cost_mixture"],
                "vs_privileged_subject": row["matched_cost_privileged_subject"],
            },
            computation={
                "measurement_id": "r1-serial-fold-replay",
                "worst_fold_complete_p95_ms": max(
                    f["single_request"]["full_ms_p50_p95_p99"][1] for f in trials
                ),
                "fit_seconds": sum(f["fit_wall_s"] for f in trials),
                "whole_process_peak_bytes": perf["peak_bytes_end_to_end"],
            },
            limit="R.1 compares to analytic mixture at the candidate cost. Subject controls use privileged metadata.",
        )
    phase = ARTIFACTS / "phase4br2"
    repr_plan = read_json(phase / "plan.json")
    ep = read_json(phase / "embedding-resume-profile.json")
    for scope in ("full", "dense"):
        path = phase / scope
        d = read_json(path / "results.json")
        trade = read_json(path / "tradeoffs.json")
        perf = read_json(path / "resources.json")
        cname = "full" if scope == "full" else "dense_matched"
        for model, row in d["comparison"].items():
            t = trade["profiles"][model]
            compute = t["resource_screen"] or {}
            embed = model.startswith("dense") or model == "hybrid"
            measured = perf["profiles"][model]
            status: Status = (
                "computationally_infeasible"
                if embed
                or (compute and not compute["local_online_path_passes_2ms_component_screen"])
                else "supported_development_evidence"
                if model == "engineered"
                else "inconclusive"
            )
            builder.add(
                f"4B-R.2/{scope}/{model}",
                cname,
                model,
                "Signed ridge on fold-local features",
                {
                    "penalty": repr_plan["signed_ridge_penalty"]
                    if not model.startswith("word_l2")
                    else float(model.split("_")[-1])
                },
                (
                    path / "results.json",
                    path / "tradeoffs.json",
                    path / "resources.json",
                    phase / "plan.json",
                )
                + ((phase / "embedding-resume-profile.json",) if embed else ()),
                status,
                value=row["registered_primary"],
                effect={
                    "symmetric": statistics(t),
                    "reported_asymmetric": row["vs_same_cohort_engineered"],
                    "signed_mse": row["benefit_mse"],
                },
                computation={
                    "measurement_id": f"r2-{scope}-serial-extraction-and-score",
                    "local_parts": compute,
                    "fit_seconds_excludes_shared_transform": measured[
                        "fit_wall_s_total_excludes_shared_transform"
                    ],
                    "whole_process_peak_bytes": perf["peak_process_bytes"],
                    "max_fit_matrix_bytes": t["maximum_fit_matrix_bytes"],
                    "separate_encoder_source_requests": len(ep["request_ids"]) if embed else None,
                    "separate_encoder_p50_p95_ms": ep["single_online_encoder_ms_p50_p95"]
                    if embed
                    else None,
                },
                limit="Compare only to engineered within this cohort. Separate encoder and feature p95s cannot be added. Matrix bytes are a training quantity.",
            )


def nonlinear_allocation_uncertainty(builder: Builder) -> None:
    phase = ARTIFACTS / "phase4br3"
    r = read_json(phase / "results.json")
    review = read_json(phase / "review.json")["diagnostics"]
    primary = read_json(phase / "resources.json")["summary"]
    repeat = read_json(phase / "resources-repeat.json")["summary"]
    objectives = {
        "ridge": "signed ridge",
        "polynomial": "quadratic signed ridge",
        "exact": "squared-loss exact boosting",
        "histogram": "squared-loss histogram boosting",
        "regression": "tanh MLP signed squared loss",
        "signed": "tanh MLP signed cross-entropy",
        "joint": "tanh MLP joint cross-entropy",
        "auxiliary": "tanh MLP joint and marginal cross-entropy",
        "subject": "privileged shrinkage prior",
    }
    for model, objective in objectives.items():
        row = r["policies"][model]
        detailed = review.get(model, [])
        statuses: Status = (
            "supported_development_evidence"
            if model in ("ridge", "subject")
            else (
                "computationally_infeasible"
                if model in ("exact", "histogram")
                else "negative_result"
            )
        )
        builder.add(
            f"4B-R.3/{model}",
            "full",
            "engineered" if model != "subject" else "privileged domain metadata",
            objective,
            {
                "fold_settings": [d["setting"] for d in detailed],
                "fold_parameter_or_split_values": [d["parameters"] for d in detailed],
            },
            (
                phase / "results.json",
                phase / "review.json",
                phase / "resources.json",
                phase / "resources-repeat.json",
            ),
            statuses,
            value=row["grid"][2],
            effect={"to_e0": row["matched_to_ridge"], "signed_mse": row["benefit_mse"]},
            computation={
                "measurement_id": "r3-stage-and-worker-waves",
                "initial": primary.get(model),
                "repeat": repeat.get(model),
            },
            limit="No nonlinear challenger met the joint quality criteria. The subject result uses privileged information.",
        )
    for baseline in ("always_cheap", "always_strong", "expected_mixture", "heuristic"):
        row = r["policies"][baseline]
        builder.add(
            f"4B-R.3/control/{baseline}",
            "full",
            "published deterministic rule" if baseline == "heuristic" else "none",
            "Baseline evaluated on the same eligible requests",
            {"policy": baseline, "registered_primary_cheap_share": r["primary_cheap_share"]},
            (phase / "results.json",),
            "supported_development_evidence",
            value=row["grid"][2],
            effect={"to_e0": row["matched_to_ridge"]},
            limit="The mixture is evaluated analytically. The online heuristic is a different fixed rule and may be infeasible at the matched budget.",
        )
    oracle = r["oracle"]
    builder.add(
        "4B-R.3/control/hindsight-oracle",
        "full",
        "observed paired outcomes and prices",
        "Hindsight optimal quality and cost envelope",
        {"can_serve": False, "objective": "minimum cost at retrospectively attainable quality"},
        (phase / "results.json",),
        "supported_development_evidence",
        value={
            "quality": oracle["max_quality"],
            "estimated_usd_per_1000": oracle["estimated_usd_per_1000_at_max_quality"],
        },
        effect={"quality_at_fixed_cost": oracle["expected_quality_at_fixed_25_cost"]},
        limit="Non-deployable reference. Uses outcome and price information revealed after inference.",
    )
    phase = ARTIFACTS / "phase4br4"
    r = read_json(phase / "results.json")
    resources = read_json(phase / "resources.json")
    repeat = read_json(phase / "resources-repeat.json")
    for name in ("constant", "request_cost", "pessimistic"):
        row = r["scenarios"]["(1, 1)"]["policies"][name]
        builder.add(
            f"4B-R.4/{name}",
            "full",
            "engineered and quoted cost",
            "Dual weighted signed benefit",
            {"multipliers": "fold-local budget cutoffs", "nominal_price_ratio": [1, 1]},
            (phase / "results.json", phase / "resources.json", phase / "resources-repeat.json"),
            "negative_result",
            value=row["grid"][4],
            effect={
                "to_e0": row["vs_ridge"],
                "cost_prediction": r["cost_metrics"],
                "comparison_by_price_scenario": {
                    scenario: summary["policies"][name]["vs_ridge"]
                    for scenario, summary in r["scenarios"].items()
                },
            },
            computation={
                "measurement_id": "r4-stage-and-worker-waves",
                "initial": resources["summary"].get(name),
                "repeat": repeat["summary"].get(name),
            },
            limit="Estimated costs and conditional feasibility. Higher forecast accuracy did not establish better budget-matched quality.",
        )
    for name in ("static", "fixed", "adaptive", "pacing", "hard"):
        trials = [d for d in r["streams"] if d["policy"] == name and not d["short_first"]]
        for rate in sorted({d["eta"] for d in trials}):
            s = [v for v in trials if v["eta"] == rate]
            n = sum(t["requests"] for t in s)
            builder.add(
                f"4B-R.4/stream/{name}/{rate}",
                "full",
                "engineered and quotes",
                "Causal sequential replay",
                {"mode": name, "rate": rate, "individual_streams": len(s)},
                (phase / "results.json", phase / "plan.json"),
                "negative_result",
                value={
                    "quality": sum(v["accepted"] for v in s) / n,
                    "estimated_usd_per_1000": sum(v["cost_ns"] for v in s) / (n * 1e6),
                },
                effect={
                    "terminal_violations": sum(v["terminal_excess_ns"] > 0 for v in s),
                    "capped_attempts": sum(v["capped_attempts"] for v in s),
                },
                limit="Three orders replay the same cohort. Hard cap assumes synthetic enforceable prices and outcome truncation.",
            )
    phase = ARTIFACTS / "phase4br5"
    r = read_json(phase / "results.json")
    uncertainty_plan = read_json(phase / "plan.json")
    initial, repeat = (
        read_json(phase / name)["summary"] for name in ("resources.json", "resources-repeat.json")
    )
    for name, data in r["joint_calibration"].items():
        builder.add(
            f"4B-R.5/calibration/{name}",
            "full",
            "engineered with signed or joint forecast",
            "Joint proper scoring and calibration",
            {"calibration": name},
            (phase / "results.json", phase / "plan.json"),
            "supported_development_evidence" if name == "joint_raw" else "negative_result",
            effect={
                key: data[key]
                for key in (
                    "joint_nll",
                    "joint_brier",
                    "signed_nll",
                    "top_label_ece",
                    "joint_nll_delta_vs_uncalibrated_95",
                )
            },
            limit="Calibration-only effect. Complete routing utility must be checked separately.",
        )
    for name, data in r["signed_moments"].items():
        builder.add(
            f"4B-R.5/calibration/{name}",
            "full",
            "engineered signed score",
            "Signed moment calibration",
            {"calibration": name},
            (phase / "results.json", phase / "plan.json"),
            "supported_development_evidence" if name == "ridge_raw" else "negative_result",
            effect={key: data[key] for key in ("mse", "slope", "calibration_in_large")},
            limit="A signed conditional mean is not a joint probability estimate.",
        )
    for name, data in r["conformal"].items():
        builder.add(
            f"4B-R.5/coverage/{name}",
            "full",
            "joint MLP signed outcome sets",
            "Conformal coverage and efficiency",
            {"conformal_method": name},
            (phase / "results.json", phase / "plan.json"),
            "supported_development_evidence",
            effect=data,
            limit="Exploratory coverage conditional on archived folds. No guarantee under domain shift.",
        )
    for name in (
        "uncalibrated_joint",
        "probability",
        "conformal",
        "parameter",
        "ood",
        "cost_stress",
    ):
        row = r["policies"][name]
        builder.add(
            f"4B-R.5/routing/{name}",
            "full",
            "engineered and joint probability",
            "Selective routing with deterministic fallback",
            {"guard": name},
            (phase / "results.json", phase / "resources.json", phase / "resources-repeat.json"),
            "computationally_infeasible",
            value=row["primary"],
            effect={
                "to_e0": row["vs_ridge"],
                "retained_harm": row["primary"]["selective_risk"],
                "selection_coverage": row["primary"]["selection_coverage"],
            },
            computation={
                "measurement_id": "r5-stage-and-worker-waves",
                "initial": initial[name],
                "repeat": repeat[name],
            },
            limit="Complete quality gate missed and both 16-worker profiles exceeded 2 ms.",
        )
    builder.add(
        "4B-R.5/outcome-and-parameter",
        "full",
        "engineered signed and paired-probability features",
        "Conditional variance and parameter uncertainty",
        {"group_bootstrap_draws": uncertainty_plan["parameter_bootstrap_draws"]},
        (phase / "results.json", phase / "plan.json"),
        "supported_development_evidence",
        effect=r["uncertainty_quantiles_05_50_95"],
        limit="Parameter uncertainty is conditional on the fitted recipe. One paired observation does not identify within-prompt generative uncertainty.",
    )
    builder.add(
        "4B-R.5/novelty-detector",
        "full",
        "Mahalanobis and coordinate ranges",
        "Detect visible feature changes",
        {
            "ridge_covariance_regularization": uncertainty_plan["ood_regularization"],
            "padded_probe_newlines": uncertainty_plan["ood_newlines"],
        },
        (phase / "results.json", phase / "plan.json"),
        "negative_result",
        effect=r["ood_rates"],
        limit="Padding detection worked. The physics shift raised errors with few flags.",
    )


def comparable_pareto(rows: Sequence[Claim]) -> dict[str, Any]:
    finals = {}
    for profile in (
        "r3-stage-and-worker-waves",
        "r4-stage-and-worker-waves",
        "r5-stage-and-worker-waves",
    ):
        comparable: list[tuple[str, list[float]]] = []
        for row in rows:
            c = row.computation
            if (
                c.get("measurement_id") != profile
                or row.cohort != "full"
                or row.quality is None
                or row.estimated_usd_per_1000 is None
                or not (c.get("initial") and c.get("repeat"))
            ):
                continue
            first, last = c["initial"], c["repeat"]
            latency_key = (
                "concurrent_max_fold_p95_ms"
                if profile.startswith("r5")
                else (
                    "concurrent_worst_fold_p95_ms"
                    if profile.startswith("r4")
                    else "warm_max_fold_submission_to_decision_p95_ms"
                )
            )
            peak_key = (
                "peak_rss_bytes"
                if profile.startswith("r5")
                else (
                    "max_peak_rss_bytes"
                    if profile.startswith("r4")
                    else "max_process_peak_rss_bytes"
                )
            )
            artifact_key = (
                "artifact_bytes_shared" if profile.startswith("r5") else "max_artifact_bytes"
            )
            p95 = max(first[latency_key]["16"], last[latency_key]["16"])
            peak = max(first[peak_key], last[peak_key])
            comparable.append(
                (
                    row.experiment_id,
                    [-row.quality, row.estimated_usd_per_1000, p95, peak, first[artifact_key]],
                )
            )
        objectives = np.asarray([x[1] for x in comparable]).reshape(-1, 5)
        keep = nondominated(objectives)
        core = nondominated(objectives[:, :3])
        finals[profile] = {
            "columns": [
                "negative_quality",
                "estimated_usd_per_1000",
                "max_across_runs_16_worker_p95_ms",
                "peak_rss_bytes",
                "artifact_bytes",
            ],
            "rows": {
                name: {
                    "values": values,
                    "nondominated": bool(qualified),
                    "nondominated_quality_cost_latency": bool(practical),
                }
                for (name, values), qualified, practical in zip(comparable, keep, core, strict=True)
            },
            "limits": "Within recorded measurement protocol only. This descriptive dominance check does not replace uncertainty, risk or generalization gates.",
        }
    return finals


def build(path: Path) -> Ledger:
    config = plan()
    prospective = protect_frozen(config)
    for phase in KNOWN_ARCHIVES:
        verify_manifest(ARTIFACTS / phase)
    diagnosis = read_json(path)
    source_manifest = read_json(SOURCE)
    builder = Builder(source_manifest["revision"], diagnosis)
    initial(builder)
    signed_and_representations(builder)
    nonlinear_allocation_uncertainty(builder)
    for variant, row in diagnosis["ablation"]["models"].items():
        builder.add(
            f"4B-R.6/engineered/{variant}",
            "full",
            variant,
            "Signed ridge factorial",
            {"l2": config.signed_ridge_penalty},
            (path, EVIDENCE / "plan.json"),
            "supported_development_evidence" if variant == "full" else "inconclusive",
            value=row["primary"],
            effect={"to_e0": row["vs_full"], "signed_mse": row["signed_mse"]},
            limit="Controlled on archived folds. The form/heuristic block retains an indirect length proxy.",
        )
    builder.add(
        "4C-R/frozen-independent",
        "future_unenrolled",
        "engineered and analytic mixture",
        "Independent paired confirmation",
        {"candidate_sha256": config.fresh_candidate_sha256},
        (
            ROOT / "docs/research/FRESH_PAIRED_EVALUATION.md",
            ARTIFACTS / "phase4br4/candidate.json",
            ARTIFACTS / "phase4br4/power.json",
        ),
        "awaiting_independent_validation",
        limit="Authorized and compatible independent paired cohort and owner ratification pending.",
        revision="unenrolled",
    )
    ledger = Ledger(
        schema_version=1,
        prices=source_manifest["price_scenario"]["id"],
        historical_frozen_sha256=prospective,
        cohort_contracts=diagnosis["cohorts"],
        claims=tuple(builder.rows),
        descriptive_matched_benchmark_pareto=comparable_pareto(builder.rows),
    )
    verify_ledger(ledger)
    return ledger


def main() -> None:
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--diagnostics", type=Path, required=True)
    cli.add_argument("--output", type=Path, required=True)
    args = cli.parse_args()
    ledger = build(args.diagnostics)
    publish_same(args.output, canonical(ledger.model_dump()))


if __name__ == "__main__":
    main()
