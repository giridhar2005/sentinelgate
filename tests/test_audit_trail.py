from __future__ import annotations

import sqlite3

from starlette.testclient import TestClient

from sentinelgate.core.database import managed_connection


def test_audit_events_endpoint_returns_recorded_events(test_app):
    client, app = test_app
    evals = app.state.evals

    from sentinelgate.services.audit import record_audit_event

    record_audit_event(
        db_path=evals.db_path,
        event_type="test.event",
        request_id="req-audit-1",
        subject="tester",
        action="unit_test",
        outcome="success",
        detail="audit trail smoke",
    )

    resp = client.get("/api/audit/events?limit=10")
    assert resp.status_code == 200
    events = resp.json()["events"]
    assert len(events) >= 1
    assert any(e["event_type"] == "test.event" and e["request_id"] == "req-audit-1" for e in events)


def test_audit_events_filtered_by_event_type(test_app):
    client, app = test_app
    evals = app.state.evals

    from sentinelgate.services.audit import record_audit_event

    record_audit_event(
        db_path=evals.db_path,
        event_type="auth.success",
        subject="admin",
        action="token_verify",
        outcome="success",
    )

    resp = client.get("/api/audit/events?limit=10&event_type=auth.success")
    assert resp.status_code == 200
    events = resp.json()["events"]
    assert len(events) >= 1
    assert all(e["event_type"] == "auth.success" for e in events)


def test_audit_events_no_match_returns_empty_list(test_app):
    client, app = test_app

    resp = client.get("/api/audit/events?limit=10&event_type=no.such.event")
    assert resp.status_code == 200
    assert resp.json()["events"] == []


def test_auth_failure_persists_audit_event(test_app):
    client, app = test_app
    evals = app.state.evals

    unauth_client = TestClient(app)
    resp = unauth_client.get("/v1/models")
    assert resp.status_code == 401

    with managed_connection(evals.db_path) as conn:
        conn.row_factory = sqlite3.Row
        rows = conn.execute(
            "SELECT * FROM audit_events WHERE event_type = 'auth.failure'"
        ).fetchall()
    assert len(rows) >= 1
    assert rows[0]["outcome"] == "denied"


def test_admin_success_persists_audit_event(test_app):
    client, app = test_app
    evals = app.state.evals

    resp = client.get("/v1/models", headers={"Authorization": "Bearer test-admin-token"})
    assert resp.status_code == 200

    with managed_connection(evals.db_path) as conn:
        conn.row_factory = sqlite3.Row
        rows = conn.execute(
            "SELECT * FROM audit_events WHERE event_type = 'auth.success' AND subject = 'admin'"
        ).fetchall()
    assert len(rows) >= 1
    assert rows[0]["outcome"] == "success"
