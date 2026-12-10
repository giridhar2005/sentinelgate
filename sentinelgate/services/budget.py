from __future__ import annotations

import logging
import math
import secrets
import sqlite3
import time
from contextlib import closing
from typing import Any, Dict, List, Optional, Tuple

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
        with closing(sqlite3.connect(self.db_path, timeout=15.0)) as conn, conn:
            row = conn.execute(
                "SELECT spend_usd, request_count FROM daily_spend WHERE day_key = ?",
                (self.get_today_key(),),
            ).fetchone()
            return (float(row[0]), int(row[1])) if row else (0.0, 0)

    def check_budget(self) -> Tuple[bool, float, float]:
        spent, _ = self.get_today_spend()
        return spent < self.daily_limit_usd, spent, self.daily_limit_usd

    def record_spend(self, cost_usd: float):
        if cost_usd <= 0:
            return
        with closing(sqlite3.connect(self.db_path, timeout=15.0)) as conn, conn:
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
        budget_tenant: Optional[str] = None,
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

        for limit in (eff_daily, eff_monthly):
            if not math.isfinite(limit) or not 0 <= limit <= 1_000_000_000:
                raise ValueError("Invalid key spending limit")
        clean = "".join(c for c in name.lower() if c.isalnum() or c in "-_")[:12] or "app"
        raw_key = f"sg-live-{clean}-{secrets.token_hex(16)}"
        key_hash = hash_virtual_key(raw_key)
        key_prefix = f"sg-live-{clean[:4]}..."
        principal_id = f"key_{secrets.token_hex(16)}"
        now = time.time()
        with closing(sqlite3.connect(self.db_path, timeout=15.0)) as conn, conn:
            conn.execute(
                """
                INSERT INTO virtual_keys (key_hash, principal_id, key_prefix, name, daily_budget_usd, monthly_budget_usd, rate_limit_rpm, rate_limit_tpm, created_at, is_active, budget_tenant)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 1, ?)
                """,
                (
                    key_hash,
                    principal_id,
                    key_prefix,
                    name,
                    eff_daily,
                    eff_monthly,
                    eff_rpm,
                    eff_tpm,
                    now,
                    budget_tenant,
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
            "principal_id": principal_id,
            "key_prefix": key_prefix,
            "name": name,
            "tier": tier_name,
            "daily_budget_usd": eff_daily,
            "monthly_budget_usd": eff_monthly,
            "budget_tenant": budget_tenant,
            "rate_limit_rpm": eff_rpm,
            "rate_limit_tpm": eff_tpm,
            "created_at": now,
        }

    def list_keys(self) -> List[Dict[str, Any]]:
        with closing(sqlite3.connect(self.db_path, timeout=15.0)) as conn, conn:
            conn.row_factory = sqlite3.Row
            return [
                dict(r)
                for r in conn.execute(
                    """
                    SELECT vk.key_hash, vk.principal_id, vk.key_prefix, vk.name, vk.daily_budget_usd,
                           vk.monthly_budget_usd, vk.rate_limit_rpm, vk.rate_limit_tpm,
                           vk.created_at, vk.is_active, kt.tier, vk.budget_tenant
                    FROM virtual_keys vk
                    LEFT JOIN key_tiers kt ON vk.key_hash = kt.key_hash
                    ORDER BY vk.created_at DESC
                    """
                ).fetchall()
            ]

    def revoke_key(self, principal_id: str) -> bool:
        with closing(sqlite3.connect(self.db_path, timeout=15.0)) as conn, conn:
            cursor = conn.execute(
                "UPDATE virtual_keys SET is_active = 0 WHERE principal_id = ?", (principal_id,)
            )
            return cursor.rowcount > 0

    def active_principal_for_key(self, key_hash: str) -> Optional[str]:
        with closing(sqlite3.connect(self.db_path, timeout=15.0)) as conn, conn:
            row = conn.execute(
                "SELECT principal_id FROM virtual_keys WHERE key_hash = ? AND is_active = 1",
                (key_hash,),
            ).fetchone()
            return str(row[0]) if row and row[0] else None

    def verify_and_rate_limit(
        self, key_val: str, estimated_tokens: int = 0
    ) -> Tuple[bool, Optional[str], Dict[str, str]]:
        principal_id, error, headers = self.admit_key(hash_virtual_key(key_val), estimated_tokens)
        return principal_id is not None and error is None, error, headers

    def admit_key(
        self, key_hash: str, estimated_tokens: int = 0, *, window_minute: Optional[int] = None
    ) -> Tuple[Optional[str], Optional[str], Dict[str, str]]:
        now = time.time()
        minute = int(now // 60) if window_minute is None else window_minute
        reset_seconds = max(1, int(60 - (now % 60)))
        default_headers: Dict[str, str] = {}

        with closing(sqlite3.connect(self.db_path, timeout=15.0)) as conn, conn:
            conn.execute("BEGIN IMMEDIATE")
            row = conn.execute(
                """
                SELECT vk.principal_id, vk.rate_limit_rpm,
                       COALESCE(vk.rate_limit_tpm, 60000), vk.is_active, kt.tier
                FROM virtual_keys vk
                LEFT JOIN key_tiers kt ON vk.key_hash = kt.key_hash
                WHERE vk.key_hash = ?
                """,
                (key_hash,),
            ).fetchone()
            if not row or not row[0]:
                return None, "Invalid virtual gateway key", default_headers
            principal_id, rpm, tpm, is_active, assigned_tier = row
            if not is_active:
                return None, "Virtual key is revoked", default_headers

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
                    principal_id,
                    f"Rate limit exceeded: {rpm} RPM limit{plan_suffix}",
                    headers,
                )

            if (tok_cnt + estimated_tokens) > tpm:
                return (
                    principal_id,
                    f"Rate limit exceeded: {tpm} TPM limit (current {tok_cnt} + requested {estimated_tokens}){plan_suffix}",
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
            return principal_id, None, headers

    def record_token_adjustment(self, key_val: str, token_delta: int):
        self.record_token_adjustment_for_hash(hash_virtual_key(key_val), token_delta)

    def record_token_adjustment_for_hash(
        self, key_hash: str, token_delta: int, *, window_minute: Optional[int] = None
    ):
        """Adjust token consumption delta after exact response usage is known."""
        if token_delta == 0:
            return
        now = time.time()
        minute = int(now // 60) if window_minute is None else window_minute
        with closing(sqlite3.connect(self.db_path, timeout=15.0)) as conn, conn:
            conn.execute(
                """
                INSERT INTO key_rate_limits (key_hash, window_minute, request_count, token_count)
                VALUES (?, ?, 0, MAX(0, ?))
                ON CONFLICT(key_hash, window_minute) DO UPDATE SET
                    token_count = MAX(0, token_count + ?)
                """,
                (key_hash, minute, token_delta, token_delta),
            )
