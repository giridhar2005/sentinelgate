# Phase X-R defensive runtime verification

## Confirmed findings

| ID | Severity | Root cause | Correction |
|---|---|---|---|
| XR-06 | P1 availability/accounting | A second cancellation reached an unshielded admission/settlement await. The SQLite thread could finish after its task wrapper was cancelled. In the pre-dispatch case this left a reserved attempt with no transport call. | Drain the shielded transaction task through repeated caller cancellations, then propagate cancellation. Release an admitted reservation before any provider dispatch. Settlement remains idempotent and uses the original charge. |
| XR-07 | P2 availability | The configured MCP forward used a per-operation HTTPX timeout and a byte cap. Neither bounded elapsed wall time for the complete upstream response. | Add a 30-second absolute deadline across the HTTPS response lifecycle. Preserve the pinned destination, TLS name, body/encoding limits, no redirects, no ambient proxy and the existing 502 error contract. |
| XR-08 | P2 image privacy | The newer pinned Linux ONNX SDK attempted device-ID persistence during startup on a restricted image. | Set the documented process-lifetime SDK opt-out before import in the image. Restricted startup confirmed the warning was gone and the verified model remained available. See the [container run](PHASE_XR_CONTAINER.md). |

Focused test-only runs before the source corrections reproduced `reserved` instead of `released`, a skipped completion marker after durable settlement, and 200 instead of the deadline response from a configured mocked MCP server. The tests use disposable SQLite and in-process mocked HTTP. After correction, the exact commands passed within the 36-test focused run.

```bash
HF_HUB_OFFLINE=1 .venv/bin/python -m pytest -q tests/test_atomic_accounting.py -k repeated_cancellation
HF_HUB_OFFLINE=1 .venv/bin/python -m pytest -q tests/test_request_boundaries.py -k forward_deadline
HF_HUB_OFFLINE=1 .venv/bin/python -m pytest -q tests/test_atomic_accounting.py tests/test_request_boundaries.py
```

The check keeps `BEGIN IMMEDIATE`, existing accounting and quota semantics, documented per-attempt billing, and existing handling of uncertain provider charges. A caller cancellation does not terminate a native SQLite call already running in a thread. Draining retains the prior single-cancellation behavior under a repeated cancellation. MCP deadline cleanup is verified by the mock response's `aclose` callback.

## Reviewed invariants

- Authorization defaults deny by method and route role. Administrative MCP forwarding is separate from tenant inspection. Tenant-scoped reporting, authentication before cache access, redacted configuration errors and checked cache identity continue to rely on the existing regressions.
- Request-body byte reservations span downstream replay and are released on errors, cancellation and disconnect. The worker cap, cache close semantics and admission lock remain as documented. Large-object behavior retains the 6D early buffer release.
- Streams require normalized bounded events before delivery and preserve mixed tool/message validation, secret redaction and cancellation behavior. No new streaming path was introduced.
- Global/key/tenant reservation, rollback, attempt settlement, retry visibility and cancellation are verified on disposable data. External provider billing and production traffic remain separate acceptance work.
