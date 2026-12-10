import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from research.routing.allocation_power import SLICES
from research.routing.consolidation import plan
from research.routing.independent_intake import Intake, evaluate


def manifest() -> dict:
    digest = "a" * 64
    config = plan()
    return {
        "schema_version": 1,
        "language": "en",
        "task": "multiple_choice",
        "protocol_sha256": config.fresh_protocol_sha256,
        "candidate_sha256": config.fresh_candidate_sha256,
        **{
            role: {
                "model": f"Qwen/Qwen3.5-{size}B",
                "weights_sha256": pin * 64,
                "tokenizer_sha256": digest,
                "generation_sha256": digest,
            }
            for role, size, pin in (("cheap", 9, "b"), ("strong", 27, "c"))
        },
        "sources": [{"source_id": "source-a", "revision": "r1", "rights_record_sha256": digest}],
        "requests": [
            {
                "request_id": "row-a",
                "duplicate_group": "g1",
                "source_id": "source-a",
                "subject": "physics",
            }
        ],
        **{
            f"{key}_sha256": digest
            for key in (
                "owner_ratification",
                "compatibility_review",
                "overlap_review",
                "sampling_power_review",
                "scoring_and_price_contract",
                "gateway_workload",
            )
        },
    }


def test_provisional_counts_use_groups_and_deduplicate_across_slices(tmp_path: Path) -> None:
    data = manifest()
    original = data["requests"][0]
    data["requests"] += [
        {**original, "request_id": "row-b"},
        {**original, "request_id": "row-c", "subject": "law"},
    ]
    path = tmp_path / "intake.json"
    path.write_text(json.dumps(data))
    report = evaluate(path)
    assert report["status"] == "blocked"
    assert report["requests"] == 3
    assert report["duplicate_groups"] == 1
    assert report["confirmatory_slice_groups"]["physics"] == 1
    assert report["confirmatory_slice_groups"]["law"] == 1
    assert report["provisional_floor"]["by_slice"]["physics"] == 2400
    assert report["blockers"] == [
        "aggregate_group_floor",
        *(f"slice_group_floor/{subject}" for subject in SLICES),
    ]


def test_pass_still_requires_custodian_review(tmp_path: Path) -> None:
    data = manifest()
    subjects = (
        ["physics"] * 2400
        + ["computer science"] * 400
        + ["economics"] * 400
        + ["biology"] * 200
        + ["health"] * 200
        + ["law"] * 200
        + ["other"] * 1200
    )
    data["requests"] = [
        {
            **data["requests"][0],
            "request_id": f"r{i}",
            "duplicate_group": f"g{i}",
            "subject": subject,
        }
        for i, subject in enumerate(subjects)
    ]
    path = tmp_path / "intake.json"
    path.write_text(json.dumps(data))
    report = evaluate(path)
    assert report["duplicate_groups"] == 5000
    assert report["status"] == "metadata_checks_passed"
    assert report["blockers"] == []
    assert "Custodian must verify" in report["scope"]
    data["cheap"], data["strong"] = data["strong"], data["cheap"]
    path.write_text(json.dumps(data))
    assert evaluate(path)["blockers"] == ["model_role_mismatch"]


def test_outcome_fields_are_rejected_by_intake_schema() -> None:
    data = manifest()
    data["requests"][0]["correct"] = True
    with pytest.raises(ValidationError, match="extra_forbidden"):
        Intake.model_validate_json(json.dumps(data))


def test_duplicate_json_field_is_rejected(tmp_path: Path) -> None:
    path = tmp_path / "intake.json"
    path.write_text('{"requests":[{"correct":true}],"requests":[]}')
    with pytest.raises(ValueError, match="duplicate JSON field"):
        evaluate(path)


@pytest.mark.parametrize(
    ("change", "message"),
    [
        ("candidate", "different protocol or candidate"),
        ("source", "undeclared source"),
        ("duplicate", "Duplicate request"),
    ],
)
def test_invalid_manifest_is_rejected(tmp_path: Path, change: str, message: str) -> None:
    data = manifest()
    if change == "candidate":
        data["candidate_sha256"] = "d" * 64
    elif change == "source":
        data["requests"][0]["source_id"] = "absent"
    else:
        data["requests"].append(data["requests"][0])
    path = tmp_path / "intake.json"
    path.write_text(json.dumps(data))
    with pytest.raises(ValueError, match=message):
        evaluate(path)
