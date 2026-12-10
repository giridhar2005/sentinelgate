"""Reproduce immutable historical test results without fitting or policy selection."""

from __future__ import annotations

import argparse
import gzip
import json
from pathlib import Path
from time import monotonic

import numpy as np

from research.routing.baselines import stable_draw
from research.routing.dataset import Roles, file_sha256
from research.routing.paired_math import observed_pairs, paired_interval
from research.routing.policy_artifact import load_policy
from research.routing.research_io import publish_json
from research.routing.train import load_split, read_prompts, validate_prepared

STUDY = Path(__file__).parent / "artifacts/mmlu-prox-en-v1"
ORIGINAL_COMMIT = "b2f8114df2a44481f3b1d3da19344f5964162ed7"
ORIGINAL_ARTIFACTS_TREE = "c7f623f83a62e6d103f38f5711872c3f109f9537"
ORIGINAL_MANIFESTS_TREE = "64f1d532e7541f86eb8537e7273c0f60ac0c232a"
ORIGINAL_POLICY_SHA256 = "114879dfde585a335e59bd0016d9b0e27f6024e1eb2d60e2fc8f95534a55f5ea"


def reproduce(dataset: Path) -> dict[str, object]:
    manifest = validate_prepared(dataset)
    roles = Roles.model_validate(manifest["model_roles"])
    report = STUDY / "evaluation/heldout.json.gz"
    previous = json.loads(gzip.decompress(report.read_bytes()))
    plan = STUDY / "evaluation/frozen-plan.json"
    policy = load_policy(STUDY / "policy/policy.json", ORIGINAL_POLICY_SHA256)
    if (
        policy.heldout_report_sha256 != file_sha256(report)
        or file_sha256(plan) != policy.frozen_plan_sha256
    ):
        raise ValueError("The historical report or plan differs from the frozen artifact.")
    original = previous["results"]["test"]
    rows = load_split(dataset, manifest, "test")
    pairs, missing = observed_pairs(rows, roles)
    if any(missing.values()) or len(pairs) != original["paired_rows"]:
        raise ValueError("Historical test denominator differs.")
    values = np.asarray([pair.quality for pair in pairs])
    cost = np.asarray([pair.cost_ns for pair in pairs])
    candidates = frozenset([roles.cheap, roles.strong])
    predictions = [
        policy.propose(prompt, candidates, deadline=monotonic() + 10).model_id
        for prompt in read_prompts(rows)
    ]
    if any(model not in candidates for model in predictions):
        raise ValueError("Historical replay abstained unexpectedly.")
    decisions = {
        "always_strong": np.ones(len(rows), dtype=int),
        "fixed_25": np.asarray(
            [stable_draw(previous["seed"], row.request_id) >= 0.25 for row in rows], dtype=int
        ),
        "calibrated": np.asarray([model == roles.strong for model in predictions], dtype=int),
    }
    replay = {}
    for name, actions in decisions.items():
        indices = np.arange(len(rows))
        accepted = int(values[indices, actions].sum())
        total_cost = int(cost[indices, actions].sum())
        observed = original["observed"][name]
        usd_per_request = total_cost / len(rows) / 1e9
        if accepted != observed["accepted"] or not np.isclose(
            usd_per_request, observed["estimated_cost_usd_per_request"], atol=1e-14, rtol=0
        ):
            raise ValueError(f"Historical policy replay differs for {name}.")
        replay[name] = {
            "accepted": accepted,
            "quality": accepted / len(rows),
            "cost_ns_total": total_cost,
            "estimated_usd_per_1000": usd_per_request * 1000,
        }
    ci = paired_interval(
        [row.group_id for row in rows],
        values[np.arange(len(rows)), decisions["calibrated"]] - values[:, 1],
        seed=previous["seed"],
    )
    reference_ci = original["paired_group_bootstrap"]["always_strong"]["quality_difference"][
        "two_sided_95"
    ]
    if not np.allclose(ci, reference_ci, atol=1e-14, rtol=0):
        raise ValueError("Independently accumulated group bootstrap differs.")
    return {
        "schema_version": 1,
        "original_commit": ORIGINAL_COMMIT,
        "original_artifacts_git_tree": ORIGINAL_ARTIFACTS_TREE,
        "original_manifests_git_tree": ORIGINAL_MANIFESTS_TREE,
        "dataset_manifest_sha256": policy.dataset_manifest_sha256,
        "frozen_report_sha256": policy.heldout_report_sha256,
        "plan_sha256": policy.frozen_plan_sha256,
        "policy_sha256": ORIGINAL_POLICY_SHA256,
        "test_rows": len(rows),
        "test_groups": len({row.group_id for row in rows}),
        "historical_replay": replay,
        "calibrated_minus_always_strong_95pct": ci,
        "scope": "historical_immutable_replay_only",
    }


def main() -> None:
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--dataset", type=Path, required=True)
    cli.add_argument("--output", type=Path, required=True)
    args = cli.parse_args()
    if args.output.exists():
        cli.error("Use a fresh output path.")
    publish_json(args.output, reproduce(args.dataset))


if __name__ == "__main__":
    main()
