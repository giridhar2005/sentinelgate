# SentinelGate

SentinelGate is a Python gateway for OpenAI-compatible chat traffic and Anthropic
Messages clients. It combines provider routing, request controls, exact and
optional semantic caching, SQLite-backed usage accounting, and an operator
dashboard in a single-host service.

The default routing path is deterministic. Learned routing and learned response
reuse are research topics and are not enabled as production decisions. SentinelGate
is not a distributed control plane or a multi-region billing system.

## Quick start

Use Python 3.11–3.13 and the committed `uv.lock`. From a clone with `uv` already
available:

```sh
uv sync --locked --extra dev
uv run sentinelgate --help
```

To run the loopback-only keyless development mode:

```sh
uv run sentinelgate --host 127.0.0.1 --port 8000 --demo
```

Open [http://127.0.0.1:8000/dashboard](http://127.0.0.1:8000/dashboard). Demo
mode disables gateway credential checks and refuses configured real provider
keys. It does not create a mock model provider or guarantee that a chat request
can be completed offline. Do not expose this mode beyond loopback. The dashboard
shows actual instance telemetry and provides an administrator-token form for
normal deployments; the token is held in browser memory only.

For a configured deployment, set a strong `SENTINELGATE_ADMIN_TOKEN`, configure
provider credentials through the environment or a secret manager, and start in
normal mode. See [configuration](docs/CONFIGURATION.md),
[authentication](docs/AUTHENTICATION.md), and
[integration examples](docs/INTEGRATIONS.md). Keep administrator credentials for
operators; issue scoped virtual keys to applications.

Example authenticated request:

```sh
export SENTINELGATE_CLIENT_KEY='your-issued-virtual-key'
curl http://127.0.0.1:8000/v1/chat/completions \
  -H "Authorization: Bearer $SENTINELGATE_CLIENT_KEY" \
  -H 'Content-Type: application/json' \
  -d '{"model":"gpt-4o-mini","messages":[{"role":"user","content":"Hello"}]}'
```

The selected model must be configured for an available provider. This request
can incur upstream charges under that provider's pricing.

## What the gateway does

- **Compatible request surfaces:** OpenAI-style chat completions, embeddings,
  and Anthropic Messages, subject to the configured providers and route support.
- **Deterministic routing:** explicit model selection and configured fallback
  behavior. Experimental learned routing remains disabled.
- **Cache:** exact reuse and opt-in, model-scoped semantic matching. Cache
  eligibility and response validity are separate concerns; semantic cache
  behavior remains subject to the current configuration and release gates.
- **Request controls:** authentication, per-principal limits, budget reservation
  and settlement, secret handling, and configured tool/MCP destination checks.
- **Persistence and telemetry:** SQLite WAL state and request metadata. The
  dashboard displays measured instance values; cost and avoided-cost values are
  derived from configured pricing and usage records.
- **Streaming:** supported upstream response streaming with configured response
  safeguards. Consult the API schema and integration guide for endpoint details.

## Architecture

```mermaid
flowchart LR
    Client[Application with virtual key] --> API[FastAPI routes]
    API --> Auth[Authentication and principal scope]
    Auth --> Policy[Validation, guardrails and budget reservation]
    Policy --> Cache[Exact / configured semantic cache]
    Cache --> Route[Deterministic provider routing]
    Route --> Upstream[Configured upstream provider]
    Upstream --> Settle[Usage settlement and SQLite WAL]
    Settle --> Telemetry[Scoped metrics and audit metadata]
    Telemetry --> UI[Operator dashboard]
```

Authentication determines the principal scope used for authorization, reporting,
rate limits, and budget controls. Cache hits and provider requests pass through
the request policy and accounting pipeline; persistence behavior and failure
semantics are described in the source and audit reports. The application is
designed for a single-host deployment with one configured SQLite database.

## Dashboard and security model

The `/dashboard` route serves a static UI shell. Its data and key-management
requests use protected APIs. In normal mode, enter an administrator token in the
connection panel; it remains in memory for the current page session and is not
written to browser storage. Use TLS and an operator-only network boundary for
remote administration. Client applications should use individual virtual keys.

The dashboard avoids rendering prompt and response content. Reporting APIs
derive scope from the authenticated principal rather than a caller-supplied
tenant identifier. See [authentication and migration](docs/AUTHENTICATION.md)
for route roles and database upgrade behavior.

## Cache and routing

Exact cache matching and semantic matching are separate configured behaviors.
Semantic matching uses the installed local embedding path and model eligibility
configuration. A similarity score is a retrieval signal, not proof that a
cached response is valid for a new request. Learned cache correctness has not
passed its independent response-level acceptance requirements.

Production routing remains deterministic. The frozen routing candidate and
historical model results are preserved, but independent scientific validation
has not passed. Do not interpret historical research, shadow evaluations, or
local feasibility work as authorization to activate learned routing.

## Accounting

Budget enforcement uses reservation and settlement state around provider
attempts, with conservative handling when an outcome is uncertain. Usage costs
depend on configured provider prices and upstream usage data. The dashboard's
cost-avoided fields are estimates derived from those configured prices; they are
not a promise of realized savings. See the accounting implementation and
Phase 6 reliability evidence before selecting deployment limits.

## Research and performance evidence

Benchmark results are workload-specific and must be read with their concurrency,
measurement boundaries, platform, and uncertainty. The repository retains raw
artifacts and negative results in `docs/research/` and `benchmarks/`; start with
the [Phase 6E reliability report](docs/research/PHASE6E_RELIABILITY.md),
[Phase 6F comparison](docs/research/PHASE6F_COMPETITIVE.md), and
[final acceptance report](docs/audit/PHASE6EF_FINAL_ACCEPTANCE.md). Do not infer
general production capacity from local loopback or mock-provider measurements.

## Current limitations and release status

Phase 7 product work is independent of release acceptance. The current release
remains blocked by the items recorded in the latest acceptance report, including
HIGH container vulnerability findings on both architectures, missing native
architecture qualification, unresolved Phase 4C-R and Phase 5B independent
scientific evidence, owner-ratified production workload targets, and registry
trust/access requirements. This README does not claim those gates have passed.

The project is intended for single-host gateway deployments. Review the current
container, platform, provider, and research status before using it for production
traffic. The default router stays deterministic and learned features stay off.

## Development

Install the locked development environment and run the project checks:

```sh
uv sync --locked --extra dev
uv run pytest
uv run ruff check .
uv run ruff format --check .
```

The model-dependent ONNX checks require the separately provisioned pinned model
artifact; offline tests do not download it. Frontend development uses the
existing lockfile and scripts in `frontend/package.json`:

```sh
cd frontend
npm ci
npm run lint
npm run build
```

See [contribution guidance](CONTRIBUTING.md) and `AGENTS.md` for engineering
workflow and verification expectations. Keep experiments reproducible, preserve
negative findings, and do not weaken security, accounting, scientific, or
vulnerability acceptance criteria.
