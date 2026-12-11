from __future__ import annotations

import asyncio
import sqlite3
from contextlib import contextmanager

import pytest

from benchmarks.phase6b_trace import TRACE_ID, TraceCollector
from benchmarks.phase6c_accounting import AccountingTraceProfile
from benchmarks.phase6c_query_ab import read_global_exposure
from sentinelgate.core.database import get_db, init_db
from sentinelgate.services.accounting import (
    AttemptLedger,
    BillingScope,
    BudgetAdmissionError,
)
from sentinelgate.services.budget import BudgetManager


@pytest.mark.asyncio
async def test_accounting_profile_separates_worker_sql_and_commit_spans(tmp_path):
    path = str(tmp_path / "profile.db")
    init_db(path)
    ledger = AttemptLedger(BudgetManager(path, daily_limit_usd=1), {})
    traces = TraceCollector()
    traces.register("accounting-profile")
    profile = AccountingTraceProfile(ledger, traces)
    token = TRACE_ID.set("accounting-profile")
    profile.install()
    try:
        attempt = await asyncio.to_thread(
            ledger.reserve,
            BillingScope("system", "request-a"),
            "fixture",
            "model-a",
            1000,
        )
        applied = await asyncio.to_thread(ledger.finalize, attempt, "settled", 750)
    finally:
        profile.restore()
        TRACE_ID.reset(token)

    assert applied
    record = traces.export(["accounting-profile"])[0]
    names = [span["name"] for span in record["spans_ms"]]
    assert "accounting_worker_queue:reserve" in names
    assert "accounting_worker_queue:finalize" in names
    assert "accounting_worker_execution:reserve" in names
    assert "accounting_worker_execution:finalize" in names
    assert names.count("accounting_connection_acquire") == 2
    assert names.count("accounting_transaction") == 2
    assert names.count("accounting_sql_begin_immediate_wait_plus_execute") == 2
    assert names.count("accounting_commit") == 2
    assert names.count("accounting_sql_select") >= 3
    assert "request-a" not in repr(record)
    with get_db(path) as connection:
        assert tuple(
            connection.execute("SELECT state, charged_ns FROM provider_attempts").fetchone()
        ) == ("settled", 750)


@pytest.mark.asyncio
async def test_profile_records_rollback_and_failed_reservation_is_not_published(
    tmp_path, monkeypatch
):
    import sentinelgate.services.accounting as accounting_module

    path = str(tmp_path / "rollback.db")
    init_db(path)
    ledger = AttemptLedger(BudgetManager(path, daily_limit_usd=1), {})
    original_get_db = accounting_module.get_db

    class FailingConnection:
        def __init__(self, connection):
            self.connection = connection

        def execute(self, statement, *args):
            if statement.lstrip().upper().startswith("INSERT INTO PROVIDER_ATTEMPTS"):
                raise sqlite3.OperationalError("injected disposable database failure")
            return self.connection.execute(statement, *args)

    @contextmanager
    def failing_get_db(db_path):
        with original_get_db(db_path) as connection:
            yield FailingConnection(connection)

    monkeypatch.setattr(accounting_module, "get_db", failing_get_db)
    traces = TraceCollector()
    traces.register("accounting-rollback")
    token = TRACE_ID.set("accounting-rollback")
    profile = AccountingTraceProfile(ledger, traces)
    profile.install()
    try:
        with pytest.raises(sqlite3.OperationalError, match="injected"):
            await asyncio.to_thread(
                ledger.reserve,
                BillingScope("system", "request-fail"),
                "fixture",
                "model-a",
                1000,
            )
    finally:
        profile.restore()
        TRACE_ID.reset(token)

    record = traces.export(["accounting-rollback"])[0]
    rollback_spans = [span for span in record["spans_ms"] if span["name"] == "accounting_rollback"]
    assert len(rollback_spans) == 1
    with get_db(path) as connection:
        assert connection.execute("SELECT COUNT(*) FROM provider_attempts").fetchone()[0] == 0


def test_reserved_attempt_survives_ledger_recreation_and_remains_budget_exposure(tmp_path):
    path = str(tmp_path / "restart.db")
    init_db(path)
    budget = BudgetManager(path, daily_limit_usd=0.000000150)
    scope = BillingScope("system", "restart-request")
    first = AttemptLedger(budget, {})
    attempt = first.reserve(scope, "fixture", "model-a", 100)

    restarted = AttemptLedger(BudgetManager(path, daily_limit_usd=0.000000150), {})
    with pytest.raises(BudgetAdmissionError, match="Daily Budget"):
        restarted.reserve(BillingScope("system", "after-restart"), "fixture", "model-a", 51)
    assert restarted.finalize(attempt, "uncertain")
    assert not restarted.finalize(attempt, "settled", 1)


def test_combined_global_budget_query_matches_current_two_selects(tmp_path):
    path = str(tmp_path / "query-equivalence.db")
    init_db(path)
    with get_db(path) as connection:
        connection.execute(
            "INSERT INTO daily_spend(day_key, spend_usd, request_count, updated_at) "
            "VALUES ('2099-01-01', 1.25, 1, 1.0)"
        )
        connection.execute(
            """INSERT INTO provider_attempts
               (attempt_id, request_id, principal_id, tenant_id, day_key, provider, model,
                reserved_ns, charged_ns, state, created_at)
               VALUES ('reserved', 'request', 'principal', 'tenant', '2099-01-01',
                       'fixture', 'model', 250, 0, 'reserved', 1.0)"""
        )
        assert read_global_exposure(connection, "2099-01-01", combined=False) == (
            1.25,
            250,
        )
        assert read_global_exposure(connection, "2099-01-01", combined=True) == (
            1.25,
            250,
        )
