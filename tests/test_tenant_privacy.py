from __future__ import annotations

import json
import sqlite3
import time
from contextlib import closing

import httpx
import pytest
import respx
from fastapi.testclient import TestClient

from sentinelgate.core.database import init_db
from sentinelgate.core.security import hash_virtual_key
from sentinelgate.services.agent_guard import AgentToolGuard
from sentinelgate.services.audit import record_audit_event
from sentinelgate.services.budget import VirtualKeyManager


@respx.mock
def test_own_cache_reports_and_audit_exports(test_app, monkeypatch):
    admin, app = test_app
    a = admin.post("/v1/keys", json={"name": "tenant-a"}).json()
    b = admin.post("/v1/keys", json={"name": "tenant-b"}).json()
    clients = [TestClient(app, headers={"x-api-key": key["key"]}) for key in (a, b)]
    prompt = "A synthetic confidential conversation with arbitrary text."
    outputs = ["Private reply alpha", "Private reply bravo"]
    upstream = respx.post("https://api.openai.com/v1/chat/completions")
    upstream.side_effect = [
        httpx.Response(
            200,
            json={
                "choices": [{"message": {"content": content}}],
                "model": "upstream-private-model-field",
                "usage": {"prompt_tokens": 5, "completion_tokens": 4},
            },
        )
        for content in outputs
    ]

    payload = {"model": "gpt-4o-mini", "messages": [{"role": "user", "content": prompt}]}
    request_ids = []
    for client, expected in zip(clients, outputs):
        miss = client.post("/v1/chat/completions", json=payload)
        hit = client.post("/v1/chat/completions", json=payload)
        assert miss.status_code == hit.status_code == 200
        assert miss.headers["x-cache"] == "MISS"
        assert hit.headers["x-cache"] == "HIT"
        assert hit.json()["choices"][0]["message"]["content"] == expected
        request_ids.append({miss.headers["x-request-id"], hit.headers["x-request-id"]})
    assert upstream.call_count == 2

    private_detail = "Private diagnostic with sensitive tool input."
    monkeypatch.setattr(
        AgentToolGuard,
        "inspect_mcp_message",
        lambda _message: (False, "TEST_POLICY_BLOCK", private_detail),
    )
    assert clients[0].post("/v1/mcp/inspect", json={"method": "tools/call"}).status_code == 200
    assert len(clients[0].get("/api/guardrails/audit").json()["events"]) == 1
    assert clients[1].get("/api/guardrails/audit").json()["events"] == []

    for idx, client in enumerate(clients):
        params = {"principal_id": (b if idx == 0 else a)["principal_id"]}
        summary = client.get("/api/analytics/summary", params=params).json()
        assert (summary["total_requests"], summary["cache_hits"], summary["active_keys"]) == (
            2,
            1,
            1,
        )
        models = client.get("/api/analytics/models", params=params).json()["models"]
        assert sum(model["requests"] for model in models) == 2
        assert client.get("/api/analytics/latency").json()["sample_count"] == 2

        ndjson = client.get("/api/export/traces.jsonl", params=params)
        assert ndjson.status_code == 200
        for row in ndjson.text.splitlines():
            assert all(not message["content"] for message in json.loads(row)["messages"])
        csv = client.get("/api/export/traces.csv", params=params).text
        assert all(request_id in csv for request_id in request_ids[idx])
        assert all(request_id not in csv for request_id in request_ids[1 - idx])

        audit = client.get("/api/audit/events", params={"event_type": "cache.hit", **params})
        assert audit.status_code == 200 and audit.headers["cache-control"] == "no-store"
        events = audit.json()["events"]
        assert len(events) == 1
        assert events[0]["request_id"] in request_ids[idx]
        assert events[0]["subject"] == (a, b)[idx]["principal_id"]
        assert "id" not in events[0]
        assert client.get("/api/metrics").status_code == 403
        assert client.get("/api/analytics/keys").status_code == 403

    assert admin.get("/api/analytics/summary").json()["total_requests"] == 4
    assert (
        len(admin.get("/api/audit/events", params={"event_type": "cache.hit"}).json()["events"])
        == 2
    )

    with closing(sqlite3.connect(app.state.db_path)) as conn, conn:
        assert conn.execute("SELECT COUNT(*) FROM semantic_cache").fetchone() == (0,)
        assert set(conn.execute("SELECT DISTINCT principal_id FROM request_metrics")) == {
            (a["principal_id"],),
            (b["principal_id"],),
        }
        logical_contents = "\n".join(conn.iterdump())
    for value in (
        a["key"],
        b["key"],
        prompt,
        *outputs,
        private_detail,
        "upstream-private-model-field",
    ):
        assert value not in logical_contents


def test_audit_writer_discards_free_form_subject_and_detail(tmp_path):
    path = str(tmp_path / "audit.db")
    init_db(path)
    marker = "plain private audit input"
    payload = record_audit_event(path, "custom.event", subject=marker, detail=marker)
    assert payload["subject"] == payload["detail"] == ""
    with closing(sqlite3.connect(path)) as conn, conn:
        assert conn.execute("SELECT subject, detail FROM audit_events").fetchone() == ("", "")


def test_legacy_hashed_key_gets_stable_opaque_id(tmp_path):
    path = str(tmp_path / "legacy-key.db")
    bearer = "sg-live-synthetic-migration-key-only"
    digest = hash_virtual_key(bearer)
    with closing(sqlite3.connect(path)) as conn, conn:
        conn.execute("""
            CREATE TABLE virtual_keys (
                key_hash TEXT PRIMARY KEY, key_prefix TEXT, name TEXT, daily_budget_usd REAL,
                monthly_budget_usd REAL, rate_limit_rpm INTEGER, rate_limit_tpm INTEGER,
                created_at REAL, is_active INTEGER
            )
        """)
        conn.execute(
            "INSERT INTO virtual_keys VALUES (?, ?, ?, 10, 300, 60, 60000, ?, 1)",
            (digest, "sg-live-synt...", "legacy", time.time()),
        )

    init_db(path)
    keys = VirtualKeyManager(path)
    principal_id = keys.list_keys()[0]["principal_id"]
    assert principal_id.startswith("key_") and principal_id not in (bearer, digest)
    assert keys.verify_and_rate_limit(bearer)[0]
    assert keys.list_keys()[0]["key_prefix"] == "sg-live-..."
    init_db(path)
    assert keys.list_keys()[0]["principal_id"] == principal_id
    assert keys.verify_and_rate_limit(bearer)[0]


@pytest.mark.parametrize("table", ["virtual_keys", "key_rate_limits"])
def test_unsupported_plaintext_schema_is_left_intact(tmp_path, table):
    path = str(tmp_path / "plaintext.db")
    with closing(sqlite3.connect(path)) as conn, conn:
        conn.execute(f"CREATE TABLE {table} (key TEXT PRIMARY KEY)")
        conn.execute(f"INSERT INTO {table} VALUES (?)", ("synthetic-legacy-key",))

    with pytest.raises(ValueError, match="Unsupported plaintext"):
        init_db(path)

    with closing(sqlite3.connect(path)) as conn, conn:
        assert conn.execute(f"SELECT key FROM {table}").fetchall() == [("synthetic-legacy-key",)]
        assert conn.execute("SELECT name FROM sqlite_schema WHERE type = 'table'").fetchall() == [
            (table,)
        ]


def test_privacy_migration_scrubs_legacy_content_and_preserves_counters(tmp_path):
    path = str(tmp_path / "legacy.db")
    init_db(path)
    marker = "legacy sensitive input"
    with closing(sqlite3.connect(path)) as conn, conn:
        conn.execute("DELETE FROM schema_migrations WHERE name = 'phase2a_content_privacy'")
        conn.execute(
            """
            INSERT INTO semantic_cache
                (model, prompt_hash, prompt_text, embedding, response_json, prompt_tokens,
                 completion_tokens, created_at, expires_at)
            VALUES ('legacy', 'hash', ?, x'', ?, 2, 3, 100, 200)
        """,
            (marker, marker),
        )
        conn.execute(
            """
            INSERT INTO request_metrics
                (request_id, model, provider, latency_ms, cache_hit, prompt_tokens, completion_tokens,
                 cost_usd, cost_saved_usd, timestamp, prompt_snippet, response_snippet)
            VALUES ('legacy', ?, 'provider', 10, 0, 2, 3, 0.01, 0, 100, ?, ?)
        """,
            (marker, marker, marker),
        )
        conn.execute(
            "INSERT INTO audit_events (timestamp, event_type, subject, detail) VALUES (100, 'test', ?, ?)",
            (marker, marker),
        )
        conn.execute(
            "INSERT INTO guardrail_events (request_id, event_type, threat_detail, blocked, timestamp) VALUES ('legacy', 'test', ?, 1, 100)",
            (marker,),
        )
        conn.execute(
            """
            INSERT INTO shadow_evals
                (request_id, original_model, shadow_model, prompt, original_response, shadow_response,
                 judge_score, judge_reasoning, is_win, timestamp)
            VALUES ('legacy', 'first', 'second', ?, ?, ?, 9, ?, 1, 100)
        """,
            (marker,) * 4,
        )
        conn.execute("INSERT INTO daily_spend VALUES ('2026-01-01', 0.01, 1, 100)")

    init_db(path)
    principal = "key_" + "a" * 32
    record_audit_event(path, "auth.success", detail="virtual_key", principal_id=principal)
    init_db(path)
    with closing(sqlite3.connect(path)) as conn, conn:
        assert conn.execute("SELECT COUNT(*) FROM semantic_cache").fetchone() == (0,)
        assert conn.execute(
            "SELECT principal_id, prompt_tokens, completion_tokens FROM request_metrics"
        ).fetchone() == (None, 2, 3)
        assert conn.execute("SELECT spend_usd, request_count FROM daily_spend").fetchone() == (
            0.01,
            1,
        )
        assert conn.execute("SELECT judge_score, is_win FROM shadow_evals").fetchone() == (9, 1)
        assert conn.execute(
            "SELECT principal_id, detail FROM audit_events ORDER BY id DESC LIMIT 1"
        ).fetchone() == (principal, "virtual_key")
        assert marker not in "\n".join(conn.iterdump())
