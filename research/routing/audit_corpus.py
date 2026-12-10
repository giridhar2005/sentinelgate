"""Audit pinned source records and reproduce the historical dataset contract."""

from __future__ import annotations

import argparse
import json
from collections import Counter
from datetime import UTC, datetime
from fractions import Fraction
from pathlib import Path
from typing import Any

from research.routing.dataset import Example, SourceManifest, file_sha256
from research.routing.partition import Item, assign, words
from research.routing.prepare import SOURCE, SPLITS, Question, read_question, verify_sources
from research.routing.research_io import publish_json
from research.routing.train import PINNED, load_split, validate_prepared

UPSTREAM_REVISION = "8e6106a6c6ce1c5027e66cc338143cf997b2aa09"
UPSTREAM_FILES = {
    "test.parquet": "0b0e1451ca45d44385d936c953336a3a9e68a53af498c699b02c4f960ae24b7f",
    "validation.parquet": "2db70f771e66a321b8c6dd816b461d2dcc06044a4dff0d95bfc3ffd97fe3ef54",
}
OPTION_FIELDS = tuple(f"option_{i}" for i in range(10))
IDENTITY_FIELDS = (
    "question",
    *OPTION_FIELDS,
    "answer",
    "answer_index",
    "category",
    "src",
    "question_id_src",
)


def partition_checks(rows: list[Example]) -> dict[str, int]:
    requests = set()
    groups: dict[str, str] = {}
    for row in rows:
        if row.request_id in requests or groups.setdefault(row.group_id, row.split) != row.split:
            raise ValueError("Duplicate request or request group crosses splits.")
        requests.add(row.request_id)
    return {"requests": len(requests), "groups": len(groups), "cross_split_groups": 0}


def verify_recorded_score(row: dict[str, Any], choices: int) -> bool:
    """Check the stored metric against its stored extraction and reference."""
    letters = "ABCDEFGHIJ"[:choices]
    target = row["target"]
    responses = row["filtered_resps"]
    score = row["exact_match"]
    if (
        not isinstance(target, str)
        or len(target) != 1
        or target not in letters
        or target != row["doc"]["answer"]
        or not isinstance(responses, list)
        or len(responses) != 1
        or not isinstance(responses[0], str)
        or type(score) not in (int, float)
        or score != int(responses[0] == target)
    ):
        raise ValueError("Recorded exact-match metric or reference is inconsistent.")
    extracted = responses[0]
    return len(extracted) == 1 and extracted in letters


def upstream_comparison(
    directory: Path, documents: dict[int, tuple[object, ...]]
) -> dict[str, object]:
    import duckdb

    for name, digest in UPSTREAM_FILES.items():
        if file_sha256(directory / name) != digest:
            raise ValueError("Upstream parquet checksum mismatch.")
    with duckdb.connect(config={"threads": 1}) as connection:
        columns = ", ".join(("question_id", *IDENTITY_FIELDS))
        test = connection.execute(
            f"SELECT {columns} FROM read_parquet(?)", [str(directory / "test.parquet")]
        ).fetchall()
        few_shot = connection.execute(
            "SELECT question_id, question FROM read_parquet(?)",
            [str(directory / "validation.parquet")],
        ).fetchall()
    by_id = {row[0]: tuple(row[1:]) for row in test}
    normalized_questions = {words(str(values[0])) for values in documents.values()}
    if len(by_id) != len(test) or documents != by_id:
        raise ValueError("Published prediction documents differ from the pinned upstream test.")
    return {
        "revision": UPSTREAM_REVISION,
        "sha256": UPSTREAM_FILES,
        "matched_rows": len(by_id),
        "compared_fields": IDENTITY_FIELDS,
        "few_shot_pool_rows": len(few_shot),
        "same_id_as_few_shot_pool": len(set(by_id).intersection(row[0] for row in few_shot)),
        "normalized_question_matches_few_shot": sum(
            words(row[1]) in normalized_questions for row in few_shot
        ),
    }


def review_corpus(raw: Path, prepared: Path, upstream: Path) -> dict[str, object]:
    source = SourceManifest.model_validate_json(SOURCE.read_bytes())
    verify_sources(source, raw)
    manifest = validate_prepared(prepared)
    rows = [row for split in SPLITS for row in load_split(prepared, manifest, split)]
    integrity = partition_checks(rows)
    frozen = {row.request_id: row for row in rows}
    questions: dict[str, Question] = {}
    documents: dict[int, tuple[object, ...]] = {}
    hashes: dict[str, tuple[str, str, str]] = {}
    model_statistics = {}
    for model, spec in source.models.items():
        provenance = json.loads((raw / spec.run).read_bytes())
        seen: set[str] = set()
        subject_counts: Counter[str] = Counter()
        misses: Counter[str] = Counter()
        stats: Counter[str] = Counter()
        for sample in spec.samples:
            with (raw / sample).open(encoding="utf-8") as stream:
                for line_number, line in enumerate(stream, 1):
                    record = json.loads(line)
                    question = read_question(record, source)
                    key = question.item.request_id
                    doc = record["doc"]
                    identity = tuple(doc[field] for field in IDENTITY_FIELDS)
                    record_hashes = tuple(
                        record[field] for field in ("doc_hash", "prompt_hash", "target_hash")
                    )
                    if (
                        key in seen
                        or questions.setdefault(key, question) != question
                        or documents.setdefault(doc["question_id"], identity) != identity
                        or hashes.setdefault(key, record_hashes) != record_hashes
                    ):
                        raise ValueError(f"Inconsistent paired record at {sample}:{line_number}.")
                    seen.add(key)
                    extracted = verify_recorded_score(record, len(question.options))
                    stored = frozen[key]
                    outcome = stored.outcomes.get(model)
                    if (
                        stored.question != question.item.question
                        or stored.subject != question.item.subject
                        or tuple(stored.options) != question.options
                        or outcome is None
                        or outcome.source_path != sample
                        or outcome.source_line != line_number
                        or outcome.score != record["exact_match"]
                    ):
                        raise ValueError("Prepared record does not match its pinned source.")
                    price = spec.price_ns_per_token
                    # Independent scalar reconstruction from the recorded token estimates.
                    value = (
                        outcome.estimated_input_tokens * price.input
                        + outcome.estimated_output_tokens * price.output
                    )
                    if value != outcome.estimated_cost_ns:
                        raise ValueError("Prepared cost differs from its component prices.")
                    subject = question.item.subject
                    subject_counts[subject] += 1
                    stats["empty_response"] += outcome.status == "empty_response"
                    stats["letter_index_disagreement"] += (
                        ord(record["target"]) - 65 != doc["answer_index"]
                    )
                    stats["duplicate_option_text"] += len(set(question.options)) != len(
                        question.options
                    )
                    if not extracted:
                        misses[subject] += 1
        reports = provenance["n-samples"]
        reported = {
            k.removeprefix("mmlu_prox_en_").replace("_", " "): v["effective"]
            for k, v in reports.items()
        }
        if reported != dict(subject_counts) or any(
            v["original"] != v["effective"] for v in reports.values()
        ):
            raise ValueError("Source outcomes do not match the run's recorded sample counts.")
        if any(frozen[key].outcomes.get(model) is not None for key in frozen.keys() - seen):
            raise ValueError("Prepared data contains an outcome absent from the source.")
        model_statistics[model] = {
            **stats,
            "records": len(seen),
            "missing_records": len(frozen.keys() - seen),
            "invalid_or_out_of_range_extraction_by_subject": dict(misses),
            "total_invalid_or_out_of_range_extractions": sum(misses.values()),
            "run_utc": datetime.fromtimestamp(provenance["date"], UTC).isoformat(),
            "lm_eval_version": provenance["lm_eval_version"],
            "few_shot_counts": sorted(set(provenance["n-shot"].values())),
            "weights_revision": spec.weights_revision,
            "tokenizer_revision": spec.tokenizer_revision,
        }
    items = [question.item for question in questions.values()]
    expected = assign(
        items,
        seed=source.partition.seed,
        holdout_subject=source.partition.holdout_subject,
        near_threshold=Fraction(str(source.partition.near_duplicate_threshold)),
    )
    if any(expected[row.request_id] != (row.group_id, row.split) for row in rows):
        raise ValueError("Frozen request groups do not match label-blind assignment.")
    declared = {file.path: file.sha256 for file in source.files}
    return {
        "schema_version": 1,
        "source_manifest_sha256": file_sha256(SOURCE),
        "dataset_manifest_sha256": file_sha256(PINNED),
        "prediction_revision": source.revision,
        "license": source.license,
        "prompt_license": source.prompt_license,
        "language": source.language,
        "source_files_verified": declared,
        "integrity": integrity,
        "paired_rows": sum(
            all(row.outcomes.get(m) is not None for m in source.models) for row in rows
        ),
        "models": model_statistics,
        "corpus_scope": {
            "number_of_source_categories": len({item.source_id[0] for item in items}),
            "source_families": dict(Counter(item.source_id[0].split("-")[0] for item in items)),
            "prepared_split_counts": manifest["counts"],
        },
        "duplicate_sensitivity": duplicate_summary(items, frozen, source),
        "upstream": upstream_comparison(upstream, documents),
        "price_scenario": source.price_scenario.model_dump(),
    }


def duplicate_summary(
    items: list[Item], frozen: dict[str, Example], source: SourceManifest
) -> dict[str, object]:
    repeated_sources = Counter(item.source_id for item in items)
    repeated_questions = Counter(words(item.question) for item in items)
    existing = Counter(row.group_id for row in frozen.values())
    looser = assign(
        items,
        seed=source.partition.seed,
        holdout_subject=source.partition.holdout_subject,
        near_threshold=Fraction(7, 10),
    )
    legacy_splits: dict[str, set[str]] = {}
    for request, (revision_group, _) in looser.items():
        legacy_splits.setdefault(revision_group, set()).add(frozen[request].split)
    return {
        "shared_source_ids": sum(count > 1 for count in repeated_sources.values()),
        "normalized_question_duplicates": sum(count > 1 for count in repeated_questions.values()),
        "frozen_multi_request_groups": sum(count > 1 for count in existing.values()),
        "frozen_largest_group": max(existing.values()),
        "looser_jaccard_threshold": 0.70,
        "looser_group_count": len(legacy_splits),
        "looser_components_spanning_historical_splits": sum(
            len(splits) > 1 for splits in legacy_splits.values()
        ),
    }


def main() -> None:
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--raw", type=Path, required=True)
    cli.add_argument("--prepared", type=Path, required=True)
    cli.add_argument("--upstream", type=Path, required=True)
    cli.add_argument("--output", type=Path, required=True)
    args = cli.parse_args()
    if args.output.exists():
        cli.error("Use a fresh output path.")
    publish_json(args.output, review_corpus(args.raw, args.prepared, args.upstream))


if __name__ == "__main__":
    main()
