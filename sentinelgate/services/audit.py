from __future__ import annotations

import logging
import os
import sqlite3
import time
from typing import Any, Dict

logger = logging.getLogger("sentinelgate.audit")

DEFAULT_AUDIT_DB_PATH = "sentinelgate.db"


def resolve_audit_db_path() -> str:
    """Resolve the SQLite DB path used for the decision audit trail."""
    return os.getenv("SENTINELGATE_DB") or DEFAULT_AUDIT_DB_PATH


def record_audit_event(
    db_path: str,
    event_type: str,
    request_id: str = "",
    subject: str = "",
    action: str = "",
    outcome: str = "info",
    detail: str = "",
) -> Dict[str, Any]:
    """Persist one structured decision-audit event. Best-effort: never raises."""
    payload: Dict[str, Any] = {
        "timestamp": time.time(),
        "event_type": event_type,
        "request_id": request_id,
        "subject": subject,
        "action": action,
        "outcome": outcome,
        "detail": detail,
    }
    conn = sqlite3.connect(db_path, timeout=30.0, check_same_thread=False)
    try:
        with conn:
            conn.execute(
                """
                INSERT INTO audit_events
                    (timestamp, event_type, request_id, subject, action, outcome, detail)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    payload["timestamp"],
                    payload["event_type"],
                    payload["request_id"],
                    payload["subject"],
                    payload["action"],
                    payload["outcome"],
                    payload["detail"],
                ),
            )
    finally:
        conn.close()
    return payload
