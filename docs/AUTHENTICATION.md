# Authentication and authorization

Start a normal gateway with a generated administrator credential. Generate one with
`python3 -c 'import secrets; print(secrets.token_urlsafe(32))'` and supply it through
`SENTINELGATE_ADMIN_TOKEN` or the deployment's secret manager via `server.admin_token`.
Use a random URL-safe token of at least 32 characters. Keep it out of committed
configuration and URLs. For SDK and agent traffic, issue a distinct virtual key per tenant.
The key creation response shows the bearer once. Key listings expose the opaque
`principal_id` for revocation at `DELETE /v1/keys/{principal_id}`.

## Replacing URL authentication

Send `Authorization: Bearer <credential>` or `x-api-key: <credential>`.
Replace old dashboard bookmarks containing `?token=` or `?key=` with the clean URL and
rotate credentials that appeared in URLs. Review proxy logs and browser history.
For the production dashboard, use a trusted operator-only reverse proxy that
authenticates the operator and attaches the administrator header server-side
to the dashboard and its API requests. Restrict direct gateway access behind the
proxy, replace incoming credential headers, and exclude credentials from logs.

For local demos, `sentinelgate --host 127.0.0.1 --demo` allows direct loopback
requests without a credential. SDKs that require one can send `demo` on that listener.
Keep demo mode off shared hosts and away from reverse proxies. Use production mode
and header authentication with live credentials.

## Route roles

| Role | Routes |
| --- | --- |
| Public | GET `/health`, `/health/live`, `/health/ready`, `/livez`, and `/readyz`. The static `/assets` mount serves only compiled UI files. |
| Virtual key or administrator | GET `/v1/models`. POST `/v1/chat/completions`, `/v1/messages`, `/v1/embeddings`, and `/v1/mcp/inspect`. The inspect route never forwards to an MCP upstream. |
| Administrator | Dashboard and API documentation, key lifecycle, tier management, cache warming, MCP forwarding, chaos, benchmarks, replay, provider health, Prometheus and global metrics, analytics and budget, audit and trace exports, shadow evaluation exports, and OTLP inspection. |

Missing or invalid credentials receive HTTP 401. A valid virtual key without the
required role receives HTTP 403. Unclassified application routes deny access.
