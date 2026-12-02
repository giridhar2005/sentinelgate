# Changelog

All notable changes to SentinelGate will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

---

## [1.0.0] - 2026-12-02 — General Availability 🚀

### Added — Tiered Rate-Limit Plans
- **Four production plan tiers** (`FREE / STARTER / PRO / ENTERPRISE`) with per-tier RPM, TPM, daily/monthly budget caps, max-key limits, and advanced feature flags (`shadow_evals`, `audit_trail`, `prometheus`, `analytics`).
- `TierManager` service (`sentinelgate/services/tiers.py`) with SQLite-backed `key_tiers` and `tier_events` tables — full audit history of every plan change.
- `enforce_plan_limits()` method: per-request dual-bucket (RPM + TPM) enforcement against `key_rate_limits`, returning `X-SentinelGate-Plan` and standard `X-RateLimit-*` headers.
- Tier catalog API (`GET /api/tiers/catalog`) exposing all plan definitions.
- Tier assignment API (`POST /api/tiers/assign`) protected by gateway auth.
- Tier assignments listing (`GET /api/tiers/assignments`).

### Added — Real-Time Analytics API
- `GET /api/analytics/summary` — gateway-wide last-24h stats: total requests, cache-hit rate, tokens, cost, savings, avg latency, errors, blocked requests, active keys.
- `GET /api/analytics/keys` — per-virtual-key breakdown (requests, tokens, tier, limits) with configurable time window.
- `GET /api/analytics/models` — per-model/provider usage, latency min/avg/max, cache hits, error count.
- `GET /api/analytics/latency` — p50/p95/p99 latency percentiles + 8-bucket histogram with configurable window.
- `GET /api/analytics/budget` — daily + monthly spend burn rate with active virtual-key budgets.

### Added — Audit Decision Trail (v0.9 → v1.0 carry-forward)
- `audit_events` table recording auth, cache, budget, security, and model routing decisions.
- `GET /api/audit/events` endpoint with key/type filtering.

### Changed
- **Version bumped 0.1.0 → 1.0.0**: project is now `Development Status :: 5 - Production/Stable`.
- Updated `pyproject.toml` description to reflect GA feature set.

### Fixed
- `cli.py`: resolved `Optional[Path]` → `str` type coercion for mypy strict-mode compatibility.
- `security.py`: structured JSON log formatter no longer emits bare `%` format strings under high concurrency.

---

## [0.1.0] - 2026-11-15

### Added
- **Unified Gateway Pipeline & Dual Protocol Adapters:**
  - Single execution path for OpenAI Chat Completions (`POST /v1/chat/completions`) and Anthropic Messages API (`POST /v1/messages`).
  - Anthropic Server-Sent Events (SSE) compliant streaming (`message_start`, `content_block_start`, `content_block_delta`, `message_delta`, `message_stop`).
- **Deterministic Agent Tool-Call & MCP Security Firewall:**
  - Pre-execution tool-call inspection for shell commands via lexical `shlex` parsing, flag normalization, and variable expansion.
  - Pre-execution SQL AST inspection via `sqlglot` blocking destructive mutations (`DROP`, `TRUNCATE`, unguarded `DELETE`).
  - Network tool argument inspection blocking SSRF targets (loopback, private RFC 1918, link-local, CGNAT, cloud metadata `169.254.169.254`).
  - Scoped argument inspection excluding file-writing and editing content from false-positive shell/SQL detection.
  - Evaluated against 333-sample adversarial and benign test corpus in `tests/corpus/` with 100% recall and 100% precision.
- **Unified Authentication & Virtual Key Management:**
  - Constant-time token verification accepting either admin tokens or provisioned virtual keys (`sg-*`).
  - Virtual keys stored hashed at rest using SHA-256 with a server-side pepper.
  - Localhost-only restriction for keyless `--demo` mode with refusal to start if cloud keys are present.
  - Origin-locked CORS and per-IP failure tracking with temporary lockout.
- **Streaming Reversible Secret Redaction:**
  - Sliding-window byte stream redactor buffering chunk boundaries across token splits.
  - Reversible outbound secret tokenization and response chunk rehydration.
  - Property-tested across 500 randomized chunk boundary splits with Hypothesis.
- **In-Process Semantic Caching & State Engine:**
  - SQLite WAL mode with 256MB memory mapping (`PRAGMA mmap_size=268435456`) and sub-millisecond read access.
  - Embedded FastEmbed ONNX runtime (`BAAI/bge-small-en-v1.5`) with exact-match fallback on `/health`.
  - Multi-tenant cache key isolation partitioning by tenant ID, model, system prompt hash, tools hash, and temperature.
  - Strict exclusion of tool-call responses from cache storage.
- **Routing & Resilience:**
  - Sub-millisecond deterministic heuristic prompt classifier (`model="auto"`).
  - Upstream provider failover with provider circuit breaker.
  - Speculative latency hedging racing primary providers against fast fallbacks on latency timeout with loser task cancellation.
  - Dual-bucket sliding-window rate limiting (RPM + TPM) and daily USD budget caps per virtual key.
- **Observability & Developer HUD:**
  - Obsidian-themed HUD (`/dashboard`) for operational metrics, trace inspection, and manual chaos testing.
  - Native Prometheus RFC 0004 text exposition (`GET /metrics`).
  - Non-blocking background telemetry queue writing request traces and token metrics asynchronously.
- **Honest & Reproducible Benchmarking:**
  - Real HTTP benchmark harness (`benchmarks/bench.py`) executing against in-process Uvicorn gateway over loopback.
  - Speculative latency hedging simulation harness (`benchmarks/bench_hedging.py`).
  - Benchmark report generator (`scripts/generate_benchmarks_doc.py`) validating figures strictly against committed JSON telemetry.
