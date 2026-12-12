from __future__ import annotations

import asyncio
import sqlite3
from contextlib import closing

import httpx
import pytest


def test_dashboard_and_metrics_endpoints(test_app):
    client, _ = test_app
    dash_resp = client.get("/dashboard")
    assert dash_resp.status_code == 200
    assert "SentinelGate" in dash_resp.text
    assert 'id="root"' in dash_resp.text

    metrics_resp = client.get("/api/metrics")
    assert metrics_resp.status_code == 200
    m_data = metrics_resp.json()
    assert "total_requests" in m_data
    assert "cache_hit_rate" in m_data
    assert "p50_latency_ms" in m_data
    assert isinstance(m_data["semantic_cache_enabled"], bool)
    assert isinstance(m_data["embedding_model_status"], str)


def test_dashboard_snapshot_is_admin_only_and_emits_one_auth_audit(test_app):
    client, app = test_app
    with closing(sqlite3.connect(app.state.db_path)) as conn:
        before = conn.execute(
            "SELECT COUNT(*) FROM audit_events WHERE event_type = 'auth.success'"
        ).fetchone()[0]

    response = client.get("/api/dashboard/snapshot")

    assert response.status_code == 200
    snapshot = response.json()
    assert set(
        ("metrics", "summary", "latency", "models", "spend", "providers", "audit", "readiness")
    ) <= set(snapshot)
    assert isinstance(snapshot["metrics"]["total_requests"], int)
    assert "auth.success" not in {event["event_type"] for event in snapshot["audit"]}
    with closing(sqlite3.connect(app.state.db_path)) as conn:
        after = conn.execute(
            "SELECT COUNT(*) FROM audit_events WHERE event_type = 'auth.success'"
        ).fetchone()[0]
    assert after - before == 1


@pytest.mark.anyio
async def test_concurrent_dashboard_polling_reduces_auth_audit_writes_without_billing(test_app):
    _, app = test_app
    old_fanout = (
        "/api/analytics/summary",
        "/api/analytics/models",
        "/api/analytics/latency",
        "/api/metrics",
        "/v1/providers/health",
        "/api/audit/events",
    )
    admin_headers = {"Authorization": "Bearer sg_test_q8Y3KX5g9uT6N4RpE2vL7bM0A1cF"}
    with closing(sqlite3.connect(app.state.db_path)) as conn:
        auth_before = conn.execute(
            "SELECT COUNT(*) FROM audit_events WHERE event_type = 'auth.success'"
        ).fetchone()[0]
        attempts_before = conn.execute("SELECT COUNT(*) FROM provider_attempts").fetchone()[0]

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:

        async def fetch(path: str):
            return await client.get(path, headers=admin_headers)

        legacy_responses = await asyncio.gather(
            *(fetch(path) for _ in range(5) for path in old_fanout)
        )
        snapshot_responses = await asyncio.gather(
            *(fetch("/api/dashboard/snapshot") for _ in range(5))
        )

    assert all(response.status_code == 200 for response in legacy_responses)
    assert all(response.status_code == 200 for response in snapshot_responses)
    with closing(sqlite3.connect(app.state.db_path)) as conn:
        auth_after = conn.execute(
            "SELECT COUNT(*) FROM audit_events WHERE event_type = 'auth.success'"
        ).fetchone()[0]
        attempts_after = conn.execute("SELECT COUNT(*) FROM provider_attempts").fetchone()[0]
    assert auth_after - auth_before == len(legacy_responses) + len(snapshot_responses)
    assert len(legacy_responses) == 6 * len(snapshot_responses)
    assert attempts_after == attempts_before


@pytest.mark.parametrize("limit", [-1, 0, 501])
@pytest.mark.parametrize("path", ["/api/export/traces.jsonl", "/api/export/traces.csv"])
def test_trace_exports_reject_unbounded_or_out_of_range_limits(test_app, limit, path):
    client, _ = test_app
    response = client.get(path, params={"limit": limit})
    assert response.status_code == 422


def test_golden_dataset_export(test_app):
    client, app = test_app
    evals = app.state.evals

    with closing(sqlite3.connect(evals.db_path)) as conn, conn:
        conn.execute(
            """
            INSERT INTO shadow_evals (
                request_id, original_model, shadow_model, prompt, original_response,
                shadow_response, judge_score, judge_reasoning, is_win, timestamp
            ) VALUES ('req-golden-1', 'gpt-4o', 'llama-3.1-8b', 'Explain Python GIL', 'GIL is...', 'Python GIL is...', 9, 'High parity', 1, 1000.0)
            """
        )

    resp = client.get("/v1/evals/export?limit=10")
    assert resp.status_code == 200
    assert resp.json()["dataset"] == []
    assert resp.json()["unverified_legacy_count"] == 1
    assert "Explain Python GIL" not in resp.text


def test_cache_warming_endpoint(test_app):
    client, app = test_app

    warm_resp = client.post(
        "/v1/cache/warm",
        json=[
            {
                "prompt": "What is SentinelGate?",
                "response": "SentinelGate is a zero-bloat OpenAI-compatible LLM Gateway.",
                "model": "gpt-4o-mini",
            }
        ],
    )
    assert warm_resp.status_code == 200
    assert warm_resp.json()["prewarmed_count"] == 1

    # Exact query should hit cache immediately
    q_resp = client.post(
        "/v1/chat/completions",
        json={
            "model": "gpt-4o-mini",
            "messages": [{"role": "user", "content": "What is SentinelGate?"}],
        },
    )
    assert q_resp.status_code == 200
    assert q_resp.headers.get("X-Cache") == "HIT"
    assert (
        "zero-bloat OpenAI-compatible LLM Gateway"
        in q_resp.json()["choices"][0]["message"]["content"]
    )


def test_export_traces_endpoints(test_app):
    client, app = test_app
    evals = app.state.evals

    with closing(sqlite3.connect(evals.db_path)) as conn, conn:
        conn.execute(
            """
            INSERT INTO request_metrics (
                request_id, model, provider, latency_ms, cache_hit, prompt_tokens,
                completion_tokens, cost_usd, cost_saved_usd, timestamp, ttft_ms,
                status, prompt_snippet, similarity_score, timing_breakdown, response_snippet
            ) VALUES ('req-exp-1', 'gpt-4o', 'openai', 45.2, 0, 10, 20, 0.0003, 0.0, 1000.0, 30.0,
                     'UPSTREAM', 'Test export prompt', 0.0, '{}', 'Test export answer')
            """
        )

    jsonl_resp = client.get("/api/export/traces.jsonl?limit=5")
    assert jsonl_resp.status_code == 200
    assert "application/x-ndjson" in jsonl_resp.headers["content-type"]
    assert "req-exp-1" in jsonl_resp.text
    assert "Test export prompt" not in jsonl_resp.text
    assert "Test export answer" not in jsonl_resp.text

    csv_resp = client.get("/api/export/traces.csv?limit=5")
    assert csv_resp.status_code == 200
    assert "text/csv" in csv_resp.headers["content-type"]
    assert "req-exp-1" in csv_resp.text
    assert "Test export prompt" not in csv_resp.text


def test_live_benchmark_and_otel_audit_endpoints(test_app):
    client, app = test_app

    # 1. Test live in-process benchmark execution
    bench_resp = client.post(
        "/api/benchmark/run",
        json={"concurrency": 5, "requests": 15, "test_type": "cache_hit"},
    )
    assert bench_resp.status_code == 200
    b_data = bench_resp.json()
    assert b_data["status"] == "success"
    assert b_data["total_requests"] == 15
    assert b_data["throughput_rps"] > 0
    assert "p50_ms" in b_data["latencies"]
    assert "process_rss_mb" in b_data

    # 2. Test guardrail audit logs endpoint
    evals = app.state.evals
    evals.log_guardrail_event(
        "req-test-audit", "TOOL_CALL_BLOCKED", "rm -rf / blocked", blocked=True
    )

    audit_resp = client.get("/api/guardrails/audit?limit=10")
    assert audit_resp.status_code == 200
    events = audit_resp.json()["events"]
    assert len(events) >= 1
    assert any(e["event_type"] == "TOOL_CALL_BLOCKED" for e in events)

    # 3. Test OTLP traces ring buffer endpoint
    otel_resp = client.get("/api/traces/otel?limit=10")
    assert otel_resp.status_code == 200
    assert "spans" in otel_resp.json()
