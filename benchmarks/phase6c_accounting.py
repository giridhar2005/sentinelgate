"""Opt-in accounting timing hooks for local Phase 6C experiments."""

from __future__ import annotations

import asyncio
import sys
from contextlib import contextmanager
from typing import Any

from benchmarks.phase6b_trace import TraceCollector
from sentinelgate.services import accounting as accounting_module
from sentinelgate.services.router import provider_budget


class _ConnectionProxy:
    """Time accounting SQL calls without capturing SQL arguments or result data."""

    def __init__(self, connection: Any, traces: TraceCollector) -> None:
        self._connection = connection
        self._traces = traces

    def execute(self, statement: str, *args: Any, **kwargs: Any) -> Any:
        command = statement.lstrip().split(None, 1)[0].upper() if statement.strip() else "EMPTY"
        if command == "BEGIN" and "IMMEDIATE" in statement.upper():
            name = "accounting_sql_begin_immediate_wait_plus_execute"
        else:
            name = f"accounting_sql_{command.lower()}"
        token = self._traces.begin(name)
        try:
            return self._connection.execute(statement, *args, **kwargs)
        finally:
            self._traces.end(token)


class AccountingTraceProfile:
    """Measure reserve/finalize executor and SQLite boundaries; always restore hooks."""

    def __init__(self, ledger: Any, traces: TraceCollector) -> None:
        self.ledger = ledger
        self.traces = traces
        self._original_get_db = accounting_module.get_db
        self._original_to_thread = asyncio.to_thread
        self._installed = False

    def install(self) -> None:
        if self._installed:
            raise RuntimeError("Accounting trace profile is already installed.")
        original_get_db = self._original_get_db
        traces = self.traces

        @contextmanager
        def get_db_profiled(db_path: str = "sentinelgate.db"):
            acquiring = traces.begin("accounting_connection_acquire")
            context = original_get_db(db_path)
            try:
                connection = context.__enter__()
            finally:
                traces.end(acquiring)
            transaction = traces.begin("accounting_transaction")
            try:
                yield _ConnectionProxy(connection, traces)
            except BaseException:
                rollback = traces.begin("accounting_rollback")
                try:
                    context.__exit__(*sys.exc_info())
                finally:
                    traces.end(rollback)
                raise
            else:
                commit = traces.begin("accounting_commit")
                try:
                    context.__exit__(None, None, None)
                except BaseException:
                    traces.end(commit)
                    raise
                else:
                    traces.end(commit)
            finally:
                traces.end(transaction)

        original_to_thread = self._original_to_thread
        ledger = self.ledger

        async def to_thread_profiled(func, /, *args, **kwargs):
            if getattr(func, "__self__", None) is not ledger or getattr(
                func, "__name__", ""
            ) not in {"reserve", "finalize"}:
                return await original_to_thread(func, *args, **kwargs)

            operation = func.__name__
            submitted = traces.begin(f"accounting_worker_queue:{operation}")

            def execute_accounting(*inner_args, **inner_kwargs):
                traces.end(submitted)
                execution = traces.begin(f"accounting_worker_execution:{operation}")
                try:
                    return func(*inner_args, **inner_kwargs)
                finally:
                    traces.end(execution)

            return await original_to_thread(execute_accounting, *args, **kwargs)

        accounting_module.get_db = get_db_profiled
        provider_budget.asyncio.to_thread = to_thread_profiled
        self._installed = True

    def restore(self) -> None:
        if not self._installed:
            return
        accounting_module.get_db = self._original_get_db
        provider_budget.asyncio.to_thread = self._original_to_thread
        self._installed = False
