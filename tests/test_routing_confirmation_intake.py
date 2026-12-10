"""Synthetic input contracts for the label-blind screen, with no evaluation outcomes."""

from datetime import date
from hashlib import sha256
from pathlib import Path

import pytest

from research.routing.confirmation_intake import (
    CohortRow,
    HistoricalRow,
    Manifest,
    Source,
    cohort_request_id,
    preflight,
    read_projection,
    screen,
    verify_core_history_bytes,
    verify_history,
)
from research.routing.dataset import file_sha256

STEM = "a b c d e f g h i"
PIN = "a" * 64


def question(
    index: int, text: str, subject: str = "physics", origin: str = "independent"
) -> dict[str, str]:
    return {
        "request_id": f"{index:064x}",
        "origin": origin,
        "origin_row_id": str(index),
        "subject": subject,
        "question": text,
    }


def manifest(*origins: str) -> Manifest:
    return Manifest(
        schema_version=1,
        cohort_id="fixture",
        language="en",
        cohort_sha256=PIN,
        history_sha256=PIN,
        history_inventory_sha256=PIN,
        eligibility_and_taxonomy_sha256=PIN,
        sources=tuple(
            Source(
                source_id=origin,
                owner="fixture",
                revision="fixture",
                release_date=date(2026, 1, 1),
                lineages=(origin,),
                provenance_sha256=PIN,
                rights_sha256=PIN,
            )
            for origin in origins
        ),
    )


def cohort(
    index: int, text: str, subject: str = "physics", origin: str = "independent"
) -> CohortRow:
    return CohortRow.model_validate({**question(index, text, subject, origin), "source_id": origin})


def history(index: int, text: str, pool: str = "mmlu-prox-partitions") -> HistoricalRow:
    return HistoricalRow.model_validate(
        {**question(index, text, origin="historical"), "pool": pool}
    )


def test_threshold_boundary_and_transitive_exclusions() -> None:
    # The first project shares exactly 7/10 trigrams. The second links to it
    # at 10/13 but only 7/13 to the history stem.
    first = cohort(2, f"j k l {STEM}")
    second = cohort(3, f"m n o j k l {STEM}")
    below = cohort(4, f"p q r s {STEM}")
    prior = [history(1, STEM)]
    intake = manifest("independent")
    report = screen(intake, [first, second, below], prior, {"physics": 2})
    assert report == screen(intake, [below, second, first], prior, {"physics": 2})
    assert report["eligible_lexical_groups"] == 1
    assert report["excluded_requests"] == 2
    assert report["excluded_requests_by_reason"] == {"historical_linkage": 2}
    assert report["assignments"] == {
        first.request_id: {"group_id": first.request_id, "exclusions": ["historical_linkage"]},
        second.request_id: {"group_id": first.request_id, "exclusions": ["historical_linkage"]},
        below.request_id: {"group_id": below.request_id, "exclusions": []},
    }


def test_lineage_and_normalized_exact_link_quarantine_whole_component() -> None:
    prior = [history(9, "different historical stem")]
    old_source = cohort(1, "Fixture K!", origin="mmlu-pro")
    linked = cohort(2, "fixture k")
    report = screen(manifest("mmlu-pro", "independent"), [old_source, linked], prior, {})
    assert report["excluded_requests"] == 2
    assert report["excluded_requests_by_reason"] == {"historical_lineage": 2}


def test_same_identity_across_projections_excludes_entire_group() -> None:
    report = screen(
        manifest("independent"),
        [cohort(1, "new stem"), cohort(2, "NEW STEM")],
        [history(1, "different historical stem")],
        {},
    )
    assert report["excluded_requests_by_reason"] == {"historical_linkage": 2}


def test_counts_do_not_treat_requests_or_cross_slice_groups_as_independent() -> None:
    rows = [cohort(1, "same"), cohort(2, "same"), cohort(3, "same", subject="biology")]
    report = screen(
        manifest("independent"), rows, [history(10, "prior")], {"physics": 2, "biology": 1}
    )
    assert report["eligible_requests"] == 3
    assert report["eligible_lexical_groups"] == 1
    assert report["group_size_histogram"] == {3: 1}
    assert report["confirmatory_slice_count_screen"] == {
        "physics": {"groups": 1, "minimum": 2, "met": False},
        "biology": {"groups": 1, "minimum": 1, "met": True},
    }


def test_requires_source_membership_and_distinct_ids() -> None:
    baseline = [history(9, "prior")]
    existing = cohort(1, "same")
    mismatch = existing.model_copy(update={"origin": "unknown"})
    with pytest.raises(ValueError, match="absent from its declared source lineage"):
        screen(manifest("independent"), [mismatch], baseline, {})
    with pytest.raises(ValueError, match="Duplicate request ID"):
        screen(manifest("independent"), [existing, existing], baseline, {})


def test_request_identity_is_stable_and_uses_unambiguous_lineage_components() -> None:
    digest = sha256(b'["sentinelgate/phase4cr/v1","en","fixture","row1"]').hexdigest()
    assert cohort_request_id("fixture", "row1") == digest
    assert cohort_request_id("a", "b.c") != cohort_request_id("a.b", "c")


def test_history_requires_every_frozen_partition_identity_and_few_shot_count() -> None:
    partition = history(1, STEM)
    few_shot = history(2, "prior pool", "mmlu-prox-few-shot")
    subjects = {partition.request_id: partition.subject}
    verify_history([partition, few_shot], subjects, 1)
    with pytest.raises(ValueError, match="omits or changes"):
        verify_history([partition], subjects, 1)
    with pytest.raises(ValueError, match="omits or changes"):
        verify_history([partition, few_shot], {partition.request_id: "biology"}, 1)
    with pytest.raises(ValueError, match="projection checksum mismatch"):
        verify_core_history_bytes([partition, few_shot])


def test_projection_with_outcome_field_fails_without_echoing_input(tmp_path: Path) -> None:
    path = tmp_path / "projection.jsonl"
    row = cohort(1, "private text").model_dump_json()
    path.write_text(row[:-1] + ',"outcome":"private outcome"}\n', encoding="utf-8")
    with pytest.raises(ValueError, match=r"^Invalid CohortRow at line 1\.$"):
        read_projection(path, CohortRow, file_sha256(path))
    path.write_text(row + "\n", encoding="utf-8")
    with pytest.raises(ValueError, match="checksum mismatch"):
        read_projection(path, CohortRow, PIN)


def test_production_preflight_rejects_incomplete_history(tmp_path: Path) -> None:
    # Exercise the actual archive checks without using or acquiring fresh prompts.
    old = tmp_path / "history.jsonl"
    old.write_text(history(1, STEM).model_dump_json() + "\n", encoding="utf-8")
    data = manifest("independent").model_copy(update={"history_sha256": file_sha256(old)})
    path = tmp_path / "manifest.json"
    path.write_text(data.model_dump_json(), encoding="utf-8")
    with pytest.raises(ValueError, match="Intake manifest checksum mismatch"):
        preflight(path, PIN, tmp_path / "absent.jsonl", old)
    with pytest.raises(ValueError, match="omits or changes"):
        preflight(path, sha256(path.read_bytes()).hexdigest(), tmp_path / "absent.jsonl", old)
