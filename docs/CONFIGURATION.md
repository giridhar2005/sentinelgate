# SentinelGate Configuration Reference

SentinelGate reads configuration from `config.yaml` at startup. If `config.yaml` is absent, it falls back to defaults defined in `config.example.yaml`.

Production startup requires a securely generated `SENTINELGATE_ADMIN_TOKEN`.
See [Authentication and authorization](AUTHENTICATION.md) for roles, credential
headers, and the database upgrade steps.

---

## 1. Example Configuration

```yaml
server:
  host: "0.0.0.0"
  port: 8000
  workers: 1
  log_level: "info"

cache:
  enabled: true
  similarity_threshold: 0.92
  ttl_seconds: 3600

budget:
  daily_limit_usd: 50.0
  alert_webhook_url: null

routing:
  hedge_delay_ms: 450
  auto_route_threshold: 30
  fallback_model: "llama-3.1-8b-instant"

guardrails:
  secret_action: "redact"  # "redact" or "block"
  block_shell_commands: true
  block_sql_mutations: true
  block_ssrf: true

providers:
  openai:
    base_url: "https://api.openai.com/v1"
    api_key: "${OPENAI_API_KEY}"
  groq:
    base_url: "https://api.groq.com/openai/v1"
    api_key: "${GROQ_API_KEY}"
```

---

## 2. Configuration Parameters

### `server`
- `host` (string): Bind interface (default: `"0.0.0.0"`).
- `port` (integer): Listening port (default: `8000`).
- `workers` (integer): Number of Uvicorn ASGI worker processes (default: `1`).
- `max_body_size_bytes` (integer): Maximum bytes received for one HTTP request body (default: 10 MiB).

### `mcp_destinations`

MCP runs in inspection mode by default. To enable forwarding for a specific
destination, configure its full HTTPS endpoint and a public unicast connection
IP known to serve the endpoint's TLS certificate.

```yaml
mcp_destinations:
  approved-tools:
    url: "https://tools.example.org/mcp"
    connect_ip: "<public IP approved by the operator>"
```

Send `X-MCP-Destination: approved-tools` on an administrator request to
`/v1/mcp/proxy`. The legacy `X-MCP-Target` header works with an exact configured
URL. A hostname-only allowlist cannot authorize forwarding. Connections use
the configured IP directly and verify TLS for the configured URL hostname.
Redirects, inherited proxy settings, and client credential forwarding are
disabled. The tenant route `/v1/mcp/inspect` always performs local inspection.

### `cache`
- `enabled` (boolean): Enables or disables the in-process response cache.
- `semantic_models` (list): Defaults to empty. Only specified `provider/model` entries may use the documented semantic request contract with pinned BGE.
- `similarity_threshold` (float): Minimum cosine similarity ($0.0$ to $1.0$) within the restricted semantic request contract (default: `0.92`). Similarity is only a retrieval gate and does not establish response correctness.
- `ttl_seconds` (integer): Time-to-live for cached responses in seconds (default: `3600` / 1 hour; maximum `86400`).
- `db_path` (string): SQLite metadata path. `SENTINELGATE_DB` overrides this setting. The gateway's response cache stays in worker memory.
- `embedding_model` is not a configurable setting. The gateway uses the pinned and verified `BAAI/bge-small-en-v1.5` ONNX contract; semantic reuse is off unless a provider/model is explicitly allowlisted.

### `budget`
- `daily_limit_usd` (float): Global ceiling on daily upstream provider expenditures across all tenants. When exceeded, the gateway responds with HTTP 429 budget exhaustion errors.
- `alert_webhook_url` (string, optional): HTTP webhook endpoint notified when spend crosses 80% and 100% of the daily limit.

Each virtual key has daily and monthly spending limits. Administrators can
group keys under additional shared limits by setting `budget_tenant` on
`POST /v1/keys` to a name defined in `budget.tenant_limits`. Billing groups
leave the individual keys' cache and reporting scopes separate.

```yaml
budget:
  daily_limit_usd: 50.0
  tenant_limits:
    example-team:
      daily_limit_usd: 12.0
      monthly_limit_usd: 200.0
```

All gateway workers must use the same SQLite database and budget configuration.
The gateway reserves estimated cost before each paid upstream attempt and
charges reported usage when available. The ledger charges the reserved
estimate when a dispatched attempt ends with unknown usage. Attempts rejected
before billing release their reservations. Unfinalized reservations survive
process restarts and count against their original UTC billing period.
The administrator budget report lists held reservations and the estimated
charges included in spend separately.

Configure the provider model's input and output prices in USD per million
tokens. The gateway denies attempts without a usable price. Its estimates
depend on provider tokenization, output limits, and accurate rates. Reported
usage can exceed an estimate and is recorded in full, reducing future
admission capacity. Historical aggregate spend remains part of the global
limit. Previous spend without a principal is unavailable to the per-key ledger.

### `routing`
- `hedge_delay_ms` (integer): Milliseconds to wait before speculatively dispatching a secondary request to a fast fallback provider (default: `450`).
- `auto_route_threshold` (integer): Prompt complexity threshold (0 to 100). Prompts scoring below this threshold are routed to lightweight, lower-cost models.
- `fallback_model` (string): Target model ID used for speculative hedging and provider failover.

### `guardrails`

Chat, embeddings, and replay use the configured secret policy. A request may
select a stricter `X-Secret-Action`. Weaker values use the operator policy.
OpenAI and Anthropic adapters accept text blocks and function tools. Binary
and remotely hosted media require a separate validated serving path. Streaming
responses are bounded and inspected before the gateway emits client events.
- `secret_action` (string): Action taken when API keys, tokens, or credentials are found in requests/responses (`"redact"` to replace with placeholders or `"block"` to reject with HTTP 400).
- `block_shell_commands` (boolean): Scans tool-call arguments for destructive shell commands (`rm -rf`, pipe-to-sh, reverse shells).
- `block_sql_mutations` (boolean): Scans tool-call arguments for destructive SQL statements (`DROP TABLE`, `TRUNCATE`, unconstrained deletions).
- `block_ssrf` (boolean): Inspects outbound tool call destinations and MCP proxy targets to reject RFC 1918 private IPs, link-local addresses, and loopbacks.

---

## 3. Virtual API Keys & Rate Limiting

SentinelGate implements token-bucket rate limiting stored directly in SQLite WAL:

- **RPM (Requests Per Minute):** Sliding window counter tracking active request frequency.
- **TPM (Tokens Per Minute):** Approximate token budget tracking.
- **Daily Spend Allocation:** Optional per-key spending limits in USD.

Virtual keys can be created using the CLI or through `/dashboard`:

```bash
sentinelgate create-key --name "agent-local" --rpm 60 --tpm 100000
```
