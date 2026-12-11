from __future__ import annotations

import json
import math
from pathlib import Path

import pytest

from research.semantic_cache.diagnostics import (
    baseline_suite,
    diagnostic_report,
    evaluate_baseline,
    generate_diagnostic_pairs,
    lexical_cosine,
    structured_contract_compatible,
    write_report_atomic,
)
from research.semantic_cache.evaluation import (
    CacheObservation,
    SplitRecord,
    grouped_hash_split,
    summarize_cache_policy,
    validate_split_isolation,
)


def test_cache_policy_metrics_keep_conditional_and_unconditional_risk_distinct():
    result = summarize_cache_policy(
        [
            CacheObservation(True, True, None, 0.99),
            CacheObservation(True, False, None, 0.97),
            CacheObservation(False, None, True, 0.8),
            CacheObservation(False, None, False, 0.7),
        ]
    )
    assert result.eligible_requests == 4
    assert result.accepted_hits == 2
    assert result.conditional_wrong_hit_risk == 0.5
    assert result.unconditional_wrong_reuse_rate == 0.25
    assert result.coverage == 0.5
    assert result.complete_policy_quality == 0.5
    assert "Wilson" in result.confidence_method


def test_zero_wrong_hits_uses_exact_one_sided_binomial_bound():
    result = summarize_cache_policy(
        [CacheObservation(True, True, None) for _ in range(299)]
        + [CacheObservation(False, None, True)]
    )
    assert result.wrong_hits == 0
    assert result.one_sided_wrong_hit_upper_bound == pytest.approx(1 - 0.05 ** (1 / 299))
    assert result.one_sided_wrong_hit_upper_bound < 0.01
    assert "exact" in result.confidence_method


def test_incomplete_labels_are_rejected_instead_of_removed_from_denominators():
    with pytest.raises(ValueError, match="fresh-response"):
        summarize_cache_policy(
            [CacheObservation(False, None, True), CacheObservation(False, None, None)]
        )
    with pytest.raises(ValueError, match="validity labels"):
        summarize_cache_policy([CacheObservation(True, None, None)])


def test_grouped_split_joins_transitive_request_and_response_dependencies():
    rows = [
        SplitRecord("a", ("query:a", "response:r1")),
        SplitRecord("b", ("query:b", "response:r1")),
        SplitRecord("c", ("query:c", "response:r2")),
    ]
    first = grouped_hash_split(rows, seed="registered-v1")
    assert first == grouped_hash_split(list(reversed(rows)), seed="registered-v1")
    assert first["a"] == first["b"]
    validate_split_isolation(rows, first)


def test_split_validator_rejects_shared_components_across_partitions():
    rows = [SplitRecord("a", ("response:r",)), SplitRecord("b", ("response:r",))]
    with pytest.raises(ValueError, match="crosses"):
        validate_split_isolation(rows, {"a": "train", "b": "test"})


@pytest.mark.parametrize("alpha", (0.0, 0.5, 1.0, math.nan))
def test_invalid_confidence_levels_rejected(alpha):
    with pytest.raises(ValueError, match="alpha"):
        summarize_cache_policy([CacheObservation(False, None, True)], alpha=alpha)


def test_invalid_similarity_rejected():
    with pytest.raises(ValueError, match="Similarity"):
        summarize_cache_policy([CacheObservation(False, None, True, 1.01)])


def test_machine_readable_protocol_artifacts_record_blocked_scoring():
    root = Path(__file__).parents[1] / "research" / "semantic_cache"
    schema = json.loads((root / "pair_schema.json").read_text())
    review = json.loads((root / "acquisition_review.json").read_text())
    status = json.loads((root / "baseline_status.json").read_text())
    assert schema["properties"]["schema_version"]["const"] == 1
    assert review["scoring_performed"] is False
    assert status["status"] == "blocked_pending_response_validity_cohort"
    assert status["scored_requests"] == 0
    assert status["results"] is None


def test_numeric_truthy_labels_are_rejected():
    with pytest.raises(ValueError, match="boolean"):
        summarize_cache_policy([CacheObservation(True, 1, None)])


def test_diagnostic_generator_is_deterministic_and_origin_grouped():
    first = generate_diagnostic_pairs(seed=42, tasks=2)
    second = generate_diagnostic_pairs(seed=42, tasks=2)
    assert first == second
    assert len(first) == 30
    assert len({row.origin_group for row in first}) == 8
    assert all(row.pair_id for row in first)
    transforms = {row.transformation for row in first}
    assert {
        "meaning_preserving",
        "changed_number",
        "changed_unit",
        "changed_entity",
        "negation",
        "reversed_relation",
        "response_format",
        "contradictory_constraint",
        "context_change",
    } <= transforms


def test_closed_task_reference_answers_and_transformation_labels():
    pairs = generate_diagnostic_pairs(seed=11, tasks=3)
    labels = {(row.domain, row.transformation): row.label for row in pairs}
    assert labels[("arithmetic", "meaning_preserving")] == "correct_reusable"
    assert labels[("arithmetic", "changed_number")] == "incorrect"
    assert labels[("arithmetic", "contradictory_constraint")] == "unsupported"
    assert labels[("unit_conversion", "meaning_preserving")] == "correct_reusable"
    assert labels[("unit_conversion", "changed_unit")] == "incorrect"
    assert labels[("boolean_logic", "negation")] == "incorrect"
    assert labels[("boolean_logic", "reversed_relation")] == "incorrect"
    assert labels[("closed_classification", "changed_entity")] == "incorrect"
    assert labels[("closed_classification", "context_change")] == "ineligible"
    assert lexical_cosine("same exact text", "same exact text") == pytest.approx(1.0)


def test_structured_contract_filter_rejects_parameter_context_and_format_changes():
    pairs = generate_diagnostic_pairs(seed=6, tasks=1)
    paraphrase = next(row for row in pairs if row.transformation == "meaning_preserving")
    changed_number = next(row for row in pairs if row.transformation == "changed_number")
    changed_format = next(row for row in pairs if row.transformation == "response_format")
    changed_context = next(row for row in pairs if row.transformation == "context_change")
    assert structured_contract_compatible(paraphrase)
    assert not structured_contract_compatible(changed_number)
    assert not structured_contract_compatible(changed_format)
    assert not structured_contract_compatible(changed_context)


def test_synthetic_baseline_metrics_are_explicit_and_denominators_correct():
    pairs = generate_diagnostic_pairs(seed=4, tasks=2)
    baselines = baseline_suite(pairs)
    exact = baselines[0]
    structured = baselines[-1]
    assert exact.accepted_hits == 8
    assert exact.wrong_hits == 0
    assert exact.eligible_pairs == 26
    assert exact.coverage == pytest.approx(8 / 26)
    assert exact.evidence_type == "synthetic_diagnostic"
    assert structured.accepted_hits == 14
    assert structured.wrong_hits == 0
    assert structured.positive_reuse_recall == pytest.approx(1.0)
    assert structured.avoided_inference_calls == 14


def test_baseline_rejects_misaligned_acceptance_vector():
    pairs = generate_diagnostic_pairs(seed=4, tasks=1)
    with pytest.raises(ValueError, match="one boolean"):
        evaluate_baseline(pairs, method="bad", accepted=[True])


def test_versioned_response_validity_schema_keeps_human_and_synthetic_labels_distinct():
    schema_path = (
        Path(__file__).parents[1]
        / "research"
        / "semantic_cache"
        / "response_validity_schema_v2.json"
    )
    schema = json.loads(schema_path.read_text())
    assert schema["properties"]["schema_version"]["const"] == 2
    assert set(schema["properties"]["label"]["enum"]) == {
        "correct_reusable",
        "incorrect",
        "ambiguous",
        "unsupported",
        "ineligible",
    }
    assert "synthetic_diagnostic" in schema["properties"]["label_method"]["enum"]
    assert "independent_human" in schema["properties"]["label_method"]["enum"]
    assert "candidate_request" not in schema["properties"]
    assert "cached_response" not in schema["properties"]


def test_aggregate_diagnostic_report_is_reproducible_and_written_atomically(tmp_path):
    first = diagnostic_report(seed=23, tasks=1)
    second = diagnostic_report(seed=23, tasks=1)
    assert first == second
    assert "candidate_request" not in json.dumps(first)
    destination = tmp_path / "nested" / "report.json"
    write_report_atomic(first, destination)
    assert json.loads(destination.read_text()) == first
    with pytest.raises(TypeError):
        write_report_atomic({"unserializable": object()}, destination)
    assert json.loads(destination.read_text()) == first
    assert list(destination.parent.iterdir()) == [destination]
