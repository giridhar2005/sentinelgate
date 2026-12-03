from __future__ import annotations

import contextlib
import logging
import os
import sqlite3
from typing import Generator

logger = logging.getLogger("sentinelgate.database")


@contextlib.contextmanager
def managed_connection(
    db_path: str, timeout: float = 15.0, check_same_thread: bool = True
) -> Generator[sqlite3.Connection, None, None]:
    """Commit or roll back the transaction and always close its connection."""
    with contextlib.closing(
        sqlite3.connect(db_path, timeout=timeout, check_same_thread=check_same_thread)
    ) as conn, conn:
        yield conn


def init_db(db_path: str = "sentinelgate.db"):
    """Initialize SQLite database with WAL mode and core schemas."""
    db_dir = os.path.dirname(os.path.abspath(db_path))
    if db_dir:
        os.makedirs(db_dir, exist_ok=True)
    with managed_connection(db_path, timeout=30.0, check_same_thread=False) as conn:
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("PRAGMA synchronous=NORMAL;")
        conn.execute("PRAGMA temp_store=MEMORY;")
        conn.execute("PRAGMA mmap_size=30000000000;")
        conn.execute("PRAGMA cache_size=-64000;")

        cursor = conn.cursor()
        # Schema migration check: ensure semantic_cache has multi-tenant fields
        cursor.execute("PRAGMA table_info(semantic_cache);")
        cache_cols = {row[1] for row in cursor.fetchall()}
        if cache_cols and (
            "tenant_id" not in cache_cols
            or "system_hash" not in cache_cols
            or "prompt_hash" not in cache_cols
        ):
            logger.warning("Migrating legacy semantic_cache schema to multi-tenant...")
            conn.execute("DROP TABLE semantic_cache;")

        # 1. Semantic Cache Table (Multi-Tenant Isolated)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS semantic_cache (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                tenant_id TEXT NOT NULL DEFAULT 'default',
                model TEXT NOT NULL,
                system_hash TEXT NOT NULL DEFAULT 'none',
                tools_hash TEXT NOT NULL DEFAULT 'none',
                temperature REAL NOT NULL DEFAULT 0.0,
                prompt_hash TEXT NOT NULL,
                prompt_text TEXT NOT NULL,
                embedding BLOB NOT NULL,
                response_json TEXT NOT NULL,
                prompt_tokens INTEGER NOT NULL,
                completion_tokens INTEGER NOT NULL,
                created_at REAL NOT NULL,
                expires_at REAL NOT NULL
            );
        """)
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_cache_tenant_lookup ON semantic_cache(tenant_id, model, prompt_hash);"
        )
        conn.execute("CREATE INDEX IF NOT EXISTS idx_cache_expires ON semantic_cache(expires_at);")
        conn.execute(
            """
            CREATE INDEX IF NOT EXISTS idx_cache_partition_recent ON semantic_cache(
                tenant_id, model, system_hash, tools_hash, temperature, id DESC
            );
            """
        )

        # 2. Telemetry Request Metrics Table
        conn.execute("""
            CREATE TABLE IF NOT EXISTS request_metrics (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                request_id TEXT NOT NULL,
                model TEXT NOT NULL,
                provider TEXT NOT NULL,
                latency_ms REAL NOT NULL,
                cache_hit INTEGER NOT NULL,
                prompt_tokens INTEGER NOT NULL,
                completion_tokens INTEGER NOT NULL,
                cost_usd REAL NOT NULL,
                cost_saved_usd REAL NOT NULL,
                timestamp REAL NOT NULL,
                ttft_ms REAL DEFAULT 0.0,
                status TEXT DEFAULT 'UPSTREAM',
                prompt_snippet TEXT DEFAULT '',
                similarity_score REAL DEFAULT 0.0,
                timing_breakdown TEXT DEFAULT '{}',
                response_snippet TEXT DEFAULT ''
            );
        """)
        conn.execute("CREATE INDEX IF NOT EXISTS idx_metrics_ts ON request_metrics(timestamp);")

        cursor.execute("PRAGMA table_info(request_metrics);")
        rm_cols = {row[1] for row in cursor.fetchall()}
        for col_name, col_type in [
            ("status", "TEXT DEFAULT 'UPSTREAM'"),
            ("prompt_snippet", "TEXT DEFAULT ''"),
            ("similarity_score", "REAL DEFAULT 0.0"),
            ("timing_breakdown", "TEXT DEFAULT '{}'"),
            ("response_snippet", "TEXT DEFAULT ''"),
        ]:
            if col_name not in rm_cols:
                conn.execute(f"ALTER TABLE request_metrics ADD COLUMN {col_name} {col_type};")

        # 3. Continuous Shadow Parity Evals Table
        conn.execute("""
            CREATE TABLE IF NOT EXISTS shadow_evals (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                request_id TEXT NOT NULL,
                original_model TEXT NOT NULL,
                shadow_model TEXT NOT NULL,
                prompt TEXT NOT NULL,
                original_response TEXT NOT NULL,
                shadow_response TEXT NOT NULL,
                judge_score INTEGER NOT NULL,
                judge_reasoning TEXT NOT NULL,
                is_win INTEGER NOT NULL,
                timestamp REAL NOT NULL
            );
        """)

        # 4. Daily Spend Circuit Breaker Table
        conn.execute("""
            CREATE TABLE IF NOT EXISTS daily_spend (
                day_key TEXT PRIMARY KEY,
                spend_usd REAL DEFAULT 0.0,
                request_count INTEGER DEFAULT 0,
                updated_at REAL NOT NULL
            );
        """)

        conn.execute("""
            CREATE TABLE IF NOT EXISTS spend_reservations (
                reservation_id TEXT PRIMARY KEY,
                day_key TEXT NOT NULL,
                reserved_micros INTEGER NOT NULL CHECK (reserved_micros >= 0),
                created_at REAL NOT NULL
            );
        """)
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_spend_reservations_day ON spend_reservations(day_key);"
        )

        # 5. Multi-Tenant Virtual Keys Table (Hashed at rest with server-side pepper)
        cursor.execute("PRAGMA table_info(virtual_keys);")
        vk_cols = {row[1] for row in cursor.fetchall()}
        if vk_cols and "key_hash" not in vk_cols:
            conn.execute("DROP TABLE virtual_keys;")

        conn.execute("""
            CREATE TABLE IF NOT EXISTS virtual_keys (
                key_hash TEXT PRIMARY KEY,
                key_prefix TEXT NOT NULL,
                name TEXT NOT NULL,
                daily_budget_usd REAL DEFAULT 10.0,
                monthly_budget_usd REAL DEFAULT 300.0,
                rate_limit_rpm INTEGER DEFAULT 60,
                rate_limit_tpm INTEGER DEFAULT 60000,
                created_at REAL NOT NULL,
                is_active INTEGER DEFAULT 1
            );
        """)
        conn.execute("CREATE INDEX IF NOT EXISTS idx_vk_hash ON virtual_keys(key_hash);")

        # 6. Sliding-Window Rate Limiting Table (Dual-Bucket RPM + TPM)
        cursor.execute("PRAGMA table_info(key_rate_limits);")
        krl_cols = {row[1] for row in cursor.fetchall()}
        if krl_cols and "key_hash" not in krl_cols:
            conn.execute("DROP TABLE key_rate_limits;")

        conn.execute("""
            CREATE TABLE IF NOT EXISTS key_rate_limits (
                key_hash TEXT NOT NULL,
                window_minute INTEGER NOT NULL,
                request_count INTEGER DEFAULT 0,
                token_count INTEGER DEFAULT 0,
                PRIMARY KEY(key_hash, window_minute)
            );
        """)

        # 7. Security & Guardrail Audit Log Table
        conn.execute("""
            CREATE TABLE IF NOT EXISTS guardrail_events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                request_id TEXT NOT NULL,
                event_type TEXT NOT NULL,
                threat_detail TEXT NOT NULL,
                blocked INTEGER NOT NULL,
                timestamp REAL NOT NULL
            );
        """)

        # 8. Full Decision Audit Trail Table (auth, cache, budget, security, model)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS audit_events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                timestamp REAL NOT NULL,
                event_type TEXT NOT NULL,
                request_id TEXT NOT NULL DEFAULT '',
                subject TEXT NOT NULL DEFAULT '',
                action TEXT NOT NULL DEFAULT '',
                outcome TEXT NOT NULL DEFAULT 'info',
                detail TEXT NOT NULL DEFAULT ''
            );
        """)
        conn.execute("CREATE INDEX IF NOT EXISTS idx_audit_ts ON audit_events(timestamp);")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_audit_request ON audit_events(request_id);")

        # 9. Tiered Rate-Limit Plans Tables
        conn.execute("""
            CREATE TABLE IF NOT EXISTS key_tiers (
                key_hash       TEXT PRIMARY KEY,
                tier           TEXT NOT NULL DEFAULT 'FREE',
                assigned_at    REAL NOT NULL,
                assigned_by    TEXT NOT NULL DEFAULT 'system',
                notes          TEXT
            );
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
            );
        """)


@contextlib.contextmanager
def get_db(db_path: str = "sentinelgate.db") -> Generator[sqlite3.Connection, None, None]:
    """Yield a connection with WAL mode enabled and Row factory."""
    db_dir = os.path.dirname(os.path.abspath(db_path))
    if db_dir:
        os.makedirs(db_dir, exist_ok=True)
    conn = sqlite3.connect(db_path, timeout=30.0, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()
