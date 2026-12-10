"""Check a label-blind cohort manifest against the frozen evaluation and power floor."""

from __future__ import annotations

import argparse
import hashlib
import json
from collections import defaultdict
from pathlib import Path
from typing import Annotated, Literal

from pydantic import Field

from research.routing.allocation_power import SLICES
from research.routing.benefit_experiment import canonical, publish_same
from research.routing.consolidation import ARTIFACTS, plan, protect_frozen
from research.routing.dataset import Digest, StrictRecord, file_sha256

POWER = ARTIFACTS / "phase4br4/power.json"
POWER_SHA256 = "17ca83208fe283fffce90012e6df0972ff54c7f9310646c7e2829def944a7783"
MAX_BYTES = 24 * 1024**2
Identifier = Annotated[str, Field(pattern=r"^[a-zA-Z0-9][a-zA-Z0-9_.-]{0,127}$")]
Text = Annotated[str, Field(min_length=1, max_length=128, pattern=r"\S")]


class ModelPin(StrictRecord):
    model: Literal["Qwen/Qwen3.5-9B", "Qwen/Qwen3.5-27B"]
    weights_sha256: Digest
    tokenizer_sha256: Digest
    generation_sha256: Digest


class Source(StrictRecord):
    source_id: Identifier
    revision: Text
    rights_record_sha256: Digest


class Request(StrictRecord):
    request_id: Identifier
    duplicate_group: Identifier
    source_id: Identifier
    subject: Text


class Intake(StrictRecord):
    schema_version: Literal[1]
    language: Literal["en"]
    task: Literal["multiple_choice"]
    protocol_sha256: Digest
    candidate_sha256: Digest
    cheap: ModelPin
    strong: ModelPin
    sources: list[Source] = Field(min_length=1, max_length=1000)
    requests: list[Request] = Field(min_length=1, max_length=100_000)
    owner_ratification_sha256: Digest
    compatibility_review_sha256: Digest
    overlap_review_sha256: Digest
    sampling_power_review_sha256: Digest
    scoring_and_price_contract_sha256: Digest
    gateway_workload_sha256: Digest


class PowerFloor(StrictRecord):
    aggregate: Annotated[int, Field(ge=5000)]
    by_slice: dict[str, Annotated[int, Field(ge=200)]]


def summarize(intake: Intake, floor: PowerFloor) -> dict[str, object]:
    if set(floor.by_slice) != set(SLICES):
        raise ValueError("Power design must cover every frozen confirmatory slice.")
    sources = {source.source_id for source in intake.sources}
    if len(sources) != len(intake.sources):
        raise ValueError("Duplicate source ID.")
    requests: set[str] = set()
    groups: set[str] = set()
    slice_groups: dict[str, set[str]] = defaultdict(set)
    for row in intake.requests:
        if row.request_id in requests:
            raise ValueError("Duplicate request ID.")
        if row.source_id not in sources:
            raise ValueError("Request references an undeclared source.")
        requests.add(row.request_id)
        groups.add(row.duplicate_group)
        slice_groups[row.subject].add(row.duplicate_group)

    blockers = []
    if intake.cheap.model != "Qwen/Qwen3.5-9B" or intake.strong.model != "Qwen/Qwen3.5-27B":
        blockers.append("model_role_mismatch")
    if intake.cheap.weights_sha256 == intake.strong.weights_sha256:
        blockers.append("identical_weight_pins")
    if len(groups) < floor.aggregate:
        blockers.append("aggregate_group_floor")
    subject_counts = {subject: len(slice_groups[subject]) for subject in SLICES}
    blockers.extend(
        f"slice_group_floor/{subject}"
        for subject in SLICES
        if subject_counts[subject] < floor.by_slice[subject]
    )
    return {
        "status": "blocked" if blockers else "metadata_checks_passed",
        "blockers": blockers,
        "requests": len(requests),
        "duplicate_groups": len(groups),
        "confirmatory_slice_groups": subject_counts,
        "provisional_floor": floor.model_dump(),
        "scope": "Metadata checks only. Custodian must verify the referenced records before unsealing.",
    }


def unique_object(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("Manifest contains a duplicate JSON field.")
    return result


def evaluate(path: Path) -> dict[str, object]:
    config = plan()
    protect_frozen(config)
    with path.open("rb") as stream:
        raw = stream.read(MAX_BYTES + 1)
    if len(raw) > MAX_BYTES:
        raise ValueError("Intake exceeds the size limit.")
    intake = Intake.model_validate(json.loads(raw, object_pairs_hook=unique_object))
    if (intake.protocol_sha256, intake.candidate_sha256) != (
        config.fresh_protocol_sha256,
        config.fresh_candidate_sha256,
    ):
        raise ValueError("Manifest references a different protocol or candidate.")
    if file_sha256(POWER) != POWER_SHA256:
        raise ValueError("Frozen provisional power design changed.")
    design = json.loads(POWER.read_bytes())
    floor = PowerFloor(
        aggregate=design["provisional_min_total_groups"],
        by_slice={
            subject: row["provisional_min_groups"] for subject, row in design["subjects"].items()
        },
    )
    return {
        "schema_version": 1,
        "manifest_sha256": hashlib.sha256(raw).hexdigest(),
        **summarize(intake, floor),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        report = evaluate(args.manifest)
    except (OSError, ValueError):
        # Validation exceptions can contain the raw input supplied by the custodian.
        parser.error("Intake validation failed. Check the manifest schema and frozen checksums.")
    publish_same(args.output, canonical(report))
    if report["status"] == "blocked":
        raise SystemExit(1)


if __name__ == "__main__":
    main()
