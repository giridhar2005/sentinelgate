"""Development-only routing diagnosis and nested split manifest. No model fitting."""

from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import math
from collections import Counter, defaultdict
from fractions import Fraction
from pathlib import Path

import numpy as np

from research.routing.baselines import stable_draw
from research.routing.calibration import calibrated
from research.routing.dataset import Example, SourceManifest, file_sha256
from research.routing.evaluate import ARTIFACT, pick, predictors
from research.routing.feature_signal import distribution, score_signal
from research.routing.features import matrices
from research.routing.paired_math import (
    expected_mixture,
    grouped_mean_draws,
    observed_pairs,
    oracle_frontier,
)
from research.routing.partition import Item, assign
from research.routing.prepare import SOURCE
from research.routing.research_io import publish_bytes, publish_json
from research.routing.train import DEVELOPMENT, PINNED, load_split, read_prompts, validate_prepared

SEED = 4_001_709
SHARES = (0.0, 0.10, 0.25, 0.50, 0.75, 0.90, 1.0)


def cohort(dataset: Path) -> tuple[list[Example], list[Example]]:
    manifest = validate_prepared(dataset)
    train, validation = (load_split(dataset, manifest, name) for name in DEVELOPMENT)
    if {row.group_id for row in train} & {row.group_id for row in validation}:
        raise ValueError("Development partitions contain a shared group.")
    return train, validation


def fold_bucket(group: str, salt: str, count: int) -> int:
    data = hashlib.sha256(f"phase4ar:{SEED}:{salt}:{group}".encode()).digest()
    return int.from_bytes(data[:8], "big") % count


def nested_partition(rows: list[Example]) -> dict[str, object]:
    if not rows or any(row.split not in DEVELOPMENT for row in rows):
        raise ValueError("Nested diagnostics may only use the historical development pool.")
    # Preserve the historical groups and connect additional lexical matches within this pool.
    items = [Item(row.request_id, (row.group_id, 0), row.subject, row.question) for row in rows]
    grouped = assign(items, seed=SEED, holdout_subject="", near_threshold=Fraction(7, 10))
    mapping: dict[str, str] = {}
    for row in rows:
        merged, _ = grouped[row.request_id]
        existing = mapping.setdefault(row.group_id, merged)
        if existing != merged:
            raise ValueError("Historical group fragmented into multiple nested groups.")
    folds = {}
    for group in sorted(set(mapping.values())):
        outer = fold_bucket(group, "outer", 5)
        inner = [None if outer == i else fold_bucket(group, f"inner:{i}", 4) for i in range(5)]
        folds[group] = [outer, inner]
    outer_counts = Counter(folds[mapping[row.group_id]][0] for row in rows)
    return {
        "schema_version": 1,
        "scope": "historical_train_and_validation_exploratory_only",
        "dataset_manifest_sha256": file_sha256(PINNED),
        "seed": SEED,
        "near_duplicate_jaccard": 0.70,
        "outer_rows": dict(outer_counts),
        "old_group_to_nested_group": mapping,
        "nested_group_to_outer_and_inner_folds": folds,
    }


def outcome_summary(values: np.ndarray) -> dict[str, int]:
    return {
        "A_both_correct": int(np.count_nonzero((values[:, 0] == 1) & (values[:, 1] == 1))),
        "B_cheap_only": int(np.count_nonzero((values[:, 0] == 1) & (values[:, 1] == 0))),
        "C_strong_only": int(np.count_nonzero((values[:, 0] == 0) & (values[:, 1] == 1))),
        "D_both_fail": int(np.count_nonzero((values[:, 0] == 0) & (values[:, 1] == 0))),
    }


def benefit_bins(
    training: np.ndarray, validation: np.ndarray, quality: np.ndarray
) -> list[dict[str, object]]:
    edges = np.unique(np.quantile(training, [0.2, 0.4, 0.6, 0.8]))
    indices = np.searchsorted(edges, validation, side="right")
    return [
        {
            "lower_inclusive": float(edges[i - 1]) if i else None,
            "upper_exclusive": float(edges[i]) if i < len(edges) else None,
            "expected_benefit": float(validation[indices == i].mean()),
            "observed_outcomes": outcome_summary(quality[indices == i]),
        }
        for i in np.unique(indices)
    ]


def matched_probability(target: float, cheap: float, strong: float) -> float | None:
    """Constant cheap share at a comparable aggregate target, if feasible."""
    if strong == cheap:
        return 0.0 if target == strong else None
    result = (strong - target) / (strong - cheap)
    return float(np.clip(result, 0, 1)) if -1e-12 <= result <= 1 + 1e-12 else None


def matched_interval(draws: np.ndarray, *, match_cost: bool) -> dict[str, object]:
    q, c, qcheap, qstrong, ccheap, cstrong = draws.T
    target, cheap, strong = (c, ccheap, cstrong) if match_cost else (q, qcheap, qstrong)
    ratio = np.divide(
        strong - target, strong - cheap, out=np.full(len(target), np.nan), where=strong != cheap
    )
    ratio[(strong == target) & (strong == cheap)] = 0
    feasible = (ratio >= -1e-12) & (ratio <= 1 + 1e-12)
    p = ratio[feasible].clip(0, 1)
    outcome, low, high = (q, qcheap, qstrong) if match_cost else (c, ccheap, cstrong)
    differences = outcome[feasible] - (p * low[feasible] + (1 - p) * high[feasible])
    return {
        "feasible_draws": int(feasible.sum()),
        "paired_group_95_if_feasible": np.quantile(differences, [0.025, 0.975]).tolist()
        if len(p)
        else None,
    }


def policy_summary(
    quality: np.ndarray, cost: np.ndarray, groups: list[str], probability: float | np.ndarray
) -> dict[str, object]:
    scores, score_random_sd = expected_mixture(quality, probability)
    costs, cost_random_sd = expected_mixture(cost, probability)
    mean_quality = float(scores.mean())
    mean_cost = float(costs.mean())
    draws = grouped_mean_draws(groups, np.column_stack((scores, costs, quality, cost)), seed=SEED)
    share = matched_probability(mean_cost, float(cost[:, 0].mean()), float(cost[:, 1].mean()))
    equal_quality = matched_probability(
        mean_quality, float(quality[:, 0].mean()), float(quality[:, 1].mean())
    )
    delta = quality[:, 1] - quality[:, 0]
    cheap_select = np.broadcast_to(probability, (len(groups),))
    matched_cost = None
    if share is not None:
        comparison, _ = expected_mixture(quality, share)
        difference = scores - comparison
        matched_cost = {
            "cheap_share": share,
            "quality_delta": float(difference.mean()),
            **matched_interval(draws, match_cost=True),
        }
    matched_quality = None
    if equal_quality is not None:
        comparison, _ = expected_mixture(cost, equal_quality)
        difference = costs - comparison
        matched_quality = {
            "cheap_share": equal_quality,
            "usd_per_1000_delta": float(difference.mean()),
            **matched_interval(draws, match_cost=False),
        }
    return {
        "quality": mean_quality,
        "cost_usd_per_1000": mean_cost,
        "cost_usd_per_accepted": mean_cost / 1000 / mean_quality if mean_quality else None,
        "cheap_share": float(cheap_select.mean()),
        "quality_seed_only_sd": score_random_sd,
        "cost_usd_per_1000_seed_only_sd": cost_random_sd,
        "same_share_quality_advantage": float(
            -np.mean((cheap_select - cheap_select.mean()) * delta)
        ),
        "quality_gains_from_cheap_only_cases_vs_strong": float(
            np.mean(cheap_select * (delta == -1))
        ),
        "quality_losses_from_strong_only_cases_vs_strong": float(
            np.mean(cheap_select * (delta == 1))
        ),
        "quality_delta_vs_strong_paired_group_95": np.quantile(
            draws[:, 0] - draws[:, 3], [0.025, 0.975]
        ).tolist(),
        "known_corpus_matched_cost_mixture": matched_cost,
        "known_corpus_matched_quality_mixture": matched_quality,
    }


def quota(scores: np.ndarray, fraction: float) -> np.ndarray:
    order = np.argsort(scores, kind="stable")
    selected = np.zeros(len(scores))
    selected[order[: round(fraction * len(scores))]] = 1
    return selected


def pricing(
    quality: np.ndarray, input_tokens: np.ndarray, output_tokens: np.ndarray, rates: np.ndarray
) -> dict[str, object]:
    scenarios = {
        f"cheap_rate_x{scale:g}": rates * np.array([[scale, scale], [1, 1]])
        for scale in (0.5, 1, 2, 4, 6, 8)
    }
    scenarios["same_tariff_both_models"] = np.broadcast_to(rates[1], rates.shape)
    scenarios["cheap_output_rate_x4"] = rates * [[1, 4], [1, 1]]
    summaries: dict[str, object] = {}
    for label, prices in scenarios.items():
        cost = (input_tokens * prices[:, 0] + output_tokens * prices[:, 1]) / 1e6
        cheap, strong = cost.mean(axis=0)
        mixed = 0.25 * cheap + 0.75 * strong
        quality_mix = 0.25 * quality[:, 0].mean() + 0.75 * quality[:, 1].mean()
        summaries[label] = {
            "price_ns_per_token": prices.tolist(),
            "cheap_to_strong_mean_cost_ratio": float(cheap / strong),
            "fixed_25_cost_usd_per_1000": float(mixed),
            "fixed_25_vs_strong_cost_ratio": float(mixed / strong),
            "fixed_25_cost_usd_per_accepted": float(mixed / 1000 / quality_mix),
            "cheap_cheaper_on_fraction_of_rows": float((cost[:, 0] < cost[:, 1]).mean()),
            "max_unconditional_cascade_share_for_lower_direct_cost": float(
                max(0, 1 - cheap / strong)
            ),
        }
    return summaries


def analyze(train: list[Example], validation: list[Example]) -> dict[str, object]:
    source = SourceManifest.model_validate_json(SOURCE.read_bytes())
    training, missing_train = observed_pairs(train, source.roles)
    valid, missing_valid = observed_pairs(validation, source.roles)
    if not valid or not training:
        raise ValueError("Paired development diagnostics need both splits.")
    train_q = np.asarray([p.quality for p in training])
    quality = np.asarray([p.quality for p in valid])
    ns = np.asarray([p.cost_ns for p in valid], dtype=np.int64)
    dollars = ns / 1e6  # USD per 1,000 requests for the mean input in nanodollars.
    groups = [p.row.group_id for p in valid]
    subject = np.asarray([p.row.subject for p in valid])
    training_subject = np.asarray([p.row.subject for p in training])
    train_delta = train_q[:, 1] - train_q[:, 0]
    train_prompts = read_prompts([p.row for p in training])
    valid_prompts = read_prompts([p.row for p in valid])
    train_x = matrices(train_prompts, ("engineered",))["engineered"]
    valid_x = matrices(valid_prompts, ("engineered",))["engineered"]
    weights = predictors()
    cheap = weights[source.roles.cheap].probability(valid_x)
    strong = weights[source.roles.strong].probability(valid_x)
    benefit = strong - cheap
    frozen_file = ARTIFACT.parents[1] / "evaluation/frozen-plan.json"
    frozen = json.loads(frozen_file.read_bytes())
    if frozen["weights_sha256"] != file_sha256(ARTIFACT):
        raise ValueError("Development diagnostics require the original frozen weights.")
    probability_maps = {
        model: calibrated(fit.logits(valid_x), **frozen["calibrators"][model])
        for model, fit in weights.items()
    }
    frozen_choices, _ = pick(
        probability_maps,
        frozen["expected_cost_order"],
        frozen["operating_points"]["calibrated"]["threshold"],
        source.roles.strong,
    )
    # The subject score is an exploratory constant per task. The prior is
    # 100 training requests worth of the overall training difference.
    subject_means = {}
    for name in np.unique(subject):
        local = train_delta[training_subject == name]
        subject_means[name] = (local.sum() + 100 * train_delta.mean()) / (len(local) + 100)
    task = np.asarray([subject_means[name] for name in subject])
    probability: dict[str, float | np.ndarray] = {
        **{f"fixed_cheap_{share:g}": share for share in SHARES},
        "seeded_random_50": np.asarray(
            [stable_draw(source.partition.seed, p.row.request_id) < 0.5 for p in valid]
        ),
        "seeded_fixed_25": np.asarray(
            [stable_draw(source.partition.seed, p.row.request_id) < 0.25 for p in valid]
        ),
        "gateway_heuristic": np.asarray(
            [prompt.heuristic()[1] == "simple" for prompt in valid_prompts]
        ),
        "frozen_cheap_probability_at_25pct_quota": quota(-cheap, 0.25),
        "frozen_incremental_score_at_25pct_quota": quota(benefit, 0.25),
        "original_calibrated_operating_point": np.asarray(
            [model == source.roles.cheap for model in frozen_choices]
        ),
        "subject_prior_at_25pct_quota": quota(task, 0.25),
    }
    start, frontier = oracle_frontier(quality, ns)
    group_sizes = np.asarray(list(Counter(groups).values()))
    signal = {
        "cheap_error": score_signal(quality, 1 - cheap),
        "incremental": score_signal(quality, benefit),
        "subject_prior": score_signal(quality, task),
        "incremental_by_subject": {
            name: score_signal(quality[subject == name], benefit[subject == name])
            for name in np.unique(subject)
        },
    }
    # Planning approximation uses group-aggregated variance of the paired quality
    # residual. No coverage claim is made for small per-subject samples.
    n = len(quality)
    sample_margin = min(0.02, 0.03 * float(quality[:, 1].mean()))
    sample_design = {}
    for name in ("seeded_fixed_25", "frozen_incremental_score_at_25pct_quota"):
        difference = expected_mixture(quality, probability[name])[0] - quality[:, 1]
        group_totals: dict[str, float] = defaultdict(float)
        for group, change in zip(groups, difference, strict=True):
            group_totals[group] += float(change - difference.mean())
        variance = n / (n - 1) * sum(total**2 for total in group_totals.values()) / n
        sample_design[name] = {
            "cluster_variance_per_row": variance,
            "required_rows_if_true_loss_zero": math.ceil(
                variance * (1.644853627 + 0.841621234) ** 2 / sample_margin**2
            ),
            "required_rows_if_true_loss_one_point": math.ceil(
                variance * (1.644853627 + 0.841621234) ** 2 / (sample_margin - 0.01) ** 2
            )
            if sample_margin > 0.01
            else None,
        }
    return {
        "schema_version": 1,
        "seed": SEED,
        "dataset_manifest_sha256": file_sha256(PINNED),
        "scope": "historical_development_descriptive_no_new_fit",
        "frozen_plan_sha256": file_sha256(frozen_file),
        "original_weights_sha256": file_sha256(ARTIFACT),
        "counts": {
            "train": len(training),
            "validation": n,
            "validation_groups": len(group_sizes),
            "train_missing": missing_train,
            "validation_missing": missing_valid,
        },
        "outcomes": {"train": outcome_summary(train_q), "validation": outcome_summary(quality)},
        "by_subject": {
            str(name): outcome_summary(quality[subject == name]) for name in np.unique(subject)
        },
        "oracle_frontier": {
            "first_accepted": start,
            "cost_ns_total_by_successive_accepted": frontier,
        },
        "policy": {
            name: policy_summary(quality, dollars, groups, share)
            for name, share in probability.items()
        },
        "feature_signal": {
            **distribution(train_x, valid_x, quality, training_subject, subject),
            "ranks": signal,
            "benefit_by_training_quantile": benefit_bins(
                weights[source.roles.strong].probability(train_x)
                - weights[source.roles.cheap].probability(train_x),
                benefit,
                quality,
            ),
            "cheap_probability_quantiles": np.quantile(cheap, [0.05, 0.5, 0.95]).tolist(),
            "strong_probability_quantiles": np.quantile(strong, [0.05, 0.5, 0.95]).tolist(),
            "incremental_probability_quantiles": np.quantile(benefit, [0.05, 0.5, 0.95]).tolist(),
        },
        "prices": pricing(
            quality,
            np.asarray([p.input_tokens for p in valid]),
            np.asarray([p.output_tokens for p in valid]),
            np.asarray(
                [
                    [
                        source.models[model].price_ns_per_token.input,
                        source.models[model].price_ns_per_token.output,
                    ]
                    for model in (source.roles.cheap, source.roles.strong)
                ]
            ),
        ),
        "sample_design": {
            "effective_n_perfect_within_group_dependence": float(
                n**2 / np.square(group_sizes).sum()
            ),
            "illustrative_row_requirements": sample_design,
            "illustrative_margin": sample_margin,
        },
    }


def main() -> None:
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--dataset", type=Path, required=True)
    cli.add_argument("--output", type=Path, required=True)
    cli.add_argument("--folds", type=Path, required=True)
    args = cli.parse_args()
    if args.output.exists() or args.folds.exists() or args.output == args.folds:
        cli.error("Use distinct, fresh output paths.")
    train, validation = cohort(args.dataset)
    folds = nested_partition(train + validation)
    report = analyze(train, validation)
    publish_bytes(
        args.folds,
        gzip.compress(json.dumps(folds, sort_keys=True, separators=(",", ":")).encode(), mtime=0),
    )
    publish_json(args.output, report)


if __name__ == "__main__":
    main()
