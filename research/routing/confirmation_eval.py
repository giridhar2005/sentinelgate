"""Run the frozen paired comparison in the custodian's authorized workspace."""

from __future__ import annotations

import argparse
import hashlib
import json
from collections import Counter
from pathlib import Path
from typing import Annotated, Literal

import numpy as np
from pydantic import Field, model_validator

from research.routing.allocation_power import SLICES
from research.routing.baselines import stable_draw
from research.routing.benefit_experiment import canonical, publish_same
from research.routing.consolidation import (
    ARTIFACTS,
    ROOT,
    analytic_mixture_deltas,
    plan,
    protect_frozen,
)
from research.routing.dataset import Digest, StrictRecord, TokenPrice, file_sha256
from research.routing.features import RoutingPrompt, engineered
from research.routing.independent_intake import Identifier, Intake, evaluate, unique_object
from research.routing.nonlinear_model import Scorer
from research.routing.paired_math import grouped_mean_draws

SEEDS = (20261230, 20261231)
DRAW_COUNT = 10_000
MAX_BYTES = 128 * 1024**2
Tokens = Annotated[int, Field(ge=0, le=10**9)]


class Prompt(StrictRecord):
    request_id: Identifier
    question: Annotated[str, Field(min_length=1, max_length=16_384)]
    options: list[Annotated[str, Field(min_length=1, max_length=16_384)]] = Field(
        min_length=2, max_length=10
    )


class Arm(StrictRecord):
    status: Literal["scored", "operational_failure", "missing"]
    correct: bool | None
    input_tokens: Tokens | None
    output_tokens: Tokens | None
    retries: Annotated[int, Field(ge=0, le=100)] | None

    @model_validator(mode="after")
    def consistent(self) -> Arm:
        usage = (self.input_tokens, self.output_tokens, self.retries)
        if self.status == "missing":
            valid = self.correct is None and all(value is None for value in usage)
        else:
            valid = all(value is not None for value in usage) and (
                self.correct is not None if self.status == "scored" else self.correct is False
            )
        if not valid:
            raise ValueError("Invalid paired outcome status, score or usage.")
        return self


class Pair(StrictRecord):
    request_id: Identifier
    cheap: Arm
    strong: Arm


class PriceContract(StrictRecord):
    cheap: TokenPrice
    strong: TokenPrice
    # Administrative upper bound on all attempts per request, including retries.
    cheap_cap_ns: Annotated[int, Field(gt=0, le=10**15)]
    strong_cap_ns: Annotated[int, Field(gt=0, le=10**15)]
    scorer_sha256: Digest


class Release(StrictRecord):
    schema_version: Literal[1]
    authorized_to_score: Literal[True]
    protocol_sha256: Digest
    candidate_sha256: Digest
    cohort_manifest_sha256: Digest
    owner_ratification_sha256: Digest
    sampling_power_review_sha256: Digest
    overlap_review_sha256: Digest
    compatibility_review_sha256: Digest
    gateway_workload_sha256: Digest
    scoring_and_price_contract_sha256: Digest
    evaluator_sha256: Digest
    inference_scorer_sha256: Digest
    prompts_sha256: Digest
    outcomes_sha256: Digest


def confirmed_bytes(path: Path, digest: str) -> bytes:
    with path.open("rb") as stream:
        raw = stream.read(MAX_BYTES + 1)
    if len(raw) > MAX_BYTES or hashlib.sha256(raw).hexdigest() != digest:
        raise ValueError("Input exceeds the bound or differs from the approved SHA-256.")
    return raw


def frozen_scorer() -> Scorer:
    protect_frozen(plan())
    candidate = json.loads((ARTIFACTS / "phase4br4/candidate.json").read_bytes())
    for relative, key in (
        ("research/routing/features.py", "feature_source_sha256"),
        ("sentinelgate/services/router/routing.py", "routing_heuristic_source_sha256"),
    ):
        if file_sha256(ROOT / relative) != candidate[key]:
            raise ValueError("Frozen feature or heuristic source changed.")
    return Scorer.load(canonical(candidate["artifact"]), candidate["artifact_sha256"])


def align_ids(expected: list[str], actual: list[str]) -> None:
    if len(expected) != len(actual) or set(expected) != set(actual):
        raise ValueError("Rows do not match the full eligible denominator.")


class OverlapAssignment(StrictRecord):
    group_id: Annotated[str, Field(pattern=r"^(history:)?[0-9a-f]{64}$")]
    exclusions: list[Literal["historical_lineage", "historical_linkage"]]


def verify_overlap(intake: Intake, raw: bytes) -> None:
    report = json.loads(raw, object_pairs_hook=unique_object)
    if (
        not isinstance(report, dict)
        or report.get("status") != "label_blind_screen_only"
        or not isinstance(report.get("assignments"), dict)
    ):
        raise ValueError("Expected the custodian's label-blind overlap report.")
    assignments = {
        key: OverlapAssignment.model_validate(value) for key, value in report["assignments"].items()
    }
    kept = {key: value.group_id for key, value in assignments.items() if not value.exclusions}
    excluded = {value.group_id for value in assignments.values() if value.exclusions}
    if excluded.intersection(kept.values()) or any(
        group.startswith("history:") for group in kept.values()
    ):
        raise ValueError("Overlap report retains a quarantined component.")
    align_ids([r.request_id for r in intake.requests], list(kept))
    mapping: dict[str, str] = {}
    for row in intake.requests:
        if mapping.setdefault(kept[row.request_id], row.duplicate_group) != row.duplicate_group:
            raise ValueError("An overlap component was split across evaluation groups.")


def arm_bounds(arm: Arm, price: TokenPrice, cap: int) -> tuple[int, int, int, int]:
    if arm.status == "missing":
        return (0, 1, 0, cap)
    assert arm.input_tokens is not None and arm.output_tokens is not None
    cost = price.cost(arm.input_tokens, arm.output_tokens)
    if cost > cap:
        raise ValueError("Recorded estimate exceeds the approved spend cap.")
    return (int(bool(arm.correct)), int(bool(arm.correct)), cost, cost)


def endpoints(
    coefficients: np.ndarray, lower: np.ndarray, upper: np.ndarray
) -> tuple[np.ndarray, np.ndarray]:
    """Sharp per-row endpoints of a linear contrast over a paired box."""
    x, y = coefficients * lower, coefficients * upper
    return np.minimum(x, y).sum(axis=1), np.maximum(x, y).sum(axis=1)


def analysis(
    groups: list[str],
    subjects: np.ndarray,
    routes: np.ndarray,
    bounds: np.ndarray,
    *,
    seed: int,
    draws: int = DRAW_COUNT,
) -> dict[str, object]:
    ylo, yhi, clo, chi = bounds.transpose(2, 0, 1)
    ridge = routes[:, 0]
    mix = np.full_like(ridge, 0.75)
    rp = np.column_stack((1 - ridge, ridge))
    mp = np.column_stack((1 - mix, mix))
    sp = np.broadcast_to([0.0, 1.0], rp.shape)
    main = (
        ("strong_absolute", rp - sp, ylo, yhi, -0.02, False, False),
        ("strong_relative", rp - 0.97 * sp, ylo, yhi, 0.0, False, False),
        ("mixture_quality_point", rp - mp, ylo, yhi, 0.01, True, True),
        ("mixture_quality_bound", rp - mp, ylo, yhi, 0.0, False, False),
    )
    cols = np.column_stack([v for _, coeff, lo, hi, *_ in main for v in endpoints(coeff, lo, hi)])
    estimates = cols.mean(axis=0)
    sims = grouped_mean_draws(groups, cols, seed=seed, draws=draws)
    checks: dict[str, object] = {}
    passed = True

    def record(
        name: str, point: np.ndarray, bound: np.ndarray, threshold: float, inclusive: bool
    ) -> None:
        nonlocal passed
        meets = bool((bound >= threshold if inclusive else bound > threshold).all())
        passed &= meets
        checks[name] = {
            "point_bounds": point.tolist(),
            "tested_lower_bounds": bound.tolist(),
            "threshold": threshold,
            "passed": meets,
        }

    for i, (name, _, _, _, threshold, point_only, inclusive) in enumerate(main):
        columns = slice(i * 2, i * 2 + 2)
        point = estimates[columns]
        band = point if point_only else np.quantile(sims[:, columns], 0.05, axis=0)
        record(name, point, band, threshold, inclusive)

    for name, ref in (("strong", sp), ("mixture", mp)):
        cost_values = np.column_stack(
            [(weights * limit).sum(axis=1) for weights in (rp, ref) for limit in (clo, chi)]
        )
        cost_draws = grouped_mean_draws(groups, cost_values, seed=seed, draws=draws)
        ref_min = cost_draws[:, 2]
        if (ref_min <= 0).any():
            passed = False
            checks[f"{name}_spend"] = {"passed": False, "reason": "undefined_spend_ratio"}
            continue
        # With missing usage these endpoints conservatively enclose the ratio,
        # including dependence from shared arm costs. With complete data they coincide.
        best = cost_draws[:, 0] / cost_draws[:, 3]
        worst = cost_draws[:, 1] / ref_min
        c0, c1, r0, r1 = cost_values.mean(axis=0)
        point_upper = float(c1 / r0)
        lower_upper = float(np.quantile(best, 0.95))
        upper_upper = float(np.quantile(worst, 0.95))
        meets = (
            point_upper <= 0.90 and upper_upper < 1.0 if name == "strong" else upper_upper <= 1.02
        )
        passed &= meets
        checks[f"{name}_spend"] = {
            "ratio_point_bounds": [float(c0 / r1), point_upper],
            "ratio_upper_95_bounds": [lower_upper, upper_upper],
            "passed": meets,
        }

    g = np.asarray(groups)
    slice_values = cols[:, :2]
    for subject in SLICES:
        mask = subjects == subject
        values = slice_values[mask]
        if not len(values):
            checks[subject] = {"passed": False, "reason": "absent_slice"}
            passed = False
            continue
        band = grouped_mean_draws(g[mask].tolist(), values, seed=seed, draws=draws)
        record(
            subject,
            values.mean(axis=0),
            np.quantile(band, 0.05 / len(SLICES), axis=0),
            -0.05,
            False,
        )

    summaries = {}
    for name, prob in zip(
        ("ridge", "mixture", "always_cheap", "always_strong", "heuristic"),
        (ridge, mix, np.zeros_like(ridge), np.ones_like(ridge), routes[:, 1]),
        strict=True,
    ):
        weights = np.column_stack((1 - prob, prob))
        summaries[name] = {
            "quality_bounds": [float((weights * y).sum(axis=1).mean()) for y in (ylo, yhi)],
            "estimated_usd_per_1000_bounds": [
                float((weights * c).sum(axis=1).mean() / 1e6) for c in (clo, chi)
            ],
            "strong_share": float(prob.mean()),
        }
    price_share_sensitivity = {}
    for mix_share in (0.50, 0.75, 0.90):
        comparator = np.array([1 - mix_share, mix_share])
        ql, qh = endpoints(rp - comparator, ylo, yhi)
        for price_ratio in (0.5, 1.0, 2.0):
            cl, ch = endpoints((rp - comparator) * [1, price_ratio], clo, chi)
            price_share_sensitivity[f"{mix_share}/{price_ratio}"] = {
                "quality_difference_bounds": [float(ql.mean()), float(qh.mean())],
                "cost_difference_usd_per_1000_bounds": [
                    float(cl.mean() / 1e6),
                    float(ch.mean() / 1e6),
                ],
            }
    matched: dict[str, object] = {"status": "unavailable_with_missing_arms"}
    if np.array_equal(ylo, yhi) and np.array_equal(clo, chi):
        prices = clo / 1e6
        values = np.column_stack((ylo, prices, (rp * ylo).sum(axis=1), (rp * prices).sum(axis=1)))
        matched_points = analytic_mixture_deltas(values.mean(axis=0, keepdims=True))
        boot = analytic_mixture_deltas(grouped_mean_draws(groups, values, seed=seed, draws=draws))
        matched = {
            name: {
                "point": float(observed[0]) if np.isfinite(observed[0]) else None,
                "feasible_draws": int(np.isfinite(sample).sum()),
                "total_draws": draws,
                "conditional_95": np.quantile(sample[np.isfinite(sample)], [0.025, 0.975]).tolist()
                if np.isfinite(sample).any()
                else None,
            }
            for name, observed, sample in zip(
                ("quality_at_matched_cost", "cost_at_matched_quality"),
                matched_points,
                boot,
                strict=True,
            )
        }
    return {
        "seed": seed,
        "passed": passed,
        "checks": checks,
        "policies": summaries,
        "matched_mixture": matched,
        "price_share_sensitivity": price_share_sensitivity,
    }


def run(
    release_path: Path,
    release_digest: str,
    manifest_path: Path,
    overlap_path: Path,
    prompts_path: Path,
    contract_path: Path,
    outcomes_path: Path,
) -> dict[str, object]:
    receipt = json.loads(
        confirmed_bytes(release_path, release_digest), object_pairs_hook=unique_object
    )
    if not isinstance(receipt, dict) or receipt.get("authorized_to_score") is not True:
        raise ValueError("The trusted release must expressly authorize scoring.")
    release = Release.model_validate(receipt)
    meta = evaluate(manifest_path)
    if meta["status"] != "metadata_checks_passed":
        raise ValueError("The frozen intake checks block this cohort.")
    manifest = Intake.model_validate_json(
        confirmed_bytes(manifest_path, release.cohort_manifest_sha256)
    )
    if meta["manifest_sha256"] != release.cohort_manifest_sha256:
        raise ValueError("Intake changed during verification.")
    for key in (
        "protocol_sha256",
        "candidate_sha256",
        "owner_ratification_sha256",
        "sampling_power_review_sha256",
        "overlap_review_sha256",
        "compatibility_review_sha256",
        "gateway_workload_sha256",
        "scoring_and_price_contract_sha256",
    ):
        if getattr(manifest, key) != getattr(release, key):
            raise ValueError("Release attestation does not match the cohort manifest.")
    verify_overlap(manifest, confirmed_bytes(overlap_path, release.overlap_review_sha256))
    scorer = frozen_scorer()
    if (
        file_sha256(Path(__file__)) != release.evaluator_sha256
        or file_sha256(Path(__file__).with_name("nonlinear_model.py"))
        != release.inference_scorer_sha256
    ):
        raise ValueError("Executor or inference scorer differs from the approved source.")
    contract = PriceContract.model_validate(
        json.loads(
            confirmed_bytes(contract_path, release.scoring_and_price_contract_sha256),
            object_pairs_hook=unique_object,
        )
    )
    invites = [req.request_id for req in manifest.requests]
    prompts = [
        Prompt.model_validate(json.loads(line, object_pairs_hook=unique_object))
        for line in confirmed_bytes(prompts_path, release.prompts_sha256).splitlines()
    ]
    align_ids(invites, [row.request_id for row in prompts])
    routes_by_id = {}
    for row in prompts:
        prompt = RoutingPrompt(row.question, tuple(row.options))
        if len(prompt.question) + sum(map(len, prompt.options)) > 16_384:
            raise ValueError("Prompt exceeds the frozen scorer's input bound.")
        score = float(scorer.predict(engineered(prompt)[None, :])[0][0])
        routes_by_id[row.request_id] = (
            scorer.artifact.cutoffs[0].decide(score),
            prompt.heuristic()[1] != "simple",
            score,
        )
    routes = np.asarray([routes_by_id[key] for key in invites], dtype=float)

    # Outcome access occurs after authorization, freeze, complete prompt
    # alignment and label-blind calculation of every routing decision.
    pairs = [
        Pair.model_validate(json.loads(line, object_pairs_hook=unique_object))
        for line in confirmed_bytes(outcomes_path, release.outcomes_sha256).splitlines()
    ]
    align_ids(invites, [row.request_id for row in pairs])
    indexed = {row.request_id: row for row in pairs}
    prices = (contract.cheap, contract.strong)
    caps = (contract.cheap_cap_ns, contract.strong_cap_ns)
    subjects = np.asarray([row.subject for row in manifest.requests])
    stats: dict[str, Counter[str]] = {}
    bounds = []
    for req in manifest.requests:
        pair = indexed[req.request_id]
        arms = (pair.cheap, pair.strong)
        bounds.append(
            [
                arm_bounds(arm, price, cap)
                for arm, price, cap in zip(arms, prices, caps, strict=True)
            ]
        )
        for role, arm in zip(("cheap", "strong"), arms, strict=True):
            for key in (role, f"{req.subject}/{role}"):
                count = stats.setdefault(key, Counter())
                count[arm.status] += 1
                count["retries"] += arm.retries or 0

    arm_limits = np.asarray(bounds)
    reports = [
        analysis(
            [row.duplicate_group for row in manifest.requests],
            subjects,
            routes,
            arm_limits,
            seed=seed,
        )
        for seed in SEEDS
    ]
    complete = np.all(arm_limits[:, :, 0] == arm_limits[:, :, 1], axis=1)
    measured_y = arm_limits[complete, :, 0]
    benefits = measured_y[:, 1] - measured_y[:, 0]
    scores = routes[complete, 2]
    # Preserve the signed-benefit bins used in the development replay.
    bins = np.searchsorted(np.linspace(-1, 1, 21)[1:-1], scores, side="right")
    calibration = [
        {
            "bin": int(i),
            "requests": int(mask.sum()),
            "mean_score": float(scores[mask].mean()),
            "mean_benefit": float(benefits[mask].mean()),
        }
        for i in np.unique(bins)
        if (mask := bins == i).any()
    ]
    assignments = {
        str(seed): {
            label: sum(
                stable_draw(seed, key) < prob
                for key, prob in zip(invites, probabilities, strict=True)
            )
            for label, probabilities in (
                ("ridge", routes[:, 0]),
                ("mixture", np.full(len(routes), 0.75)),
            )
        }
        for seed in (41, 83, 127)
    }
    return {
        "schema_version": 1,
        "scope": "paired_statistical_report_only",
        "release_sha256": release_digest,
        "manifest_sha256": release.cohort_manifest_sha256,
        "candidate_sha256": release.candidate_sha256,
        "protocol_sha256": release.protocol_sha256,
        "outcomes_sha256": release.outcomes_sha256,
        "requests": len(invites),
        "operational_counts": stats,
        "assignment_checks": assignments,
        "secondary": {
            "complete_pairs": int(complete.sum()),
            "disagreement_pairs": int(np.count_nonzero(benefits)),
            "signed_calibration_complete_pairs": calibration,
            "scored_routing_coverage": 1.0,
        },
        "statistical_pass_both_seeds": all(report["passed"] for report in reports),
        "reports": reports,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("release", "manifest", "overlap", "prompts", "contract", "outcomes", "output"):
        parser.add_argument(f"--{name}", type=Path, required=True)
    parser.add_argument("--release-sha256", required=True)
    args = parser.parse_args()
    try:
        report = run(
            args.release,
            args.release_sha256,
            args.manifest,
            args.overlap,
            args.prompts,
            args.contract,
            args.outcomes,
        )
        publish_same(args.output, canonical(report))
    except (OSError, ValueError):
        parser.error(
            "Confirmation run rejected. Check the trusted release, schemas and input hashes."
        )


if __name__ == "__main__":
    main()
