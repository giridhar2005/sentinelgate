"""Screen an authorized Phase 4C-R prompt projection before outcomes are opened."""

from __future__ import annotations

import argparse
import hashlib
import json
from collections import Counter, defaultdict
from datetime import date
from pathlib import Path
from typing import Annotated, Literal, TypeVar

from pydantic import Field

from research.routing.benefit_folds import ARTIFACTS, NEAR, published_rows
from research.routing.dataset import Digest, StrictRecord, file_sha256
from research.routing.independent_intake import unique_object
from research.routing.partition import Item, assign
from research.routing.research_io import publish_json

ROOT = Path(__file__).parents[2]
HISTORICAL_LINEAGES = frozenset(
    {"mmlu", "mmlu-pro", "mmlu-prox", "scibench", "stemez", "theoremqa", "cot-lib"}
)
FROZEN_DIGESTS = {
    "docs/research/FRESH_PAIRED_EVALUATION.md": "ea36f3b6d48cfdd3a3bc073954af6445696ffe04b43f4d794f886cbf96d0422c",
    "research/routing/artifacts/phase4br4/candidate.json": "525f35c459993d72c3607007cf79be1675b07abcb054c2f0750e79a9dde4c621",
    "research/routing/artifacts/phase4br4/power.json": "17ca83208fe283fffce90012e6df0972ff54c7f9310646c7e2829def944a7783",
    "research/routing/artifacts/phase4ar/data-audit.json": "32e8532d2c0ea08b1556aeba6078c8b14f054275c47102208fe857d2eeb34137",
    "research/routing/manifests/mmlu-prox-en-v1/dataset_manifest.json": "2d4f7cb284191151a8dcc81e97f870457f7160c9c0881dcbb2bed7a60e0791ab",
    "research/routing/partition.py": "5cd726f518a3fc09ae7d8d8bdcb6d8b86ef5d91ce31ec5cfd50bb1ae5cb1c4a4",
}
CORE_HISTORY_SHA256 = "350c475e7dccf1b648f9f1bd48147e9c614d64b743c1f4cc86dfca465f5f3519"
MAX_PROJECTION_BYTES = 128 * 1024**2
MAX_ROW_BYTES = 65_536
MAX_ROWS = 100_000
Key = Annotated[str, Field(pattern=r"^[a-z0-9][a-z0-9.-]*$")]
Nonblank = Annotated[str, Field(pattern=r"\S")]


class Source(StrictRecord):
    source_id: Key
    owner: Nonblank
    revision: Nonblank
    release_date: date
    lineages: tuple[Key, ...] = Field(min_length=1)
    provenance_sha256: Digest
    rights_sha256: Digest


class Manifest(StrictRecord):
    schema_version: Literal[1]
    cohort_id: Key
    language: Literal["en"]
    cohort_sha256: Digest
    history_sha256: Digest
    history_inventory_sha256: Digest
    eligibility_and_taxonomy_sha256: Digest
    sources: tuple[Source, ...] = Field(min_length=1)


class PromptIdentity(StrictRecord):
    request_id: Digest
    origin: Key
    origin_row_id: Nonblank
    subject: Nonblank
    question: Nonblank

    def item(self, namespace: str) -> Item:
        # Preserve the pair as an unambiguous key for the historical join.
        origin_key = json.dumps([self.origin, self.origin_row_id], separators=(",", ":"))
        return Item(f"{namespace}:{self.request_id}", (origin_key, 0), self.subject, self.question)


class CohortRow(PromptIdentity):
    source_id: Key


def cohort_request_id(origin: str, origin_row_id: str) -> str:
    identity = json.dumps(
        ["sentinelgate/phase4cr/v1", "en", origin, origin_row_id], separators=(",", ":")
    )
    return hashlib.sha256(identity.encode()).hexdigest()


class HistoricalRow(PromptIdentity):
    pool: Literal["mmlu-prox-partitions", "mmlu-prox-few-shot", "other-history"]


Row = TypeVar("Row", bound=PromptIdentity)


def historical_bytes(rows: list[HistoricalRow]) -> bytes:
    ordered = sorted(rows, key=lambda row: row.request_id)
    return "".join(row.model_dump_json() + "\n" for row in ordered).encode()


def read_projection(path: Path, schema: type[Row], expected: str) -> list[Row]:
    digest = hashlib.sha256()
    records = []
    with path.open("rb") as stream:
        total = 0
        for number in range(1, MAX_ROWS + 2):
            line = stream.readline(MAX_ROW_BYTES + 1)
            if not line:
                break
            total += len(line)
            if len(line) > MAX_ROW_BYTES or number > MAX_ROWS or total > MAX_PROJECTION_BYTES:
                raise ValueError("Prompt projection exceeds its input bounds.")
            digest.update(line)
            try:
                json.loads(line, object_pairs_hook=unique_object)
                records.append(schema.model_validate_json(line))
            except ValueError:
                raise ValueError(f"Invalid {schema.__name__} at line {number}.") from None
    if not records or digest.hexdigest() != expected:
        raise ValueError(f"Empty {schema.__name__} projection or checksum mismatch.")
    return records


def verify_history(
    rows: list[HistoricalRow], partition_subjects: dict[str, str], few_shot_count: int
) -> None:
    partition_rows = [row for row in rows if row.pool == "mmlu-prox-partitions"]
    if (
        len(partition_rows) != len(partition_subjects)
        or {row.request_id: row.subject for row in partition_rows} != partition_subjects
        or sum(row.pool == "mmlu-prox-few-shot" for row in rows) != few_shot_count
    ):
        raise ValueError(
            "Historical projection omits or changes frozen partition or few-shot rows."
        )


def verify_core_history_bytes(rows: list[HistoricalRow]) -> None:
    core = [row for row in rows if row.pool != "other-history"]
    if hashlib.sha256(historical_bytes(core)).hexdigest() != CORE_HISTORY_SHA256:
        raise ValueError("Historical partition or few-shot projection checksum mismatch.")


def screen(
    manifest: Manifest,
    cohort: list[CohortRow],
    history: list[HistoricalRow],
    slice_floors: dict[str, int],
) -> dict[str, object]:
    sources = {source.source_id: frozenset(source.lineages) for source in manifest.sources}
    if sources.keys() != {row.source_id for row in cohort} or len(sources) != len(manifest.sources):
        raise ValueError("Every cohort source must be declared exactly once and represented.")
    if any(row.origin not in sources[row.source_id] for row in cohort):
        raise ValueError("Cohort row origin is absent from its declared source lineage.")

    # Use the identical normalization, minimum shingle size and exact threshold
    # as the historical quarantine. Split assignments are irrelevant here.
    items = [row.item("cohort") for row in cohort] + [row.item("history") for row in history]
    membership = assign(items, seed=0, holdout_subject="", near_threshold=NEAR)
    cohort_groups = {
        row.request_id: membership[f"cohort:{row.request_id}"][0].removeprefix("cohort:")
        for row in cohort
    }
    history_lineages = HISTORICAL_LINEAGES | {row.origin for row in history}
    lineage_groups = {
        cohort_groups[row.request_id] for row in cohort if sources[row.source_id] & history_lineages
    }
    overlap_groups = {
        membership[f"history:{row.request_id}"][0].removeprefix("cohort:") for row in history
    }
    # An identical opaque request identity is evidence of overlap even if the
    # custodian recorded different text or source aliases in the two projections.
    overlap_groups.update(
        cohort_groups[row.request_id] for row in history if row.request_id in cohort_groups
    )
    assignments = {}
    groups: dict[str, set[str]] = defaultdict(set)
    sizes: Counter[str] = Counter()
    counts: Counter[str] = Counter()
    for row in sorted(cohort, key=lambda row: row.request_id):
        group = cohort_groups[row.request_id]
        reasons = []
        if group in lineage_groups:
            reasons.append("historical_lineage")
        if group in overlap_groups:
            reasons.append("historical_linkage")
        assignments[row.request_id] = {"group_id": group, "exclusions": reasons}
        if reasons:
            counts.update(reasons)
            continue
        groups[row.subject].add(group)
        sizes[group] += 1

    slice_counts = {subject: len(groups.get(subject, ())) for subject in slice_floors}
    return {
        "status": "label_blind_screen_only",
        "near_duplicate_jaccard": float(NEAR),
        "historical_rows": len(history),
        "eligible_requests": sizes.total(),
        "excluded_requests": len(cohort) - sizes.total(),
        "excluded_requests_by_reason": dict(counts),
        "eligible_lexical_groups": len(sizes),
        "group_size_histogram": dict(Counter(sizes.values())),
        "lexical_groups_by_subject": {subject: len(values) for subject, values in groups.items()},
        "confirmatory_slice_count_screen": {
            subject: {
                "groups": count,
                "minimum": slice_floors[subject],
                "met": count >= slice_floors[subject],
            }
            for subject, count in slice_counts.items()
        },
        "overall_count_screen": {"minimum": 5_000, "met": len(sizes) >= 5_000},
        "assignments": assignments,
    }


def preflight(
    manifest_path: Path, expected: str, cohort_path: Path, history_path: Path
) -> dict[str, object]:
    with manifest_path.open("rb") as stream:
        manifest_bytes = stream.read(1024**2 + 1)
    if len(manifest_bytes) > 1024**2:
        raise ValueError("Intake manifest exceeds its input bounds.")
    if hashlib.sha256(manifest_bytes).hexdigest() != expected:
        raise ValueError("Intake manifest checksum mismatch.")
    try:
        json.loads(manifest_bytes, object_pairs_hook=unique_object)
        manifest = Manifest.model_validate_json(manifest_bytes)
    except ValueError:
        raise ValueError("Invalid intake manifest.") from None
    if any(file_sha256(ROOT / path) != digest for path, digest in FROZEN_DIGESTS.items()):
        raise ValueError("Frozen confirmation or historical evidence checksum mismatch.")

    audit = json.loads((ARTIFACTS / "phase4ar/data-audit.json").read_bytes())
    power = json.loads((ARTIFACTS / "phase4br4/power.json").read_bytes())
    slice_floors = {
        subject: max(200, row["provisional_min_groups"])
        for subject, row in power["subjects"].items()
    }
    history = read_projection(history_path, HistoricalRow, manifest.history_sha256)
    verify_history(
        history,
        {key: row.subject for key, row in published_rows().items()},
        audit["upstream"]["few_shot_pool_rows"],
    )
    verify_core_history_bytes(history)
    cohort = read_projection(cohort_path, CohortRow, manifest.cohort_sha256)
    if any(row.request_id != cohort_request_id(row.origin, row.origin_row_id) for row in cohort):
        raise ValueError("Cohort projection contains a noncanonical request identity.")
    return {
        "schema_version": 1,
        "cohort_id": manifest.cohort_id,
        "intake_manifest_sha256": expected,
        "core_history_sha256": CORE_HISTORY_SHA256,
        "frozen_input_sha256": FROZEN_DIGESTS,
        **screen(manifest, cohort, history, slice_floors),
    }


def main() -> None:
    cli = argparse.ArgumentParser(description=__doc__)
    for name in ("manifest", "cohort", "history", "output"):
        cli.add_argument(f"--{name}", type=Path, required=True)
    cli.add_argument("--manifest-sha256", required=True)
    args = cli.parse_args()
    try:
        report = preflight(args.manifest, args.manifest_sha256, args.cohort, args.history)
        publish_json(args.output, report)
    except (OSError, ValueError) as exc:
        cli.error(str(exc))


if __name__ == "__main__":
    main()
