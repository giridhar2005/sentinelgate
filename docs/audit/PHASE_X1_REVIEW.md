# Phase X.1 — Maximum Source, Architecture, and Correctness Audit

**Review checkpoint:** `af2ad47d83008436881712cda9b6b88f5ef0071b`
**Working branch:** `v2/foundation-audit`
**Review date:** 2026-12-12
**Status:** reviewed; two confirmed bounded-resource defects fixed; Phase 6E paused.

The source-by-source inventory is [PHASE_X1_INVENTORY.csv](PHASE_X1_INVENTORY.csv). It records 61 production Python modules, 79 research Python modules, 19 frontend source files, 61 test/fixture files, five CI workflows, ten deployment/monitoring files, and six configuration/dependency manifests. The review examined production modules by request/authentication, provider execution, accounting, storage, streaming, telemetry, and lifecycle boundaries. Historical research implementations and result artifacts were treated as immutable evidence; the signed-ridge candidate and frozen evaluation protocol were not edited.

## Checkpoint and preservation

- The starting tree was clean at `af2ad47d83008436881712cda9b6b88f5ef0071b` on `v2/foundation-audit`.
- `git fsck --full --strict --no-reflogs` reported no corrupt objects. It listed eight unreachable dangling blobs; they were left untouched.
- The frozen signed-ridge candidate SHA-256 remains `525f35c459993d72c3607007cf79be1675b07abcb054c2f0750e79a9dde4c621`.
- The frozen independent-evaluation protocol SHA-256 remains `ea36f3b6d48cfdd3a3bc073954af6445696ffe04b43f4d794f886cbf96d0422c`.
- All 23 existing checksum manifests and 173 entries were verified. No historical research output was rewritten.
- Phase 4C-R independent routing validation and Phase 5B response-validity training remain blocked. No provider was called and no model was trained or activated.

## Severity-ranked issue register

| ID | Severity / state | Location | Finding and affected invariant | Evidence, correction, and acceptance |
|---|---|---|---|---|
| X1-01 | **P1 fixed** | `sentinelgate/core/security.py:322` | Per-request body limits did not bound aggregate buffered bodies. The middleware reads complete bodies before application dispatch; the configured maximum could also exceed a defensible single-request bound. Unauthenticated and non-admission routes could create concurrent buffers. | Added a 64 MiB process-local aggregate payload-byte budget, HTTP 503 with `Retry-After` on temporary saturation, and a 64 MiB maximum configured single-request size. Capacity is held through downstream body replay and released in `finally`, including disconnect, oversize, cancellation, and downstream failure. Deterministic concurrent ASGI test verifies saturation and capacity recovery; byte-exact replay regression remains passing. The immutable replay copy can temporarily coexist with the accumulation buffer, so peak transient payload storage can approach twice the aggregate payload budget plus ASGI transport chunks. |
| X1-02 | **P2 fixed** | `sentinelgate/core/security.py:28` | The IP-auth-failure dictionary and each per-IP timestamp list were attacker-influenced and unbounded; accesses were not synchronized. High-cardinality failed-auth traffic could grow process memory. | Tracking now uses a lock-protected 4,096-entry LRU map, monotonic time, and at most ten timestamps per address. Existing ten-failure/60-second behavior is covered; new deterministic capacity and lockout regression passes. This is process-local best-effort throttling, not a substitute for edge rate limiting. |
| X1-03 | **P2 fixed** | `sentinelgate/core/config.py:64` | `EvalsConfig.sample_rate` accepted nonfinite and out-of-range values despite representing a probability. | Added finite `[0, 1]` validation and tests for negative, greater-than-one, NaN, and infinity. The value is passed into `EvalsManager`, but no serving caller reads it to sample live model evaluations; the setting does not enable an evaluation workflow (see X1-04). |
| X1-04 | **P2 open; documented** | `sentinelgate/core/config.py:46,56-64`, `sentinelgate/services/evals.py:20-24`, `sentinelgate/main.py:124`, `config.example.yaml`, `deploy/kubernetes/configmap.yaml`, `docs/CONFIGURATION.md` | Several retained settings imply behavior that is not implemented: `budget.enabled` does not disable enforcement; `evals.enabled` does not gate an evaluation workflow and `sample_rate` is not read by a serving caller; `guardrails.max_repair_attempts` does not run JSON repair. No automatic shadow-evaluation caller exists. | No execution behavior was changed: disabling budget enforcement could weaken financial invariants, and implementing live evaluation could create provider calls. Examples no longer advertise unsupported settings; reference documentation now states the compatibility-only behavior. A future change needs an explicit product decision and tests. |
| X1-05 | **P2 fixed in X.2** | `sentinelgate/core/telemetry_otlp.py` | `OTLPExporter.record_span` had no first-party call site. | X.2 added a privacy-minimal HTTP server span producer, bounded ring and export queue, one lifecycle-managed HTTP client/worker, endpoint validation, no redirects or ambient proxy, and cancellation-safe close. Tests cover sanitized spans, queue saturation and shutdown. External export is opt-in; without an endpoint spans remain local to the authorized admin endpoint. |
| X1-06 | **P3 fixed in X.2** | `frontend/package.json`, `frontend/eslint.config.js` | `npm run lint` invoked an absent tool. | X.2 added exact ESLint 10 / typescript-eslint / globals versions, flat config and CI lint gate. Real findings were fixed; `npm ci`, lint, TypeScript build, and npm audit pass. Frontend code continues to avoid raw HTML injection and browser storage of credentials. |
| X1-07 | **P3 fixed in X.2** | `sentinelgate/core/config.py` | Unknown/typoed configuration keys were ignored. | X.2 made config models reject extra keys, added redacted path/type diagnostics and retained documented compatibility fields. Corrected stale integration fixtures to current documented schema rather than adding undocumented aliases. Kubernetes ConfigMap parses under the strict schema. |
| X1-08 | **Scientific blocker** | `research/routing/confirmation_intake.py`, `research/routing/confirmation_eval.py`, frozen protocol | No suitable fresh independent paired routing cohort is available; the independent quality/cost promotion claim cannot be tested. | Frozen signed ridge, analytic mixture, and acceptance gates remain intact. Independent scoring is still prohibited until authorized compatible data and required ratification exist. |
| X1-09 | **Scientific blocker** | `research/semantic_cache/`, Phase 5 reports | No suitable response-level validity labels establish semantic cached-response correctness. Paraphrase datasets do not provide response reuse labels. | Learned semantic-cache training and activation remain blocked. Diagnostic synthetic fixtures remain identified as synthetic. |
| X1-10 | **P2 open; performance findings** | Phase 3D, 5D-R/5E-R, 6A–6D reports and `benchmarks/artifacts/` | Historical exact-hit, streaming, unique-request, concurrent-tail, and accounting-contention regressions are not established as one production defect. The evidence mixes synthetic loopback, ASGI, ONNX, SQLite and mock-provider boundaries; several paired results are noisy or workload-sensitive. | Phase 5E-R observed synthetic unique throughput `4,556 → 3,365 req/s` and p95 `5.323 → 6.555 ms` with single-flight; Phase 6D paired gateway results were mixed. Phase 6C measured high-concurrency SQLite `BEGIN IMMEDIATE`/transaction tail growth but could not separate busy-handler wait. Phase X.1 did not rerun the old harnesses; no causal attribution or speedup is claimed. Preserve the Phase 6 backlog and compare fixed, equivalent workloads before any optimization. |
| X4-01 | **P2 fixed (benchmark only)** | `benchmarks/runtime_lab.py`, `tests/test_runtime_lab_profile.py` | Selecting the budget-contention scenario applied its finite `$0.0039` budget to the shared app and ledger for every later workload cell, allowing unrelated synthetic requests to receive 429s. Gateway financial accounting was not implicated. | Reproduced the cross-workload fixture leak, scoped the low limit to only `accounting_budget_contention`, and archived a corrected 70-trial run. The new test verifies normal workload budgets remain nonbinding. Ordinary/mock multi-tenant/admission cells returned 200, explicit provider-failure cells 503, and cancellation cells 499. See [X.4 report](PHASE_X4_RUNTIME_CORRECTNESS.md). No production performance claim or optimization is made. |
| X4-02 | **P2 fixed (reporting provenance)** | `docs/audit/PHASE_X4_RUNTIME_CORRECTNESS.md`, `HANDOFF.md`, `benchmarks/artifacts/phasex4/runtime_workloads.json.gz` | The X.4 narrative called the benchmark host an M4 Pro although its artifact says `Mac14,2`; hardware inventory identifies an M2 MacBook Air with 8 GB. This misstates benchmark provenance but does not change timing samples. | Corrected the X.4 report and handoff to the artifact/system-profiler identity and recorded the discrepancy and limits in [X.5 closure report](PHASE_X5_PERFORMANCE_CLOSURE.md). The original artifact is unchanged. |

**Review severity conclusion:** no confirmed Critical or High defect remains in the reviewed source paths after the two resource fixes. This is a code-review conclusion, not a proof that unknown defects do not exist. The open items above are explicit; scientific blockers are not misclassified as software bugs.

## Architecture and security findings

- Auth routes deny unregistered method/path pairs; admin and tenant role checks are centralized. Dashboard/admin operations remain authenticated. Reporting queries use tenant scope for non-admins. MCP outbound connections use an operator-configured HTTPS URL, pinned public unicast IP, original Host/SNI, no redirects, and no inherited proxy or client authorization forwarding.
- Chat cache identity includes principal, resolved provider/model, protocol, normalized messages, generation parameters, guardrail policy, deployment endpoint/revision, and sandbox state. Recognized PII/secrets, streaming, tools, system context, bypass, hedging, and unsupported options bypass cache. Semantic lookup remains restricted; no new reuse behavior was enabled.
- Provider attempts reserve before transport; settlement is idempotent and cancellation is shielded through reservation/finalization. Existing `BEGIN IMMEDIATE`, durable reservations, retry charging, and tenant limits were not changed.
- Stream processing is bounded and validates normalized events before client commitment; tool calls are checked after complete argument assembly. The standalone sliding-window redactor module has no serving call site; the active path buffers and validates the bounded stream before response generation. Avoid describing that as incremental client streaming.
- Artifact loading is data-only and SHA-256 allowlisted; ONNX model files are revision-pinned and individually hashed. Candidate and evaluation protocol hashes are unchanged.
- The test configuration previously ignored all `DeprecationWarning`s. The blanket filter was removed and pytest-asyncio fixture loop scope is explicit. The full offline suite with warnings enabled produced no warnings. Targeted test output also showed no Starlette/httpx TestClient warning after the locked `httpx2` dev dependency.

## Performance evidence disposition

Historical measurements remain in their original reports and checksum manifests. Phase 6A–6D local workloads documented loopback/client residuals, benchmark classification errors later corrected, SQLite writer contention, and mixed paired performance. The client/server percentile residual is not attributed by subtracting independent percentiles. No source-level optimization was justified by these measurements in Phase X.1. Phase 6E remains paused.

## Verification

- Baseline at review start: `592 passed, 7 skipped, 2 deselected`, 89.18% coverage.
- Updated locked offline suite with warnings visible: `599 passed, 7 skipped, 2 deselected`, 89.20% coverage. The seven skips are optional SciPy (five tests) and scikit-learn (two tests) research tests. The two deselections are the model-integration tests, run separately below.
- Pinned ONNX integration: 2 passed, 1 skipped, 605 deselected, using the already provisioned revision and `HF_HUB_OFFLINE=1`.
- Ruff check and format passed for `sentinelgate`, `tests`, and `scripts`; mypy passed for 136 first-party/research modules.
- `uv lock --check --offline`, `git diff --check`, and the full existing checksum-manifest verification passed.
- Locked Python dependency audit: `pip-audit --disable-pip --require-hashes` reported no known vulnerabilities. Frontend `npm audit` reported zero vulnerabilities across 130 dependency records.
- `npm ci --no-audit --no-fund` and `npm run build` passed. `npm run lint` remains unavailable because its undeclared ESLint tool is absent (X1-06).
- Local Trivy and actionlint binaries were unavailable; container/workflow scans are still enforced by the pinned CI workflow. No dependency upgrades were made.

## Reproduction commands

```bash
uv run --locked --offline --extra dev pytest -q -W default -rs -m 'not model_integration' --cov=sentinelgate --cov-fail-under=85
FASTEMBED_CACHE_PATH=/private/tmp/fastembed_cache uv run --locked --offline --extra dev python scripts/prepare_embedding_model.py /private/tmp/fastembed_cache --offline
HF_HUB_OFFLINE=1 FASTEMBED_CACHE_PATH=/private/tmp/fastembed_cache uv run --locked --offline --extra dev pytest -q --model-integration -m model_integration
uv run --locked --offline --extra dev ruff check sentinelgate tests scripts
uv run --locked --offline --extra dev ruff format --check sentinelgate tests scripts
uv run --locked --offline --extra dev mypy sentinelgate research/routing
uv lock --check --offline
cd frontend && npm ci --no-audit --no-fund && npm run build && npm audit --audit-level=info
```

## Prioritized Phase X.2 backlog

1. Specify a compatible strict-configuration mode (unknown-key errors with a migration path) and remove or version obsolete no-op keys.
2. Add the missing ESLint tool/config or remove the nonfunctional frontend lint script; keep it as a defined CI gate.
3. Decide whether OTLP export is an intended product feature; if yes, define sampled span schema, privacy, bounded concurrency, shutdown, and end-to-end tests before wiring a producer.
4. Reproduce exact-hit/streaming and high-concurrency unique-request regressions on a fixed, matched, benchmark-client-controlled workload. Keep security, cache, budget, and SQLite invariants unchanged.
5. Continue Phase 4C-R and Phase 5B only when their independent data-acquisition blockers are resolved under the frozen protocols.

**Stop condition:** Phase X.1 is complete at the verified local checkpoint recorded in `HANDOFF.md`. Phase 6E and Rust work remain paused.
