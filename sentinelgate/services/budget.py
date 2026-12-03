from __future__ import annotations

import logging
import math
import secrets
import sqlite3
import time
import uuid
from typing import Any, Dict, List, Optional, Tuple

from sentinelgate.core.database import managed_connection

logger = logging.getLogger("sentinelgate.budget")


class BudgetManager:
    """Spend Circuit Breaker: Tracks daily spend and halts upstream queries on breach."""

    def __init__(self, db_path: str = "sentinelgate.db", daily_limit_usd: float = 10.0):
        self.db_path = db_path
        self.daily_limit_usd = daily_limit_usd

    @staticmethod
    def get_today_key() -> str:
        return time.strftime("%Y-%m-%d", time.gmtime())

    def get_today_spend(self) -> Tuple[float, int]:
        with managed_connection(self.db_path, timeout=15.0) as conn:
            row = conn.execute(
                "SELECT spend_usd, request_count FROM daily_spend WHERE day_key = ?",
                (self.get_today_key(),),
            ).fetchone()
            return (float(row[0]), int(row[1])) if row else (0.0, 0)

    def check_budget(self) -> Tuple[bool, float, float]:
        spent, _ = self.get_today_spend()
        return spent < self.daily_limit_usd, spent, self.daily_limit_usd

    @staticmethod
    def _micros(amount: float) -> int:
        if not math.isfinite(amount) or amount < 0:
            raise ValueError("Budget amount must be finite and nonnegative")
        # Decimal conversion avoids binary floating-point boundary errors.
        from decimal import ROUND_CEILING, Decimal

        return int((Decimal(str(amount)) * 1_000_000).to_integral_value(rounding=ROUND_CEILING))

    def reserve(self, estimated_cost_usd: float) -> Optional[str]:
        """Atomically reserve estimated cost across workers; None means insufficient budget."""
        estimated = self._micros(estimated_cost_usd)
        limit = self._micros(self.daily_limit_usd)
        day = self.get_today_key()
        reservation_id = uuid.uuid4().hex
        with managed_connection(self.db_path, timeout=15.0) as conn:
            conn.execute("BEGIN IMMEDIATE")
            spend = conn.execute(
                "SELECT spend_usd FROM daily_spend WHERE day_key = ?", (day,)
            ).fetchone()
            reserved = conn.execute(
                "SELECT COALESCE(SUM(reserved_micros), 0) FROM spend_reservations WHERE day_key = ?",
                (day,),
            ).fetchone()
            used = self._micros(float(spend[0])) if spend else 0
            if used + int(reserved[0]) + estimated > limit:
                return None
            conn.execute(
                "INSERT INTO spend_reservations VALUES (?, ?, ?, ?)",
                (reservation_id, day, estimated, time.time()),
            )
        return reservation_id

    def settle(self, reservation_id: str, actual_cost_usd: float) -> bool:
        """Record actual cost once, against the original reservation's UTC day."""
        actual = self._micros(actual_cost_usd) / 1_000_000
        with managed_connection(self.db_path, timeout=15.0) as conn:
            conn.execute("BEGIN IMMEDIATE")
            row = conn.execute(
                "SELECT day_key FROM spend_reservations WHERE reservation_id = ?",
                (reservation_id,),
            ).fetchone()
            if row is None:
                return False
            conn.execute(
                """
                INSERT INTO daily_spend (day_key, spend_usd, request_count, updated_at)
                VALUES (?, ?, 1, ?)
                ON CONFLICT(day_key) DO UPDATE SET
                    spend_usd = spend_usd + excluded.spend_usd,
                    request_count = request_count + 1, updated_at = excluded.updated_at
                """,
                (row[0], actual, time.time()),
            )
            conn.execute(
                "DELETE FROM spend_reservations WHERE reservation_id = ?", (reservation_id,)
            )
        return True

    def release(self, reservation_id: str) -> bool:
        """Release only when upstream was not billed; ambiguous outcomes must be reconciled."""
        with managed_connection(self.db_path, timeout=15.0) as conn:
            return (
                conn.execute(
                    "DELETE FROM spend_reservations WHERE reservation_id = ?", (reservation_id,)
                ).rowcount
                == 1
            )

    def record_spend(self, cost_usd: float):
        if cost_usd <= 0:
            return
        with managed_connection(self.db_path, timeout=15.0) as conn:
            conn.execute(
                """
                INSERT INTO daily_spend (day_key, spend_usd, request_count, updated_at)
                VALUES (?, ?, 1, ?)
                ON CONFLICT(day_key) DO UPDATE SET
                    spend_usd = spend_usd + excluded.spend_usd,
                    request_count = request_count + 1, updated_at = excluded.updated_at
                """,
                (self.get_today_key(), round(cost_usd, 6), time.time()),
            )


from sentinelgate.core.security import hash_virtual_key
from sentinelgate.services.tiers import TIERS


class VirtualKeyManager:
    """Enterprise Virtual Key Manager & Dual-Bucket Sliding-Window Rate Limiter (RPM + TPM)."""

    def __init__(self, db_path: str = "sentinelgate.db"):
        self.db_path = db_path

    def create_key(
        self,
        name: str,
        daily_budget_usd: Optional[float] = None,
        monthly_budget_usd: Optional[float] = None,
        rate_limit_rpm: Optional[int] = None,
        rate_limit_tpm: Optional[int] = None,
        tier: Optional[str] = None,
    ) -> Dict[str, Any]:
        tier_name: Optional[str] = None
        if tier is not None:
            tier_name = tier.upper()
            if tier_name not in TIERS:
                raise ValueError(f"Unknown tier '{tier}'. Valid: {list(TIERS)}")
            tier_def = TIERS[tier_name]
            eff_daily = (
                daily_budget_usd if daily_budget_usd is not None else tier_def.daily_budget_usd
            )
            eff_monthly = (
                monthly_budget_usd
                if monthly_budget_usd is not None
                else tier_def.monthly_budget_usd
            )
            eff_rpm = rate_limit_rpm if rate_limit_rpm is not None else tier_def.rpm
            eff_tpm = rate_limit_tpm if rate_limit_tpm is not None else tier_def.tpm
        else:
            eff_daily = daily_budget_usd if daily_budget_usd is not None else 10.0
            eff_monthly = monthly_budget_usd if monthly_budget_usd is not None else 300.0
            eff_rpm = rate_limit_rpm if rate_limit_rpm is not None else 60
            eff_tpm = rate_limit_tpm if rate_limit_tpm is not None else 60000

        clean = "".join(c for c in name.lower() if c.isalnum() or c in "-_")[:12] or "app"
        raw_key = f"sg-live-{clean}-{secrets.token_hex(16)}"
        key_hash = hash_virtual_key(raw_key)
        key_prefix = raw_key[:12] + "..."
        now = time.time()
        with managed_connection(self.db_path, timeout=15.0) as conn:
            conn.execute(
                """
                INSERT INTO virtual_keys (key_hash, key_prefix, name, daily_budget_usd, monthly_budget_usd, rate_limit_rpm, rate_limit_tpm, created_at, is_active)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, 1)
                """,
                (
                    key_hash,
                    key_prefix,
                    name,
                    eff_daily,
                    eff_monthly,
                    eff_rpm,
                    eff_tpm,
                    now,
                ),
            )
            if tier_name is not None:
                conn.execute(
                    """
                    INSERT INTO key_tiers (key_hash, tier, assigned_at, assigned_by, notes)
                    VALUES (?, ?, ?, 'key_create', 'initial_tier')
                    ON CONFLICT(key_hash) DO UPDATE SET
                        tier = excluded.tier,
                        assigned_at = excluded.assigned_at,
                        assigned_by = excluded.assigned_by,
                        notes = excluded.notes
                    """,
                    (key_hash, tier_name, now),
                )
                conn.execute(
                    """
                    INSERT INTO tier_events (key_hash, old_tier, new_tier, changed_at, changed_by, reason)
                    VALUES (?, NULL, ?, ?, 'key_create', 'initial_tier')
                    """,
                    (key_hash, tier_name, now),
                )
        return {
            "key": raw_key,
            "key_hash": key_hash,
            "key_prefix": key_prefix,
            "name": name,
            "tier": tier_name,
            "daily_budget_usd": eff_daily,
            "monthly_budget_usd": eff_monthly,
            "rate_limit_rpm": eff_rpm,
            "rate_limit_tpm": eff_tpm,
            "created_at": now,
        }

    def list_keys(self) -> List[Dict[str, Any]]:
        with managed_connection(self.db_path, timeout=15.0) as conn:
            conn.row_factory = sqlite3.Row
            return [
                dict(r)
                for r in conn.execute(
                    """
                    SELECT vk.key_hash, vk.key_prefix, vk.name, vk.daily_budget_usd,
                           vk.monthly_budget_usd, vk.rate_limit_rpm, vk.rate_limit_tpm,
                           vk.created_at, vk.is_active, kt.tier
                    FROM virtual_keys vk
                    LEFT JOIN key_tiers kt ON vk.key_hash = kt.key_hash
                    ORDER BY vk.created_at DESC
                    """
                ).fetchall()
            ]

    def revoke_key(self, key_identifier: str) -> bool:
        key_hash = hash_virtual_key(key_identifier)
        with managed_connection(self.db_path, timeout=15.0) as conn:
            cursor = conn.execute(
                "UPDATE virtual_keys SET is_active = 0 WHERE key_hash = ? OR key_prefix LIKE ?",
                (key_hash, f"{key_identifier[:12]}%"),
            )
            return cursor.rowcount > 0

    def verify_and_rate_limit(
        self, key_val: str, estimated_tokens: int = 0
    ) -> Tuple[bool, Optional[str], Dict[str, str]]:
        key_hash = hash_virtual_key(key_val)
        now = time.time()
        minute = int(now // 60)
        reset_seconds = max(1, int(60 - (now % 60)))
        default_headers: Dict[str, str] = {}
        if estimated_tokens < 0:
            return False, "Invalid token estimate", default_headers

        with managed_connection(self.db_path, timeout=15.0) as conn:
            conn.execute("BEGIN IMMEDIATE")
            row = conn.execute(
                """
                SELECT vk.key_hash, vk.name, vk.rate_limit_rpm,
                       COALESCE(vk.rate_limit_tpm, 60000), vk.is_active, kt.tier
                FROM virtual_keys vk
                LEFT JOIN key_tiers kt ON vk.key_hash = kt.key_hash
                WHERE vk.key_hash = ?
                """,
                (key_hash,),
            ).fetchone()
            if not row:
                return False, "Invalid virtual gateway key", default_headers

            db_hash, name, rpm, tpm, is_active, assigned_tier = (
                row[0],
                row[1],
                int(row[2]),
                int(row[3]),
                bool(row[4]),
                row[5],
            )
            if not secrets.compare_digest(key_hash, db_hash):
                return False, "Invalid virtual gateway key", default_headers

            if not is_active:
                return False, f"Virtual key '{name}' is revoked", default_headers

            plan_name: Optional[str] = None
            if assigned_tier and assigned_tier in TIERS:
                tier_def = TIERS[assigned_tier]
                rpm = tier_def.rpm
                tpm = tier_def.tpm
                plan_name = tier_def.name

            rl = conn.execute(
                "SELECT request_count, COALESCE(token_count, 0) FROM key_rate_limits WHERE key_hash = ? AND window_minute = ?",
                (key_hash, minute),
            ).fetchone()
            cnt = int(rl[0]) if rl else 0
            tok_cnt = int(rl[1]) if rl else 0

            headers = {
                "X-RateLimit-Limit-Requests": str(rpm),
                "X-RateLimit-Remaining-Requests": str(max(0, rpm - (cnt + 1))),
                "X-RateLimit-Reset-Requests": str(reset_seconds),
                "X-RateLimit-Limit-Tokens": str(tpm),
                "X-RateLimit-Remaining-Tokens": str(max(0, tpm - (tok_cnt + estimated_tokens))),
                "X-RateLimit-Reset-Tokens": str(reset_seconds),
            }
            if plan_name:
                headers["X-SentinelGate-Plan"] = plan_name

            plan_suffix = f" ({plan_name} plan)" if plan_name else ""
            if cnt >= rpm:
                return (
                    False,
                    f"Rate limit exceeded for virtual key '{name}': {rpm} RPM limit{plan_suffix}",
                    headers,
                )

            if (tok_cnt + estimated_tokens) > tpm:
                return (
                    False,
                    f"Rate limit exceeded for virtual key '{name}': {tpm} TPM limit (current {tok_cnt} + requested {estimated_tokens}){plan_suffix}",
                    headers,
                )

            conn.execute(
                """
                INSERT INTO key_rate_limits (key_hash, window_minute, request_count, token_count)
                VALUES (?, ?, 1, ?)
                ON CONFLICT(key_hash, window_minute) DO UPDATE SET
                    request_count = request_count + 1,
                    token_count = token_count + excluded.token_count
                """,
                (key_hash, minute, estimated_tokens),
            )
            return True, None, headers

    def record_token_adjustment(self, key_val: str, token_delta: int):
        """Adjust token consumption delta after exact response usage is known."""
        if token_delta == 0:
            return
        key_hash = hash_virtual_key(key_val)
        now = time.time()
        minute = int(now // 60)
        with managed_connection(self.db_path, timeout=15.0) as conn:
            conn.execute(
                """
                INSERT INTO key_rate_limits (key_hash, window_minute, request_count, token_count)
                VALUES (?, ?, 0, ?)
                ON CONFLICT(key_hash, window_minute) DO UPDATE SET
                    token_count = MAX(0, token_count + excluded.token_count)
                """,
                (key_hash, minute, token_delta),
            )
