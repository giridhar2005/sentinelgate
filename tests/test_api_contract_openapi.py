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
