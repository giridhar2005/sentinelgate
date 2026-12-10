"""Small fold-local factorial and robustness probes over archived routing policies."""

from __future__ import annotations

import argparse
import os
from collections.abc import Sequence
from dataclasses import asdict
from pathlib import Path
from typing import Any

import numpy as np

from research.routing.benefit_evaluation import summarize_actions
from research.routing.benefit_experiment import canonical, publish_same
from research.routing.benefit_model import Family, signed_labels
from research.routing.benefit_train import InnerFold, Labeled, Predictors, fit_nested
from research.routing.consolidation import (
    ARTIFACTS,
    EVIDENCE,
    KNOWN_ARCHIVES,
    CohortIdentity,
    ConsolidationPlan,
    align,
    archived_grid,
    compare_procedures,
    effective_size,
    plan,
    protect_frozen,
    read_json,
    verify_manifest,
)
from research.routing.dataset import SourceManifest, file_sha256
from research.routing.features import ENGINEERED_FIELDS, RoutingPrompt, engineered
from research.routing.nonlinear_evaluation import matched, operating_grid
from research.routing.nonlinear_experiment import controls, partition, read_fold
from research.routing.nonlinear_plan import THREAD_LIMITS
from research.routing.nonlinear_review import compare
from research.routing.paired_math import grouped_mean_draws, observed_pairs
from research.routing.prepare import SOURCE
from research.routing.representation_plan import Study, development, group_subset, registered
from research.routing.representation_tradeoffs import maximum_at_budget
from research.routing.train import read_prompts
from research.routing.uncertainty_experiment import read_evidence

CONTRASTS = {
    "scale_without_form": (-1, 1, 0, 0),
    "scale_with_form": (0, 0, -1, 1),
    "form_without_scale": (-1, 0, 1, 0),
    "form_with_scale": (0, -1, 0, 1),
    "interaction": (1, -1, -1, 1),
}


def feature_blocks(scale_fields: Sequence[str]) -> dict[str, np.ndarray]:
    if len(scale_fields) != len(set(scale_fields)) or not set(scale_fields) < set(
        ENGINEERED_FIELDS
    ):
        raise ValueError("Registered scale features must be a distinct strict subset of E0.")
    mask = np.isin(ENGINEERED_FIELDS, scale_fields)
    return {
        "intercept": np.array([], dtype=int),
        "scale": np.flatnonzero(mask),
        "form": np.flatnonzero(~mask),
        "full": np.arange(len(ENGINEERED_FIELDS)),
    }


def fit_ablation(
    study: Study,
    x: np.ndarray,
    paired: np.ndarray,
    ns: np.ndarray,
    saved: list[dict[str, Any]],
    config: ConsolidationPlan,
    shares: tuple[float, ...],
) -> tuple[dict[str, np.ndarray], dict[str, np.ndarray], list[dict[str, Any]]]:
    cols = feature_blocks(config.scale_feature_fields)
    scores = {name: np.empty(len(x)) for name in cols}
    actions = {name: np.empty((len(x), len(shares))) for name in cols}
    groups = np.asarray(study.groups)
    empty_subject = np.full(len(x), "", dtype=str)
    detail = []
    for fold, frozen in zip(study.folds, saved, strict=True):
        train, cells = partition(fold, groups)
        out, cal = fold.outer, fold.calibration
        records = {}
        for name, indices in cols.items():
            predictors = Predictors(x[:, indices], empty_subject)
            inner = InnerFold(Labeled(predictors.subset(train), paired[train]), cells, ns[train])
            family: Family = "intercept" if name == "intercept" else "ridge"
            model = fit_nested(
                family,
                (config.signed_ridge_penalty,),
                inner,
                Labeled(predictors.subset(cal), paired[cal]),
                shares,
            )
            forecast, _, probability = model.predict(predictors.subset(out))
            scores[name][out] = forecast.benefit
            actions[name][out] = probability
            records[name] = {
                "features": [ENGINEERED_FIELDS[i] for i in indices],
                "fit": model.model.record(),
                "cutoffs": [asdict(c) for c in model.cutoffs],
            }
        error = float(np.max(np.abs(scores["full"][out] - frozen["frozen"]["benefit"])))
        if error > 1e-12 or not np.allclose(
            actions["full"][out], frozen["frozen"]["strong_probability"], rtol=0, atol=1e-12
        ):
            raise ValueError("Factorial procedure does not reproduce archived E0.")
        detail.append(
            {
                "fold": fold.index,
                "ridge_max_abs_score_delta": error,
                "train_rows": len(train),
                "outer_rows": len(out),
                "models": records,
            }
        )
    return scores, actions, detail


def interaction(values: np.ndarray, family_size: int) -> dict[str, Any]:
    """Signed effect contrasts and descriptive Bonferroni percentile intervals."""
    if (
        values.ndim != 2
        or values.shape[1] != 4
        or len(values) < 2
        or np.isinf(values).any()
        or family_size < 1
    ):
        raise ValueError("Expected four factorial cells and aligned bootstrap draws.")
    first = values[0]
    draws = values[1:]
    result = {}
    for name, weights in CONTRASTS.items():
        scale = np.asarray(weights)
        p = (
            float(first[scale != 0] @ scale[scale != 0])
            if np.isfinite(first[scale != 0]).all()
            else None
        )
        feasible = np.isfinite(draws[:, scale != 0]).all(axis=1)
        delta = draws[feasible][:, scale != 0] @ scale[scale != 0]
        alpha = 0.05 / (2 * family_size)
        result[name] = {
            "point": p,
            "paired_familywise_percentile_interval": np.quantile(delta, [alpha, 1 - alpha]).tolist()
            if len(delta)
            else None,
            "feasible_draws": int(feasible.sum()),
            "infeasible_draws": int((~feasible).sum()),
        }
    return result


def summarize_ablation(
    scores: dict[str, np.ndarray],
    actions: dict[str, np.ndarray],
    paired: np.ndarray,
    prices: np.ndarray,
    groups: tuple[str, ...],
    config: ConsolidationPlan,
    anchor: int,
) -> dict[str, Any]:
    target = signed_labels(paired)
    loss = np.column_stack([(s - target) ** 2 for s in scores.values()])
    w = actions["full"].shape[1]
    plans = np.column_stack([operating_grid(paired, prices, a) for a in actions.values()])
    data = np.column_stack((loss, plans))
    batch = np.vstack(
        (
            data.mean(axis=0),
            grouped_mean_draws(groups, data, seed=config.seed, draws=config.bootstrap_draws),
        )
    )
    slices = np.split(batch[:, len(scores) :], len(scores), axis=1)
    ref = slices[-1]
    frontier = []
    models: dict[str, Any] = {}
    for column, (name, x, a) in enumerate(zip(scores, slices, actions.values(), strict=True)):
        q, c = np.split(x, 2, axis=1)
        frontier.append(maximum_at_budget(c, q, ref[:, w + anchor]))
        models[name] = {
            "signed_mse": float(loss[:, column].mean()),
            "primary": summarize_actions(paired, prices, a[:, anchor]),
            "vs_full": matched(x[:1], x[1:], ref[:1], ref[1:], w, anchor),
        }
    return {
        "models": models,
        "factorial_mse": interaction(batch[:, : len(scores)], 5),
        "factorial_quality_at_e0_budget": interaction(np.column_stack(frontier), 5),
    }


def format_probe(prompt: RoutingPrompt, style: str) -> RoutingPrompt | None:
    if style == "lf_to_crlf":
        fields = (prompt.question, *prompt.options)
        if not any("\n" in f for f in fields) or any("\r" in f for f in fields):
            return None
        question, *options = (text.replace("\n", "\r\n") for text in fields)
        return RoutingPrompt(question, tuple(options))
    if style == "option_suffix_space":
        if any(
            o != o.strip() or len(o.splitlines()) != 1 or any(x in o for x in ("`", "{", "}"))
            for o in prompt.options
        ):
            return None
        return RoutingPrompt(prompt.question, tuple(o + " " for o in prompt.options))
    raise ValueError("Unknown formatting probe.")


def formatting(
    study: Study,
    prompts: list[RoutingPrompt],
    saved: list[dict[str, Any]],
    actions: np.ndarray,
    anchor: int,
) -> dict[str, Any]:
    result = {}
    for style in ("lf_to_crlf", "option_suffix_space"):
        delta = []
        move = []
        for fold, ref in zip(study.folds, saved, strict=True):
            for j, i in enumerate(fold.outer):
                probe = format_probe(prompts[i], style)
                if probe is None:
                    continue
                value = ref["ridge"].predict(engineered(probe)[None, :])[0][0]
                probability = ref["ridge"].artifact.cutoffs[anchor].decide(float(value))
                delta.append(abs(value - ref["frozen"]["benefit"][j]))
                move.append(abs(probability - actions[i, anchor]) > 1e-12)
        result[style] = {
            "affected_requests": len(delta),
            "changed_primary_actions": int(sum(move)),
            "mean_abs_score_delta": float(np.mean(delta)) if delta else None,
            "p95_abs_score_delta": float(np.quantile(delta, 0.95)) if delta else None,
            "max_abs_score_delta": float(max(delta)) if delta else None,
        }
    return result


def vocabulary_probe(
    study: Study, prompts: list[RoutingPrompt], config: ConsolidationPlan
) -> tuple[np.ndarray, np.ndarray]:
    from research.routing.representations import Tfidf, lexical

    repr_plan, _ = registered()
    words = [lexical(p, repr_plan.max_lexical_chars, ("word",))["word"] for p in prompts]
    novelty = np.empty(len(words))
    score = np.zeros(len(words), dtype=bool)
    for f in study.folds:
        train = np.concatenate(f.inner_validation)
        fit = [words[i] for i in train]
        vocab = Tfidf.fit(
            fit,
            repr_plan.word_vocab,
            repr_plan.min_df,
            repr_plan.max_vocab_training_terms,
            repr_plan.max_sparse_nnz,
        ).vocabulary

        def fraction(i: int) -> float:
            terms = words[i]
            return sum(term not in vocab for term, _ in terms) / max(1, len(terms))

        cutoff = float(np.quantile([fraction(i) for i in train], config.unseen_signature_quantile))
        novelty[f.outer] = [fraction(i) for i in f.outer]
        score[f.outer] = novelty[f.outer] > cutoff
    return novelty, score


def failure_groups(
    groups: tuple[str, ...], signed: np.ndarray, action: np.ndarray, minimum: int
) -> dict[str, int]:
    if len(groups) != len(signed) or action.shape != signed.shape or minimum < 2:
        raise ValueError("Expected aligned group failures and at least two disagreements.")
    _, key, npairs = np.unique(groups, return_inverse=True, return_counts=True)
    valid = signed != 0
    deterministic = (action == 0) | (action == 1)
    agree_size = np.bincount(key, weights=valid, minlength=len(npairs))
    harmful_cheap = np.bincount(
        key, weights=(valid & deterministic & (action == 0) & (signed > 0)), minlength=len(npairs)
    )
    harmful_strong = np.bincount(
        key, weights=(valid & deterministic & (action == 1) & (signed < 0)), minlength=len(npairs)
    )
    enough = agree_size >= minimum
    count = np.maximum(harmful_cheap, harmful_strong)
    return {
        "repeat_groups": int((npairs > 1).sum()),
        "at_least_two_disagreements": int(enough.sum()),
        "same_harmful_action_at_least_twice": int((enough & (count >= minimum)).sum()),
        "same_harmful_action_on_all_disagreements": int((enough & (count == agree_size)).sum()),
    }


def slices(
    study: Study,
    prompts: list[RoutingPrompt],
    x: np.ndarray,
    paired: np.ndarray,
    prices: np.ndarray,
    actions: dict[str, np.ndarray],
    archive: list[dict[str, Any]],
    stress: dict[str, np.ndarray],
    config: ConsolidationPlan,
    anchor: int,
) -> dict[str, Any]:
    domain = np.asarray([r.subject for r in study.rows])
    groups = np.asarray(study.groups)
    signed = signed_labels(paired)
    length = np.asarray([len(p.text) for p in prompts])
    _, code, counts = np.unique(groups, return_inverse=True, return_counts=True)
    novelty, high = vocabulary_probe(study, prompts, config)
    low, long = config.length_cutoffs
    specs = {
        "domain": {str(d): domain == d for d in np.unique(domain)},
        "length": {
            f"le_{low}": length <= low,
            f"{low + 1}_to_{long}": (length > low) & (length <= long),
            f"gt_{long}": length > long,
        },
        "options": {str(int(k)): x[:, 4] == k for k in np.unique(x[:, 4])},
        "novelty": {"above_fit_p90": high, "rest": ~high},
        "duplicate": {"singleton": counts[code] == 1, "repeat": counts[code] > 1},
    }
    report = {}
    a = actions["ridge"][:, anchor]
    effect_names = ("lex_struct", "exact", "request_cost", "conformal")
    effects = np.column_stack([(actions[n][:, anchor] - a) * signed for n in effect_names])
    for family, bins in specs.items():
        result = {}
        for name, m in bins.items():
            if not m.any():
                continue
            group = tuple(groups[m])
            base = summarize_actions(paired[m], prices[m], a[m])
            b = grouped_mean_draws(
                group, effects[m], seed=config.seed, draws=config.bootstrap_draws
            )
            result[name] = {
                "rows": int(m.sum()),
                "groups": len(set(group)),
                "mean_novelty": float(novelty[m].mean()),
                "outcomes": {
                    str(int(choice)): int(np.count_nonzero(signed[m] == choice))
                    for choice in (-1, 0, 1)
                },
                "ridge_primary": base,
                "fixed_primary_quality_delta_vs_ridge": {
                    method: {
                        "point": float(effects[m, i].mean()),
                        "group_95": np.quantile(b[:, i], [0.025, 0.975]).tolist(),
                    }
                    for i, method in enumerate(effect_names)
                },
            }
        report[family] = result
    d = {}
    reference_scores = np.empty(len(signed))
    for fold, record in zip(study.folds, archive, strict=True):
        reference_scores[fold.outer] = record["frozen"]["benefit"]
    for subject, score in stress.items():
        m = domain == subject
        bump = (score[m] - signed[m]) ** 2 - (reference_scores[m] - signed[m]) ** 2
        boot = grouped_mean_draws(
            tuple(groups[m]), bump, seed=config.seed, draws=config.bootstrap_draws
        )
        d[subject] = {
            "rows": int(m.sum()),
            "groups": len(set(groups[m])),
            "ridge_reference_mse": float(np.mean((reference_scores[m] - signed[m]) ** 2)),
            "ridge_exclusion_mse": float(np.mean((score[m] - signed[m]) ** 2)),
            "paired_mse_difference": float(bump.mean()),
            "group_95": np.quantile(boot, [0.025, 0.975]).tolist(),
        }
    rare = {
        str(key): {
            "rows": int(m.sum()),
            "ridge_strong_probability": float(a[m].mean()),
            "conformal_strong_probability": float(actions["conformal"][m, anchor].mean()),
        }
        for key in (-1, 0, 1)
        if (m := signed == key).any()
    }
    return {
        "slices": report,
        "rare_outcomes": rare,
        "archived_exclusion": d,
        "failure_groups": {
            name: failure_groups(study.groups, signed, g[:, anchor], config.min_failure_group_rows)
            for name, g in actions.items()
            if name in ("ridge", "exact", "conformal")
        },
    }


def replay(
    study: Study, config: ConsolidationPlan
) -> tuple[dict[str, Any], tuple[float, ...], list[dict[str, Any]]]:
    r2_plan, ref = registered()
    shares = tuple(ref["registered_cheap_shares"])
    r2 = read_json(ARTIFACTS / "phase4br2/full/forecasts.json.gz")
    dense = read_json(ARTIFACTS / "phase4br2/dense/forecasts.json.gz")
    r3 = read_json(ARTIFACTS / "phase4br3/registration.json")
    r5 = read_json(ARTIFACTS / "phase4br5/registration.json")
    frozen = controls(study, shares)
    historical = {
        name: np.empty((len(study.rows), len(shares)))
        for name in ("ridge", "lex_struct", "exact", "request_cost", "conformal")
    }
    stress = {name: np.empty(len(study.rows)) for name in config.domain_exclusions}
    folds = np.empty(len(study.rows), dtype=int)

    for f, prior, rep in zip(study.folds, frozen, r2["folds"], strict=True):
        requests = [study.rows[i].request_id for i in f.outer]
        group = [study.groups[i] for i in f.outer]
        align(rep, requests, group)
        if rep["fold"] != f.index:
            raise ValueError("R.2 outer fold labels differ.")
        exact = read_fold(ARTIFACTS / f"phase4br3/fold-{f.index}.json.gz", r3["run_id"], requests)
        uncertainty = read_evidence(
            ARTIFACTS / f"phase4br5/fold-{f.index}.json.gz", r5["run_id"], requests
        )
        out = f.outer
        folds[out] = f.index
        e0 = archived_grid(prior["frozen"], len(out), shares, shares, source_is_strong=False)
        independent = archived_grid(
            rep["models"]["engineered"], len(out), shares, shares, source_is_strong=False
        )
        if not np.array_equal(e0, independent):
            raise ValueError("R.2 full E0 control no longer agrees with R.1.")
        historical["ridge"][out] = e0
        historical["lex_struct"][out] = archived_grid(
            rep["models"]["lex_struct"], len(out), shares, shares, source_is_strong=False
        )
        historical["exact"][out] = archived_grid(
            exact["models"]["exact"], len(out), shares, shares, source_is_strong=False
        )
        strong_shares = tuple(read_json(ARTIFACTS / "phase4br5/plan.json")["strong_shares"])
        for name in ("ridge", "request_cost", "conformal"):
            a = archived_grid(
                {"actions": uncertainty["actions"][name]},
                len(out),
                strong_shares,
                shares,
                source_is_strong=True,
            )
            if name == "ridge" and not np.array_equal(e0, a):
                raise ValueError("R.5 archived E0 differs from the frozen reference.")
            historical[name][out] = a
        for subject in stress:
            stress[subject][out] = exact["models"]["ridge"]["diagnostics"]["stress"][subject][
                "score"
            ]

    matched = group_subset(study, r2_plan.group_seed, r2_plan.dense_groups_per_outer)
    subfold = np.empty(len(matched.rows), dtype=int)
    for f, row in zip(matched.folds, dense["folds"], strict=True):
        align(
            row, [matched.rows[i].request_id for i in f.outer], [matched.groups[i] for i in f.outer]
        )
        for prediction in row["models"].values():
            archived_grid(prediction, len(f.outer), shares, shares, source_is_strong=False)
        subfold[f.outer] = f.index
    price = SourceManifest.model_validate_json(SOURCE.read_bytes()).price_scenario.id
    full_id = CohortIdentity.verified(
        [x.request_id for x in study.rows], study.groups, folds, price
    )
    dense_id = CohortIdentity.verified(
        [x.request_id for x in matched.rows], matched.groups, subfold, price
    )
    if full_id == dense_id:
        raise ValueError("The two representation populations unexpectedly coincide.")
    return (
        {
            "actions": historical,
            "stress": stress,
            "cohorts": {"full": asdict(full_id), "dense_matched": asdict(dense_id)},
        },
        shares,
        frozen,
    )


def nominal_check(report: dict[str, Any], a: dict[str, Any]) -> None:
    previous = {
        "lex_struct": read_json(ARTIFACTS / "phase4br2/full/tradeoffs.json")["profiles"][
            "lex_struct"
        ],
        "exact": read_json(ARTIFACTS / "phase4br3/results.json")["policies"]["exact"][
            "matched_to_ridge"
        ],
        "request_cost": read_json(ARTIFACTS / "phase4br4/results.json")["scenarios"]["(1, 1)"][
            "policies"
        ]["request_cost"]["vs_ridge"],
        "conformal": read_json(ARTIFACTS / "phase4br5/results.json")["policies"]["conformal"][
            "vs_ridge"
        ],
    }
    for name, row in previous.items():
        quality_key = (
            "quality_delta_at_common_cost"
            if name != "lex_struct"
            else "quality_gain_at_e0_primary_cost"
        )
        cost_key = (
            "cost_delta_at_common_quality"
            if name != "lex_struct"
            else "cost_usd_per_1000_delta_at_e0_primary_quality"
        )
        current = report[name]
        compare(current["quality_delta_at_e0_cost"], row[quality_key])
        compare(current["cost_delta_at_e0_quality"], row[cost_key])
        group = current["grouping_sensitivity"]["quarantine_groups"][0]
        if "cost_feasible_draws" in row and row["cost_feasible_draws"] != group["cost_feasible"]:
            raise ValueError("The archived matched-quality feasibility count changed.")
    compare(a["quality"], 0.7030712676390372)
    compare(a["estimated_usd_per_1000"], 0.6769200201588996)


def run(dataset: Path, output: Path) -> None:
    config = plan()
    frozen_hash = protect_frozen(config)
    if any(os.environ.get(key) != "1" for key in THREAD_LIMITS):
        raise ValueError("Set the registered single-thread environment.")
    for path in KNOWN_ARCHIVES:
        verify_manifest(ARTIFACTS / path)
    study = development(dataset)
    source = SourceManifest.model_validate_json(SOURCE.read_bytes())
    rows, missing = observed_pairs(study.rows, source.roles)
    if any(missing.values()):
        raise ValueError("The frozen development replay requires complete paired outcomes.")
    paired = np.asarray([row.quality for row in rows], dtype=int)
    ns = np.asarray([row.cost_ns for row in rows], dtype=np.int64)
    prices = ns / 1e6
    saved, shares, frozen = replay(study, config)
    anchor = shares.index(config.primary_cheap_share)
    prompts = read_prompts(study.rows)
    x = np.asarray([engineered(prompt) for prompt in prompts])
    groups = study.groups
    subjects = np.asarray([r.subject for r in study.rows])
    groupings = {
        "quarantine_groups": groups,
        "historical_groups": tuple(r.group_id for r in study.rows),
        "iid_rows_sensitivity": tuple(r.request_id for r in study.rows),
    }
    scores, routes, models = fit_ablation(study, x, paired, ns, frozen, config, shares)
    a = saved["actions"]
    baseline = summarize_actions(paired, prices, a["ridge"][:, anchor])
    audits = {
        name: compare_procedures(
            pred, a["ridge"], paired, prices, groupings, subjects, config, anchor
        )
        for name, pred in a.items()
        if name != "ridge"
    }
    nominal_check(audits, baseline)
    delta = signed_labels(paired)
    eff = {
        name: effective_size(
            keys, (a["ridge"][:, anchor] - (1 - config.primary_cheap_share)) * delta
        )
        for name, keys in groupings.items()
    }
    r1 = read_json(ARTIFACTS / "phase4br1/results.json")
    mixture_mark = (baseline["estimated_usd_per_1000"] - prices[:, 0].mean()) / (
        prices[:, 1] - prices[:, 0]
    ).mean()
    analytical = float(baseline["quality"] - np.mean(paired[:, 0] + mixture_mark * delta))
    compare(analytical, r1["primary_policies"]["ridge"]["matched_cost_mixture"]["difference"])
    output.mkdir(parents=True, exist_ok=True)
    publish_same(
        output / "models.json",
        canonical({"schema_version": 1, "cohort": saved["cohorts"]["full"], "folds": models}),
    )
    publish_same(
        output / "results.json",
        canonical(
            {
                "schema_version": 1,
                "scope": "historical_quarantined_development_exploratory",
                "cohorts": saved["cohorts"],
                "frozen_sha256": frozen_hash,
                "plan_sha256": file_sha256(EVIDENCE / "plan.json"),
                "source_sha256": {
                    p.name: file_sha256(p)
                    for p in (Path(__file__), Path(__file__).with_name("consolidation.py"))
                },
                "missing_pairs": missing,
                "primary_ridge": baseline,
                "primary_ridge_minus_matched_analytic_mixture": analytical,
                "effective_sample": eff,
                "archive_statistical_audit": audits,
                "ablation": summarize_ablation(
                    scores, routes, paired, prices, groups, config, anchor
                ),
                "shift_and_slices": slices(
                    study, prompts, x, paired, prices, a, frozen, saved["stress"], config, anchor
                ),
                "formatting_probe": formatting(study, prompts, frozen, a["ridge"], anchor),
            }
        ),
    )


def main() -> None:
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--dataset", type=Path, required=True)
    cli.add_argument("--output", type=Path, required=True)
    args = cli.parse_args()
    run(args.dataset, args.output)


if __name__ == "__main__":
    main()
