from __future__ import annotations

import contextlib
import logging
import os
import sqlite3
from typing import Generator

logger = logging.getLogger("sentinelgate.database")


def init_cache_schema(conn: sqlite3.Connection) -> None:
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


def init_db(db_path: str = "sentinelgate.db"):
    """Initialize SQLite database with WAL mode and core schemas."""
    db_dir = os.path.dirname(os.path.abspath(db_path))
    if db_dir:
        os.makedirs(db_dir, exist_ok=True)
    with (
        contextlib.closing(sqlite3.connect(db_path, timeout=30.0, check_same_thread=False)) as conn,
        conn,
    ):
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("PRAGMA synchronous=NORMAL;")
        conn.execute("PRAGMA temp_store=MEMORY;")
        conn.execute("PRAGMA mmap_size=30000000000;")
        conn.execute("PRAGMA cache_size=-64000;")

        conn.execute("PRAGMA secure_delete=ON;")
        conn.execute("BEGIN IMMEDIATE")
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

        init_cache_schema(conn)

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
            ("principal_id", "TEXT"),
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

        conn.execute("""
            CREATE TABLE IF NOT EXISTS evaluation_results (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                run_id TEXT NOT NULL,
                dataset TEXT NOT NULL,
                dataset_version TEXT NOT NULL,
                sample_id TEXT NOT NULL,
                method TEXT NOT NULL CHECK (method IN ('exact_match_v1', 'judge_preference_v1')),
                outcome TEXT NOT NULL CHECK (outcome IN ('valid', 'invalid', 'failed', 'abstained', 'timed_out')),
                score INTEGER,
                reason TEXT NOT NULL,
                provenance TEXT NOT NULL,
                timestamp REAL NOT NULL,
                UNIQUE (run_id, dataset, dataset_version, sample_id),
                CHECK ((outcome = 'valid') = (score IS NOT NULL)),
                CHECK (score IS NULL OR typeof(score) = 'integer' AND (
                    method = 'exact_match_v1' AND score BETWEEN 0 AND 1
                    OR method = 'judge_preference_v1' AND score BETWEEN 1 AND 10
                ))
            )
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

        # 5. Multi-Tenant Virtual Keys Table (Hashed at rest with server-side pepper)
        cursor.execute("PRAGMA table_info(virtual_keys);")
        vk_cols = {row[1] for row in cursor.fetchall()}
        if vk_cols and "key_hash" not in vk_cols:
            raise ValueError(
                "Unsupported plaintext virtual-key schema. Reissue keys in a new database."
            )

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
        if "principal_id" not in vk_cols:
            conn.execute("ALTER TABLE virtual_keys ADD COLUMN principal_id TEXT")
        if "budget_tenant" not in vk_cols:
            conn.execute("ALTER TABLE virtual_keys ADD COLUMN budget_tenant TEXT")
        conn.execute("""
            UPDATE virtual_keys SET principal_id = 'key_' || lower(hex(randomblob(16)))
            WHERE principal_id IS NULL
        """)
        conn.execute(
            "CREATE UNIQUE INDEX IF NOT EXISTS idx_vk_principal ON virtual_keys(principal_id)"
        )
        conn.execute("CREATE INDEX IF NOT EXISTS idx_vk_hash ON virtual_keys(key_hash);")

        conn.execute("""
            CREATE TABLE IF NOT EXISTS provider_attempts (
                attempt_id TEXT PRIMARY KEY,
                request_id TEXT NOT NULL,
                principal_id TEXT NOT NULL,
                tenant_id TEXT NOT NULL,
                day_key TEXT NOT NULL,
                provider TEXT NOT NULL,
                model TEXT NOT NULL,
                reserved_ns INTEGER NOT NULL CHECK (reserved_ns >= 0),
                charged_ns INTEGER NOT NULL DEFAULT 0 CHECK (charged_ns >= 0),
                state TEXT NOT NULL CHECK (state IN ('reserved', 'settled', 'released', 'uncertain')),
                created_at REAL NOT NULL,
                finalized_at REAL
            )
        """)
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_attempt_global ON provider_attempts(state, day_key)"
        )
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_attempt_principal ON provider_attempts(principal_id, day_key)"
        )
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_attempt_tenant ON provider_attempts(tenant_id, day_key)"
        )

        # 6. Sliding-Window Rate Limiting Table (Dual-Bucket RPM + TPM)
        cursor.execute("PRAGMA table_info(key_rate_limits);")
        krl_cols = {row[1] for row in cursor.fetchall()}
        if krl_cols and "key_hash" not in krl_cols:
            raise ValueError(
                "Unsupported plaintext rate-limit schema. Reissue keys in a new database."
            )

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

        if "principal_id" not in {
            row[1] for row in conn.execute("PRAGMA table_info(guardrail_events)")
        }:
            conn.execute("ALTER TABLE guardrail_events ADD COLUMN principal_id TEXT")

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
        if "principal_id" not in {
            row[1] for row in conn.execute("PRAGMA table_info(audit_events)")
        }:
            conn.execute("ALTER TABLE audit_events ADD COLUMN principal_id TEXT")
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

        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_metrics_principal_ts ON request_metrics(principal_id, timestamp)"
        )
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_guardrail_principal ON guardrail_events(principal_id, id)"
        )
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_audit_principal ON audit_events(principal_id, id)"
        )
        _migrate_content_storage(conn)


def _migrate_content_storage(conn: sqlite3.Connection) -> None:
    """Discard old cached content and retain only safe historical counters."""
    conn.execute("CREATE TABLE IF NOT EXISTS schema_migrations (name TEXT PRIMARY KEY)")
    if conn.execute(
        "SELECT 1 FROM schema_migrations WHERE name = 'phase2a_content_privacy'"
    ).fetchone():
        return

    conn.execute("DELETE FROM semantic_cache")
    conn.execute("UPDATE virtual_keys SET key_prefix = 'sg-live-...'")
    conn.execute("""
        UPDATE request_metrics
        SET prompt_snippet = '', response_snippet = '', timing_breakdown = '{}',
            model = 'legacy', provider = 'legacy'
        WHERE principal_id IS NULL
    """)
    conn.execute("UPDATE guardrail_events SET threat_detail = '' WHERE principal_id IS NULL")
    conn.execute("UPDATE audit_events SET subject = COALESCE(principal_id, ''), detail = ''")
    conn.execute("""
        UPDATE shadow_evals SET prompt = '', original_response = '', shadow_response = '',
            judge_reasoning = '', original_model = 'legacy', shadow_model = 'legacy'
    """)
    conn.execute("UPDATE key_tiers SET notes = NULL, assigned_by = 'legacy'")
    conn.execute("UPDATE tier_events SET reason = NULL, changed_by = 'legacy'")
    conn.execute("INSERT INTO schema_migrations (name) VALUES ('phase2a_content_privacy')")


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
