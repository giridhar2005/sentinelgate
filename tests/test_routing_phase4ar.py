from __future__ import annotations

import itertools
from pathlib import Path

import numpy as np
import pytest
from hypothesis import given
from hypothesis import strategies as st

from research.routing import features, train
from research.routing.audit_corpus import partition_checks, verify_recorded_score
from research.routing.dataset import Example, Outcome, Roles, SourceManifest, file_sha256
from research.routing.feature_cache import EmbeddingCache
from research.routing.feature_signal import information_bits
from research.routing.features import RoutingPrompt
from research.routing.paired_math import (
    expected_mixture,
    grouped_mean_draws,
    observed_pairs,
    oracle_frontier,
)
from research.routing.phase4ar import cohort, matched_interval, nested_partition
from research.routing.prepare import SOURCE
from research.routing.research_io import publish_bytes


def row(identity: int, group: int, **updates: object) -> Example:
    return Example.model_validate(
        {
            "request_id": f"{identity:064x}",
            "group_id": f"{group:064x}",
            "split": "train",
            "subject": "fixture",
            "question": "Which example belongs to these instructions?",
            "options": ["A", "B"],
            "outcomes": {},
            **updates,
        }
    )


def test_paired_categories_separate_missing_from_failed_outcomes():
    failed = Outcome(
        source_path="test",
        source_line=1,
        status="recorded",
        score=0,
        estimated_input_tokens=1,
        estimated_output_tokens=1,
        estimated_cost_ns=1000,
    )
    examples = [
        row(1, 1, outcomes={"cheap": failed, "strong": failed}),
        row(2, 2, outcomes={"cheap": failed, "strong": None}),
        row(3, 3, outcomes={"strong": failed}),
        row(4, 4),
    ]
    paired, missing = observed_pairs(examples, Roles(cheap="cheap", strong="strong"))
    assert [sample.quality for sample in paired] == [(0, 0)]
    assert missing == {"cheap_only": 1, "strong_only": 1, "neither": 1}


def test_corpus_rejects_cross_split_groups_and_mismatched_metrics():
    with pytest.raises(ValueError, match="crosses"):
        partition_checks([row(1, 1), row(2, 1, split="validation")])
    sample = {
        "target": "A",
        "doc": {"answer": "A"},
        "filtered_resps": ["[invalid]"],
        "exact_match": 0.0,
    }
    assert not verify_recorded_score(sample, 2)
    assert verify_recorded_score({**sample, "filtered_resps": ["B"]}, 2)
    with pytest.raises(ValueError, match="inconsistent"):
        verify_recorded_score({**sample, "exact_match": 1.0}, 2)


@given(
    st.lists(
        st.tuples(st.integers(0, 1), st.integers(0, 1), st.integers(0, 50), st.integers(0, 50)),
        min_size=1,
        max_size=8,
    )
)
def test_oracle_frontier_matches_all_possible_assignments(rows):
    array = np.asarray(rows)
    quality, cost = array[:, :2], array[:, 2:]
    points = []
    for choice in itertools.product((0, 1), repeat=len(rows)):
        indices = np.arange(len(rows))
        points.append((quality[indices, choice].sum(), cost[indices, choice].sum()))
    initial, frontier = oracle_frontier(quality, cost)
    assert initial == max(
        accepted for accepted, spend in points if spend == min(map(lambda p: p[1], points))
    )
    assert len(frontier) == max(accepted for accepted, _ in points) - initial + 1
    assert frontier == [
        min(spend for accepted, spend in points if accepted >= floor)
        for floor in range(initial, initial + len(frontier))
    ]


def test_mixture_expected_value_and_variance_match_exact_seed_distribution():
    values = np.array([[0, 1], [1, 0]])
    mean, sd = expected_mixture(values, 0.25)
    possible = [
        (
            np.mean(values[np.arange(2), choices]),
            0.25 ** choices.count(0) * 0.75 ** choices.count(1),
        )
        for choices in itertools.product((0, 1), repeat=2)
    ]
    assert mean.mean() == pytest.approx(sum(score * probability for score, probability in possible))
    assert sd**2 == pytest.approx(
        sum((score - mean.mean()) ** 2 * probability for score, probability in possible)
    )


def test_group_bootstrap_preserves_cluster_size_and_joint_means():
    row_values = np.array([[1, 10], [3, 30], [10, 100]])
    values = grouped_mean_draws(["a", "a", "b"], row_values, seed=23)
    assert set(values[:, 0]) == {2.0, 14.0 / 3, 10.0}
    np.testing.assert_allclose(values[:, 1], 10 * values[:, 0])
    np.testing.assert_array_equal(
        grouped_mean_draws(["a", "a", "b"], row_values[:, 0], seed=23),
        values[:, 0],
    )


def test_matched_comparison_recomputes_share_and_excludes_infeasible_draws():
    draws = np.array(
        [
            [0.70, 1.0, 0.60, 0.80, 0.5, 1.5],
            [0.70, 1.0, 0.60, 0.80, 0.5, 1.0],
            [0.70, 2.0, 0.60, 0.80, 0.5, 1.5],
        ]
    )
    comparison = matched_interval(draws, match_cost=True)
    assert comparison["feasible_draws"] == 2
    assert comparison["paired_group_95_if_feasible"] == pytest.approx([-0.0975, -0.0025])


def test_nested_groups_stay_whole_and_protected_splits_are_refused():
    first = row(1, 1)
    duplicate = row(2, 2, split="validation")
    separate = row(3, 3, question="What is the height of the fictional building?")
    rows = [first, duplicate, separate]
    result = nested_partition(rows)
    assert result == nested_partition(rows[::-1])
    mapping = result["old_group_to_nested_group"]
    assert mapping[first.group_id] == mapping[duplicate.group_id]
    for outer, inner in result["nested_group_to_outer_and_inner_folds"].values():
        assert inner[outer] is None
        assert all(0 <= fold < 4 for i, fold in enumerate(inner) if i != outer)
    with pytest.raises(ValueError, match="development"):
        nested_partition([row(4, 4, split="test")])


def test_training_and_diagnostics_complete_with_only_development_files(monkeypatch, tmp_path):
    source = SourceManifest.model_validate_json(SOURCE.read_bytes())
    files = {}
    for offset, split in enumerate(("train", "validation")):
        values = []
        for index in range(6):
            i = index + 6 * offset
            outcomes = {
                model: Outcome(
                    source_path="fixture",
                    source_line=i + 1,
                    status="recorded",
                    score=int(index >= 3),
                    estimated_input_tokens=1,
                    estimated_output_tokens=1,
                    estimated_cost_ns=100 + j,
                )
                for j, model in enumerate(source.models)
            }
            sample = row(
                i,
                i,
                split=split,
                outcomes=outcomes,
                question="What is the result? " + "context " * index,
            )
            values.append(sample.model_dump_json())
        sample_file = tmp_path / f"{split}.jsonl"
        sample_file.write_text("\n".join(values) + "\n")
        files[sample_file.name] = file_sha256(sample_file)

    def synthetic_manifest(_):
        return {"files": files}

    monkeypatch.setattr(train, "validate_prepared", synthetic_manifest)
    monkeypatch.setattr("research.routing.phase4ar.validate_prepared", synthetic_manifest)
    opened = set()
    original = Path.open

    def observe(path, *args, **kwargs):
        if path.parent == tmp_path and path.suffix == ".jsonl":
            opened.add(path.name)
            if path.name not in files:
                raise AssertionError("protected data opened")
        return original(path, *args, **kwargs)

    monkeypatch.setattr(Path, "open", observe)
    assert [len(split) for split in cohort(tmp_path)] == [6, 6]
    for attempt in ("first", "repeated"):
        train.train(tmp_path, tmp_path / attempt, ("engineered",))
    assert (tmp_path / "first/weights.json").read_bytes() == (
        tmp_path / "repeated/weights.json"
    ).read_bytes()
    assert opened == {"train.jsonl", "validation.jsonl"}


def test_embedding_resumes_only_uncached_batches(tmp_path, monkeypatch):
    first = RoutingPrompt("Which is first?", ("A", "B"))
    second = RoutingPrompt("Which is the other numbered item?", ("A", "B"))
    vector = np.zeros(384, dtype=np.float32)
    vector[4] = 1
    EmbeddingCache(tmp_path, features.SCHEMA).write([first.text], vector[None, :])

    class RestoredEmbedder:
        def embed(self, texts, **kwargs):
            assert texts == [second.text]
            yield vector

    monkeypatch.setattr(features, "get_shared_text_embedding", RestoredEmbedder)
    reopened = EmbeddingCache(tmp_path, features.SCHEMA)
    batch = features.embedding_matrix([second, first], workers=2, batch_size=1, cache=reopened)
    np.testing.assert_array_equal(batch, np.stack([vector, vector]))


def test_atomic_research_write_leaves_existing_artifact(tmp_path):
    output = tmp_path / "evidence.json"
    publish_bytes(output, b"original")
    with pytest.raises(FileExistsError):
        publish_bytes(output, b"replacement")
    assert output.read_bytes() == b"original"
    assert list(tmp_path.iterdir()) == [output]


def test_mutual_information_respects_discrete_independence_and_perfect_signal():
    labels = np.array([0, 0, 1, 1])
    assert information_bits(np.array([0, 1, 0, 1]), labels) == 0
    assert information_bits(labels, labels) == 1
