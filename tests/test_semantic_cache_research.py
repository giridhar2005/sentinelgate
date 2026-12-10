from __future__ import annotations

import json
import math
from pathlib import Path

import pytest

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
