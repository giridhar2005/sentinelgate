from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor

import pytest

from sentinelgate.core.database import init_db
from sentinelgate.services.budget import BudgetManager


@pytest.fixture
def manager(tmp_path):
    path = str(tmp_path / "budget.db")
    init_db(path)
    return BudgetManager(path, daily_limit_usd=1.0)


def test_reservations_are_atomic(manager):
    with ThreadPoolExecutor(max_workers=10) as pool:
        reservations = list(pool.map(lambda _: manager.reserve(0.2), range(20)))
    assert sum(value is not None for value in reservations) == 5
    assert manager.reserve(0.000001) is None


def test_settle_is_idempotent(manager):
    reservation = manager.reserve(0.8)
    assert reservation is not None
    assert manager.settle(reservation, 0.3)
    assert not manager.settle(reservation, 0.3)
    assert manager.get_today_spend() == (0.3, 1)
    assert manager.reserve(0.7) is not None
    assert manager.reserve(0.000001) is None


def test_release_is_idempotent(manager):
    reservation = manager.reserve(1.0)
    assert reservation is not None
    assert manager.reserve(0.1) is None
    assert manager.release(reservation)
    assert not manager.release(reservation)
    assert manager.reserve(1.0) is not None


@pytest.mark.parametrize("amount", [-1.0, float("nan"), float("inf")])
def test_invalid_reservation_amount(manager, amount):
    with pytest.raises(ValueError):
        manager.reserve(amount)


def test_actual_cost_can_exceed_reservation(manager):
    reservation = manager.reserve(0.5)
    assert reservation is not None
    assert manager.settle(reservation, 1.1)
    assert manager.get_today_spend() == (1.1, 1)
    assert manager.reserve(0.01) is None
