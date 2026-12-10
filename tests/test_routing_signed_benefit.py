from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pytest
from hypothesis import given
from hypothesis import strategies as st

from research.routing import benefit_experiment
from research.routing.benefit_evaluation import quality_at_grid_cost
from research.routing.benefit_experiment import Plan, envelope, publish_same, read_checkpoint
from research.routing.benefit_folds import Fold, PartitionRow, categorize_components, make_folds
from research.routing.benefit_model import (
    FAMILIES,
    AffineCalibration,
    SubjectPrior,
    fit_benefit,
    marginal_benefit,
    probability_benefit,
    ridge_coefficients,
    signed_labels,
    softmax,
    softmax_objective,
)
from research.routing.benefit_policy import budget_cutoffs, choose_strong
from research.routing.benefit_train import InnerFold, Labeled, Predictors, fit_nested
from research.routing.features import RoutingPrompt


def test_signed_target_distinguishes_harm_from_benefit():
    pair = np.array([[0, 0], [1, 0], [0, 1], [1, 1]])
    np.testing.assert_array_equal(signed_labels(pair), [0, -1, 1, 0])
    independent_difference = marginal_benefit(np.array([[0.7, 0.8]]))
    for joint_success in (0.5, 0.64, 0.7):
        distribution = np.array(
            [[0.7 - joint_success, 1 - 0.7 - 0.8 + 2 * joint_success, 0.8 - joint_success]]
        )
        np.testing.assert_allclose(probability_benefit(distribution), independent_difference)
    with pytest.raises(ValueError, match="binary"):
        signed_labels(np.array([[0, np.nan]]))
    with pytest.raises(ValueError, match="normalized"):
        probability_benefit(np.array([[0.2, 0.3, 0.6]]))


@given(
    st.lists(st.tuples(st.integers(-5, 5), st.integers(-5, 5)), min_size=1, max_size=25),
    st.integers(0, 5),
)
def test_utility_rule_matches_enumerating_both_actions(choices, penalty):
    values = np.asarray(choices)
    benefit, cost = values.T
    picked = choose_strong(benefit, cost, penalty)
    utility = benefit - penalty * cost
    np.testing.assert_array_equal(picked * utility, np.maximum(utility, 0))
    assert np.array_equal(picked[utility == 0], cost[utility == 0] < 0)


def test_subject_smoothing_and_unseen_subject_fallback():
    subjects = np.array(["math", "math", "law"])
    labels = np.array([1, 1, -1])
    fitted = SubjectPrior.fit(subjects, labels, 2)
    assert fitted.predict(np.array(["unknown"]))[0] == pytest.approx(
        [1.5 / 4.5, 0.5 / 4.5, 2.5 / 4.5]
    )
    assert fitted.predict(np.array(["math"]))[0] == pytest.approx(
        (np.array([0, 0, 2]) + 2 * fitted.global_probability) / 4
    )
    assert probability_benefit(fitted.predict(np.array(["math", "law"])))[0] > 0


def test_analytic_ridge_loss_and_softmax_gradient():
    x = np.array([[-1.0], [1.0]])
    ridge = ridge_coefficients(x, np.array([-1, 1]), 1)
    np.testing.assert_allclose(ridge, [0, 0.5])
    design = np.column_stack((np.ones(4), np.array([[-2.0], [-1.0], [1.0], [3.0]])))
    labels = np.eye(3)[[0, 1, 2, 1]]
    weight = np.array([1, 2, 1, 0.5])
    theta = np.linspace(-0.3, 0.6, 6)
    loss, gradient = softmax_objective(np.zeros(6), design, labels, weight, 0.17)
    assert loss == pytest.approx(np.log(3))
    assert np.isfinite(gradient).all()
    _, derivative = softmax_objective(theta, design, labels, weight, 0.17)
    difference = np.eye(len(theta)) * 1e-6
    numerical = [
        (
            softmax_objective(theta + d, design, labels, weight, 0.17)[0]
            - softmax_objective(theta - d, design, labels, weight, 0.17)[0]
        )
        / 2e-6
        for d in difference
    ]
    np.testing.assert_allclose(derivative, numerical, atol=3e-9, rtol=0)
    soft, logs = softmax(np.array([[1e308, 0, -1e308], [-1000.0, -1001.0, -1002.0]]))
    np.testing.assert_allclose(soft.sum(axis=1), [1, 1])
    assert np.isfinite(logs).all()


@pytest.mark.parametrize("family", FAMILIES)
def test_models_are_reproducible_in_degenerate_classes(family):
    if family == "multinomial":
        pytest.importorskip("scipy")
    x = np.array([[-2.0], [-1.0], [0.0], [1.0]])
    subject = np.array(["sample", "sample", "different", "sample"])
    pair = np.zeros((4, 2), dtype=int)
    first = fit_benefit(family, x, subject, pair, 0.1)
    second = fit_benefit(family, x, subject, pair, 0.1)
    assert first.record() == second.record()
    forecast = first.predict(x, subject)
    assert np.isfinite(forecast.benefit).all()
    if forecast.distribution is not None:
        np.testing.assert_allclose(forecast.distribution.sum(axis=1), np.ones(4))
    with pytest.raises(ValueError, match="finite"):
        fit_benefit(family, x * np.nan, subject, pair, 0.1)


def test_grouped_cost_calibration_and_unreachable_matches():
    # Negative realized cost differences are possible. A tie still gets
    # the same action probability for each member of the score cohort.
    real_cost = np.array([[10, 6], [5, 9], [10, 19], [10, 20]])
    score = np.array([0.5, 0.5, 0.2, -0.4])
    for p, cutoff in zip((0.25, 0.5), budget_cutoffs(score, real_cost, (0.25, 0.5)), strict=True):
        strong = cutoff.strong_probability(score)
        assert strong[0] == strong[1]
        assert (
            real_cost[:, 0] + strong * (real_cost[:, 1] - real_cost[:, 0])
        ).mean() == pytest.approx(p * real_cost[:, 0].mean() + (1 - p) * real_cost[:, 1].mean())
    result = quality_at_grid_cost(
        np.array([[0.8, 0.4, 1], [0.8, 0.4, 1]]),
        np.array([[0.6, 0.5, 0.8], [0.6, 0.5, 0.8]]),
        np.array([0.9, 0.1]),
    )
    assert result[0] == pytest.approx(0.7)
    assert np.isnan(result[1])


def test_intercept_only_uses_analytic_mixture_even_when_inner_fold_means_differ():
    features = Predictors(np.arange(6).reshape(-1, 1), np.asarray(["math"] * 6))
    labels = Labeled(features, np.array([[0, 1], [0, 1], [1, 0], [1, 0], [1, 1], [1, 1]]))
    inner = InnerFold(
        labels, (np.arange(2), np.arange(2, 4), np.arange(4, 6)), np.tile([10, 25], (6, 1))
    )
    result = fit_nested("intercept", (1.0,), inner, labels, (0.25, 0.50))
    _, _, action = result.predict(features)
    np.testing.assert_array_equal(action, np.tile([0.75, 0.50], (6, 1)))


def test_quarantine_blocks_transitive_retired_matches_and_fold_crossings():
    def row(i, group, split):
        return PartitionRow(
            request_id=f"{i:064x}", group_id=f"{group:064x}", split=split, subject="math"
        )

    records = [row(1, 1, "train"), row(2, 2, "validation"), row(3, 3, "test"), row(4, 4, "train")]
    lookup = {r.request_id: r for r in records}
    components = {r.request_id: "linked" if i < 3 else "separate" for i, r in enumerate(records)}
    excluded, dropped = categorize_components(components, lookup)
    assert dropped == 2
    assert excluded == {records[0].group_id: ["test"], records[1].group_id: ["test"]}

    outer = np.repeat(np.arange(5), 4)
    inner = np.tile(np.arange(4).repeat(1), 5)[:, None] * np.ones((1, 5), dtype=int)
    inner[np.arange(20), outer] = -1
    for fold in make_folds(outer, inner):
        assigned = np.concatenate([fold.outer, fold.calibration, *fold.inner_validation])
        np.testing.assert_array_equal(np.sort(assigned), np.arange(20))
    inner[0, 0] = 3
    with pytest.raises(ValueError, match="Outer"):
        make_folds(outer, inner)


def test_outer_outcomes_never_reach_fitting_or_calibration(monkeypatch):
    pytest.importorskip("scipy")
    plan = Plan.verified().model_copy(update={"grid": dict.fromkeys(FAMILIES, (0.1,))})
    features = np.column_stack((np.arange(16), np.cos(np.arange(16))))
    data = Predictors(features, np.asarray(["math", "law"] * 8))
    paired = np.tile(np.array([[0, 0], [0, 1], [1, 0], [1, 1]]), (4, 1))
    estimates = np.tile([50, 100], (16, 1))
    fold = Fold(
        0, np.arange(2), np.arange(2, 4), (np.arange(4, 8), np.arange(8, 12), np.arange(12, 16))
    )
    prompts = [RoutingPrompt("Which letter comes first?", ("A", "B"))] * 16
    monkeypatch.setattr(benefit_experiment, "benchmark", lambda *args: {})
    first = benefit_experiment.execute_fold(
        fold, data, paired, estimates, prompts, ["a", "b"], plan
    )
    paired[:2] = 1 - paired[:2]
    estimates[:2] *= 100
    second = benefit_experiment.execute_fold(
        fold, data, paired, estimates, prompts, ["a", "b"], plan
    )
    assert first["model_records"] == second["model_records"]
    assert first["predictions"] == second["predictions"]

    paired[2:4] = 1 - paired[2:4]
    third = benefit_experiment.execute_fold(
        fold, data, paired, estimates, prompts, ["a", "b"], plan
    )
    for family in FAMILIES:
        for field in ("benefit", "distribution", "marginals", "strong_probability"):
            assert first["predictions"][family][field] == third["predictions"][family][field]
    assert AffineCalibration.fit(np.zeros(2), np.array([1, 0])).intercept == 0.5


def test_checkpoint_replay_requires_identity_and_unchanged_bytes(tmp_path: Path):
    artifact = tmp_path / "fold.json.gz"
    payload = {
        "requests": ["a"],
        "predictions": dict.fromkeys(FAMILIES, {}),
        "model_records": dict.fromkeys(FAMILIES, {}),
    }
    content = envelope("example", payload)
    publish_same(artifact, content)
    publish_same(artifact, envelope("example", payload))
    assert read_checkpoint(artifact, "example", ["a"]) == payload
    with pytest.raises(ValueError, match="identity"):
        read_checkpoint(artifact, "other_run", ["a"])
    with pytest.raises(ValueError, match="identity"):
        read_checkpoint(artifact, "example", ["another_request"])
    with pytest.raises(ValueError, match="differs"):
        publish_same(artifact, envelope("example", json.loads('{"requests": ["b"]}')))
