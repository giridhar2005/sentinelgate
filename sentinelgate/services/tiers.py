"""
SentinelGate Tiered Rate-Limit & Plan Enforcement Service
==========================================================
Industry-grade plan system (FREE → STARTER → PRO → ENTERPRISE) with
per-key tier assignment, automatic plan enforcement, and upgrade prompts.

Each tier definition includes:
- requests-per-minute (RPM)
- tokens-per-minute (TPM)
- daily budget cap (USD)
- monthly budget cap (USD)
- max concurrent keys allowed
- advanced feature flags (shadow_evals, audit_trail, prometheus, analytics)
"""

from __future__ import annotations

import sqlite3
import time
from contextlib import closing
from dataclasses import asdict, dataclass
from typing import Any, Dict, List, Optional

# ---------------------------------------------------------------------------
# Tier definitions (the "product catalogue")
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class TierDefinition:
    name: str
    rpm: int
    tpm: int
    daily_budget_usd: float
    monthly_budget_usd: float
    max_keys: int
    shadow_evals: bool
    audit_trail: bool
    prometheus: bool
    analytics: bool
    description: str


TIERS: Dict[str, TierDefinition] = {
    "FREE": TierDefinition(
        name="FREE",
        rpm=10,
        tpm=10_000,
        daily_budget_usd=1.0,
        monthly_budget_usd=5.0,
        max_keys=1,
        shadow_evals=False,
        audit_trail=False,
        prometheus=False,
        analytics=False,
        description="Community tier — evaluate SentinelGate at no cost.",
    ),
    "STARTER": TierDefinition(
        name="STARTER",
        rpm=60,
        tpm=60_000,
        daily_budget_usd=10.0,
        monthly_budget_usd=100.0,
        max_keys=5,
        shadow_evals=False,
        audit_trail=True,
        prometheus=True,
        analytics=False,
        description="Individual developers and small projects.",
    ),
    "PRO": TierDefinition(
        name="PRO",
        rpm=300,
        tpm=500_000,
        daily_budget_usd=50.0,
        monthly_budget_usd=1_000.0,
        max_keys=25,
        shadow_evals=True,
        audit_trail=True,
        prometheus=True,
        analytics=True,
        description="Production workloads and growing teams.",
    ),
    "ENTERPRISE": TierDefinition(
        name="ENTERPRISE",
        rpm=2_000,
        tpm=5_000_000,
        daily_budget_usd=500.0,
        monthly_budget_usd=15_000.0,
        max_keys=1_000,
        shadow_evals=True,
        audit_trail=True,
        prometheus=True,
        analytics=True,
        description="Unlimited-scale deployments with SLA guarantees.",
    ),
}

TIER_ORDER = ["FREE", "STARTER", "PRO", "ENTERPRISE"]


# ---------------------------------------------------------------------------
# Tier Manager
# ---------------------------------------------------------------------------


class TierManager:
    """Manage tier assignments for virtual keys and enforce plan limits."""

    def __init__(self, db_path: str = "sentinelgate.db") -> None:
        self.db_path = db_path
        self._ensure_schema()

    # ------------------------------------------------------------------
    # Schema bootstrap
    # ------------------------------------------------------------------

    def _ensure_schema(self) -> None:
        with closing(sqlite3.connect(self.db_path, timeout=15.0)) as conn, conn:
            conn.execute("""
                CREATE TABLE IF NOT EXISTS key_tiers (
                    key_hash       TEXT PRIMARY KEY,
                    tier           TEXT NOT NULL DEFAULT 'FREE',
                    assigned_at    REAL NOT NULL,
                    assigned_by    TEXT NOT NULL DEFAULT 'system',
                    notes          TEXT
                )
            """)
            conn.execute("""
                CREATE TABLE IF NOT EXISTS tier_events (
                    id             INTEGER PRIMARY KEY AUTOINCREMENT,
                    key_hash       TEXT NOT NULL,
                    old_tier       TEXT,
                    new_tier       TEXT NOT NULL,
                    changed_at     REAL NOT NULL,
                    changed_by     TEXT NOT NULL DEFAULT 'system',
                    reason         TEXT
                )
            """)
            conn.execute("""
                CREATE TABLE IF NOT EXISTS key_rate_limits (
                    key_hash       TEXT NOT NULL,
                    window_minute  INTEGER NOT NULL,
                    request_count  INTEGER DEFAULT 0,
                    token_count    INTEGER DEFAULT 0,
                    PRIMARY KEY(key_hash, window_minute)
                )
            """)
            conn.commit()

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def get_tier(self, key_hash: str) -> TierDefinition:
        """Return the TierDefinition for a key hash; defaults to FREE."""
        with closing(sqlite3.connect(self.db_path, timeout=15.0)) as conn, conn:
            row = conn.execute(
                "SELECT tier FROM key_tiers WHERE key_hash = ?", (key_hash,)
            ).fetchone()
        tier_name = row[0] if row else "FREE"
        return TIERS.get(tier_name, TIERS["FREE"])

    def assign_tier(
        self,
        key_hash: str,
        tier_name: str,
        assigned_by: str = "admin",
        notes: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Assign or upgrade a key to a named tier."""
        tier_name = tier_name.upper()
        if tier_name not in TIERS:
            raise ValueError(f"Unknown tier '{tier_name}'. Valid: {list(TIERS)}")
        now = time.time()
        with closing(sqlite3.connect(self.db_path, timeout=15.0)) as conn, conn:
            existing = conn.execute(
                "SELECT tier FROM key_tiers WHERE key_hash = ?", (key_hash,)
            ).fetchone()
            old_tier = existing[0] if existing else None
            conn.execute(
                """
                INSERT INTO key_tiers (key_hash, tier, assigned_at, assigned_by, notes)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(key_hash) DO UPDATE SET
                    tier = excluded.tier,
                    assigned_at = excluded.assigned_at,
                    assigned_by = excluded.assigned_by,
                    notes = excluded.notes
            """,
                (key_hash, tier_name, now, assigned_by, notes),
            )
            tier_def = TIERS[tier_name]
            conn.execute(
                """
                INSERT INTO tier_events (key_hash, old_tier, new_tier, changed_at, changed_by, reason)
                VALUES (?, ?, ?, ?, ?, ?)
            """,
                (key_hash, old_tier, tier_name, now, assigned_by, notes),
            )
            # Keep virtual_keys limits synchronized when the key exists in virtual_keys
            conn.execute(
                """
                UPDATE virtual_keys
                SET rate_limit_rpm = ?,
                    rate_limit_tpm = ?,
                    daily_budget_usd = ?,
                    monthly_budget_usd = ?
                WHERE key_hash = ?
                """,
                (
                    tier_def.rpm,
                    tier_def.tpm,
                    tier_def.daily_budget_usd,
                    tier_def.monthly_budget_usd,
                    key_hash,
                ),
            )
            conn.commit()
        return {
            "key_hash": key_hash[:8] + "...",
            "tier": tier_name,
            "limits": asdict(tier_def),
        }

    def list_tier_assignments(self) -> List[Dict[str, Any]]:
        """List all tier assignments (key_prefix + tier)."""
        with closing(sqlite3.connect(self.db_path, timeout=15.0)) as conn, conn:
            conn.row_factory = sqlite3.Row
            rows = conn.execute("""
                SELECT kt.key_hash, kt.tier, kt.assigned_at, kt.assigned_by, kt.notes,
                       vk.key_prefix, vk.name as key_name
                FROM key_tiers kt
                LEFT JOIN virtual_keys vk ON kt.key_hash = vk.key_hash
                ORDER BY kt.assigned_at DESC
            """).fetchall()
        return [dict(r) for r in rows]

    def enforce_plan_limits(self, key_hash: str, estimated_tokens: int = 0) -> Dict[str, Any]:
        """
        Return enforcement decision for a request against the key's tier limits.
        Returns: {"allowed": bool, "tier": str, "reason": str | None, "headers": dict}
        """
        tier = self.get_tier(key_hash)
        now = time.time()
        minute = int(now // 60)
        reset_in = max(1, int(60 - (now % 60)))

        with closing(sqlite3.connect(self.db_path, timeout=15.0)) as conn, conn:
            # RPM check
            rpm_count = conn.execute(
                "SELECT COALESCE(SUM(request_count),0) FROM key_rate_limits WHERE key_hash=? AND window_minute=?",
                (key_hash, minute),
            ).fetchone()[0]

            if rpm_count >= tier.rpm:
                return {
                    "allowed": False,
                    "tier": tier.name,
                    "reason": f"RPM limit reached ({tier.rpm}/min). Upgrade to unlock higher limits.",
                    "headers": {
                        "X-RateLimit-Limit-Requests": str(tier.rpm),
                        "X-RateLimit-Remaining-Requests": "0",
                        "X-RateLimit-Reset-Requests": str(reset_in),
                        "X-SentinelGate-Plan": tier.name,
                    },
                }

            # TPM check
            tpm_used = conn.execute(
                "SELECT COALESCE(SUM(token_count),0) FROM key_rate_limits WHERE key_hash=? AND window_minute=?",
                (key_hash, minute),
            ).fetchone()[0]
            if tpm_used + estimated_tokens > tier.tpm:
                return {
                    "allowed": False,
                    "tier": tier.name,
                    "reason": f"TPM limit reached ({tier.tpm:,} tokens/min). Upgrade to unlock higher limits.",
                    "headers": {
                        "X-RateLimit-Limit-Tokens": str(tier.tpm),
                        "X-RateLimit-Remaining-Tokens": str(max(0, tier.tpm - tpm_used)),
                        "X-RateLimit-Reset-Tokens": str(reset_in),
                        "X-SentinelGate-Plan": tier.name,
                    },
                }

        remaining_rpm = max(0, tier.rpm - rpm_count - 1)
        remaining_tpm = max(0, tier.tpm - tpm_used - estimated_tokens)
        return {
            "allowed": True,
            "tier": tier.name,
            "reason": None,
            "headers": {
                "X-RateLimit-Limit-Requests": str(tier.rpm),
                "X-RateLimit-Remaining-Requests": str(remaining_rpm),
                "X-RateLimit-Limit-Tokens": str(tier.tpm),
                "X-RateLimit-Remaining-Tokens": str(remaining_tpm),
                "X-RateLimit-Reset-Requests": str(reset_in),
                "X-SentinelGate-Plan": tier.name,
            },
        }

    def catalog(self) -> List[Dict[str, Any]]:
        """Return all tier definitions as a JSON-serialisable list."""
        return [asdict(t) for t in TIERS.values()]
