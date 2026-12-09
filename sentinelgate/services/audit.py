from __future__ import annotations

import logging
import re
import sqlite3
import time
from typing import Any, Dict, Optional

logger = logging.getLogger("sentinelgate.audit")

_DECISION_CODES = {
    "missing_token",
    "invalid_token",
    "admin_required",
    "virtual_key",
    "administrator",
    "rate_limit",
    "daily_budget_limit",
    "tool_blocked",
}
_NUMERIC_SIMILARITY = re.compile(r"similarity=-?[01](?:\.[0-9]{1,18})?")
_TIER_NAME = re.compile(r"tier=(?:FREE|STARTER|PRO|ENTERPRISE)")


def record_audit_event(
    db_path: str,
    event_type: str,
    request_id: str = "",
    subject: str = "",
    action: str = "",
    outcome: str = "info",
    detail: str = "",
    principal_id: Optional[str] = None,
) -> Dict[str, Any]:
    """Persist decision metadata without free-form detail or a caller-supplied subject."""
    permitted = (
        detail in _DECISION_CODES
        or (event_type == "cache.hit" and _NUMERIC_SIMILARITY.fullmatch(detail))
        or (event_type == "tier.assigned" and _TIER_NAME.fullmatch(detail))
    )
    payload: Dict[str, Any] = {
        "timestamp": time.time(),
        "event_type": event_type,
        "request_id": request_id,
        "subject": principal_id or "",
        "action": action,
        "outcome": outcome,
        "detail": detail if permitted else "",
        "principal_id": principal_id,
    }
    conn = sqlite3.connect(db_path, timeout=30.0, check_same_thread=False)
    try:
        with conn:
            conn.execute(
                """
                INSERT INTO audit_events
                    (timestamp, event_type, request_id, subject, action, outcome, detail, principal_id)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    payload["timestamp"],
                    payload["event_type"],
                    payload["request_id"],
                    payload["subject"],
                    payload["action"],
                    payload["outcome"],
                    payload["detail"],
                    payload["principal_id"],
                ),
            )
    finally:
        conn.close()
    return payload
