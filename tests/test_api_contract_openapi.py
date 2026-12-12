from __future__ import annotations

from sentinelgate.core.security import ROUTE_ROLES


def test_openapi_documents_authentication_for_every_registered_operation(test_app):
    client, _ = test_app
    response = client.get("/openapi.json")
    assert response.status_code == 200
    schema = response.json()
    assert schema["components"]["securitySchemes"] == {
        "BearerAuth": {"type": "http", "scheme": "bearer"},
        "ApiKeyAuth": {"type": "apiKey", "in": "header", "name": "x-api-key"},
    }

    for (method, path), role in ROUTE_ROLES.items():
        operation = schema["paths"].get(path, {}).get(method.lower())
        if operation is None:  # Intentionally excluded documentation and root routes.
            continue
        assert operation["x-sentinelgate-authentication"] == role
        if role == "public":
            assert operation["security"] == []
        else:
            assert operation["security"] == [{"BearerAuth": []}, {"ApiKeyAuth": []}]
            assert "401" in operation["responses"]
            if role == "admin":
                assert "403" in operation["responses"]


def test_openapi_documents_anthropic_body_and_both_streaming_contracts(test_app):
    client, _ = test_app
    schema = client.get("/openapi.json").json()
    messages = schema["paths"]["/v1/messages"]["post"]
    body = messages["requestBody"]
    assert body["required"] is True
    body_schema = body["content"]["application/json"]["schema"]
    assert "messages" in body_schema["required"]
    assert "messages" in body_schema["properties"]
    assert {
        "model",
        "messages",
        "max_tokens",
        "temperature",
        "stream",
        "tools",
        "system",
        "top_p",
        "top_k",
        "metadata",
        "stop_sequences",
        "tool_choice",
    } == set(body_schema["properties"])

    for path, event_contract in (
        ("/v1/chat/completions", "data: [DONE]"),
        ("/v1/messages", "message_stop"),
    ):
        operation = schema["paths"][path]["post"]
        assert "text/event-stream" in operation["responses"]["200"]["content"]
        assert event_contract in operation["x-streaming-contract"]


def test_openapi_covers_every_registered_visible_route(test_app):
    client, _ = test_app
    paths = client.get("/openapi.json").json()["paths"]
    documented_exclusions = {"GET /", "GET /docs", "GET /redoc", "GET /openapi.json"}
    uncovered = [
        f"{method} {path}"
        for method, path in ROUTE_ROLES
        if f"{method} {path}" not in documented_exclusions
        and (path not in paths or method.lower() not in paths[path])
    ]
    assert uncovered == []


def test_dashboard_snapshot_publishes_typed_response_and_keeps_admin_boundary(test_app):
    client, _ = test_app
    schema = client.get("/openapi.json").json()
    operation = schema["paths"]["/api/dashboard/snapshot"]["get"]
    response_schema = operation["responses"]["200"]["content"]["application/json"]["schema"]

    assert response_schema["$ref"].endswith("/DashboardSnapshot")
    snapshot = schema["components"]["schemas"]["DashboardSnapshot"]
    assert {
        "demo_mode",
        "cache_enabled",
        "semantic_cache_enabled",
        "embedding_model_status",
        "similarity_threshold",
        "metrics",
        "summary",
        "latency",
        "models",
        "spend",
        "providers",
        "audit",
        "readiness",
    } <= set(snapshot["properties"])
    assert operation["x-sentinelgate-authentication"] == "admin"
    assert operation["security"] == [{"BearerAuth": []}, {"ApiKeyAuth": []}]


def test_health_routes_publish_field_level_json_schemas_and_match_live_payloads(test_app):
    client, _ = test_app
    schema = client.get("/openapi.json").json()
    expected = {
        "/health": (
            "HealthResponse",
            {"status", "service", "version", "embedding_model_status", "timestamp"},
        ),
        "/health/live": ("LivenessResponse", {"status", "service", "timestamp"}),
        "/health/ready": ("ReadinessResponse", {"status", "subsystems", "timestamp"}),
        "/livez": ("LivenessResponse", {"status", "service", "timestamp"}),
        "/readyz": ("ReadinessResponse", {"status", "subsystems", "timestamp"}),
    }
    for path, (schema_name, fields) in expected.items():
        response_schema = schema["paths"][path]["get"]["responses"]["200"]["content"][
            "application/json"
        ]["schema"]
        assert response_schema["$ref"].endswith(f"/{schema_name}")
        assert set(schema["components"]["schemas"][schema_name]["properties"]) == fields
        response = client.get(path)
        assert response.status_code == 200
        assert set(response.json()) == fields

    readiness = schema["paths"]["/health/ready"]["get"]["responses"]["503"]["content"][
        "application/json"
    ]["schema"]
    assert readiness["$ref"].endswith("/ReadinessResponse")


def test_dashboard_observability_routes_publish_and_validate_json_response_schemas(test_app):
    client, _ = test_app
    schema = client.get("/openapi.json").json()
    routes = {
        ("/api/benchmark/run", "post"): (
            "BenchmarkResponse",
            {
                "status",
                "test_type",
                "total_requests",
                "concurrency",
                "duration_seconds",
                "throughput_rps",
                "latencies",
                "process_rss_mb",
            },
        ),
        ("/api/guardrails/audit", "get"): ("GuardrailAuditResponse", {"events"}),
        ("/api/audit/events", "get"): ("AuditEventsResponse", {"events"}),
        ("/api/traces/otel", "get"): ("OTelSpansResponse", {"spans"}),
    }
    for (path, method), (schema_name, fields) in routes.items():
        body = schema["paths"][path][method]["responses"]["200"]["content"]["application/json"][
            "schema"
        ]
        assert body["$ref"].endswith(f"/{schema_name}")
        assert set(schema["components"]["schemas"][schema_name]["properties"]) == fields

    benchmark = client.post(
        "/api/benchmark/run",
        json={"concurrency": 2, "requests": 5, "test_type": "cache_hit"},
    )
    assert benchmark.status_code == 200
    assert set(benchmark.json()) == {
        "status",
        "test_type",
        "total_requests",
        "concurrency",
        "duration_seconds",
        "throughput_rps",
        "latencies",
        "process_rss_mb",
    }
    assert set(benchmark.json()["latencies"]) == {
        "p50_ms",
        "p90_ms",
        "p95_ms",
        "p99_ms",
        "avg_ms",
        "min_ms",
        "max_ms",
    }
    for path, key in (
        ("/api/guardrails/audit", "events"),
        ("/api/audit/events", "events"),
        ("/api/traces/otel", "spans"),
    ):
        response = client.get(path)
        assert response.status_code == 200
        assert set(response.json()) == {key}


def test_dashboard_metrics_controls_and_replay_publish_field_level_schemas(test_app):
    client, _ = test_app
    schema = client.get("/openapi.json").json()
    contracts = {
        ("/api/metrics", "get"): "_DashboardMetrics",
        ("/v1/providers/health", "get"): "_ProvidersHealthResponse",
        ("/api/chaos", "get"): "_ChaosStatus",
        ("/api/chaos", "post"): "_ChaosUpdateResponse",
        ("/api/replay", "post"): "_ReplayResponse",
    }
    for (path, method), model in contracts.items():
        response = schema["paths"][path][method]["responses"]["200"]["content"]["application/json"][
            "schema"
        ]
        assert response["$ref"].endswith(f"/{model}")
        assert schema["components"]["schemas"][model]["properties"]

    metrics = client.get("/api/metrics")
    assert metrics.status_code == 200
    assert {"budget", "providers", "chaos", "hedging"} <= set(metrics.json())
    provider_state = client.get("/v1/providers/health")
    assert provider_state.status_code == 200
    assert set(provider_state.json()) == {"providers"}
    chaos = client.get("/api/chaos")
    assert chaos.status_code == 200
    assert set(chaos.json()) == {"enabled", "target_provider", "status_code"}


def test_analytics_and_tier_json_routes_publish_explicit_field_schemas(test_app):
    client, _ = test_app
    schema = client.get("/openapi.json").json()
    contracts = {
        ("/api/analytics/summary", "get"): "AnalyticsSummaryResponse",
        ("/api/analytics/keys", "get"): "KeyAnalyticsResponse",
        ("/api/analytics/models", "get"): "ModelAnalyticsResponse",
        ("/api/analytics/latency", "get"): "LatencyAnalyticsResponse",
        ("/api/analytics/budget", "get"): "BudgetAnalyticsResponse",
        ("/api/tiers/catalog", "get"): "TierCatalogResponse",
        ("/api/tiers/assignments", "get"): "TierAssignmentsResponse",
        ("/api/tiers/assign", "post"): "TierAssignResponse",
    }
    for (path, method), model in contracts.items():
        operation = schema["paths"][path][method]
        response = operation["responses"]["200"]["content"]["application/json"]["schema"]
        assert response["$ref"].endswith(f"/{model}")
        assert schema["components"]["schemas"][model]["properties"]

    for path in (
        "/api/analytics/summary",
        "/api/analytics/keys",
        "/api/analytics/models",
        "/api/analytics/latency",
        "/api/analytics/budget",
        "/api/tiers/catalog",
        "/api/tiers/assignments",
    ):
        response = client.get(path)
        assert response.status_code == 200, (path, response.text)
        assert isinstance(response.json(), dict)


def test_openai_model_and_virtual_key_json_responses_have_field_schemas(test_app):
    client, _ = test_app
    schema = client.get("/openapi.json").json()
    contracts = {
        ("/v1/models", "get"): "ModelListResponse",
        ("/v1/keys", "get"): "VirtualKeyListResponse",
        ("/v1/keys", "post"): "KeyCreateResponse",
        ("/v1/keys/{key_val}", "delete"): "KeyRevocationResponse",
        ("/v1/cache/warm", "post"): "CacheWarmResponse",
    }
    for (path, method), model in contracts.items():
        response = schema["paths"][path][method]["responses"]["200"]["content"]["application/json"][
            "schema"
        ]
        assert response["$ref"].endswith(f"/{model}")
        assert schema["components"]["schemas"][model]["properties"]

    models = client.get("/v1/models")
    assert models.status_code == 200
    assert models.json()["object"] == "list"
    assert all(
        set(item) == {"id", "object", "created", "owned_by", "permission", "root", "parent"}
        for item in models.json()["data"]
    )

    issued = client.post("/v1/keys", json={"name": "schema-contract"})
    assert issued.status_code == 200
    assert issued.headers["cache-control"] == "no-store"
    assert set(issued.json()) == {
        "key",
        "key_hash",
        "principal_id",
        "key_prefix",
        "name",
        "tier",
        "daily_budget_usd",
        "monthly_budget_usd",
        "budget_tenant",
        "rate_limit_rpm",
        "rate_limit_tpm",
        "created_at",
    }
    listed = client.get("/v1/keys")
    assert listed.status_code == 200
    assert all("key" not in item for item in listed.json()["keys"])
