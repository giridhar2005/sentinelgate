# Authentication and authorization

Start a normal gateway with a generated administrator credential. Generate one with
`python3 -c 'import secrets; print(secrets.token_urlsafe(32))'` and supply it through
`SENTINELGATE_ADMIN_TOKEN` or the deployment's secret manager via `server.admin_token`.
Use a random URL-safe token of at least 32 characters. Keep it out of committed
configuration and URLs. Compose passes through `SENTINELGATE_ADMIN_TOKEN` from
the host. Set the variable as a secret in Render or your production orchestrator.
For SDK and agent traffic, issue a distinct virtual key per tenant.
The key creation response shows the bearer once. Key listings expose the opaque
`principal_id` for revocation at `DELETE /v1/keys/{principal_id}`.

## Replacing URL authentication

Send `Authorization: Bearer <credential>` or `x-api-key: <credential>`.
Replace old dashboard bookmarks containing `?token=` or `?key=` with the clean URL and
rotate credentials that appeared in URLs. Review proxy logs and browser history.
The dashboard HTML shell is public and contains no account data. Dashboard data
and controls remain protected API routes. Enter the administrator token in the
dashboard's connection panel; the UI keeps it in memory for the current page
session and sends it in the `Authorization` header. Reloading the page clears it.
For a shared deployment, place the dashboard behind an operator-only reverse
proxy, restrict direct gateway access, replace incoming credential headers, and
exclude credentials from logs. Apply same-origin or CSRF protection before
allowing state-changing browser requests.

For local demos, `sentinelgate --host 127.0.0.1 --demo` allows direct loopback
requests without a credential. SDKs that require one can send `demo` on that listener.
Keep demo mode off shared hosts and away from reverse proxies. Use production mode
and header authentication with live credentials.

## Route roles

| Role | Routes |
| --- | --- |
| Public | GET `/health`, `/health/live`, `/health/ready`, `/livez`, `/readyz`, and `/dashboard` (static shell only). The static `/assets` mount serves only compiled UI files. |
| Virtual key or administrator | GET `/v1/models`. POST `/v1/chat/completions`, `/v1/messages`, `/v1/embeddings`, and `/v1/mcp/inspect`. The inspect route never forwards to an MCP upstream. |
| Virtual key for its own records, administrator across records | GET `/api/analytics/summary`, `/api/analytics/models`, `/api/analytics/latency`, `/api/audit/events`, `/api/guardrails/audit`, `/api/export/traces.csv`, and `/api/export/traces.jsonl`. The gateway derives this scope from authentication. |
| Administrator | Dashboard data and controls, API documentation, key lifecycle, tier management, cache warming, MCP forwarding, chaos, benchmarks, replay, provider health, Prometheus and global metrics, per-key analytics and global budget, shadow evaluation exports, and OTLP inspection. |

Missing or invalid credentials receive HTTP 401. A valid virtual key without the
required role receives HTTP 403. Unclassified application routes deny access.
The [method and path policy](../sentinelgate/core/security.py) lists each route.

## Upgrading an existing database

1. Stop old gateway workers. Configure the administrator token and take a
   restricted, consistent backup of the SQLite database before starting the new
   version. Treat old backups, log archives, and database or WAL copies as
   sensitive. Rotate credentials that appeared in URLs, logs, or cached content.
2. Start the new version against the same database. The startup transaction
   assigns a random principal ID to each existing hashed key and preserves key
   validity, rate limits, tier assignments, and numeric telemetry. Keep
   `SENTINELGATE_PEPPER` unchanged if it was configured before the upgrade.
   Unknown historical ownership stays visible to administrators only.
3. The transaction discards the old disk cache and removes historical content
   fields. Each worker starts with an empty in-memory cache. Trace and shadow
   exports retain their metadata but provide empty transcript fields. Treat
   old storage copies according to your retention and incident response policy.
4. Update key management clients to revoke by the listed principal ID. Each
   virtual key is a separate tenant. Reissued keys start with their own scope.

The oldest plaintext-key schema requires key reissuance in a new database.
Startup rejects that schema and keeps its tables intact. To roll back the
privacy migration, restore the restricted pre-upgrade backup in an isolated
environment.
