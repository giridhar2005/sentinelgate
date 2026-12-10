from __future__ import annotations

import numpy as np
import pytest

from research.routing.calibration import calibrated, quality_diagnostics
from research.routing.evaluate import intervals, pick
from tests.test_routing_training import fixture_example


def test_reliability_counts_endpoints_and_groups_ties():
    report = quality_diagnostics(np.array([0, 1, 0, 1]), np.array([0.0, 1.0, 0.5, 0.5]))
    assert report["brier"] == pytest.approx(0.125)
    assert report["ece"] == pytest.approx(0.0)
    assert report["auroc"] == pytest.approx(0.875)
    assert report["reliability"][-1]["count"] == 1
    assert report["risk_coverage"][1]["coverage"] == pytest.approx(0.75)
    assert report["risk_coverage"][1]["risk"] == pytest.approx(1 / 3)
    with pytest.raises(ValueError, match="finite probabilities"):
        quality_diagnostics(np.array([1]), np.array([np.nan]))


def test_calibrated_policy_and_explicit_escalation():
    raw = np.array([-1.0, 0, 1])
    assert calibrated(raw, 1, 0)[1] == pytest.approx(0.5)
    probabilities = {"cheap": np.array([0.9, 0.2, 0.3]), "strong": np.array([0.95, 0.82, 0.4])}
    assert pick(probabilities, ["cheap", "strong"], 0.8, "strong") == (
        ["cheap", "strong", "strong"],
        1,
    )
    assert pick(probabilities, ["cheap", "strong"], 0.8, "strong", abstain=True) == (
        ["cheap", "strong", None],
        0,
    )


def test_paired_bootstrap_resamples_entire_groups():
    first = fixture_example("a")
    second = fixture_example("b", cheap=1).model_copy(update={"group_id": first.group_id})
    third = fixture_example("c", cheap=1)
    result = intervals(
        [first, second, third],
        ["cheap"] * 3,
        ["strong"] * 3,
        seed=31,
        repetitions=256,
    )
    # The shared group always contains one cheap failure and one success.
    assert result["quality_difference"]["two_sided_95"] == [-0.5, 0.0]
    assert result["cost_ratio"]["two_sided_95"] == [0.25, 0.25]
