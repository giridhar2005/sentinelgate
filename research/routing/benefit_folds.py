"""Build a label-blind quarantine and enforce nested folds for signed-benefit research."""

from __future__ import annotations

import argparse
import gzip
import json
from collections import Counter, defaultdict
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path
from typing import Literal

import numpy as np
from pydantic import Field

from research.routing.dataset import Digest, Example, SourceManifest, StrictRecord, file_sha256
from research.routing.partition import Item, Split, assign
from research.routing.phase4ar import SEED, fold_bucket
from research.routing.prepare import SOURCE, read_question, verify_sources
from research.routing.research_io import publish_json
from research.routing.train import DEVELOPMENT, PINNED

ARTIFACTS = Path(__file__).parent / "artifacts"
NESTED = ARTIFACTS / "phase4ar/nested-folds.json.gz"
QUARANTINE = ARTIFACTS / "phase4br1/quarantine.json"
PARTITIONS = PINNED.with_name("partitions.jsonl.gz")
QUARANTINE_SPLITS = frozenset(("test", "shift", "calibration"))
NEAR = Fraction(7, 10)


class PartitionRow(StrictRecord):
    request_id: Digest
    group_id: Digest
    split: Split
    subject: str


class Quarantine(StrictRecord):
    schema_version: Literal[1]
    dataset_manifest_sha256: Digest
    historical_partitions_sha256: Digest
    development_folds_sha256: Digest
    source_manifest_sha256: Digest
    near_duplicate_jaccard: float = Field(ge=0.7, le=0.7)
    checked_requests: int = Field(gt=0)
    checked_components: int = Field(gt=0)
    dropped_development_requests: int = Field(ge=0)
    excluded_groups: dict[Digest, list[Literal["test", "shift", "calibration"]]]


class NestedManifest(StrictRecord):
    schema_version: Literal[1]
    scope: Literal["historical_train_and_validation_exploratory_only"]
    dataset_manifest_sha256: Digest
    seed: Literal[4001709]
    near_duplicate_jaccard: float = Field(ge=0.7, le=0.7)
    outer_rows: dict[str, int]
    old_group_to_nested_group: dict[Digest, Digest]
    nested_group_to_outer_and_inner_folds: dict[Digest, tuple[int, tuple[int | None, ...]]]


@dataclass(frozen=True)
class Fold:
    index: int
    outer: np.ndarray
    calibration: np.ndarray
    inner_validation: tuple[np.ndarray, ...]


def published_rows() -> dict[str, PartitionRow]:
    registered = json.loads(PINNED.read_bytes())["files"][PARTITIONS.name]
    if file_sha256(PARTITIONS) != registered:
        raise ValueError("Historical partition manifest digest does not match.")
    records: dict[str, PartitionRow] = {}
    groups: dict[str, Split] = {}
    with gzip.open(PARTITIONS, "rb") as stream:
        for line in stream:
            row = PartitionRow.model_validate_json(line)
            if row.request_id in records or groups.setdefault(row.group_id, row.split) != row.split:
                raise ValueError("Historical manifest has an invalid request or group identity.")
            records[row.request_id] = row
    return records


def categorize_components(
    components: dict[str, str], records: dict[str, PartitionRow]
) -> tuple[dict[str, list[str]], int]:
    if components.keys() != records.keys():
        raise ValueError("Source questions and historical partitions differ.")
    protected: dict[str, set[str]] = defaultdict(set)
    for key, row in records.items():
        if row.split in QUARANTINE_SPLITS:
            protected[components[key]].add(row.split)
    exclusions: dict[str, set[str]] = defaultdict(set)
    dropped = 0
    for key, row in records.items():
        if row.split in DEVELOPMENT and components[key] in protected:
            exclusions[row.group_id].update(protected[components[key]])
            dropped += 1
    return {key: sorted(splits) for key, splits in exclusions.items()}, dropped


def create_quarantine(raw: Path) -> Quarantine:
    """Separate preparation step. Consume only document identity and text from source rows."""
    source = SourceManifest.model_validate_json(SOURCE.read_bytes())
    verify_sources(source, raw)
    records = published_rows()
    items = []
    for asset in source.models[source.roles.cheap].samples:
        with (raw / asset).open(encoding="utf-8") as stream:
            for line in stream:
                doc = json.loads(line)["doc"]
                item = read_question({"doc": doc}, source).item
                previous = records.get(item.request_id)
                if previous is None or previous.subject != item.subject:
                    raise ValueError("Document identity differs from the historical manifest.")
                items.append(
                    Item(item.request_id, (previous.group_id, 0), item.subject, item.question)
                )
    linkage = assign(items, seed=SEED, holdout_subject="", near_threshold=NEAR)
    components = {request: group for request, (group, _) in linkage.items()}
    groups, dropped = categorize_components(components, records)
    return Quarantine.model_validate(
        {
            "schema_version": 1,
            "dataset_manifest_sha256": file_sha256(PINNED),
            "historical_partitions_sha256": file_sha256(PARTITIONS),
            "development_folds_sha256": file_sha256(NESTED),
            "source_manifest_sha256": file_sha256(SOURCE),
            "near_duplicate_jaccard": float(NEAR),
            "checked_requests": len(records),
            "checked_components": len(set(components.values())),
            "dropped_development_requests": dropped,
            "excluded_groups": groups,
        }
    )


def make_folds(outer: np.ndarray, inner: np.ndarray) -> list[Fold]:
    if outer.ndim != 1 or inner.shape != (len(outer), 5) or not np.isin(outer, range(5)).all():
        raise ValueError("Invalid nested fold arrays.")
    out = []
    for i in range(5):
        held = outer == i
        local = inner[:, i]
        if not np.all(local[held] == -1) or not np.isin(local[~held], range(4)).all():
            raise ValueError("Outer groups may not appear in inner folds.")
        rotation = i % 4
        calibration = local == rotation
        cells = tuple(np.flatnonzero(local == j) for j in range(4) if j != rotation)
        if not held.any() or not calibration.any() or any(not len(cell) for cell in cells):
            raise ValueError("A nested fold or required holdout is empty.")
        out.append(Fold(i, np.flatnonzero(held), np.flatnonzero(calibration), cells))
    return out


def verify_memberships(
    cohort: list[Example],
    historical: dict[str, PartitionRow],
    manifest: NestedManifest,
    quarantine: Quarantine,
) -> tuple[list[Example], list[str], list[Fold]]:
    if quarantine.checked_requests != len(historical):
        raise ValueError("Quarantine and historical request counts differ.")
    expected = {key for key, row in historical.items() if row.split in DEVELOPMENT}
    if len(cohort) != len(expected) or {row.request_id for row in cohort} != expected:
        raise ValueError(
            "Development inputs must contain exactly the registered train and validation rows."
        )
    if set(manifest.old_group_to_nested_group) != {row.group_id for row in cohort}:
        raise ValueError("Fold manifest must cover exactly the historical development groups.")
    if not set(quarantine.excluded_groups) <= set(manifest.old_group_to_nested_group):
        raise ValueError("Quarantine references a group outside development.")
    if set(manifest.old_group_to_nested_group.values()) != set(
        manifest.nested_group_to_outer_and_inner_folds
    ):
        raise ValueError("Nested manifest has missing or orphaned groups.")

    # Drop the entire existing nested component if any member is quarantined.
    excluded = {manifest.old_group_to_nested_group[group] for group in quarantine.excluded_groups}
    rows = []
    groups = []
    counts: Counter[int] = Counter()
    for row in sorted(cohort, key=lambda entry: entry.request_id):
        original = historical[row.request_id]
        if (row.group_id, row.split, row.subject) != (
            original.group_id,
            original.split,
            original.subject,
        ):
            raise ValueError(
                "Request split, subject, or group differs from the historical manifest."
            )
        nested = manifest.old_group_to_nested_group[row.group_id]
        outer, inners = manifest.nested_group_to_outer_and_inner_folds[nested]
        expected_outer = fold_bucket(nested, "outer", 5)
        expected_inner = tuple(
            None if outer == i else fold_bucket(nested, f"inner:{i}", 4) for i in range(5)
        )
        if (outer, inners) != (expected_outer, expected_inner):
            raise ValueError("Nested assignments differ from the registered group hash.")
        counts[outer] += 1
        if nested not in excluded:
            rows.append(row)
            groups.append(nested)
    if {str(key): count for key, count in counts.items()} != manifest.outer_rows:
        raise ValueError("Fold row counts differ from the registered manifest.")
    if len(cohort) - len(rows) != quarantine.dropped_development_requests:
        raise ValueError("Quarantine does not account for the complete nested components.")
    membership = [manifest.nested_group_to_outer_and_inner_folds[group] for group in groups]
    outer_idx = np.asarray([o for o, _ in membership], dtype=int)
    inner_idx = np.asarray(
        [[i if i is not None else -1 for i in inner] for _, inner in membership], dtype=int
    )
    return rows, groups, make_folds(outer_idx, inner_idx)


def load_folds(cohort: list[Example]) -> tuple[list[Example], list[str], list[Fold]]:
    manifest = NestedManifest.model_validate_json(gzip.decompress(NESTED.read_bytes()))
    quarantine = Quarantine.model_validate_json(QUARANTINE.read_bytes())
    if (
        manifest.dataset_manifest_sha256 != file_sha256(PINNED)
        or quarantine.dataset_manifest_sha256 != manifest.dataset_manifest_sha256
        or quarantine.development_folds_sha256 != file_sha256(NESTED)
        or quarantine.source_manifest_sha256 != file_sha256(SOURCE)
        or quarantine.historical_partitions_sha256 != file_sha256(PARTITIONS)
    ):
        raise ValueError("Quarantine or nested assignment provenance differs.")
    return verify_memberships(cohort, published_rows(), manifest, quarantine)


def main() -> None:
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--raw", type=Path, required=True)
    cli.add_argument("--output", type=Path, required=True)
    args = cli.parse_args()
    if args.output.exists():
        cli.error("Use a fresh quarantine output.")
    publish_json(args.output, create_quarantine(args.raw).model_dump())


if __name__ == "__main__":
    main()
