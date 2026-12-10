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
