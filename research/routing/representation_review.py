"""Reconcile archived representation actions with scalar paired replay."""

from __future__ import annotations

import argparse
import gzip
import json
import math
from pathlib import Path
from typing import Any

import numpy as np

from research.routing.dataset import file_sha256
from research.routing.representation_plan import development, group_subset, outcomes, registered
from research.routing.research_io import publish_json


def review(dataset: Path, evidence: Path) -> dict[str, Any]:
    plan, historical = registered()
    results = json.loads((evidence / "results.json").read_bytes())
    forecasts_path = evidence / "forecasts.json.gz"
    with gzip.open(forecasts_path, "rb") as stream:
        raw = stream.read(32 * 1024**2 + 1)
    if len(raw) > 32 * 1024**2:
        raise ValueError("Representation forecast bundle exceeds its intended size.")
    forecasts = json.loads(raw)
    registration = json.loads((evidence / "registration.json").read_bytes())
    if not (results["run_id"] == forecasts["run_id"] == registration["run_id"]):
        raise ValueError("Mixed experiment evidence.")
    study = development(dataset)
    if results["source_scope"] == "dense":
        study = group_subset(study, plan.group_seed, plan.dense_groups_per_outer)
        names = plan.dense_subset
    elif results["source_scope"] == "full":
        names = plan.full
    else:
        raise ValueError("Unknown experiment cohort.")
    paired, costs = outcomes(study)
    anchor = historical["registered_cheap_shares"].index(0.25)
    values = {name: np.empty(len(study.rows)) for name in names}
    verified = 0
    for fold, archived in zip(study.folds, forecasts["folds"], strict=True):
        if (
            archived["fold"] != fold.index
            or archived["requests"] != [study.rows[i].request_id for i in fold.outer]
            or archived["models"].keys() != values.keys()
        ):
            raise ValueError("Forecast membership differs from the frozen group study.")
        for name, model in archived["models"].items():
            probabilities = model["strong_probability"]
            columns = model["cutoffs"]
            if len(columns) != len(historical["registered_cheap_shares"]):
                raise ValueError("Missing registered budget cutoffs.")
            for row, (score, decisions) in enumerate(
                zip(model["benefit"], probabilities, strict=True)
            ):
                if not math.isfinite(score):
                    raise ValueError("Nonfinite saved benefit.")
                for actual, cutoff in zip(decisions, columns, strict=True):
                    bound, tie = cutoff["score"], cutoff["strong_at_tie"]
                    expected = tie if bound is None or score == bound else float(score > bound)
                    if actual != expected or not 0 <= actual <= 1:
                        raise ValueError(
                            "Failed scalar verification of a saved representation action."
                        )
                    verified += 1
                values[name][fold.outer[row]] = decisions[anchor]
    if verified != len(study.rows) * len(names) * len(historical["registered_cheap_shares"]):
        raise ValueError("Wrong number of archived actions.")
    actual = {}
    for name, strong in values.items():
        mean_quality = math.fsum(
            (1 - p) * int(c) + p * int(s) for p, (c, s) in zip(strong, paired, strict=True)
        ) / len(paired)
        mean_cost = (
            math.fsum(
                (1 - p) * int(c) + p * int(s) for p, (c, s) in zip(strong, costs, strict=True)
            )
            / len(costs)
            / 1e6
        )
        reported = results["comparison"][name]["registered_primary"]
        if not math.isclose(
            mean_quality, reported["quality"], rel_tol=0, abs_tol=1e-12
        ) or not math.isclose(
            mean_cost, reported["estimated_usd_per_1000"], rel_tol=0, abs_tol=1e-12
        ):
            raise ValueError("Independent scalar replay differs.")
        actual[name] = {"quality": mean_quality, "estimated_usd_per_1000": mean_cost}
    return {
        "schema_version": 1,
        "scope": results["source_scope"],
        "run_id": results["run_id"],
        "forecasts_sha256": file_sha256(forecasts_path),
        "results_sha256": file_sha256(evidence / "results.json"),
        "verified_probabilities": verified,
        "primary_scalar": actual,
    }


def main() -> None:
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--dataset", type=Path, required=True)
    cli.add_argument("--evidence", type=Path, required=True)
    cli.add_argument("--output", type=Path, required=True)
    args = cli.parse_args()
    if args.output.exists():
        cli.error("Use a fresh audit destination.")
    publish_json(args.output, review(args.dataset, args.evidence))


if __name__ == "__main__":
    main()
