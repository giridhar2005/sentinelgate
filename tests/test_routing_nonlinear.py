from __future__ import annotations

import hashlib
from dataclasses import replace

import numpy as np
import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from research.routing.benefit_experiment import canonical
from research.routing.benefit_folds import Fold
from research.routing.nonlinear_evaluation import matched, operating_grid, probability_metrics
from research.routing.nonlinear_experiment import (
    Inner,
    fitted_cutoffs,
    interactions,
    nested,
    partition,
)
from research.routing.nonlinear_model import (
    MAX_ARTIFACT_BYTES,
    OUTPUTS,
    WIDTH,
    Artifact,
    Cut,
    Ensemble,
    Linear,
    Scorer,
    decode,
    quadratic,
)
from research.routing.nonlinear_plan import Plan, group_prefix
from research.routing.nonlinear_train import (
    fit_model,
    initial_weights,
    objective_gradient,
    output_loss,
)


def fitted_input() -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    x = np.zeros((128, WIDTH))
    x[:, :2] = np.tile([[-1, -1], [-1, 1], [1, -1], [1, 1]], (32, 1))
    d = x[:, 0] == x[:, 1]
    return x, np.column_stack((~d, d)).astype(int), np.asarray([str(i // 2) for i in range(len(x))])


def restore(record: object) -> Scorer:
    data = canonical(record)
    return Scorer.load(data, hashlib.sha256(data).hexdigest())


@pytest.mark.parametrize("objective", list(OUTPUTS))
def test_gradient_against_central_differences(objective):
    rng = np.random.default_rng(4)
    x = rng.normal(size=(5, WIDTH))
    y = np.array([[0, 0], [1, 0], [0, 1], [1, 1], [1, 0]])
    params = initial_weights(8, OUTPUTS[objective], rng)
    value, gradient = objective_gradient(x, y, params, objective, 0.015, 0.25)
    assert np.isfinite(value)
    for param, derivative in zip(params, gradient, strict=True):
        for key in np.ndindex(param.shape):
            reference = param[key]
            param[key] = reference + 1e-5
            plus = objective_gradient(x, y, params, objective, 0.015, 0.25)[0]
            param[key] = reference - 1e-5
            minus = objective_gradient(x, y, params, objective, 0.015, 0.25)[0]
            param[key] = reference
            assert derivative[key] == pytest.approx((plus - minus) / 2e-5, abs=2e-9)


@pytest.mark.parametrize(
    "objective,loss",
    [
        ("regression", 0.25),
        ("signed", np.log(3)),
        ("joint", np.log(4)),
        ("auxiliary", np.log(4) + 0.25 * np.log(2)),
    ],
)
def test_zero_logits_have_analytic_loss_and_score(objective, loss):
    y = np.array([[0, 0], [0, 1], [1, 0], [1, 1]])
    logits = np.zeros((len(y), OUTPUTS[objective]))
    actual, _ = output_loss(objective, logits, y, 0.25)
    benefit, _ = decode(objective, logits)
    assert actual == pytest.approx(loss)
    assert np.array_equal(benefit, np.zeros(len(y)))


@given(st.lists(st.integers(-5000, 5000), min_size=4, max_size=4))
@settings(max_examples=40)
def test_joint_normalization_and_marginal_identity(values):
    logits = np.asarray([values], dtype=float)
    benefit, probability = decode("joint", logits)
    assert probability is not None
    assert probability.sum() == pytest.approx(1)
    p00, p01, p10, p11 = probability[0]
    assert benefit[0] == pytest.approx((p01 + p11) - (p10 + p11))
    assert 0 <= p00 <= 1
    loss, gradient = output_loss("joint", logits, np.array([[1, 1]]), 0.25)
    assert np.isfinite(loss)
    assert gradient.sum() == pytest.approx(0, abs=1e-14)


def test_joint_reporting_pools_agreements():
    paired = np.array([[0, 0], [0, 1], [1, 0], [1, 1]])
    p = np.broadcast_to([0.1, 0.2, 0.3, 0.4], (4, 4))
    report = probability_metrics(paired, p)
    assert report["joint_log_loss"] == pytest.approx(-np.log(0.1 * 0.2 * 0.3 * 0.4) / 4)
    assert report["signed_log_loss"] == pytest.approx(-np.log(0.5 * 0.2 * 0.3 * 0.5) / 4)
    with pytest.raises(ValueError, match="normalized"):
        probability_metrics(paired, p / 2)


def test_polynomial_captures_xor_and_exports_interaction():
    x, paired, groups = fitted_input()
    model = fit_model("polynomial", 0.1, x, paired, groups, Plan.verified(), 4).scorer
    expected = (paired[:, 1] - paired[:, 0]) / 1.1
    np.testing.assert_allclose(model.predict(x)[0], expected, atol=1e-12)
    assert quadratic(x).shape == (len(x), 90)
    assert model.parameter_count == 91
    assert max(map(abs, interactions(model, x).values())) == pytest.approx(4 / 1.1)
    np.testing.assert_array_equal(restore(model.artifact.model_dump()).predict(x)[0], expected)


@pytest.mark.parametrize("family", ["regression", "signed", "joint", "auxiliary"])
def test_neural_fit_reproducible_with_degenerate_targets(family):
    x, _, groups = fitted_input()
    y = np.ones((len(x), 2), dtype=int)
    plan = Plan.verified().model_copy(update={"neural_max_epochs": 10})
    fit = fit_model(family, 8, x, y, groups, plan, 11)
    again = fit_model(family, 8, x, y, groups, plan, 11)
    assert canonical(fit.scorer.artifact.model_dump()) == canonical(
        again.scorer.artifact.model_dump()
    )
    assert fit.diagnostics == again.diagnostics
    assert fit.scorer.parameter_count == 104 + 9 * OUTPUTS[family]
    assert np.isfinite(fit.scorer.predict(x)[0]).all()
    assert 1 <= fit.diagnostics["epochs"] <= 10


def test_group_prefix_and_outer_partition_keep_repeats_together():
    groups = np.array(list("aabbccddeeff"))
    masks = [group_prefix(groups, frac, 1, "test") for frac in (0.2, 0.5, 1)]
    assert masks[0].sum() == 2
    assert np.all(masks[0] <= masks[1]) and np.all(masks[1] <= masks[2])
    assert all(np.array_equal(mask[::2], mask[1::2]) for mask in masks)
    fold = Fold(
        0, np.arange(2), np.arange(2, 4), (np.arange(4, 6), np.arange(6, 8), np.arange(8, 12))
    )
    pool, cells = partition(fold, groups)
    assert np.array_equal(pool, np.arange(4, 12))
    assert [len(cell) for cell in cells] == [2, 2, 4]
    with pytest.raises(ValueError, match="crossed"):
        partition(replace(fold, calibration=np.array([0, 3]), outer=np.array([1, 2])), groups)


def test_nested_scaling_only_uses_inner_fit_rows(monkeypatch):
    import research.routing.nonlinear_experiment as experiment

    plan = Plan.verified()
    full, paired, groups = fitted_input()
    full[:4, 5] = 3000
    fold = Fold(0, np.arange(2), np.arange(2, 4), tuple(np.split(np.arange(4, 128), [40, 80])))
    training, cells = partition(fold, groups)
    inner = Inner(
        full[training],
        paired[training],
        np.tile([10, 50], (len(training), 1)),
        groups[training],
        cells,
    )
    seen = []

    def spy(family, setting, x, y, fit_groups, plan, seed):
        assert not np.isin(fit_groups, groups[:4]).any()
        assert np.all(x[:, 5] == 0)
        seen.append(set(fit_groups))
        return fit_model(family, setting, x, y, fit_groups, plan, seed)

    monkeypatch.setattr(experiment, "fit_model", spy)
    _, _, evaluated = nested("polynomial", inner, (0.0, 0.25, 1.0), plan, 1)
    assert len(seen) == 7 and len(evaluated) == 2
    for i, cell in enumerate(cells):
        assert not (seen[i] & set(groups[training[cell]]))
    assert seen[-1] == set(groups[training])


def test_constant_scores_use_expected_mixture():
    x, paired, groups = fitted_input()
    x[:] = 0
    fit = fit_model("polynomial", 0.1, x, paired, groups, Plan.verified(), 4)
    inner = Inner(x, paired, np.tile([10, 50], (len(x), 1)), groups, ())
    cuts = fitted_cutoffs(fit, inner, np.linspace(-0.1, 0.1, len(x)), (0, 0.25, 1))
    assert [cut.decide(0.0) for cut in cuts] == [1.0, 0.75, 0.0]


def test_portable_tree_traversal_and_schema_rejection():
    tree = ((0, 0.0), (1, 0.0), (-0.6,), (-0.2,), (0.3,))
    artifact = Artifact(
        clip=8,
        model=Ensemble(kind="histogram", intercept=0.1, trees=(tree,)),
        cutoffs=(Cut(score=0.0, strong_at_tie=0.25),),
    )
    x, _, _ = fitted_input()
    scorer = restore(artifact.model_dump())
    np.testing.assert_allclose(scorer.predict(x[:4])[0], [-0.5, -0.1, 0.4, 0.4])
    with pytest.raises(ValueError, match="bounded"):
        scorer.predict(np.full((1, WIDTH), np.inf))
    with pytest.raises(ValueError, match="Incomplete"):
        restore(
            artifact.model_copy(
                update={
                    "model": Ensemble(kind="histogram", intercept=0, trees=(((0, 1.0), (0.0,)),))
                }
            ).model_dump()
        )
    with pytest.raises(ValueError, match="Unreachable"):
        restore(
            artifact.model_copy(
                update={"model": Ensemble(kind="histogram", intercept=0, trees=(((0.0,), (0.0,)),))}
            ).model_dump()
        )
    with pytest.raises(ValueError, match="SHA-256"):
        Scorer.load(canonical(artifact.model_dump()), "0" * 64)
    with pytest.raises(ValueError, match="byte limit"):
        Scorer.load(b" " * (MAX_ARTIFACT_BYTES + 1), "0" * 64)


def test_corrupted_scaler_and_metadata_are_rejected():
    artefact = Artifact(
        clip=8,
        model=Linear(
            kind="ridge",
            mean=(0.0,) * WIDTH,
            scale=(0.0,) * WIDTH,
            coefficients=(0.0,) * (WIDTH + 1),
        ),
        cutoffs=(Cut(score=0.0, strong_at_tie=0.25),),
    ).model_dump()
    with pytest.raises(ValueError, match="scaler"):
        restore(artefact)
    with pytest.raises(ValueError, match="subject"):
        restore({**artefact, "subject": "privileged metadata"})


@pytest.mark.parametrize("family", ["exact", "histogram"])
def test_tree_fit_parity_at_degenerate_and_numeric_thresholds(family):
    pytest.importorskip("sklearn")
    x, paired, groups = fitted_input()
    x[:, 0] += np.linspace(-0.1, 0.1, len(x))
    plan = Plan.verified().model_copy(update={"tree_min_samples_leaf": 4, "tree_iterations": 8})
    for y in (paired, np.zeros_like(paired)):
        model = fit_model(family, 2, x, y, groups, plan, 4)
        restored = restore(model.scorer.artifact.model_dump())
        assert model.diagnostics["max_sklearn_fit_score_delta"] <= 2e-12
        np.testing.assert_array_equal(restored.predict(x)[0], model.scorer.predict(x)[0])


def test_common_cost_and_quality_use_feasible_convex_envelopes():
    # Three policies with a middle point dominated by an interpolated mixture.
    reference = np.array([[0.4, 0.5, 0.8, 0.0, 1.0, 2.0]])
    candidate = np.array([[0.4, 0.7, 0.8, 0.0, 1.0, 2.0]])
    report = matched(candidate, candidate, reference, reference, 3, 1)
    assert report["quality_delta_at_common_cost"] == pytest.approx(0.1)
    assert report["cost_delta_at_common_quality"] == pytest.approx(-1 / 6)
    y = np.array([[0, 1], [1, 0]])
    cost = np.array([[1, 7], [2, 8]])
    a = np.array([[0.25, 0], [0.5, 1]])
    np.testing.assert_allclose(operating_grid(y, cost, a), [[0.25, 0, 2.5, 1], [0.5, 0, 5, 8]])


def test_early_stop_scaler_excludes_its_monitor_groups(monkeypatch):
    import research.routing.nonlinear_train as training

    plan = Plan.verified()
    x, y, groups = fitted_input()
    stop = group_prefix(groups, plan.neural_stop_group_fraction, 7, "early-stop")
    x[:, 4] = np.where(stop, 1234, 2)
    calls = []

    def fake_optimize(fit, labels, width, objective, plan, seed, epochs, validation):
        calls.append((fit.copy(), validation))
        return initial_weights(width, 1, np.random.default_rng(seed)), 2, []

    monkeypatch.setattr(training, "optimize", fake_optimize)
    fit = fit_model("regression", 8, x, y, groups, plan, 7)
    monitor = calls[0][1]
    assert monitor is not None
    assert np.all(calls[0][0][:, 4] == 0)
    assert np.all(monitor[0][:, 4] == plan.clip_standardized_features)
    assert len(calls[1][0]) == len(x)
    assert calls[1][1] is None
    assert fit.diagnostics["epochs"] == 2


def test_mlp_training_learns_a_nonlinear_xor():
    x, paired, _ = fitted_input()
    x, paired = np.tile(x, (8, 1)), np.tile(paired, (8, 1))
    groups = np.asarray([str(i // 2) for i in range(len(x))])
    plan = Plan.verified()
    row = fit_model("regression", 16, x, paired, groups, plan, 45)
    predicted = row.scorer.predict(x)[0]
    assert np.mean((predicted - (paired[:, 1] - paired[:, 0])) ** 2) < 0.1


def test_checkpoint_rejects_content_substitution_and_bounded_decode(tmp_path):
    import gzip
    import json

    from research.routing.benefit_experiment import envelope
    from research.routing.nonlinear_experiment import MAX_FOLD_BYTES, read_fold

    payload = {"requests": ["row"], "models": {}}
    with pytest.raises(ValueError, match="identity"):
        path = tmp_path / "fold.json.gz"
        sealed = json.loads(gzip.decompress(envelope("abcd", payload)))
        sealed["payload"]["requests"] = ["other"]
        path.write_bytes(gzip.compress(canonical(sealed)))
        read_fold(path, "abcd", ["other"])
    oversized = tmp_path / "oversized.json.gz"
    oversized.write_bytes(gzip.compress(b" " * (MAX_FOLD_BYTES + 1)))
    with pytest.raises(ValueError, match="Oversized"):
        read_fold(oversized, "abcd", ["row"])


def test_routing_bounds_and_single_request_parity():
    from research.routing.features import RoutingPrompt, engineered

    x, paired, groups = fitted_input()
    scorer = fit_model("polynomial", 0.1, x, paired, groups, Plan.verified(), 4).scorer
    scorer = Scorer.compile(
        scorer.artifact.model_copy(
            update={
                "cutoffs": (Cut(score=0.05, strong_at_tie=0.25),),
            }
        )
    )
    prompt = RoutingPrompt("Calculate 2 + 2.", ("4", "5"))
    expected = scorer.artifact.cutoffs[0].decide(scorer.predict(engineered(prompt)[None, :])[0][0])
    assert scorer.route(prompt, 0) == expected
    with pytest.raises(ValueError, match="character bound"):
        scorer.route(RoutingPrompt("x" * 16_384, ("A", "B")), 0)
    with pytest.raises(ValueError, match="operating point"):
        scorer.route(prompt, -1)
