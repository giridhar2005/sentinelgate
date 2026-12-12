"""Regression tests for the research-only runtime histogram export."""

import json
import sqlite3

import pytest

from benchmarks.gateway_soak import (
    accounting_evidence,
    accounting_invariants_pass,
    ledger_snapshot,
    one_probe_per_provider,
)
from benchmarks.phase6b_trace import (
    TRACE_ID,
    CorrelatedASGI,
    ProfiledLock,
    TimedASGILayer,
    TraceCollector,
)
from benchmarks.runtime_lab import (
    CONTENTION_BUDGET_USD,
    DEFAULT_BENCHMARK_BUDGET_USD,
    budget_limit_for_workload,
    cache_bypass_requested,
    semantic_unique_prompt,
    stage_delta,
    stage_snapshot,
)
from sentinelgate.core.database import init_db
from sentinelgate.core.runtime_metrics import RuntimeMetrics, Stage


def test_stage_delta_exports_overflow_as_standard_json_null() -> None:
    metrics = RuntimeMetrics()
    before = stage_snapshot(metrics)
    metrics.observe(Stage.COMPLETION, 91.0)

    row = stage_delta(before, stage_snapshot(metrics))[Stage.COMPLETION]

    assert row["count"] == 1
    assert row["p99_upper_bound_ms"] is None
    assert json.loads(json.dumps(row, allow_nan=False))["p99_upper_bound_ms"] is None


def test_correlated_asgi_trace_records_boundaries_without_payloads() -> None:
    traces = TraceCollector()
    traces.register("fixture-1")
    traces.mark("client_dispatch_ns", "fixture-1")

    async def endpoint(scope, receive, send):
        message = await receive()
        assert message["body"] == b"private fixture body"
        await send({"type": "http.response.start", "status": 200, "headers": []})
        await send({"type": "http.response.body", "body": b"private fixture response"})

    async def receive():
        return {"type": "http.request", "body": b"private fixture body", "more_body": False}

    sent = []

    async def send(message):
        sent.append(message)

    app = CorrelatedASGI(TimedASGILayer(endpoint, "fixture", traces), traces)
    scope = {
        "type": "http",
        "method": "POST",
        "path": "/fixture",
        "headers": [(b"x-phase6-trace-id", b"fixture-1")],
    }
    import asyncio

    asyncio.run(app(scope, receive, send))
    traces.mark("client_response_ns", "fixture-1")
    record = traces.export(["fixture-1"])[0]

    assert [message["status"] for message in sent if message["type"] == "http.response.start"] == [
        200
    ]
    assert "server_ingress_ns" in record["events_ms_from_dispatch"]
    assert "request_body_complete_ns" in record["events_ms_from_dispatch"]
    assert "response_body_complete_ns" in record["events_ms_from_dispatch"]
    assert [span["name"] for span in record["spans_ms"]] == ["middleware:fixture"]
    assert "private fixture" not in repr(record)


def test_profiled_lock_records_wait_after_releasing_the_wrapped_lock() -> None:
    import threading

    traces = TraceCollector()
    traces.register("lock-1")
    token = TRACE_ID.set("lock-1")
    try:
        with ProfiledLock(threading.Lock(), "fixture", traces):
            pass
    finally:
        TRACE_ID.reset(token)

    record = traces.export(["lock-1"])[0]
    lock_spans = [span for span in record["spans_ms"] if span["name"] == "lock_wait:fixture"]
    assert len(lock_spans) == 1
    assert lock_spans[0]["duration_ms"] >= 0


def test_benchmark_cache_classification_uses_only_explicit_bypass_headers() -> None:
    assert not cache_bypass_requested({"X-Phase6-Trace-ID": "trace-1"})
    assert not cache_bypass_requested({"Authorization": "Bearer synthetic-token"})
    assert cache_bypass_requested({"X-No-Cache": "true"})
    assert cache_bypass_requested({"Cache-Control": "private, no-store"})
    assert cache_bypass_requested({"Cache-Control": "max-age=0"})
    assert cache_bypass_requested({"Cache-Control": "private, max-age=3600"})


def test_semantic_unique_workload_uses_unique_fully_scoped_request_keys() -> None:
    principal = "benchmark-principal"
    model = "mock-model"
    identities = {
        (principal, model, 0.0, semantic_unique_prompt(sequence)) for sequence in range(512)
    }

    assert len(identities) == 512
    assert semantic_unique_prompt(9) != semantic_unique_prompt(9 + 68)
    with pytest.raises(ValueError):
        semantic_unique_prompt(-1)


def test_budget_contention_limit_isolated_from_other_benchmark_cells() -> None:
    assert budget_limit_for_workload("accounting_budget_contention") == CONTENTION_BUDGET_USD
    assert budget_limit_for_workload("accounting_unique") == DEFAULT_BENCHMARK_BUDGET_USD
    assert budget_limit_for_workload("exact_hit") == DEFAULT_BENCHMARK_BUDGET_USD


def test_qualification_ledger_snapshot_counts_only_unresolved_reservations(tmp_path) -> None:
    database = tmp_path / "qualification.sqlite"
    init_db(str(database))
    with sqlite3.connect(database) as connection:
        connection.executemany(
            """
            INSERT INTO provider_attempts
              (attempt_id, request_id, principal_id, tenant_id, day_key, provider,
               model, reserved_ns, charged_ns, state, created_at, finalized_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            [
                (
                    "settled-1",
                    "request-1",
                    "principal-1",
                    "tenant-1",
                    "2026-12-12",
                    "mock",
                    "mock-model",
                    5,
                    5,
                    "settled",
                    1.0,
                    2.0,
                ),
                (
                    "reserved-1",
                    "request-2",
                    "principal-2",
                    "tenant-2",
                    "2026-12-12",
                    "mock",
                    "mock-model",
                    5,
                    0,
                    "reserved",
                    1.0,
                    None,
                ),
                (
                    "uncertain-1",
                    "request-3",
                    "principal-3",
                    "tenant-3",
                    "2026-12-12",
                    "mock",
                    "mock-model",
                    5,
                    0,
                    "uncertain",
                    1.0,
                    2.0,
                ),
                (
                    "released-1",
                    "request-4",
                    "principal-4",
                    "tenant-4",
                    "2026-12-12",
                    "mock",
                    "mock-model",
                    5,
                    0,
                    "released",
                    1.0,
                    2.0,
                ),
            ],
        )

    assert ledger_snapshot(database) == {
        "attempts": 4,
        "unresolved": 1,
        "duplicate_attempt_ids": 0,
    }


def test_qualification_probe_invariant_is_scoped_per_provider() -> None:
    assert one_probe_per_provider([("openai", 1.0), ("groq", 1.1)])
    assert not one_probe_per_provider([("openai", 1.0), ("openai", 1.2)])
    assert not one_probe_per_provider([])


def test_accounting_evidence_keeps_failing_reconciliation_counts() -> None:
    evidence = accounting_evidence(
        {"attempts": 7, "unresolved": 0, "duplicate_attempt_ids": 0},
        {"attempts": 18, "unresolved": 2, "duplicate_attempt_ids": 1},
        upstream_call_delta=10,
        unauthorized_probe={"status": 401, "upstream_call_delta": 0, "ledger_attempt_delta": 0},
    )

    assert evidence == {
        "attempt_delta": 11,
        "upstream_call_delta": 10,
        "unresolved_attempts": 2,
        "duplicate_attempt_ids": 1,
        "provider_attempt_delta_matches_mock_calls": False,
        "all_attempts_finalized": False,
        "unique_attempt_ids": False,
        "unauthorized_probe": {
            "status": 401,
            "upstream_call_delta": 0,
            "ledger_attempt_delta": 0,
        },
    }
    assert not accounting_invariants_pass(evidence)


def test_accounting_diagnostics_do_not_change_boolean_acceptance_gate() -> None:
    evidence = accounting_evidence(
        {"attempts": 7, "unresolved": 0, "duplicate_attempt_ids": 0},
        {"attempts": 17, "unresolved": 0, "duplicate_attempt_ids": 0},
        upstream_call_delta=10,
        unauthorized_probe={"status": 401, "upstream_call_delta": 0, "ledger_attempt_delta": 0},
    )

    assert accounting_invariants_pass(evidence)
    assert evidence["attempt_delta"] == 10
