"""
Tests: Tiered Rate-Limit Plans & Analytics API
"""

from __future__ import annotations

import sqlite3
import time

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from sentinelgate.core.database import init_db
from sentinelgate.routers.analytics import router
from sentinelgate.services.tiers import TIER_ORDER, TIERS, TierManager

# ---------------------------------------------------------------------------
# TierManager unit tests
# ---------------------------------------------------------------------------


@pytest.fixture
def tier_db(tmp_path):
    db = str(tmp_path / "test_tiers.db")
    init_db(db)
    return db


def test_tier_catalog_complete():
    """All four tiers exist with correct ordering."""
    assert set(TIERS) == {"FREE", "STARTER", "PRO", "ENTERPRISE"}
    assert TIER_ORDER == ["FREE", "STARTER", "PRO", "ENTERPRISE"]


def test_tier_limits_ascending():
    """Each tier's RPM/TPM/budgets are strictly higher than the previous."""
    for i in range(1, len(TIER_ORDER)):
        prev = TIERS[TIER_ORDER[i - 1]]
        curr = TIERS[TIER_ORDER[i]]
        assert curr.rpm > prev.rpm, f"{curr.name} RPM should exceed {prev.name}"
        assert curr.tpm > prev.tpm, f"{curr.name} TPM should exceed {prev.name}"
        assert curr.daily_budget_usd > prev.daily_budget_usd


def test_enterprise_has_all_features():
    ent = TIERS["ENTERPRISE"]
    assert ent.shadow_evals
    assert ent.audit_trail
    assert ent.prometheus
    assert ent.analytics


def test_free_has_no_advanced_features():
    free = TIERS["FREE"]
    assert not free.shadow_evals
    assert not free.audit_trail
    assert not free.prometheus
    assert not free.analytics


def test_assign_and_get_tier(tier_db):
    tm = TierManager(tier_db)
    result = tm.assign_tier("deadbeef1234", "PRO", assigned_by="test")
    assert result["tier"] == "PRO"
    tier = tm.get_tier("deadbeef1234")
    assert tier.name == "PRO"
    assert tier.rpm == TIERS["PRO"].rpm


def test_get_tier_defaults_to_free(tier_db):
    tm = TierManager(tier_db)
    tier = tm.get_tier("unknown-key-hash")
    assert tier.name == "FREE"


def test_upgrade_and_downgrade_tier(tier_db):
    tm = TierManager(tier_db)
    tm.assign_tier("key001", "STARTER")
    tm.assign_tier("key001", "ENTERPRISE", assigned_by="sales")
    tier = tm.get_tier("key001")
    assert tier.name == "ENTERPRISE"
    # Downgrade
    tm.assign_tier("key001", "PRO", assigned_by="admin", notes="plan_change")
    assert tm.get_tier("key001").name == "PRO"


def test_assign_invalid_tier_raises(tier_db):
    tm = TierManager(tier_db)
    with pytest.raises(ValueError, match="Unknown tier"):
        tm.assign_tier("key999", "ULTRA")


def test_list_tier_assignments(tier_db):
    tm = TierManager(tier_db)
    tm.assign_tier("hashA", "STARTER")
    tm.assign_tier("hashB", "ENTERPRISE")
    assignments = tm.list_tier_assignments()
    hashes = [a["key_hash"] for a in assignments]
    assert "hashA" in hashes
    assert "hashB" in hashes


def test_enforce_plan_allowed(tier_db):
    """With no prior requests, enforcement should allow."""
    tm = TierManager(tier_db)
    tm.assign_tier("newkey", "PRO")
    result = tm.enforce_plan_limits("newkey", estimated_tokens=100)
    assert result["allowed"] is True
    assert result["tier"] == "PRO"
    assert "X-SentinelGate-Plan" in result["headers"]


def test_enforce_plan_rpm_blocked(tier_db):
    """Simulate RPM exhaustion by filling the key_rate_limits bucket."""
    tm = TierManager(tier_db)
    tm.assign_tier("busykey", "FREE")  # FREE = 10 RPM
    minute = int(time.time() // 60)
    with sqlite3.connect(tier_db) as conn:
        conn.execute(
            "INSERT INTO key_rate_limits (key_hash, window_minute, request_count, token_count) VALUES (?,?,?,?)",
            ("busykey", minute, 10, 500),  # request_count == FREE rpm limit
        )
        conn.commit()
    result = tm.enforce_plan_limits("busykey", estimated_tokens=10)
    assert result["allowed"] is False
    assert "RPM limit reached" in result["reason"]


def test_enforce_plan_tpm_blocked(tier_db):
    """Simulate TPM exhaustion while RPM is still under limit."""
    tm = TierManager(tier_db)
    tm.assign_tier("tokenkey", "FREE")  # FREE = 10,000 TPM
    minute = int(time.time() // 60)
    with sqlite3.connect(tier_db) as conn:
        conn.execute(
            "INSERT INTO key_rate_limits (key_hash, window_minute, request_count, token_count) VALUES (?,?,?,?)",
            ("tokenkey", minute, 1, 9_900),
        )
        conn.commit()
    result = tm.enforce_plan_limits("tokenkey", estimated_tokens=200)
    assert result["allowed"] is False
    assert "TPM limit reached" in result["reason"]


def test_tier_catalog_serialisable():
    """catalog() must return JSON-serialisable dicts."""
    import json

    tm_cls = TierManager.__new__(TierManager)
    tm_cls.db_path = ":memory:"
    catalog = [__import__("dataclasses").asdict(t) for t in TIERS.values()]
    # Should not raise
    json.dumps(catalog)


# ---------------------------------------------------------------------------
# Analytics router smoke tests (via TestClient)
# ---------------------------------------------------------------------------


@pytest.fixture
def analytics_client(tier_db):
    """Minimal FastAPI app with analytics router mounted and real schema seeded."""
    now = time.time()
    minute = int(now // 60)
    today_key = time.strftime("%Y-%m-%d", time.gmtime(now))

    with sqlite3.connect(tier_db) as conn:
        conn.execute(
            """
            INSERT INTO virtual_keys (
                key_hash, key_prefix, name, daily_budget_usd, monthly_budget_usd,
                rate_limit_rpm, rate_limit_tpm, created_at, is_active
            ) VALUES (?,?,?,?,?,?,?,?,?)
            """,
            ("hash-app-1", "sg-live-te...", "test-app", 10.0, 300.0, 60, 60000, now - 600, 1),
        )
        conn.execute(
            "INSERT INTO key_rate_limits (key_hash, window_minute, request_count, token_count) VALUES (?,?,?,?)",
            ("hash-app-1", minute, 2, 800),
        )
        conn.executemany(
            """
            INSERT INTO request_metrics (
                request_id, model, provider, latency_ms, cache_hit,
                prompt_tokens, completion_tokens, cost_usd, cost_saved_usd, timestamp, status
            ) VALUES (?,?,?,?,?,?,?,?,?,?,?)
            """,
            [
                (
                    "req-1",
                    "gpt-4o-mini",
                    "openai",
                    85.0,
                    0,
                    200,
                    300,
                    0.001,
                    0.0,
                    now - 100,
                    "UPSTREAM",
                ),
                (
                    "req-2",
                    "gpt-4o-mini",
                    "openai",
                    45.0,
                    1,
                    100,
                    200,
                    0.0,
                    0.0005,
                    now - 200,
                    "CACHE_HIT",
                ),
                (
                    "req-3",
                    "claude-3-haiku",
                    "anthropic",
                    2200.0,
                    0,
                    0,
                    0,
                    0.0,
                    0.0,
                    now - 300,
                    "ERROR",
                ),
            ],
        )
        conn.execute(
            "INSERT INTO audit_events (timestamp, event_type, request_id, subject, action, outcome, detail) VALUES (?,?,?,?,?,?,?)",
            (now - 50, "security.block", "req-4", "hash-app-1", "guardrail", "denied", "pii"),
        )
        conn.execute(
            "INSERT INTO daily_spend (day_key, spend_usd, request_count, updated_at) VALUES (?,?,?,?)",
            (today_key, 0.001, 2, now),
        )
        conn.commit()

    app = FastAPI()
    app.include_router(router)
    app.state.db_path = tier_db

    return TestClient(app)


def test_analytics_summary(analytics_client):
    r = analytics_client.get("/api/analytics/summary")
    assert r.status_code == 200
    data = r.json()
    assert data["total_requests"] == 3
    assert data["cache_hits"] == 1
    assert data["errors"] == 1
    assert data["blocked_requests"] == 1
    assert data["active_keys"] == 1
    assert "cache_hit_rate_pct" in data


def test_analytics_summary_empty_db(tier_db):
    app = FastAPI()
    app.include_router(router)
    app.state.db_path = tier_db
    client = TestClient(app)
    r = client.get("/api/analytics/summary")
    assert r.status_code == 200
    data = r.json()
    assert data["total_requests"] == 0
    assert data["cache_hits"] == 0
    assert data["cache_hit_rate_pct"] == 0.0


def test_analytics_per_key(analytics_client):
    r = analytics_client.get("/api/analytics/keys?hours=24")
    assert r.status_code == 200
    keys = r.json()["keys"]
    assert len(keys) == 1
    assert keys[0]["key_prefix"] == "sg-live-te..."
    assert keys[0]["requests"] == 2
    assert keys[0]["tokens"] == 800


def test_analytics_per_model(analytics_client):
    r = analytics_client.get("/api/analytics/models")
    assert r.status_code == 200
    models = r.json()["models"]
    model_names = [m["model"] for m in models]
    assert "gpt-4o-mini" in model_names
    assert "claude-3-haiku" in model_names


def test_analytics_latency(analytics_client):
    r = analytics_client.get("/api/analytics/latency")
    assert r.status_code == 200
    data = r.json()
    assert data["sample_count"] == 3
    assert "p50_ms" in data
    assert "p99_ms" in data
    assert "histogram" in data


def test_analytics_budget(analytics_client):
    r = analytics_client.get("/api/analytics/budget")
    assert r.status_code == 200
    data = r.json()
    assert "today" in data
    assert "month" in data
    assert data["today"]["spend_usd"] == pytest.approx(0.001, rel=1e-4)
    assert len(data["active_key_budgets"]) == 1


def test_tiers_catalog_endpoint(analytics_client):
    r = analytics_client.get("/api/tiers/catalog")
    assert r.status_code == 200
    tiers = r.json()["tiers"]
    names = [t["name"] for t in tiers]
    assert "FREE" in names
    assert "ENTERPRISE" in names


def test_tiers_assignments_endpoint(analytics_client, tier_db):
    tm = TierManager(tier_db)
    tm.assign_tier("testhash123", "PRO")
    r = analytics_client.get("/api/tiers/assignments")
    assert r.status_code == 200
    assignments = r.json()["assignments"]
    assert any(a["key_hash"] == "testhash123" for a in assignments)


def test_assign_tier_endpoint(analytics_client):
    r = analytics_client.post(
        "/api/tiers/assign",
        json={"key_hash": "hash-app-1", "tier": "PRO", "notes": "upgraded"},
    )
    assert r.status_code == 200
    assert r.json()["tier"] == "PRO"


def test_assign_invalid_tier_endpoint(analytics_client):
    r = analytics_client.post(
        "/api/tiers/assign",
        json={"key_hash": "hash-app-1", "tier": "PLATINUM"},
    )
    assert r.status_code == 400
