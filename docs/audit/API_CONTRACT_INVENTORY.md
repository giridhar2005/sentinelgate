# Public API contract inventory

Date: 2026-12-12. This inventory was reconciled against the registered FastAPI
routes, `ROUTE_ROLES`, the router implementations and generated `/openapi.json`.
The OpenAPI endpoint is admin protected. Runtime auth accepts either the
configured administrator bearer or a tenant virtual key where the route role
allows it; `x-api-key` is an equivalent credential header. Tenant credentials
cannot invoke administrator routes. `public` means no credential is required.

## Route inventory

| Method and path | Access | Request contract | Success contract |
| --- | --- | --- | --- |
| `GET /health`, `/livez`, `/health/live`, `/readyz`, `/health/ready` | public | none | Typed field-level health/readiness JSON; `/health/ready` documents both 200 and 503 bodies. |
| `GET /dashboard` | public | none | Static dashboard shell; contains no tenant data. |
| `GET /v1/models` | tenant | none | Typed OpenAI-style `{object: list, data: [...]}` model entries. |
| `POST /v1/chat/completions` | tenant | `ChatCompletionRequest`; OpenAI messages, model, token, tool, stream and hedge fields; cache/trace controls are headers. | Field-level OpenAI completion or chunk JSON schema; SSE media type and `[DONE]` terminal event documented. Provider extension fields remain allowed. |
| `POST /v1/embeddings` | tenant | `EmbeddingsRequest` (`model`, string or 1–128 strings in `input`). | Field-level embedding list, item, model-space and usage schema; invalid input 400, unavailable encoder 503. |
| `POST /v1/messages` | tenant | Anthropic Messages JSON; adapter validates protocol version, messages, tools, stream and supported fields. | Field-level Anthropic Messages JSON or named SSE events ending in `message_stop`; vendor-compatible extension fields remain allowed. |
| `POST /v1/mcp/inspect` | tenant | MCP JSON-RPC envelope; runtime validation rejects malformed requests. | Field-level JSON-RPC result/error envelope. |
| `GET /api/export/traces.jsonl`, `GET /api/export/traces.csv` | tenant | Optional `limit` 1–500. | Bounded `application/x-ndjson` lines with an explicit per-line schema or CSV string with ordered header; both remain scoped and prompt snippets are blank. |
| `GET /api/guardrails/audit`, `GET /api/audit/events` | tenant | Bounded pagination/filter query parameters in their router. | Typed scoped event lists; routine success events can be filtered, not deleted. Principal scope omits event IDs. |
| `GET /api/analytics/summary`, `/api/analytics/keys`, `/api/analytics/models`, `/api/analytics/latency`, `/api/analytics/budget` | tenant for summary/models/latency/budget; admin for keys | Optional bounded time-window parameters where supported. | Typed summary, per-key/model rows, latency histogram/percentiles and budget exposure structures. Empty histories return empty/zero values. |
| `GET /v1/keys` | admin | none | Typed `{keys: [...]}` metadata; raw bearer keys are not returned. |
| `POST /v1/keys` | admin | `CreateKeyRequest`; name, budgets, rates, tier and optional known budget group. | Typed created-key response; secret shown on creation only; invalid group/limits 400. `Cache-Control: no-store`. |
| `DELETE /v1/keys/{key_val}` | admin | path key identifier. | Revocation status or 404. |
| `POST /v1/cache/warm` | admin | Up to 128 `CacheWarmItem` values. | Success and warmed count; malformed item/schema 422, too many items 400. |
| `GET /v1/evals/export` | admin | bounded `limit`, `after_id`, optional `through_id`. | Field-level `EvaluationExportResponse`; privacy-filtered, unverified legacy rows are counted, not exposed. |
| `GET /v1/providers/health` | admin | none | Per-provider configured breaker status, failure count and cooldown. This is breaker state, not an upstream live health probe. |
| `GET /api/dashboard/snapshot` | admin | none | One bounded snapshot containing typed metrics, summary, latency, models, spend, provider breaker state, audit and readiness. Its rendered fields are declared by `DashboardSnapshot`; diagnostic extensions remain allowed in nested payloads. Each poll still writes one durable auth success. |
| `GET /api/metrics`, `/metrics` | admin | none | JSON operational summary and Prometheus exposition, respectively. |
| `GET /api/chaos`, `POST /api/chaos` | admin | optional `ChaosConfigRequest` on POST. | Fault-injection control/status; local demonstration tooling only. |
| `POST /api/replay` | admin | `ReplayRequest`. | Mock/replay comparison and estimates; values are estimates, not settled provider charges. |
| `POST /api/benchmark/run` | admin | bounded benchmark request model in `routers/dashboard_api.py`. | Typed local benchmark summary and latency distribution. |
| `GET /api/traces/otel` | admin | `limit` 1–200. | Typed bounded OTLP spans envelope. Individual exported span attributes remain dynamic to the configured instrumentation. |
| `GET /api/analytics/keys`, `/api/analytics/budget` | admin | bounded query filters where supported. | Key and budget aggregates, restricted to admin. |
| `GET /api/tiers/catalog`, `/api/tiers/assignments` | admin | optional assignment query. | Tier catalog and assignment rows. |
| `POST /api/tiers/assign` | admin | tier assignment request model. | Assignment status; invalid key/tier is rejected. |
| `POST /v1/mcp/proxy` | admin | MCP JSON-RPC envelope and an administrator-approved destination selector. | Field-level JSON-RPC result/error envelope; bounded upstream response, unsafe destinations and forwarding deadline failures are rejected. |

`GET /`, `/docs`, `/redoc`, and `/openapi.json` are explicit admin-protected
routes but intentionally excluded from the public operation schema (`/` is a
redirect; docs and schema are administrative surfaces). Static `/assets/*`
serves only packaged frontend files and has no data API authorization role.

## Status and error contracts

FastAPI publishes request-schema/query-validation `422` responses. The app's
auth dependency returns `401` for missing/invalid credentials, `403` for a
tenant key at an admin boundary, `429` for auth/rate/budget rejection, and
`503` when auth configuration or bounded inference capacity is unavailable.
Gateway deadlines may return `504`; upstream protocol failures may return
`502`. The app-level auth/HTTP exception handler formats `/v1/*` exceptions,
including pre-handler authentication failures on `/v1/messages`, with the
OpenAI error envelope. Errors created after Anthropic adapter dispatch use the
Anthropic error envelope. Handlers that return explicit `JSONResponse` own
their additional validation statuses as described above. The exact dynamic response bodies remain defined in the
referenced router handlers; OpenAPI does not invent precise schemas for
heterogeneous raw JSON or streaming generators.

## OpenAPI corrections and regression coverage

The contract review found three generated-schema omissions: custom app-level
authentication was absent from OpenAPI; `/v1/messages` accepts a raw JSON body
and therefore had no generated request schema; and the two stream-capable
completion operations did not advertise `text/event-stream`. OpenAPI now
publishes bearer and `x-api-key` alternatives and route-role extensions,
documents the Anthropic request shape, and includes the JSON/SSE media types
and each protocol's terminal event. `tests/test_api_contract_openapi.py`
checks these contracts and visible route coverage. Existing route authorization,
validation and gateway tests remain the source of executable status and payload
behavior.

## Schema coverage and remaining work

On 2026-12-12, field-level OpenAPI response contracts were completed for
embeddings, chat completion and chunk JSON, Anthropic Messages, evaluation
exports and MCP JSON-RPC. Streaming remains documented as its actual SSE media
type with protocol terminal events; NDJSON documents each line's object schema,
and CSV correctly remains a text response with its ordered columns described.
Existing dynamic vendor extension fields remain permitted. The schemas do not
claim to close provider-specific extensions or turn SSE into a JSON response.
Regression tests check generated component properties, references and actual
MCP success behavior; the existing endpoint suites cover embeddings, Anthropic,
firewall and evaluation behavior. Authentication and transport-level errors
continue to use the app's shared exception behavior, so schemas are not
fabricated for error shapes the route does not own.
