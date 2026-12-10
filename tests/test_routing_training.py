from __future__ import annotations

import numpy as np
import pytest

from research.routing.baselines import paired, policies, replay
from research.routing.dataset import Example, Outcome, Roles
from research.routing.features import RoutingPrompt, engineered, feature_width
from research.routing.logistic import fit, log_loss, sigmoid
from research.routing.train import read_prompts, training_targets


def fixture_example(identifier, *, cheap=0, strong=1):
    def outcome(score, cost):
        if score is None:
            return None
        return Outcome(
            source_path="test-fixture",
            source_line=1,
            status="recorded",
            score=score,
            estimated_input_tokens=1,
            estimated_output_tokens=1,
            estimated_cost_ns=cost,
        )

    return Example(
        request_id=identifier * 64,
        group_id=identifier * 64,
        split="train",
        subject="example",
        question="Which answer follows from the question?",
        options=["A", "B"],
        outcomes={"cheap": outcome(cheap, 100), "strong": outcome(strong, 400)},
    )


def test_features_use_only_whitelisted_request_content():
    left = fixture_example("a")
    right = fixture_example("b", cheap=1, strong=None)
    a, b = read_prompts([left, right])
    assert a == b
    np.testing.assert_array_equal(engineered(a), engineered(b))
    assert engineered(a).shape == (feature_width("engineered"),)
    with pytest.raises(ValueError, match="Unsupported"):
        RoutingPrompt("Solve this task.", ("A", "B"), task="other")


def test_logistic_is_deterministic_and_numerically_stable():
    features = np.array([[-2, 4], [-1, 4], [1, 4], [2, 4]], dtype=float)
    labels = np.array([0, 0, 1, 1])
    a = fit(features, labels, 0.1)
    b = fit(features, labels, 0.1)
    np.testing.assert_array_equal(a.weights, b.weights)
    np.testing.assert_array_equal(a.probability(features), b.probability(features))
    assert np.all(a.probability(features[:2]) < 0.5)
    assert np.all(a.probability(features[2:]) > 0.5)
    assert a.scale[1] == 1
    assert log_loss(labels, a.probability(features)) < log_loss(labels, np.full(4, 0.5))
    np.testing.assert_array_equal(sigmoid(np.array([-1000, 1000])), [0, 1])
    assert np.isfinite(log_loss(np.array([1, 0]), np.array([0, 1])))
    with pytest.raises(ValueError, match="both classes"):
        fit(features, np.zeros(len(features)), 0.1)


def test_baselines_respect_replay_costs_and_missing_outcomes():
    roles = Roles(cheap="cheap", strong="strong")
    items = [fixture_example("a"), fixture_example("b", cheap=1), fixture_example("c", cheap=None)]
    present, labels = training_targets(items, "cheap")
    np.testing.assert_array_equal(present, [True, True, False])
    np.testing.assert_array_equal(labels, [0, 1])
    rows = paired(items, roles)
    decisions = policies(rows, roles, seed=3, mixture_cheap_share=0.25)
    assert decisions == policies(rows, roles, seed=3, mixture_cheap_share=0.25)
    assert decisions["oracle"] == ["strong", "cheap"]
    oracle = replay(rows, decisions["oracle"])
    assert oracle["accepted"] == 2
    assert oracle["estimated_cost_usd_per_request"] == 250 / 1e9
    assert replay(rows, ["cheap", None])["quality"] == 0
    with pytest.raises(ValueError, match="Unobserved"):
        replay(items, ["cheap"] * 3)


def test_pilot_selects_whole_groups_before_reading_labels():
    from research.routing.train import choose_groups

    first = fixture_example("a")
    related = fixture_example("b").model_copy(update={"group_id": first.group_id})
    rows = [first, related, fixture_example("c"), fixture_example("d")]
    selected = choose_groups(rows, 2, 7)
    assert len({row.group_id for row in selected}) == 2
    assert (first in selected) == (related in selected)
    assert {row.request_id for row in selected} == {
        row.request_id for row in choose_groups(rows[::-1], 2, 7)
    }


def test_parallel_embedding_preserves_request_order(monkeypatch):
    from research.routing import features

    class Embedder:
        def embed(self, prompts, **kwargs):
            for prompt in prompts:
                vector = np.zeros(384, dtype=np.float32)
                vector[len(prompt) % 384] = 1
                yield vector

    monkeypatch.setattr(features, "get_shared_text_embedding", Embedder)
    prompts = [RoutingPrompt("Q" * size, ("A", "B")) for size in (19, 3, 12, 10, 8)]
    vectors = features.embedding_matrix(prompts, workers=2, batch_size=2)
    assert list(vectors.argmax(axis=1)) == [len(prompt.text) for prompt in prompts]
    np.testing.assert_array_equal(vectors, features.embedding_matrix(prompts, batch_size=1))


def test_embedding_cache_reuses_batches_without_a_model(tmp_path, monkeypatch):
    from research.routing import features
    from research.routing.feature_cache import EmbeddingCache

    class Embedder:
        def embed(self, prompts, **kwargs):
            for prompt in prompts:
                vector = np.zeros(384, dtype=np.float32)
                vector[len(prompt) % 384] = 1
                yield vector

    cache = EmbeddingCache(tmp_path, features.SCHEMA)
    monkeypatch.setattr(features, "get_shared_text_embedding", Embedder)
    prompts = [RoutingPrompt("Q" * size, ("A", "B")) for size in (19, 3, 12, 10, 8)]
    cold = features.embedding_matrix(prompts, workers=2, batch_size=2, cache=cache)

    def unavailable():
        raise AssertionError("Warm feature cache attempted to initialize a model.")

    monkeypatch.setattr(features, "get_shared_text_embedding", unavailable)
    warm = features.embedding_matrix(
        prompts, workers=1, batch_size=2, cache=EmbeddingCache(tmp_path, features.SCHEMA)
    )
    np.testing.assert_array_equal(cold, warm)
    assert not list(tmp_path.glob(".batch-*"))
    assert all(b"Q" * 8 not in file.read_bytes() for file in tmp_path.glob("*.bin"))


def test_embedding_cache_rejects_wrong_scope_and_corrupt_vectors(tmp_path):
    from research.routing.feature_cache import EmbeddingCache

    cache = EmbeddingCache(tmp_path, "test-feature-v1")
    vector = np.zeros((1, 384), dtype=np.float32)
    vector[:, 3] = 1
    cache.write(["first"], vector)
    original = next(tmp_path.glob("*.bin"))
    cache.write(["second"], vector)
    other = next(file for file in tmp_path.glob("*.bin") if file != original)
    other.write_bytes(original.read_bytes())

    assert cache.read(["second"]) is None
    assert EmbeddingCache(tmp_path, "test-feature-v2").read(["first"]) is None
    original.write_bytes(b"bad")
    assert cache.read(["first"]) is None
    cache.write(["first"], vector)
    np.testing.assert_array_equal(cache.read(["first"]), vector)
