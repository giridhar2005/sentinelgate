from __future__ import annotations

import hashlib
from dataclasses import asdict

import numpy as np
import pytest
from hypothesis import given
from hypothesis import strategies as st

from research.routing.allocation import Dual
from research.routing.benefit_experiment import canonical, envelope
from research.routing.features import RoutingPrompt
from research.routing.nonlinear_model import Artifact, Cut, Linear, Network
from research.routing.uncertainty_calibration import (
    Isotonic,
    apply_bias,
    apply_factorized,
    bias_loss,
    conditional_sd,
    factor_probabilities,
    fast_temperature,
    fit_bias,
    fit_factorized,
    fit_temperature,
    joint_class,
    marginals,
    probabilities,
    proper_losses,
    signed_distribution,
    temperature_map,
)
from research.routing.uncertainty_experiment import read_evidence
from research.routing.uncertainty_math import (
    OOD,
    bootstrap_covariance,
    group_cells,
    group_maximum,
    posterior_covariance,
    sd_of_mean,
    sets,
    split_quantile,
)
from research.routing.uncertainty_metrics import matched_selection_risk, selected_report
from research.routing.uncertainty_plan import load_plan
from research.routing.uncertainty_policy import (
    GUARDS,
    Inputs,
    Rule,
    choose_rules,
    decide,
    decide_scalar,
)
from research.routing.uncertainty_runtime import Runtime


@given(st.lists(st.integers(1, 1000), min_size=4, max_size=4))
def test_joint_coherence_and_expected_signed_benefit(weights):
    joint = np.asarray([weights], dtype=float)
    joint /= joint.sum()
    ps = signed_distribution(joint)
    m = marginals(joint)
    assert ps.sum() == pytest.approx(1)
    assert (ps @ [-1, 0, 1])[0] == pytest.approx(m[0, 1] - m[0, 0])
    assert conditional_sd(joint)[0] ** 2 == pytest.approx(
        np.dot(ps[0], [1, 0, 1]) - (m[0, 1] - m[0, 0]) ** 2
    )


def test_identical_signed_moments_can_conceal_harm():
    p = np.array([[0.43, 0.12, 0.02, 0.43], [0.15, 0.4, 0.3, 0.15]])
    d = signed_distribution(p) @ [-1, 0, 1]
    np.testing.assert_allclose(d, [0.1, 0.1])
    assert conditional_sd(p)[1] > conditional_sd(p)[0]
    assert joint_class(np.array([[0, 0], [0, 1], [1, 0], [1, 1]])).tolist() == [0, 1, 2, 3]


def test_proper_score_known_examples_and_invalid_probabilities():
    log, brier = proper_losses(
        np.array([[0.1, 0.2, 0.3, 0.4], [1.0, 0.0, 0.0, 0.0]]), np.array([3, 1])
    )
    np.testing.assert_allclose(log, [-np.log(0.4), -np.log(1e-15)])
    np.testing.assert_allclose(brier, [0.5, 2])
    for invalid in ([[0.2, 0.2, 0.2, 0.2]], [[np.nan, 0, 0, 1]], [[-0.01, 0.01, 0, 1]]):
        with pytest.raises(ValueError, match="normalized"):
            probabilities(np.asarray(invalid), 4)
    with pytest.raises(ValueError, match="matrix"):
        proper_losses(np.array([0.0, 1.0]), np.array([1]))


def test_factorized_joint_probabilities_and_absent_classes():
    p = factor_probabilities(np.array([0.2]), np.array([0.75]), np.array([0.5]))
    np.testing.assert_allclose(p, [[0.4, 0.15, 0.05, 0.4]])
    x = np.linspace(0, 1, 10)[:, None]
    y = np.ones((10, 2), dtype=int)
    fitted = apply_factorized(fit_factorized(x, y, 0.1), x)
    assert np.all(fitted > 0)
    np.testing.assert_allclose(fitted.sum(axis=1), 1)


@given(st.lists(st.tuples(st.integers(-3, 3), st.integers(-1, 1)), min_size=2, max_size=30))
def test_pava_is_monotone_and_panel_averages_preserved(rows):
    x, y = np.asarray(rows).T
    fitted = Isotonic.fit(x, y)
    assert np.all(np.diff(fitted.levels) >= 0)
    assert fitted.apply(x).mean() == pytest.approx(y.mean())
    assert fitted.apply(np.array([-100, 100])).tolist() == [fitted.levels[0], fitted.levels[-1]]


def test_pava_aggregates_ties_before_pooling():
    f = Isotonic.fit(np.array([0, 0, 1, 2]), np.array([1, 1, -1, 0]))
    np.testing.assert_allclose(f.levels, [0.25, 0.25, 0.25])


def test_temperature_identity_and_reproducible_candidate_selection():
    p = np.array([[0.05, 0.12, 0.13, 0.7], [0.9, 0.03, 0.03, 0.04]])
    np.testing.assert_allclose(temperature_map(p, 1), p)
    for t in (0.5, 0.8, 1, 3):
        np.testing.assert_allclose(fast_temperature(p[0], t), temperature_map(p[:1], t)[0])
    assert fit_temperature(p, np.array([3, 0]), (0.5, 1, 2)) == 0.5
    with pytest.raises(ValueError, match="positive"):
        temperature_map(p, 0)


def test_logit_bias_gradient_matches_finite_differences():
    logits = np.log(np.array([[0.1, 0.5, 0.2, 0.2], [0.5, 0.1, 0.2, 0.2], [0.15, 0.3, 0.2, 0.35]]))
    y = np.array([1, 2, 3])
    state = np.array([0.2, -0.1, 0.0, 0.05])
    _, analytical = bias_loss(state, logits, y, 0.02)
    for i in range(4):
        direction = np.eye(4)[i] * 1e-5
        plus = bias_loss(state + direction, logits, y, 0.02)[0]
        minus = bias_loss(state - direction, logits, y, 0.02)[0]
        assert analytical[i] == pytest.approx((plus - minus) / 2e-5, abs=1e-9)


def test_regularized_class_bias_with_a_degenerate_target():
    pytest.importorskip("scipy")
    p = np.full((10, 4), 0.25)
    y = np.zeros(10, dtype=int)
    learned = apply_bias(p, fit_bias(p, y, 0.02))
    assert learned[:, 0].min() > 0.25
    assert (learned > 0).all()


def test_gaussian_ridge_covariance_known_design_and_group_bootstrap():
    x = np.array([[1.0, -1.0], [1.0, 1.0]])
    y = np.array([-1, 1])
    cov, variance = posterior_covariance(x, y, np.zeros(2), 0.5)
    assert variance == 1
    np.testing.assert_allclose(cov, np.diag([0.5, 1 / 3]))
    np.testing.assert_allclose(sd_of_mean(x, cov), np.sqrt(5 / 6))
    groups = np.array(["a", "b"])
    a = bootstrap_covariance(x, y, groups, 0.1, 32, 17)
    b = bootstrap_covariance(x, y, groups, 0.1, 32, 17)
    np.testing.assert_array_equal(a, b)
    assert np.linalg.eigvalsh(a).min() >= 0


def test_conformal_quantile_boundary_small_samples_and_group_maxima():
    values = np.array([0, 0.25, 0.5, 0.75])
    assert split_quantile(values, 20) == 0.75
    assert split_quantile(values, 10) == 1
    assert split_quantile(np.array([0.5, 0.5, 0.5]), 25) == 0.5
    np.testing.assert_equal(group_maximum(values, np.array(["a", "a", "a", "b"])), [0.5, 0.75])
    np.testing.assert_equal(sets(np.array([[0.25, 0.5, 0.25]]), 0.75), [[True, True, True]])
    np.testing.assert_equal(sets(np.array([[0.0, 1.0, 0.0]]), 1), [[True, True, True]])
    with pytest.raises(ValueError):
        split_quantile(np.array([np.nan]), 10)


@given(st.lists(st.integers(0, 100), min_size=1, max_size=30))
def test_conformal_order_statistic_against_sorted_reference(values):
    vals = np.asarray(values) / 100
    rank = ((len(vals) + 1) * 9 + 9) // 10
    assert split_quantile(vals, 10) == (sorted(vals)[rank - 1] if rank <= len(vals) else 1)


def test_rotation_split_preserves_all_group_boundaries_and_permutation():
    groups = np.array(list("aaaabbccddefgg"))
    ids = np.arange(len(groups))
    cells = group_cells(ids, groups, 17)
    reversed_cells = group_cells(ids[::-1], groups, 17)
    assert np.array_equal(np.sort(np.concatenate(cells)), ids)
    assert sum(len(set(groups[c])) for c in cells) == len(set(groups))
    assert all(set(a) == set(b) for a, b in zip(cells, reversed_cells, strict=True))
    with pytest.raises(ValueError):
        group_cells(ids[:5], groups, 17)


def test_ood_constant_coordinates_and_shift_detection():
    train = np.zeros((4, 2))
    train[:, 0] = [-1, -1, 1, 1]
    ood = OOD.fit(train, 0.1, 0.99, 0.005)
    distance, ranges = ood.score(np.array([[0, 0], [0, 20]]))
    assert distance[0] == 0
    assert distance[1] > ood.distance
    assert ranges.tolist() == [0, 1]


def test_decision_rejects_nonfinite_and_unsupported_inputs():
    rule = Rule("conformal", 0, 0.3)
    p = np.array([0.2, 0.2, 0.1, 0.5])
    assert decide_scalar(rule, p, 0.1, 0.01, (False, True, True), False, 0, 0, 1.645, 1.25) == (
        1,
        True,
    )
    assert decide_scalar(rule, p, 0.1, 0.01, (True, True, True), False, 0, 0, 1.645, 1.25) == (
        0,
        False,
    )
    assert decide_scalar(rule, p, 0.1, 0.01, (False, False, False), False, 0, 0, 1.645, 1.25) == (
        0,
        False,
    )
    assert decide_scalar(rule, p, np.nan, 0.01, (False, True, True), False, 0, 1, 1.645, 1.25) == (
        1,
        False,
    )
    assert decide_scalar(
        rule, p, 0.1, 0.01, (False, True, True), False, 0, 0, 1.645, 1.25, (False, False)
    ) == (None, False)
    assert decide_scalar(
        rule, p, 0.1, 0.01, (False, True, True), False, 0, 0, 1.645, 1.25, (True, False)
    ) == (0, False)


def test_empirical_policy_constraint_and_complete_fallback_accounting():
    p = np.tile([0.1, 0.3, 0.1, 0.5], (4, 1))
    inp = Inputs(
        p,
        p,
        np.full(4, 0.2),
        np.zeros(4),
        np.ones((4, 3), dtype=bool),
        np.zeros(4, dtype=bool),
        np.tile([0.1, 1.0], (4, 1)),
        np.array([0, 1, 0, 1]),
    )
    paired = np.array([[1, 0], [1, 1], [0, 1], [1, 1]])
    rules, audit = choose_rules(
        "probability", inp, paired, (0.0, 1.0), (0.0, 1.0), (0.15, 0.4), 0.10, 2, 1.645, 1.25
    )
    assert not rules[0].feasible
    assert audit[0]["eligible_configurations"] == 0
    result = decide(Rule("probability", 1, 0.15, False), inp, 1.645, 1.25)
    np.testing.assert_equal(result.strong, [0, 1, 0, 1])
    assert not result.selected.any()
    final = selected_report(
        paired,
        inp.costs,
        result.strong,
        result.selected,
        np.asarray(["a", "b", "c", "d"]),
        load_plan(),
    )
    assert final["quality"] == pytest.approx(0.75)
    assert final["fallback_estimated_usd_per_1000"] == pytest.approx(0.55)
    assert final["selective_risk"] is None


def test_exact_matched_selection_coverage_with_different_denominators():
    p = np.array([[0.25, 0.75], [0.1, 0.2], [0.5, 0.5]])
    h = np.array([[0.05, 0.09], [0.01, 0.01], [0.3, 0.1]])
    r = matched_selection_risk(p, h, 0.5)
    assert r[0] == pytest.approx(0.14)
    assert np.isnan(r[1])
    assert r[2] == pytest.approx(0.2)


def specimen() -> dict:
    ridge = Artifact(
        clip=8,
        model=Linear(kind="ridge", mean=(0.0,) * 12, scale=(1.0,) * 12, coefficients=(0.0,) * 13),
        cutoffs=tuple(Cut(score=None, strong_at_tie=0.75) for _ in range(7)),
    )
    joint = Artifact(
        clip=8,
        model=Network(
            kind="network",
            objective="joint",
            mean=(0.0,) * 12,
            scale=(1.0,) * 12,
            hidden_weights=((0.0,) * 8,) * 12,
            hidden_bias=(0.0,) * 8,
            head_weights=((0.0,) * 4,) * 8,
            head_bias=(0.0, 2.0, 0.0, 0.0),
        ),
        cutoffs=(Cut(score=None, strong_at_tie=0.5),),
    )
    return {
        "schema_version": 1,
        "ridge": ridge.model_dump(),
        "joint": joint.model_dump(),
        "temperature": 1.0,
        "param_cov": np.eye(13).tolist(),
        "prices": [85, 125, 260, 2600],
        "cost": {
            "mean": [0.0] * 12,
            "scale": [1.0] * 12,
            "coefficients": np.zeros((13, 4)).tolist(),
        },
        "ood": {
            "mean": [0.0] * 12,
            "scale": [1.0] * 12,
            "inverse": np.eye(12).tolist(),
            "low": [-1.0] * 12,
            "high": [1.0] * 12,
            "distance": 1e6,
        },
        "conformal_q": 0.9,
        "policies": {name: [asdict(Rule(name, 0.0, 0.3))] * 7 for name in GUARDS},
    }


def test_runtime_artifact_integrity_and_fallback():
    spec = specimen()
    raw = canonical(spec)
    runtime = Runtime.load(raw, hashlib.sha256(raw).hexdigest())
    prompt = RoutingPrompt("a simple question", ("yes", "no"))
    assert runtime.route(prompt, "ridge", 4, 1.645, 1.25, Dual(0))[0] == (0.75, True)
    assert runtime.route(prompt, "probability", 4, 1.645, 1.25, Dual(0))[0] == (1.0, True)
    assert runtime.route(prompt, "probability", 4, 1.645, 1.25, Dual(0), (False, False))[0] == (
        None,
        False,
    )
    with pytest.raises(ValueError, match="checksum"):
        Runtime.load(raw, "0" * 64)
    spec["param_cov"][3][3] = -1
    corrupt = canonical(spec)
    with pytest.raises(ValueError, match="covariance"):
        Runtime.load(corrupt, hashlib.sha256(corrupt).hexdigest())


def test_sealed_fold_detects_transplanted_requests_and_payload_changes(tmp_path):
    path = tmp_path / "fold.gz"
    path.write_bytes(envelope("expected", {"requests": ["a"], "guard": "saved"}))
    assert read_evidence(path, "expected", ["a"])["guard"] == "saved"
    with pytest.raises(ValueError, match="identity"):
        read_evidence(path, "expected", ["different cohort"])
    with pytest.raises(ValueError, match="identity"):
        read_evidence(path, "changed-source", ["a"])
