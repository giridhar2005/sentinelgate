"""Storage fault injections isolated to pytest's disposable SQLite files."""

from __future__ import annotations

import sqlite3
import subprocess
import sys
from contextlib import contextmanager

import pytest

from sentinelgate.core.database import get_db, init_db
from sentinelgate.services import accounting
from sentinelgate.services.accounting import AttemptLedger, BillingScope, BudgetAdmissionError
from sentinelgate.services.budget import BudgetManager


def test_sqlite_full_during_settlement_rolls_back_both_writes(tmp_path, monkeypatch):
    path = str(tmp_path / "capacity.db")
    init_db(path)
    ledger = AttemptLedger(BudgetManager(path), {})
    attempt_id = ledger.reserve(BillingScope("system", "storage-capacity"), "openai", "mock", 100)
    with get_db(path) as conn:
        conn.execute("CREATE TABLE test_capacity (body BLOB)")

    @contextmanager
    def limited_database(db_path):
        with get_db(db_path) as conn:
            pages = int(conn.execute("PRAGMA page_count").fetchone()[0])
            actual = conn.execute(f"PRAGMA max_page_count={pages}").fetchone()[0]
            assert actual == pages
            conn.execute(
                """CREATE TEMP TRIGGER full_during_spend
                AFTER INSERT ON daily_spend
                BEGIN INSERT INTO test_capacity VALUES (zeroblob(4194304)); END"""
            )
            yield conn

    with monkeypatch.context() as injected:
        injected.setattr(accounting, "get_db", limited_database)
        with pytest.raises(sqlite3.OperationalError) as failure:
            ledger.finalize(attempt_id, "settled", 75)
    assert failure.value.sqlite_errorcode == sqlite3.SQLITE_FULL
    with get_db(path) as conn:
        assert tuple(conn.execute("PRAGMA quick_check").fetchone()) == ("ok",)
        assert conn.execute("SELECT COUNT(*) FROM test_capacity").fetchone()[0] == 0
        row = conn.execute("SELECT state, charged_ns FROM provider_attempts").fetchone()
        assert tuple(row) == ("reserved", 0)
    assert ledger.budget.get_today_spend() == (0.0, 0)
    assert ledger.finalize(attempt_id, "settled", 75)
    assert not ledger.finalize(attempt_id, "settled", 75)
    assert ledger.budget.get_today_spend() == (0.000000075, 1)


def test_process_exit_during_settlement_preserves_hold_and_committed_spend(tmp_path):
    path = str(tmp_path / "interruption.db")
    init_db(path)
    budget = BudgetManager(path, daily_limit_usd=0.000000150)
    ledger = AttemptLedger(budget, {})
    prior = ledger.reserve(BillingScope("system", "already-paid"), "openai", "mock", 50)
    assert ledger.finalize(prior, "settled", 50)

    # Exit in the child during the spend write, after the attempt row is updated.
    # The child never accepts traffic and opens only the test's SQLite path.
    child = subprocess.run(
        [
            sys.executable,
            "-c",
            """
import os
import sys
from contextlib import contextmanager
from sentinelgate.core.database import get_db
from sentinelgate.services import accounting
from sentinelgate.services.accounting import AttemptLedger, BillingScope
from sentinelgate.services.budget import BudgetManager
path = sys.argv[1]
ledger = AttemptLedger(BudgetManager(path, daily_limit_usd=0.000000150), {})
attempt_id = ledger.reserve(BillingScope("system", "interrupted"), "openai", "mock", 100)

@contextmanager
def interrupted_database(db_path):
    with get_db(db_path) as conn:
        conn.create_function("test_process_exit", 0, lambda: os._exit(73))
        conn.execute('''CREATE TEMP TRIGGER stop_during_spend AFTER UPDATE ON daily_spend
                        BEGIN SELECT test_process_exit(); END''')
        yield conn

accounting.get_db = interrupted_database
ledger.finalize(attempt_id, "settled", 75)
""",
            path,
        ],
        check=False,
        capture_output=True,
        timeout=15,
    )
    assert child.returncode == 73, child.stderr.decode()
    with get_db(path) as conn:
        assert tuple(conn.execute("PRAGMA integrity_check").fetchone()) == ("ok",)
        row = conn.execute(
            "SELECT attempt_id, state, charged_ns FROM provider_attempts WHERE request_id=?",
            ("interrupted",),
        ).fetchone()
        assert tuple(row)[1:] == ("reserved", 0)
    assert budget.get_today_spend() == (0.00000005, 1)
    with pytest.raises(BudgetAdmissionError):
        ledger.reserve(BillingScope("system", "would-overspend"), "openai", "mock", 1)
    # Here the test knows the outcome from the fixture. A real operator would
    # need reliable provider evidence before resolving a surviving hold.
    assert ledger.finalize(row["attempt_id"], "settled", 75)
    assert not ledger.finalize(row["attempt_id"], "settled", 75)
    spent, attempts = budget.get_today_spend()
    assert spent == pytest.approx(0.000000125, rel=0, abs=1e-20)
    assert attempts == 2
