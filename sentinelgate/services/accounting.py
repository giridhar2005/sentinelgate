from __future__ import annotations

import sqlite3
import time
import uuid
from contextvars import ContextVar
from dataclasses import dataclass
from decimal import Decimal
from typing import Literal

from sentinelgate.core.config import TenantBudgetConfig
from sentinelgate.core.database import get_db
from sentinelgate.services.budget import BudgetManager

NANODOLLARS = 1_000_000_000
FinalState = Literal["settled", "released", "uncertain"]


class BudgetAdmissionError(RuntimeError):
    """A billable attempt cannot be admitted."""


@dataclass(frozen=True)
class BillingScope:
    principal_id: str
    request_id: str


billing_scope: ContextVar[BillingScope | None] = ContextVar("billing_scope", default=None)


class AttemptLedger:
    """Serialize admission and settlement against the shared SQLite database."""

    def __init__(self, budget: BudgetManager, tenants: dict[str, TenantBudgetConfig]):
        self.budget = budget
        self.tenants = tenants

    def reserve(self, scope: BillingScope, provider: str, model: str, estimate: int) -> str:
        attempt_id = uuid.uuid4().hex
        day = self.budget.get_today_key()
        month_start = day[:7] + "-01"
        with get_db(self.budget.db_path) as conn:
            conn.execute("BEGIN IMMEDIATE")
            settled = conn.execute(
                "SELECT spend_usd FROM daily_spend WHERE day_key = ?", (day,)
            ).fetchone()
            held = conn.execute(
                "SELECT COALESCE(SUM(reserved_ns), 0) FROM provider_attempts WHERE state = 'reserved' AND day_key = ?",
                (day,),
            ).fetchone()[0]
            spent = round(settled[0] * NANODOLLARS) if settled else 0
            if spent + held + estimate > _limit_ns(self.budget.daily_limit_usd):
                raise BudgetAdmissionError("Daily Budget Limit Exceeded.")

            tenant = scope.principal_id
            if scope.principal_id.startswith("key_"):
                key = conn.execute(
                    """SELECT daily_budget_usd, monthly_budget_usd, budget_tenant FROM virtual_keys
                    WHERE principal_id = ? AND is_active = 1""",
                    (scope.principal_id,),
                ).fetchone()
                if key is None:
                    raise BudgetAdmissionError("Virtual key is inactive.")
                self._check_limits(
                    conn, scope.principal_id, None, month_start, day, estimate, key[0], key[1]
                )
                if key[2] is not None:
                    limits = self.tenants.get(key[2])
                    if limits is None:
                        raise BudgetAdmissionError("Tenant budget configuration is unavailable.")
                    tenant = "group:" + key[2]
                    self._check_limits(
                        conn,
                        None,
                        tenant,
                        month_start,
                        day,
                        estimate,
                        limits.daily_limit_usd,
                        limits.monthly_limit_usd,
                    )
            conn.execute(
                """INSERT INTO provider_attempts
                   (attempt_id, request_id, principal_id, tenant_id, day_key, provider, model,
                    reserved_ns, state, created_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'reserved', ?)""",
                (
                    attempt_id,
                    scope.request_id,
                    scope.principal_id,
                    tenant,
                    day,
                    provider,
                    model,
                    estimate,
                    time.time(),
                ),
            )
        return attempt_id

    @staticmethod
    def _check_limits(
        conn: sqlite3.Connection,
        principal: str | None,
        tenant: str | None,
        month_start: str,
        day: str,
        estimate: int,
        daily: float,
        monthly: float,
    ) -> None:
        # Select one indexed scope, using values bound independently of the caller.
        scope_column = "principal_id" if principal is not None else "tenant_id"
        spent = conn.execute(
            f"""SELECT COALESCE(SUM(CASE WHEN day_key = ? THEN exposure ELSE 0 END), 0),
                       COALESCE(SUM(exposure), 0)
                FROM (
                    SELECT day_key, CASE WHEN state = 'reserved' THEN reserved_ns ELSE charged_ns END AS exposure
                    FROM provider_attempts WHERE {scope_column} = ? AND day_key BETWEEN ? AND ?
                )""",
            (day, principal if principal is not None else tenant, month_start, day),
        ).fetchone()
        if spent[0] + estimate > _limit_ns(daily):
            raise BudgetAdmissionError("Daily Budget Limit Exceeded.")
        if spent[1] + estimate > _limit_ns(monthly):
            raise BudgetAdmissionError("Monthly Budget Limit Exceeded.")

    def finalize(self, attempt_id: str, state: FinalState, amount_ns: int = 0) -> bool:
        with get_db(self.budget.db_path) as conn:
            conn.execute("BEGIN IMMEDIATE")
            row = conn.execute(
                """SELECT day_key, reserved_ns FROM provider_attempts
                   WHERE attempt_id = ? AND state = 'reserved'""",
                (attempt_id,),
            ).fetchone()
            if row is None:
                return False
            charged = (
                row["reserved_ns"]
                if state == "uncertain"
                else amount_ns
                if state == "settled"
                else 0
            )
            conn.execute(
                """UPDATE provider_attempts SET state = ?, charged_ns = ?, finalized_at = ?
                   WHERE attempt_id = ?""",
                (state, charged, time.time(), attempt_id),
            )
            if state != "released":
                conn.execute(
                    """INSERT INTO daily_spend (day_key, spend_usd, request_count, updated_at)
                       VALUES (?, ?, 1, ?)
                       ON CONFLICT(day_key) DO UPDATE SET spend_usd = spend_usd + excluded.spend_usd,
                       request_count = request_count + 1, updated_at = excluded.updated_at""",
                    (row["day_key"], charged / NANODOLLARS, time.time()),
                )
        return True


def _limit_ns(usd: float) -> int:
    return int(Decimal(str(usd)) * NANODOLLARS)
