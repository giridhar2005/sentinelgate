"""Export the frozen policy and measure artifact parity on validation prompts."""

from __future__ import annotations

import argparse
import gzip
import json
import platform
from pathlib import Path
from time import monotonic, perf_counter_ns
from typing import Any

import numpy as np

from research.routing.baselines import paired
from research.routing.calibration import calibrated
from research.routing.dataset import Roles, file_sha256
from research.routing.evaluate import ARTIFACT, logits, pick, predictors
from research.routing.features import ENGINEERED_FIELDS, SCHEMA
from research.routing.policy_artifact import Decision, PolicyArtifact, load_policy
from research.routing.train import PINNED, load_split, read_prompts, validate_prepared

POLICY_VERSION = "mmlu-prox-en-v1-engineered-platt"


def export(plan_file: Path, report_file: Path) -> PolicyArtifact:
    plan = json.loads(plan_file.read_bytes())
    report = json.loads(gzip.decompress(report_file.read_bytes()))
    weights = json.loads(ARTIFACT.read_bytes())
    plan_hash = file_sha256(plan_file)
    weights_hash = file_sha256(ARTIFACT)
    manifest_hash = file_sha256(PINNED)
    if (
        report["frozen_plan_sha256"] != plan_hash
        or plan["weights_sha256"] != report["weights_sha256"]
        or plan["weights_sha256"] != weights_hash
        or plan["dataset_manifest_sha256"] != manifest_hash
        or weights["dataset_manifest_sha256"] != manifest_hash
        or weights["feature_schema"] != plan["feature_schema"]
        or plan["feature_schema"] != SCHEMA
        or weights["model_roles"] != plan["roles"]
        or set(plan["expected_cost_order"]) != set(plan["roles"].values())
        or plan["calibration_method"] != "platt_l2_1e-6"
    ):
        raise ValueError("Frozen evaluation provenance does not match the training artifact.")
    models = weights["models"]["engineered"]
    return PolicyArtifact.model_validate_json(
        json.dumps(
            {
                "schema_version": 1,
                "policy_version": POLICY_VERSION,
                "intended_use": "offline_english_multiple_choice",
                "feature_schema": SCHEMA,
                "feature_fields": ENGINEERED_FIELDS,
                "dataset_manifest_sha256": manifest_hash,
                "weights_sha256": weights_hash,
                "frozen_plan_sha256": plan_hash,
                "heldout_report_sha256": file_sha256(report_file),
                "training_method": weights["training"]["solver"],
                "training_python": weights["versions"]["python"],
                "training_numpy": weights["versions"]["numpy"],
                "calibration_method": plan["calibration_method"],
                "threshold": plan["operating_points"]["calibrated"]["threshold"],
                "strong_model": plan["roles"]["strong"],
                "predictors": [
                    {
                        "model_id": model,
                        **{
                            key: models[model][key]
                            for key in ("mean", "scale", "weights", "intercept")
                        },
                        "l2": models[model]["regularization"],
                        "calibration_slope": plan["calibrators"][model]["slope"],
                        "calibration_intercept": plan["calibrators"][model]["intercept"],
                    }
                    for model in plan["expected_cost_order"]
                ],
            },
            allow_nan=False,
        )
    )


def verify(dataset: Path, plan_file: Path, policy: PolicyArtifact) -> dict[str, Any]:
    plan = json.loads(plan_file.read_bytes())
    roles = Roles.model_validate(plan["roles"])
    rows = paired(load_split(dataset, validate_prepared(dataset), "validation"), roles)
    _, pre = logits(rows, predictors())
    expected = {
        model: calibrated(values, **plan["calibrators"][model]) for model, values in pre.items()
    }
    threshold = plan["operating_points"]["calibrated"]["threshold"]
    decisions, escalations = pick(expected, plan["expected_cost_order"], threshold, roles.strong)
    qualified, _ = pick(
        expected, plan["expected_cost_order"], threshold, roles.strong, abstain=True
    )
    reference = [
        Decision("escalate" if accepted is None else "recommend", model)
        for accepted, model in zip(qualified, decisions, strict=True)
    ]
    prompts = read_prompts(rows)
    actual = [policy.probabilities(prompt) for prompt in prompts]
    error = {
        model: float(np.max(np.abs(np.asarray([p[model] for p in actual]) - values)))
        for model, values in expected.items()
    }
    candidates = frozenset(expected)
    chosen = [policy.propose(p, candidates, deadline=monotonic() + 1) for p in prompts]
    mismatches = sum(found != expected for found, expected in zip(chosen, reference, strict=True))
    if max(error.values()) > 1e-12 or mismatches:
        raise ValueError("Artifact predictions or decisions differ from the frozen reference.")
    measurements = []
    for _ in range(3):
        samples = []
        for prompt in prompts:
            start = perf_counter_ns()
            policy.propose(prompt, candidates, deadline=monotonic() + 1)
            samples.append((perf_counter_ns() - start) / 1e6)
        measurements.append(
            {
                f"p{percentile}_ms": float(np.percentile(samples, percentile))
                for percentile in (50, 95, 99)
            }
        )
    return {
        "schema_version": 1,
        "dataset_manifest_sha256": policy.dataset_manifest_sha256,
        "frozen_plan_sha256": policy.frozen_plan_sha256,
        "split": "validation",
        "rows": len(rows),
        "max_abs_probability_error_by_candidate": error,
        "decision_mismatches": mismatches,
        "escalations": escalations,
        "machine": platform.machine(),
        "system": platform.platform(),
        "python": platform.python_version(),
        "numpy": np.__version__,
        "single_request_in_process_trials": measurements,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset", type=Path, required=True)
    parser.add_argument("--plan", type=Path, required=True)
    parser.add_argument("--report", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    policy = export(args.plan, args.report)
    args.output.mkdir()
    artifact = args.output / "policy.json"
    artifact.write_text(policy.model_dump_json(indent=2) + "\n", encoding="utf-8")
    checksum = file_sha256(artifact)
    result = verify(args.dataset, args.plan, load_policy(artifact, checksum))
    result["artifact_sha256"] = checksum
    (args.output / "verification.json").write_text(
        json.dumps(result, indent=2, sort_keys=True, allow_nan=False) + "\n", encoding="utf-8"
    )


if __name__ == "__main__":
    main()
