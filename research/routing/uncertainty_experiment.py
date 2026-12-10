"""Cross-fitted probability, uncertainty and constrained decision replay."""

from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import os
from dataclasses import asdict, dataclass
from importlib.metadata import version
from pathlib import Path
from typing import Any

import numpy as np

from research.routing.allocation import NS_PER_UNIT, Dual, strong_probabilities
from research.routing.allocation_cost import Tokens, quote
from research.routing.allocation_experiment import EVIDENCE as R4
from research.routing.allocation_experiment import archive_columns
from research.routing.benefit_experiment import canonical, envelope, publish_same
from research.routing.benefit_model import AffineCalibration, signed_labels
from research.routing.dataset import file_sha256
from research.routing.features import RoutingPrompt, engineered
from research.routing.nonlinear_experiment import controls, linear, partition, read_fold
from research.routing.nonlinear_model import Artifact, Linear, Scorer
from research.routing.nonlinear_plan import THREAD_LIMITS
from research.routing.nonlinear_plan import Plan as NeuralPlan
from research.routing.nonlinear_train import fit_model
from research.routing.prepare import SOURCE
from research.routing.representation_plan import (
    HISTORICAL,
    Study,
    development,
    outcomes,
    registered,
)
from research.routing.train import read_prompts
from research.routing.uncertainty_calibration import (
    Isotonic,
    apply_bias,
    apply_factorized,
    conditional_sd,
    fit_bias,
    fit_factorized,
    fit_temperature,
    joint_class,
    proper_losses,
    signed_distribution,
    temperature_map,
)
from research.routing.uncertainty_math import (
    OOD,
    bootstrap_covariance,
    design_columns,
    group_cells,
    group_keys,
    group_maximum,
    nonconformity,
    posterior_covariance,
    sd_of_mean,
    sets,
    split_quantile,
)
from research.routing.uncertainty_metrics import (
    conformal_report,
    coverage_curve,
    joint_report,
    policy_report,
    reliability,
    signed_report,
)
from research.routing.uncertainty_plan import PLAN, ROOT, Plan, load_plan
from research.routing.uncertainty_policy import GUARDS, Inputs, Rule, choose_rules, decide

R3 = R4.with_name("phase4br3")
MAX_FOLD = 5_000_000


@dataclass(frozen=True)
class Context:
    x: np.ndarray
    paired: np.ndarray
    signed: np.ndarray
    group: np.ndarray
    subject: np.ndarray
    fallback: np.ndarray
    padded: np.ndarray


def read_json(path: Path) -> Any:
    return json.loads(path.read_bytes())


def verify_archive(path: Path) -> None:
    for row in (path / "SHA256SUMS").read_text().splitlines():
        digest, name = row.split()
        if file_sha256(path / name) != digest:
            raise ValueError(f"Historical evidence checksum mismatch: {name}")


def conformal_thresholds(
    prob: np.ndarray,
    y: np.ndarray,
    groups: np.ndarray,
    plan: Plan,
) -> tuple[dict[str, float], dict[str, int]]:
    score = nonconformity(prob, y)
    maxima = group_maximum(score, groups)
    small_groups = group_keys(groups, plan.seed)[: plan.small_calibration_groups]
    small_mask = np.isin(groups, small_groups)
    small = group_maximum(score[small_mask], groups[small_mask])
    thresholds = {f"group_{a}": split_quantile(maxima, a) for a in plan.conformal_alpha_percent}
    thresholds.update({f"row_{a}": split_quantile(score, a) for a in plan.conformal_alpha_percent})
    thresholds[f"small_{plan.primary_alpha_percent}"] = split_quantile(
        small, plan.primary_alpha_percent
    )
    return thresholds, {"rows": len(score), "groups": len(maxima), "small_groups": len(small)}


def stress_fit(
    ctx: Context,
    train: np.ndarray,
    cal: np.ndarray,
    conf: np.ndarray,
    out: np.ndarray,
    subject: str,
    plan: Plan,
    index: int,
) -> dict[str, Any]:
    touched = np.unique(ctx.group[ctx.subject == subject])
    hold = out[ctx.subject[out] == subject]
    train, cal, conf = (cell[~np.isin(ctx.group[cell], touched)] for cell in (train, cal, conf))
    if not len(hold):
        return {"rows": 0}
    prior = NeuralPlan.verified()
    joint = fit_model(
        "joint",
        8,
        ctx.x[train],
        ctx.paired[train],
        ctx.group[train],
        prior,
        plan.seed + 100 * index,
    ).scorer
    ridge = linear(ctx.x[train], ctx.paired[train], prior)
    joined = np.concatenate((cal, conf, hold))
    _, prob = joint.predict(ctx.x[joined])
    assert prob is not None
    pc, pg, pe = np.split(prob, [len(cal), len(cal) + len(conf)])
    temp = fit_temperature(pc, joint_class(ctx.paired[cal]), plan.temperatures)
    out_p = temperature_map(pe, temp)
    threshold, _ = conformal_thresholds(
        signed_distribution(temperature_map(pg, temp)), ctx.signed[conf], ctx.group[conf], plan
    )
    ood = OOD.fit(
        ctx.x[train], plan.ood_regularization, plan.ood_tail_quantile, plan.ood_range_tail
    )
    return {
        "rows": len(hold),
        "train_groups": len(set(ctx.group[train])),
        "calibration_groups": len(set(ctx.group[cal])),
        "conformal_groups": len(set(ctx.group[conf])),
        "temperature": temp,
        "ridge_mse": float(np.mean((ridge.predict(ctx.x[hold])[0] - ctx.signed[hold]) ** 2)),
        "mahalanobis_flag_fraction": float(np.mean(ood.score(ctx.x[hold])[0] > ood.distance)),
        "probabilities": joint_report(out_p, ctx.paired[hold], ctx.group[hold], plan),
        "conformal": conformal_report(
            sets(signed_distribution(out_p), threshold[f"group_{plan.primary_alpha_percent}"]),
            ctx.signed[hold],
            ctx.group[hold],
            plan,
        ),
    }


def fold_payload(
    ctx: Context,
    train: np.ndarray,
    cal: np.ndarray,
    conf: np.ndarray,
    tuning: np.ndarray,
    out: np.ndarray,
    saved: dict[str, Any],
    previous: dict[str, Any],
    r4: dict[str, Any],
    r4_targets: list[dict[str, Any]],
    legacy: dict[str, Any],
    plan: Plan,
    prices: np.ndarray,
    index: int,
) -> dict[str, Any]:
    ridge = Scorer.compile(Artifact.model_validate_json(canonical(saved["ridge"]["artifact"])))
    joint = Scorer.compile(Artifact.model_validate_json(canonical(saved["joint"]["artifact"])))
    ridge_score = ridge.predict(ctx.x)[0]
    _, p = joint.predict(ctx.x)
    assert p is not None
    if not np.allclose(
        ridge_score[out], saved["ridge"]["score"], rtol=0, atol=1e-12
    ) or not np.allclose(p[out], saved["joint"]["probability"], rtol=0, atol=1e-12):
        raise ValueError("Archived model prediction parity failed.")
    artifact = ridge.artifact.model
    if not isinstance(artifact, Linear):
        raise ValueError("Frozen reference must be signed linear ridge.")
    mean, scale, beta = map(np.asarray, (artifact.mean, artifact.scale, artifact.coefficients))
    z = design_columns(ctx.x, mean, scale)
    posterior, residual = posterior_covariance(z[train], ctx.signed[train], beta, 0.1)
    ensembles = bootstrap_covariance(
        z[train],
        ctx.signed[train],
        ctx.group[train],
        0.1,
        plan.parameter_bootstrap_draws,
        plan.seed + index,
    )
    post_sd, boot_sd = sd_of_mean(z, posterior), sd_of_mean(z, ensembles)
    ood = OOD.fit(
        ctx.x[train], plan.ood_regularization, plan.ood_tail_quantile, plan.ood_range_tail
    )
    distance, ranges = ood.score(ctx.x)
    words = np.log1p(ctx.x[:, 2])
    simple = ridge_score[:, None]
    structural = np.column_stack((ridge_score, words))
    platt = fit_factorized(simple[cal], ctx.paired[cal], plan.platt_l2)
    conditional = fit_factorized(structural[cal], ctx.paired[cal], plan.conditional_l2)
    labels = joint_class(ctx.paired[cal])
    temp = fit_temperature(p[cal], labels, plan.temperatures)
    p_temp = temperature_map(p, temp)
    bias = fit_bias(p[cal], labels, plan.joint_bias_l2)
    affine = AffineCalibration.fit(ridge_score[cal], ctx.signed[cal])
    isotonic = Isotonic.fit(ridge_score[cal], ctx.signed[cal])
    signed = signed_distribution(p_temp)
    thresholds, counts = conformal_thresholds(signed[conf], ctx.signed[conf], ctx.group[conf], plan)
    inclusion = sets(signed, thresholds[f"group_{plan.primary_alpha_percent}"])

    token = r4["cost_models"]["request_cost"]
    cost_model = Tokens(*(np.asarray(token[k]) for k in ("mean", "scale", "coefficients")))
    predictions = quote(cost_model.predict(ctx.x), prices) / NS_PER_UNIT
    inputs = Inputs(
        p_temp,
        p,
        ridge_score,
        boot_sd,
        inclusion,
        distance > ood.distance,
        predictions,
        ctx.fallback,
    )
    outer, tune = inputs.subset(out), inputs.subset(tuning)
    names = ["ridge", "request_cost", "mixture", "always_cheap", "always_strong", "heuristic"]
    width = len(plan.strong_shares)
    choice = {name: np.zeros((len(out), width)) for name in names}
    select = {name: np.ones((len(out), width), dtype=bool) for name in names}
    columns = archive_columns(plan.strong_shares, tuple(registered()[1]["registered_cheap_shares"]))
    choice["ridge"] = np.asarray(previous["frozen"]["strong_probability"])[:, columns]
    choice["mixture"][:] = plan.strong_shares
    choice["heuristic"][:] = ctx.fallback[out, None]
    choice["always_strong"][:] = 1
    choice["r1_signed_multinomial"] = np.asarray(legacy["multinomial"]["strong_probability"])[
        :, columns
    ]
    choice["r1_marginals"] = np.asarray(legacy["marginals"]["strong_probability"])[:, columns]
    for archived_model in ("r1_signed_multinomial", "r1_marginals"):
        select[archived_model] = np.ones((len(out), width), dtype=bool)
    for col, target in enumerate(r4_targets):
        spec = target["dual"]
        if target["share"] != plan.strong_shares[col]:
            raise ValueError("R.4 budget columns do not align.")
        if spec is None:
            choice["request_cost"][:, col] = predictions[out, 1] < predictions[out, 0]
        else:
            choice["request_cost"][:, col] = strong_probabilities(
                Dual(**spec), ridge_score[out], predictions[out]
            )
    settings, training_rules, curve = {}, {}, {}
    selected_z, shift = plan.parameter_guard_z, plan.cost_increment_multiplier
    for family in GUARDS:
        rules, training_rules[family] = choose_rules(
            family,
            tune,
            ctx.paired[tuning],
            plan.strong_shares,
            plan.spend_penalties,
            plan.risk_cutoffs,
            plan.risk_cap,
            plan.min_selected,
            selected_z,
            shift,
        )
        settings[family] = [asdict(rule) for rule in rules]
        actions = [decide(rule, outer, selected_z, shift) for rule in rules]
        choice[family] = np.column_stack([a.strong for a in actions])
        select[family] = np.column_stack([a.selected for a in actions])
        if family != "uncalibrated_joint":
            fixed = [
                decide(Rule(family, plan.risk_coverage_penalty, cut), outer, selected_z, shift)
                for cut in plan.risk_cutoffs
            ]
            curve[family] = {
                "strong": np.column_stack([a.strong for a in fixed]).tolist(),
                "selected": np.column_stack([a.selected for a in fixed]).tolist(),
            }

    padded_dist, padded_range = ood.score(ctx.padded[out])
    return {
        "actions": {name: a.tolist() for name, a in choice.items()},
        "selected": {name: a.tolist() for name, a in select.items()},
        "legacy": {
            "signed_multinomial": legacy["multinomial"]["distribution"],
            "marginals": legacy["marginals"]["marginals"],
        },
        "signed_scores": {
            "ridge_raw": ridge_score[out].tolist(),
            "ridge_affine": affine.apply(ridge_score[out]).tolist(),
            "ridge_isotonic": isotonic.apply(ridge_score[out]).tolist(),
        },
        "joint": {
            "joint_raw": p[out].tolist(),
            "joint_temperature": p_temp[out].tolist(),
            "joint_bias": apply_bias(p[out], bias).tolist(),
            "ridge_platt": apply_factorized(platt, simple[out]).tolist(),
            "ridge_conditional": apply_factorized(conditional, structural[out]).tolist(),
        },
        "sets": {n: sets(signed[out], q).tolist() for n, q in thresholds.items()},
        "thresholds": thresholds,
        "conformal_counts": counts,
        "curve": curve,
        "training_rules": training_rules,
        "temperature": temp,
        "logit_bias": bias.tolist(),
        "role_counts": {
            key: {"rows": len(cell), "groups": len(set(ctx.group[cell]))}
            for key, cell in zip(
                ("base", "calibration", "conformal", "policy", "outer"),
                (train, cal, conf, tuning, out),
                strict=True,
            )
        },
        "uncertainty": {
            "posterior_sd": post_sd[out].tolist(),
            "bootstrap_sd": boot_sd[out].tolist(),
            "aleatoric_sd": conditional_sd(p_temp[out]).tolist(),
            "gaussian_residual_variance": residual,
            "mahalanobis": distance[out].tolist(),
            "range_counts": ranges[out].tolist(),
            "ood_flags": (distance[out] > ood.distance).tolist(),
            "padded_flags": (padded_dist > ood.distance).tolist(),
            "padded_range_counts": padded_range.tolist(),
        },
        "shift": {
            domain: stress_fit(ctx, train, cal, conf, out, domain, plan, index)
            for domain in plan.shift_subjects
        },
        "runtime": {
            "schema_version": 1,
            "ridge": saved["ridge"]["artifact"],
            "joint": saved["joint"]["artifact"],
            "temperature": temp,
            "param_cov": ensembles.tolist(),
            "cost": token,
            "ood": {
                key: value.tolist() if isinstance(value, np.ndarray) else value
                for key, value in asdict(ood).items()
            },
            "conformal_q": thresholds[f"group_{plan.primary_alpha_percent}"],
            "prices": prices.tolist(),
            "policies": settings,
        },
    }


def read_evidence(path: Path, run_id: str, requests: list[str]) -> dict[str, Any]:
    with gzip.open(path, "rb") as stream:
        data = stream.read(MAX_FOLD + 1)
    if len(data) > MAX_FOLD:
        raise ValueError("Oversized R.5 artifact.")
    row = json.loads(data)
    payload = row["payload"]
    if (
        row["run"] != run_id
        or row["sha256"] != hashlib.sha256(canonical(payload)).hexdigest()
        or requests != payload["requests"]
    ):
        raise ValueError("Fold identity or integrity check failed.")
    return payload


def pooled(study: Study, archive: list[dict[str, Any]], key: str) -> dict[str, np.ndarray]:
    arrays = {}
    for fold, evidence in zip(study.folds, archive, strict=True):
        for name, rows in evidence[key].items():
            a = np.asarray(rows)
            if name not in arrays:
                arrays[name] = np.empty((len(study.rows), *a.shape[1:]), dtype=a.dtype)
            arrays[name][fold.outer] = a
    return arrays


def aggregate(
    study: Study,
    ctx: Context,
    ns: np.ndarray,
    archive: list[dict[str, Any]],
    plan: Plan,
    r4: dict[str, Any],
) -> dict[str, Any]:
    probabilities = pooled(study, archive, "joint")
    primary_prob = probabilities["joint_temperature"]
    actions = pooled(study, archive, "actions")
    selected = pooled(study, archive, "selected")
    policy = policy_report(ctx.paired, ns, ctx.group, ctx.subject, actions, selected, plan)
    a = policy["policies"]["request_cost"]["primary"]
    prev = r4["scenarios"]["(1, 1)"]["policies"]["request_cost"]["grid"][4]
    if (
        abs(prev["quality"] - a["quality"]) > 1e-12
        or abs(prev["estimated_usd_per_1000"] - a["estimated_usd_per_1000"]) > 1e-12
    ):
        raise ValueError("R.4 request-cost policy replay changed.")
    pset = pooled(study, archive, "sets")
    calibration = {
        name: joint_report(
            p,
            ctx.paired,
            ctx.group,
            plan,
            probabilities["joint_raw"],
            detailed=name in ("joint_raw", "joint_temperature"),
        )
        for name, p in probabilities.items()
    }
    moments = {
        name: signed_report(m, ctx.signed, ctx.group, plan)
        for name, m in pooled(study, archive, "signed_scores").items()
    }
    curve = {}
    for family in archive[0]["curve"]:
        merged = pooled(study, [{"curve": d["curve"][family]} for d in archive], "curve")
        curve[family] = coverage_curve(
            ctx.paired, ns / NS_PER_UNIT, merged["strong"], merged["selected"], ctx.group, plan
        )
    legacy = pooled(study, archive, "legacy")
    p_signed = legacy["signed_multinomial"]
    nll, brier = proper_losses(p_signed, ctx.signed + 1)
    legacy_metrics = {
        "signed_multinomial": {"nll": float(nll.mean()), "brier": float(brier.mean())}
    }
    for i, role in enumerate(("cheap", "strong")):
        marginal = legacy["marginals"][:, i]
        p_binary = np.column_stack((1 - marginal, marginal))
        nll, _ = proper_losses(p_binary, ctx.paired[:, i])
        legacy_metrics[role] = {
            "nll": float(nll.mean()),
            "brier": float(np.mean((marginal - ctx.paired[:, i]) ** 2)),
            "ece_10": reliability(marginal, ctx.paired[:, i], ctx.group, 10, plan)["ece"],
        }
    grouped_score = pset[f"group_{plan.primary_alpha_percent}"]
    forecasts = {}
    for domain in np.unique(ctx.subject):
        sel = ctx.subject == domain
        forecasts[str(domain)] = {
            "joint_raw": joint_report(
                probabilities["joint_raw"][sel], ctx.paired[sel], ctx.group[sel], plan
            ),
            "joint_temperature": joint_report(
                primary_prob[sel], ctx.paired[sel], ctx.group[sel], plan
            ),
            "conformal": conformal_report(
                grouped_score[sel], ctx.signed[sel], ctx.group[sel], plan
            ),
        }
    samples = pooled(
        study,
        [
            {"uncertainty": {k: v for k, v in row["uncertainty"].items() if isinstance(v, list)}}
            for row in archive
        ],
        "uncertainty",
    )
    quantiles = {
        n: np.quantile(a, [0.05, 0.5, 0.95]).tolist() for n, a in samples.items() if a.dtype != bool
    }
    flags = {n: float(samples[n].mean()) for n in ("ood_flags", "padded_flags")}
    flags.update(
        {
            "any_train_range_breach": float((samples["range_counts"] > 0).mean()),
            "padded_any_train_range_breach": float((samples["padded_range_counts"] > 0).mean()),
        }
    )
    return {
        **policy,
        "joint_calibration": calibration,
        "signed_moments": moments,
        "archived_probability_controls": legacy_metrics,
        "conformal": {k: conformal_report(v, ctx.signed, ctx.group, plan) for k, v in pset.items()},
        "risk_coverage": curve,
        "by_subject_forecast": forecasts,
        "uncertainty_quantiles_05_50_95": quantiles,
        "ood_rates": flags,
        "folds": [
            {
                "role_counts": r["role_counts"],
                "temperature": r["temperature"],
                "thresholds": r["thresholds"],
                "conformal_counts": r["conformal_counts"],
                "training_rules": r["training_rules"],
                "shift": r["shift"],
            }
            for r in archive
        ],
    }


def run(dataset: Path, output: Path) -> None:
    verify_archive(R3)
    verify_archive(R4)
    plan = load_plan()
    if any(os.environ.get(key) != "1" for key in THREAD_LIMITS):
        raise ValueError("Set registered numerical thread limits before inference.")
    study = development(dataset)
    pairs, ns = outcomes(study)
    prompts = read_prompts(study.rows)
    groups = np.asarray(study.groups)
    ctx = Context(
        np.asarray([engineered(p) for p in prompts]),
        pairs,
        signed_labels(pairs),
        groups,
        np.asarray([r.subject for r in study.rows]),
        np.asarray([p.heuristic()[1] != "simple" for p in prompts], dtype=int),
        np.asarray(
            [
                engineered(RoutingPrompt(p.question + "\n" * plan.ood_newlines, p.options))
                for p in prompts
            ]
        ),
    )
    r3 = read_json(R3 / "registration.json")
    r4 = read_json(R4 / "results.json")
    r4_models = read_json(R4 / "fold_models.json")
    _, frozen = registered()
    original = controls(study, tuple(frozen["registered_cheap_shares"]))
    with gzip.open(HISTORICAL / "oof.json.gz", "rb") as stream:
        legacy_folds = json.load(stream)["folds"]
    meta = {
        "plan_sha256": file_sha256(PLAN),
        "r3_sha256": file_sha256(R3 / "SHA256SUMS"),
        "r4_sha256": file_sha256(R4 / "SHA256SUMS"),
        "source_manifest_sha256": file_sha256(SOURCE),
        "fresh_protocol_sha256": file_sha256(ROOT / "docs/research/FRESH_PAIRED_EVALUATION.md"),
        "project_lock_sha256": file_sha256(ROOT / "uv.lock"),
        "research_lock_sha256": file_sha256(Path(__file__).with_name("requirements-nonlinear.txt")),
        "research_versions": {name: version(name) for name in ("numpy", "scipy", "pydantic")},
        "source_sha256": {
            name: file_sha256(Path(__file__).with_name(f"{name}.py"))
            for name in (
                "uncertainty_experiment",
                "uncertainty_calibration",
                "uncertainty_math",
                "uncertainty_metrics",
                "uncertainty_policy",
                "uncertainty_plan",
                "benefit_model",
                "benefit_folds",
                "features",
                "paired_math",
                "nonlinear_train",
                "nonlinear_model",
            )
        },
        "feature_sha256": hashlib.sha256(ctx.x.astype("<f8").tobytes()).hexdigest(),
        "request_ids_sha256": hashlib.sha256(
            canonical([r.request_id for r in study.rows])
        ).hexdigest(),
    }
    run_id = hashlib.sha256(canonical(meta)).hexdigest()
    output.mkdir(parents=True, exist_ok=True)
    publish_same(output / "registration.json", canonical({"run_id": run_id, **meta}))
    history = []
    for f, saved, tokens, legacy in zip(
        study.folds, original, r4_models["folds"], legacy_folds, strict=True
    ):
        train, _ = partition(f, groups)
        ca, co, tu = group_cells(f.calibration, groups, plan.seed + f.index)
        requests = [study.rows[i].request_id for i in f.outer]
        if legacy["requests"] != requests or legacy["fold"] != f.index:
            raise ValueError("R.1 probability controls do not align.")
        sealed = output / f"fold-{f.index}.json.gz"
        if not sealed.exists():
            src = read_fold(R3 / f"fold-{f.index}.json.gz", r3["run_id"], requests)
            targets = [
                v
                for v in r4["targets"]
                if v["fold"] == f.index
                and v["price_ratio"] == [1, 1]
                and v["policy"] == "request_cost"
            ]
            result = fold_payload(
                ctx,
                train,
                ca,
                co,
                tu,
                f.outer,
                src["models"],
                saved,
                tokens,
                targets,
                legacy["predictions"],
                plan,
                np.asarray(r4["price_ns_per_token"]),
                f.index,
            )
            publish_same(sealed, envelope(run_id, {"requests": requests, **result}))
        history.append(read_evidence(sealed, run_id, requests))
        print(f"Verified uncertainty fold {f.index}.", flush=True)
    baseline = r4["scenarios"]["(1, 1)"]["policies"]["request_cost"]
    prior = {
        "ridge_quality": r4["scenarios"]["(1, 1)"]["ridge_anchor_quality"],
        "ridge_cost": r4["scenarios"]["(1, 1)"]["ridge_anchor_cost"],
        "request_cost": baseline["grid"][4],
        "matched_cost": baseline["vs_ridge"],
        "resource": read_json(R4 / "resources.json")["summary"]["request_cost"],
        "resource_repeat": read_json(R4 / "resources-repeat.json")["summary"]["request_cost"],
    }
    publish_same(
        output / "results.json",
        canonical(
            {
                "scope": "reused_quarantined_development_exploratory",
                "run_id": run_id,
                "requests": len(pairs),
                "groups": len(set(groups)),
                "price_scenario": r4["price_scenario"],
                "r4_baseline": prior,
                **aggregate(study, ctx, ns, history, plan, r4),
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
