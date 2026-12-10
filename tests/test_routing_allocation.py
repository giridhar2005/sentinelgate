from __future__ import annotations

from itertools import product

import numpy as np
import pytest
from hypothesis import given
from hypothesis import strategies as st

from research.routing.allocation import (
    Action,
    Controller,
    Dual,
    Ledger,
    fractional,
    knapsack,
    nondominated,
    utility,
)
from research.routing.allocation_cost import Tokens, fit_nested
from research.routing.allocation_replay import Recorded, Stream, replay
from research.routing.allocation_report import feasibility
from research.routing.paired_math import oracle_frontier


def test_hand_calculated_lagrangian_and_signed_decisions():
    assert utility(
        0.8, 2, 3, 0.1, spend_weight=0.1, quality_weight=0.5, resource_weight=0.2, tail_weight=2
    ) == pytest.approx(0.2)
    dual = Dual(0.2, 0.25)
    assert dual.probability(0.2, 0, 1) == 0.25
    assert dual.probability(-0.2, 1, 0) == 0.75
    assert dual.probability(-0.1, 1, 0) == 1
    assert dual.probability(-0.5, 1, 0) == 0
    assert dual.probability(-0.5, 1, 1) == 0
    assert dual.probability(0.5, 1, 1) == 1
    assert dual.choose(0.2, (1, 2), 0.24) == Action.STRONG
    assert dual.choose(0.2, (1, 2), 0.25) == Action.CHEAP
    assert dual.choose(np.nan, (1, 2), 0) == Action.CHEAP
    assert dual.choose(0.8, (1, None), 0) == Action.CHEAP
    assert dual.choose(0.8, (1, np.inf), 0) == Action.CHEAP
    assert dual.choose(0.8, (1, 2), 0, (False, False)) is None
    assert dual.choose(0.8, (1, 2), 0, (False, True)) == Action.STRONG
    assert dual.choose(0.8, (1, 2), 0, (True, False)) == Action.CHEAP
    with pytest.raises(ValueError):
        Dual(np.inf)


def test_fractional_expensive_boundary_and_free_gain():
    costs = np.array([[1.0, 4.0], [4.0, 1.0], [0.0, 0.0]])
    benefits = np.array([0.75, -0.75, 1])
    fit = fractional(benefits, costs, 5)
    assert fit.dual == Dual(0.25, 0.5)
    np.testing.assert_array_equal(fit.strong, [0.5, 0.5, 1.0])
    assert fit.spend == 5
    assert fractional(benefits, costs, 1).spend is None
    with pytest.raises(ValueError):
        fractional(np.array([np.inf]), np.zeros((1, 2)), 1)
    report = feasibility(np.array([np.nan]), np.array([np.nan, 1, 3]))
    assert report["point"] is None
    assert report["feasible_draws"] == 2
    assert report["infeasible_draws"] == 1
    assert not report["reachable_in_at_least_95pct_draws"]


@given(
    items=st.lists(st.tuples(st.integers(0, 5), st.integers(-5, 9)), min_size=1, max_size=8),
    budget=st.integers(0, 16),
)
def test_integer_dp_matches_exhaustive_enumeration(items, budget):
    optimum = max(
        sum(gain for (weight, gain), take in zip(items, chosen, strict=True) if take)
        for chosen in product((False, True), repeat=len(items))
        if sum(weight for (weight, _), take in zip(items, chosen, strict=True) if take) <= budget
    )
    assert knapsack(tuple(items), budget) == optimum
    assert knapsack(tuple(items), budget + 1) >= optimum


@given(
    batch=st.lists(
        st.tuples(st.integers(-4, 4), st.integers(0, 5), st.integers(0, 5)), min_size=1, max_size=6
    ),
    increment=st.integers(0, 7),
)
def test_fractional_matches_vertices_and_monotonicity(batch, increment):
    array = np.asarray(batch, dtype=float)
    benefit, costs = array[:, 0] / 4, array[:, 1:]
    budget = float(costs.min(axis=1).sum() + increment)
    fit = fractional(benefit, costs, budget)
    candidates = []
    # One budget hyperplane slices the hypercube. A vertex has at most
    # one fractional coordinate, so enumerate the cube edges.
    for endpoints in product((0.0, 1.0), repeat=len(batch)):
        strong = np.asarray(endpoints)
        spent = costs[:, 0] @ (1 - strong) + costs[:, 1] @ strong
        if spent <= budget:
            candidates.append(benefit @ strong)
        for i, start in enumerate(strong):
            slope = costs[i, 1] - costs[i, 0]
            if slope != 0:
                edge = start + (budget - spent) / slope
                if 0 <= edge <= 1:
                    candidates.append(benefit @ strong + benefit[i] * (edge - start))
    assert fit.strong is not None and fit.dual is not None
    assert benefit @ fit.strong == pytest.approx(max(candidates), abs=1e-10)
    assert fit.spend <= budget + 1e-12
    more = fractional(benefit, costs, budget + 1).strong
    assert benefit @ more >= benefit @ fit.strong - 1e-12
    scalar = [
        fit.dual.probability(float(b), float(c), float(s))
        for b, (c, s) in zip(benefit, costs, strict=True)
    ]
    np.testing.assert_array_equal(fit.strong, scalar)


def test_ratio_greedy_fails_for_integer_case_and_oracle_binary_frontier():
    assert knapsack(((3, 5), (2, 3), (2, 3)), 4) == 6
    outcomes = np.array([[0, 1], [1, 0], [0, 1]])
    cost = np.array([[1, 3], [2, 1], [2, 8]])
    least, amounts = oracle_frontier(outcomes, cost)
    assert least == 0
    assert amounts == [4, 5, 7, 13]
    with pytest.raises(ValueError, match="work limit"):
        knapsack(((1, 1),), 2_000_000)


def test_dominance_and_ties():
    values = np.asarray([[1, 1], [1, 1], [2, 0], [1, 2], [4, 2]])
    np.testing.assert_equal(nondominated(values), [True, True, True, False, False])


def test_hard_ledger_is_integer_transaction_and_failed_settlement_keeps_hold():
    ledger = Ledger(10)
    assert not ledger.admits(None)
    ledger.reserve(7)
    assert not ledger.admits(0)
    with pytest.raises(ValueError, match="covered"):
        ledger.settle(8)
    assert (ledger.spent, ledger.held) == (0, 7)
    ledger.settle(6)
    assert ledger.admits(4) and not ledger.admits(5)
    with pytest.raises(ValueError):
        ledger.reserve(3.5)


def test_dual_update_and_pacing_are_causal():
    ordinary = Controller(1, 200000, 3, 1, False, 4)
    paced = Controller(1, 200000, 3, 1, True, 4)
    for model in (ordinary, paced):
        model.observe(400000)
        assert model.penalty == pytest.approx(1.2)
        model.observe(200000)
    assert ordinary.penalty == pytest.approx(1.2)
    assert paced.penalty == pytest.approx(1.3)
    paced.observe(10_000_000)
    assert paced.penalty == 4
    with pytest.raises(ValueError, match="horizon"):
        paced.observe(0)


def test_changing_hidden_counterfactual_costs_cannot_change_actual_spend():
    live = Stream(np.ones(5), np.tile([1.0, 2.0], (5, 1)), np.ones(5), np.arange(5), np.zeros(5))
    data = Recorded(np.ones((5, 2), dtype=int), np.tile([1, 2], (5, 1)))
    ref = replay(live, data, baseline=Dual(0), target_ns=3, mode="fixed", cap=64)
    altered = data.charge.copy()
    altered[:, 0] = 2000
    after = replay(
        live, Recorded(data.quality, altered), baseline=Dual(0), target_ns=3, mode="fixed", cap=64
    )
    for key in ("cost_ns", "accepted", "strong", "terminal_excess_ns"):
        assert ref[key] == after[key]
    hard = replay(
        live,
        Recorded(data.quality, altered * 10),
        baseline=Dual(0),
        target_ns=2,
        mode="hard",
        cap=64,
    )
    assert 0 < hard["capped_attempts"] and hard["abstained"] > 0
    assert hard["cost_ns"] <= hard["budget_ns"]
    assert hard["accepted"] == 0


def test_fit_uses_fold_local_targets():
    x = np.zeros((24, 12))
    y = np.ones((24, 4))
    cells = tuple(np.array_split(np.arange(len(x)), 3))
    y[cells[0]] = 61
    fit = fit_nested(x, y, cells, np.array([1, 2, 3, 4]), (1.0, 0.1))
    assert fit.penalty is None
    np.testing.assert_array_equal(fit.constant_oof[cells[0]], 1)
    np.testing.assert_array_equal(fit.selected_oof[cells[1]], 31)
    constant = Tokens.fit(x, y, None)
    np.testing.assert_allclose(constant.predict(x), 21)


def test_archive_alignment_uses_complementary_shares():
    from research.routing.allocation_experiment import archive_columns

    old = (0.0, 0.10, 0.25, 0.50, 0.75, 0.90, 1.0)
    columns = archive_columns(old, old)
    np.testing.assert_array_equal(columns, [6, 5, 4, 3, 2, 1, 0])
    assert columns[old.index(0.75)] == old.index(0.25)
    with pytest.raises(ValueError, match="disagree"):
        archive_columns((0.0, 1.0, 1.0), (0.0, 0.5, 1.0))


def test_adaptive_prefix_is_invariant_to_changes_in_future_chosen_cost(monkeypatch):
    seen = []
    choose = Dual.choose

    def observe(self, benefit, cost, draw, eligible):
        seen.append(self.penalty)
        return choose(self, benefit, cost, draw, eligible)

    monkeypatch.setattr(Dual, "choose", observe)
    x = Stream(np.ones(5), np.tile([1.0, 1.5], (5, 1)), np.ones(5), np.arange(5), np.zeros(5))
    y = np.ones((5, 2), dtype=int)
    costs = np.tile([1_000_000, 1_500_000], (5, 1))
    replay(
        x,
        Recorded(y, costs),
        baseline=Dual(0.25),
        target_ns=1_250_000,
        mode="adaptive",
        cap=64,
        eta=1,
    )
    before = seen.copy()
    seen.clear()
    costs[3:, 1] = 1_000_000_000
    replay(
        x,
        Recorded(y, costs),
        baseline=Dual(0.25),
        target_ns=1_250_000,
        mode="adaptive",
        cap=64,
        eta=1,
    )
    assert before[:4] == seen[:4]
    assert before[4] != seen[4]


def test_group_power_residual_variance_preserves_within_group_dependence():
    from research.routing.allocation_power import group_covariance

    values = np.array([[0.0], [0.0], [2.0], [2.0]])
    groups = np.asarray(["a", "a", "b", "b"])
    assert group_covariance(values, groups)[0, 0] == pytest.approx(2)


def test_independent_finite_lp_with_tail_resource_and_quality_bounds():
    pytest.importorskip("scipy")
    from research.routing.allocation_lp import Limits, Values, certificate, solve

    rows = certificate()["optima"]
    assert rows["quality"]["strong"] == pytest.approx([0.4, 0.3])
    assert rows["quality"]["expectations"]["quality"] == pytest.approx(0.615)
    assert rows["spend"]["expectations"]["spend"] == pytest.approx(29 / 15)
    for result in rows.values():
        for key, slack in result["slacks"].items():
            assert result["shadow_prices"][key] * slack == pytest.approx(0, abs=1e-12)
    data = Values(
        np.ones((1, 2)),
        np.ones((1, 2)),
        np.zeros((1, 2)),
        np.zeros((1, 2)),
        np.array([[False, True]]),
    )
    forced = solve(data, Limits(), "quality")
    assert forced is not None and forced.strong.tolist() == [1.0]
    assert solve(data, Limits(spend=0.5), "quality") is None
