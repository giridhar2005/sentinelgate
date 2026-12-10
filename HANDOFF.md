# SentinelGate v2 handoff

## Current checkpoint

- Branch: `v2/foundation-audit`.
- Phase 4A through 4D offline research is verified. The [frozen study](docs/research/LEARNED_ROUTING_RESULTS.md) missed its quality gates, so learned routing is a no-go for deployment. The [model card](docs/research/LEARNED_ROUTER_MODEL_CARD.md) and [research workflow](research/routing/README.md) link the artifacts and verification.
- [Phase 3 follow-ups](docs/audit/PHASE3_FOLLOWUPS.md) track exact-cache and streaming latency regressions and 503s at concurrency 100. Docker, container security and live-provider verification remain pending.
- Phase 3C and 3D local gates passed. Runtime candidate `c57ddb0` is the measured and verified source. Benchmark artifacts and operating limits are in [the runtime lab](docs/RUNTIME_LAB.md).
- Phase 3 began from clean checkpoint `dbd4f58`. Its invariants are in [docs/INFERENCE_RUNTIME.md](docs/INFERENCE_RUNTIME.md).
- Phase 2B is complete and verified locally. It began from the clean Phase 2A handoff at `57e1310`.
- Phase 2A implementation and verification are archived below. Phase 3 is the next roadmap phase.
- Phase 1 implementation checkpoint: `c2e70ae`.
- Baseline: `aafd095ff5838bb174e492c8f3ec54a33c78eb59`.
- Hardening reference: `origin/hardening/production-readiness` at `631b1b3b1aea30091127e862a552817742ca14aa`.
- Scope: Phase 2A authentication, authorization, tenant isolation, and content persistence. Phase 1 results are preserved below.
- Baseline verification: 287 Python tests passed with warm BGE, line coverage 87.91%. Cold offline run had one model-download-dependent failure. Ruff, formatting, and mypy passed. Wheel, frontend build, and mock HTTP smoke passed. `uv lock --check` reported package version drift. `pip-audit` reported 30 advisory records for the locked Python 3.12 filelock. A fresh frontend resolution reported a high Vite finding and a moderate esbuild finding.
- Baseline comparison: `git diff HEAD...origin/hardening/production-readiness -- .github/workflows Dockerfile uv.lock`. Reuse the explicit interpreter selection, locked synchronization, pinned uv setup, and fail-fast frontend build. The hardening change to the lock only updates the project version. Its Docker build still uses unlocked npm, mutable bases, and an unversioned apt upgrade. Its Trivy gate ignores unfixed findings. The runtime hardening commits are outside Phase 1.
- Local environment: macOS arm64, Node 24.23.0, npm 11.21.3, and uv 0.13.12 in the temporary verification environment. No local Docker-capable runtime was available.
- Phase 1 implementation and local verification are complete. The remaining release check is a native Linux amd64/arm64 build, offline smoke test, and Trivy scan of each saved image. Publication stays gated on that workflow.

## Milestone 2 — Python dependency and model-test checkpoint

- Audit preservation commit: `f08fa51`. This checkpoint changes the supported CI lines to Python 3.11–3.13, requires the patched filelock floor in wheel metadata, locks filelock 4.3.3, pins setuptools, and uses project metadata for the runtime version.
- Commands: `uv lock --upgrade-package filelock`, `uv lock --check --offline`, and `uv sync --locked --extra dev --python <version>` on 3.11.18, 3.12.16, and 3.13.18. Locked hashed dev export scanned with `pip-audit --disable-pip --require-hashes` on 3.12: 78 dependencies, zero findings.
- Offline tests ran in separate temporary source copies using `python -m pytest -q -m 'not model_integration' --cov=sentinelgate --cov-fail-under=85`. Each interpreter passed 289 tests and deselected 2; coverage was 87.16%, 87.36%, and 87.36% respectively. A stale test expecting the literal 0.1.0 header failed on the first run and was updated to assert consistency with the health version. Starlette's TestClient warning and Python 3.13 deprecation warnings remain.
- The ONNX job validates five BGE files against the pinned revision and SHA-256 values. `python scripts/prepare_embedding_model.py <cache> --offline` and `pytest --model-integration -m model_integration -q`: 2 passed. The new tests cover model loading, endpoint vectors, semantic reuse, and rejection before a corrupt snapshot changes the active ref. Ruff and mypy passed.
- Next action: commit the verified frontend lock, then run the artifact and release-gate checks.

## Milestone 3 — frontend lock checkpoint

- Python dependency and model-test commit: `26118d6`.
- Updated Vite and its React adapter within the existing frontend stack. Added the npm lock and Node version and enabled Dependabot updates for the npm and Docker inputs.
- Node 24.23.0 / npm 11.21.3: `npm ci --no-audit --no-fund`, `npm audit --audit-level=low --json`, and `npm run build` passed. npm reported zero findings across all severities. Vite 8.4.2 built the existing UI. npm noted an optional fsevents install-script warning on macOS.
- Next action: verify reproducible distributions, wheel installation, normalized source archive, fail-closed CI, and Docker artifact validation where tooling permits.

## Milestone 4 — package and image build inputs

- Frontend lock commit: `cfc4aa8`.
- Kept the verified hardening-branch pattern of locked Python in Docker and frontend build failures surfacing. Replaced the mutable image inputs and unlocked npm install with digest-pinned multi-platform Node, Python, and uv images and `npm ci`. Left out the hardening branch's time-dependent apt upgrade. The image provisions the same pinned model as integration CI and boots with offline model resolution.
- Installed the exact CI uv 0.13.12 into temporary storage. Two runs of `bash scripts/build_distributions.sh <output>` used the same source and epoch. The wheel and normalized source archive each matched byte-for-byte with `cmp`. The initial raw setuptools source archives differed in ownership and timestamps. The normalization regression test passes and the published wheel builds from the normalized source archive.
- `bash scripts/test_package_acceptance.sh <wheel>` passed from a clean locked runtime environment. It checked both CLI entry points, package metadata and the filelock floor, readiness, dashboard, and demo completions. The installed environment audit found zero known vulnerabilities in 43 third-party dependencies; PyPI could not look up the unpublished local SentinelGate 1.0.0 distribution. The pinned build backend and the 78 locked development dependencies per Python version reported zero advisories.
- Docker Hub and GHCR manifest queries verified all three base-image indexes include Linux amd64 and arm64. `docker version` returned command not found. Local image creation, smoke testing, and Trivy scanning need a Docker-capable runner.
- Next action: checkpoint the fail-closed workflow wiring and record the full local audit result.

## Milestone 5 — release gates and final local verification

- Package and image build inputs commit: `1a0ba5c`. Release-gate commit: `c2e70ae`. The CI, daily, and release workflows now share verification. The tag publishers depend on its success, verify checksums, and use the resulting wheel, source archive, and per-architecture image archives. Trivy scans the exact archives with exit code 1 for findings, all severities, and unfixed findings included. Scheduled benchmark reports are artifacts.
- `bash scripts/audit.sh` exited zero in a temporary source copy using uv 0.13.12. Ruff, mypy, the dependency audit, pinned snapshot provisioning, offline and model integration tests, both benchmarks, documentation checks, and the clean wheel smoke and audit passed. Detailed local log: `/tmp/sentinelgate-v2-full-audit.log`.
- Final offline matrix: `python -m pytest -q -m 'not model_integration' --cov=sentinelgate --cov-fail-under=85` passed 290 tests per interpreter. Coverage was 87.16% on 3.11.18 and 87.36% on both 3.12.16 and 3.13.18. The separate pinned ONNX run passed 2 tests. Existing Starlette TestClient and Python 3.13 unclosed SQLite connection warnings remain.
- Workflow verification: actionlint 1.7.12, shell syntax checks, and `git diff --check` passed. A local YAML check confirmed both publishers depend on verification and that archive upload comes after the strict Trivy scan for both architectures. The locked frontend build and npm audit passed with zero findings. The legacy dashboard still loads its existing CDN script; DNS prevented verifying a versioned, byte-equivalent URL, so the dashboard was preserved.
- Blocker and next action: on a Docker-capable runner, run the committed reusable CI workflow for Linux amd64 and arm64 and inspect both image scan artifacts before publication. The Docker registry manifests were checked; neither image was built or scanned locally. No publishing or remote branch changes were performed.

## Phase 2A checkpoint 1 — route authorization and principal IDs

- Implementation commit: `71b77dd`.
- Started from clean `v2/foundation-audit` at `4ae8a5c`. Reviewed `631b1b3`; reused its removal of predictable authentication and fail-closed invalid configuration pattern. Added the full method/path policy, local-only explicit demo, and generated per-key principal IDs. Kept the existing key hashes and rate-limit references for compatibility. Authenticated management denial does not consume the inference quota.
- Added deny-by-default policy coverage, query authentication rejection, startup and demo controls, and exact single-key revocation checks. Updated dashboard key actions to use IDs and show the bearer only when issued. Restricted MCP forwarding to the administrator proxy route.
- Targeted Python 3.12 run of `test_phase1_auth.py test_virtual_keys.py test_dual_bucket_rate_limiter.py test_anthropic_messages.py test_cli.py test_audit_trail.py`: 166 passed. Ruff, mypy, `git diff --check`, and the existing frontend build passed.
- Next action: move live cache content off disk, scope persisted metrics and reports to principals, migrate legacy content safely, and run privacy and cross-tenant tests.

## Phase 2A checkpoint 2 — tenant reports and content privacy

- Implementation commit: `2f38919`.
- Scoped analytics summaries, model and latency reports, decision and guardrail audit, and CSV/JSONL trace exports to the authenticated principal. Administrative accounts retain global views. The serving cache is isolated per principal and bounded in worker memory. Recognized secret or PII mappings bypass cache reuse. Request metrics, guardrail logs, decision audit, and shadow evaluations retain metadata in SQLite.
- Reused the hardening branch's sensitive-cache bypass and deterministic SQLite connection cleanup in the migration path. Kept the existing routing, provider transports, cache similarity algorithm, and spend ledger. Documented header authentication, dashboard proxy requirements, deployment configuration, and upgrade steps in [docs/AUTHENTICATION.md](docs/AUTHENTICATION.md).
- Migrated supported hashed-key databases in a transaction. Preserved key validity, counters, tier assignments, and financial records. Historical rows without ownership stay administrator-only. The migration discards derived cache content and scrubs legacy content fields. Startup rejects plaintext-key schemas before committing any schema change.
- Python 3.12 targeted command `python -m pytest -q tests/test_tenant_privacy.py tests/test_phase1_auth.py tests/test_dashboard_evals.py tests/test_tiers_analytics.py tests/test_async_telemetry.py` passed 186 tests in an isolated source copy. Ruff, mypy, `git diff --check`, and the locked frontend build passed.
- Next action: run the full offline Python matrix and pinned ONNX integration tests against this checkpoint.

## Phase 2A checkpoint 3 — final regression and compatibility

- Commit `070bb11` updates the legacy benchmark to send administrator headers with a locally generated credential. Ran `python benchmarks/benchmark.py` from an isolated archive with mocked providers and the pinned model cache. All 100 gateway requests returned HTTP 200. Log: `/tmp/sentinelgate-phase2a-legacy-bench.log`.
- Ran `python -m pytest -q -m 'not model_integration' --cov=sentinelgate --cov-fail-under=85` from isolated copies of the committed source. Python 3.11.18, 3.12.16, and 3.13.18 each passed 308 tests and deselected 2. Coverage was 87.87%, 88.08%, and 88.08%, respectively. Corrected a matrix launch that disabled pytest plugin discovery before rerunning. Logs: `/tmp/sentinelgate-phase2a-python311.log`, `/tmp/sentinelgate-phase2a-python312.log`, and `/tmp/sentinelgate-phase2a-python313.log`.
- Ran `python scripts/prepare_embedding_model.py "$FASTEMBED_CACHE_PATH" --offline` and `python -m pytest -q --model-integration -m model_integration` on 3.12.16. The pinned BGE snapshot validated and both ONNX tests passed. Reran the offline and ONNX suites at `070bb11` on Python 3.12, with the same results. Logs: `/tmp/sentinelgate-phase2a-model-final.log` and `/tmp/sentinelgate-phase2a-final-checkpoint.log`.
- A loopback production-mode smoke test started the actual CLI on a scratch database. It checked startup failure before database creation without a configured administrator token, query credential rejection, dashboard access with an administrator header, tenant denial on key listing, tenant analytics, opaque-ID revocation, and absence of the synthetic credentials in gateway logs.
- Ruff check and format check, mypy, `git diff --check`, `npm run build`, `node --check` on both legacy HTML inline scripts, and parsing the changed deployment YAML passed. Starlette's existing TestClient deprecation and Python 3.13 SQLite connection warnings remain. Docker was unavailable locally, so deployment manifests were parsed and container behavior remains unverified here.
- Hardening disposition: reused the credential defaults and validation approach and sensitive-cache bypass from `a26ee92` and the migration connection lifecycle from `1a84baf` and `631b1b3`. Kept the existing provider routing and cache similarity logic. Left egress and spend accounting work for Phase 2B.
- Upgrade action: follow the authentication migration guide before deploying. Rotate credentials formerly used in URLs, logs, or legacy cached content. Historical backups and logs require operator handling. The unsupported plaintext-key schema requires reissuance into a fresh database.
- Next implementation action: Phase 2B MCP egress and atomic accounting, pending a new task. No remote branches or release artifacts were published.

## Phase 2B checkpoint 1 — request bytes and MCP destination policy

- Implementation commit `12b1dfc`.
- Replaced the Content-Length-only middleware check with an ASGI counter that rejects over-limit received bodies before downstream processing. Existing declared-length rejection remains.
- MCP forwarding uses configured full HTTPS endpoints with operator-pinned public IPs and TLS verification for the configured hostname. Inspection remains available without destinations, while forwarding cannot select an unconfigured URL. Added a response limit and disabled redirects and environment proxy settings.
- Compared hardening `631b1b3`, including `a26ee92` for policy enforcement, `d9fb20e` and `86f7c83` for atomic spend, and `4060fd1` for hedge cleanup. MCP pinning and byte enforcement are new to this branch.
- `python -m pytest -q tests/test_request_boundaries.py tests/test_agent_firewall.py tests/test_phase1_auth.py tests/test_tenant_privacy.py` passed 166 tests on locked Python 3.12 in a temporary source copy. The MCP test uses a mock transport and asserts the outbound IP, TLS hostname, credential isolation, and redirect rejection. Ruff and mypy passed. Log at `/tmp/sentinelgate-phase2b-boundary.log`.
- Next action: normalize chat and embeddings inputs, run replay through the shared inference policy, then integrate transactional attempt accounting.

## Phase 2B checkpoint 2 — inference and replay policy

- Implementation commit `3944ddc`.
- Normalize text blocks and function tools for OpenAI and Anthropic, validate trace metadata, and reject private transport fields in request bodies. Operator secret policy applies to chat, embeddings, and replay. Requests may tighten the configured policy. Replay runs through the same pipeline and bypasses caching.
- Reused the zero-temperature fix and operator policy controls from `a26ee92`, and the bounded stream validator and protocol framing from `e314ec9` and `cced7d9`. The validator holds response events until the bounded stream has passed inspection, including mixed text and tools. This increases time to first client event.
- `python -m pytest -q -m 'not model_integration' tests/test_request_boundaries.py tests/test_phase2_pipeline.py tests/test_guardrails.py tests/test_universal_features.py tests/test_anthropic_messages.py tests/test_dashboard_evals.py tests/test_embeddings.py tests/test_otlp_tracing.py tests/test_phase5_integration.py` passed 58 tests with 2 model tests deselected on locked Python 3.12. Ruff and mypy passed. Log at `/tmp/sentinelgate-phase2b-policy.log`.
- Next action: enforce atomic quota and per-attempt spend admission, then verify settlement, retry, and cancellation paths.

## Phase 2B checkpoint 3 — atomic quota and provider accounting

- Implementation commit `61a7633`.
- Added a durable attempt ledger with atomic UTC global daily, per-key daily and monthly, and optional shared tenant daily and monthly limits. Secured admission under SQLite write transactions and tied token adjustments to the original quota window. Legacy aggregate spend and virtual-key identity remain intact.
- Reused the transaction and provider-boundary approach from `86f7c83` and `d9fb20e`, and deterministic hedge cleanup from `4060fd1`. Records distinguish settled, released, uncertain, and pending attempts. The streaming path consumes actual usage when provided. Client disconnects cancel provider work and retain the estimate for an attempt with uncertain billing.
- `python -m pytest -q tests/test_atomic_accounting.py tests/test_virtual_keys.py tests/test_dual_bucket_rate_limiter.py tests/test_speculative_hedging.py tests/test_phase2_pipeline.py tests/test_phase5_integration.py tests/test_request_boundaries.py` passed 51 tests on locked Python 3.12 in a temporary source copy, including streaming and non-streaming disconnects and a cancelled hedge. Ruff, mypy, and `git diff --check` passed. Log at `/tmp/sentinelgate-phase2b-accounting.log`.
- Follow-up verification: run the complete offline matrix and pinned ONNX tests. Review pending and uncertain ledger reconciliation as an operational limit.

## Phase 2B checkpoint 4 — provider limits and reconciliation metadata

- Implementation commit `14a3a1b`.
- Apply the same effective output-token limit to the adapter's upstream payload and to reservation estimates. Include provider-reported usage counters before protocol adaptation. Expose pending reservations and uncertain charges in the existing administrator budget report. Reject malformed MCP envelopes before calling the inspector or transport.
- `python -m pytest -q tests/test_atomic_accounting.py tests/test_request_boundaries.py tests/test_tiers_analytics.py tests/test_agent_firewall.py tests/test_virtual_keys.py tests/test_phase2_pipeline.py` passed 78 tests on locked Python 3.12. Ruff and mypy passed. Log at `/tmp/sentinelgate-phase2b-final-targeted.log`.
- Next action: repeat the full regression matrix against this checkpoint and record the final hashes and deployment limits.

## Phase 2B checkpoint 5 — final regression and loopback benchmark

- `python -m pytest -q -m 'not model_integration' --cov=sentinelgate --cov-fail-under=85` passed 334 tests with 2 deselected on each of Python 3.11.18, 3.12.16, and 3.13.18 against `14a3a1b`. Each interpreter reported 87.44% coverage. Logs at `/tmp/sentinelgate-phase2b-final-python311.log`, `/tmp/sentinelgate-phase2b-final-python312.log`, and `/tmp/sentinelgate-phase2b-final-python313.log`.
- `python scripts/prepare_embedding_model.py "$FASTEMBED_CACHE_PATH" --offline` verified the pinned snapshot. `python -m pytest -q --model-integration -m model_integration` passed 2 tests. Log at `/tmp/sentinelgate-phase2b-final-model.log`.
- `python benchmarks/bench.py --quick --output <scratch>/report.json` initially stopped because the synthetic model had no configured rate. Set synthetic rates so the loopback benchmark exercises real reservation and settlement. The rerun passed all four stages. Log at `/tmp/sentinelgate-phase2b-final-bench.log`.
- Ruff check, Ruff format check, mypy, and `git diff 57e1310..HEAD --check` passed. Existing Starlette TestClient and Python 3.13 SQLite connection warnings remain.
- Deployment limits: all workers must share the same SQLite database and budgets. Aborted attempts with unknown usage use the reserved estimate and need invoice reconciliation if actual charges differ. Stream events wait for bounded validation. Provider retries are accounted individually. Streaming does not retry an interrupted upstream stream. MCP connection policy and provider billing tests used mock transports. No live provider credentials, remote MCP services, or Docker runs were used.
- Next implementation action: Phase 3 under a new task. Commits remain local and the working tree is clean.

## Phase 3A — provider contracts and streaming correctness

- Implementation commit `5c9ec8f`.
- Verified clean `v2/foundation-audit` at `dbd4f58`. Reviewed the inference, routing, cache, concurrency, and evaluation findings in the baseline audit and compared `631b1b3`. Reused the existing bounded precommit strategy from `e314ec9` and `cced7d9`.
- Added typed provider contracts, bounded byte-level SSE framing, explicit Anthropic stream transitions, and Gemini choice and termination handling. Anthropic sends tools and tool results with preserved IDs and supports mixed response blocks. Gemini's supported text and sampling options are mapped and unsupported function tools fail explicitly. Invalid or interrupted streams return JSON before SSE commitment. Complete tool calls are inspected and stream credentials are checked across chunks. Usage fields reflect reported counters.
- Ran `python -m pytest -q -m 'not model_integration' --cov=sentinelgate --cov-fail-under=85` on locked Python 3.12 in a temporary source copy. All 343 offline tests passed at 87.22% coverage. Added Hypothesis byte-fragmentation, invalid-event, mixed protocol block, and precommit error tests. The initial test run caught an import cycle, corrected by moving usage extraction into the neutral contract module. Ruff and mypy passed. Log at `/tmp/sentinelgate-phase3a-offline.log`.
- Captured the `dbd4f58` loopback benchmark under cProfile with the pinned ONNX cache and synthetic upstream. Raw outputs at `/tmp/sentinelgate-phase3-baseline.json`, `/tmp/sentinelgate-phase3-baseline.prof`, and `/tmp/sentinelgate-phase3-baseline.log`. Profiled latency is diagnostic. Use the same unprofiled harness on both revisions for the final comparison.
- Next action: profile in-process serving and enforce request-wide deadlines, shared attempt bounds, single-probe recovery, and bounded runtime resource ownership in 3B.

## Phase 3B — concurrency, failover, and runtime lifecycle

- Implementation commit `0d39f2d`.
- In-process cProfile workload at `dbd4f58` used 32 chat requests, 12 local embedding requests, and 4 ms simulated upstream latency. All 44 returned 200. The event-loop profile attributed 159 ms cumulative to embedding calls, 96 ms to cache lookup, 64 ms to audit, 6 ms to telemetry batches, and roughly 1 ms to HTTP JSON encoding. The 5 ms heartbeat's maximum observed delay was 63.46 ms. The same profiled workload with this checkpoint returned 44/44 and observed 28.26 ms maximum delay. These are single-run diagnostic observations. Logs at `/tmp/sentinelgate-phase3-asgi-baseline.log` and `/tmp/sentinelgate-phase3-asgi-3b.log`.
- Added monotonic admission-to-response deadlines, per-attempt deadlines, a shared attempt budget across hedge tasks, explicit retry eligibility, and single-probe circuit recovery with generation checks. Model lookup denies unconfigured aliases and automatic planning uses the configured inventory. Routing metadata is request-local. The current streaming path uses a single upstream attempt.
- Added bounded inference admission and worker capacity. Cache and embedding compute, audit writes, and potentially blocking tool inspection run in bounded workers. Telemetry batches write off the event loop. Shutdown orders transport, telemetry, workers, and cache cleanup. Worker capacity follows actual thread completion through cancellation.
- `python -m pytest -q -m 'not model_integration' --cov=sentinelgate --cov-fail-under=85` passed 352 tests on locked Python 3.12 with 87.75% coverage. Earlier focused reliability coverage passed 40 tests, including half-open recovery, concurrent admission, deadline ledger behavior, hedge bounds, and lifespan. Ruff and mypy passed. Logs at `/tmp/sentinelgate-phase3b-final.log` and `/tmp/sentinelgate-phase3b-targeted.log`.
- Next action: version serving cache identity, restrict semantic eligibility, fix shadow results and export integrity, and instrument request lifecycle metrics in 3C.

## Phase 3C — paused checkpoint

- Verified branch `v2/foundation-audit` at `0d39f2d`. The last verified run was 352 offline passes on Python 3.12, with 2 model tests deselected and 87.75% coverage. See `/tmp/sentinelgate-phase3b-final.log`.
- Working tree after this handoff: unstaged modifications to `HANDOFF.md`, `sentinelgate/core/config.py`, and `sentinelgate/services/cache.py`. The index is clean and there are no untracked files. The Phase 3C edits are uncommitted and untested.
- `core/config.py` adds a default-empty `cache.semantic_models` allowlist and validates similarity threshold and TTL. `services/cache.py` adds `RequestCacheKey`, `CacheMatch`, and parallel versioned lookup and store entry points. They compute canonical exact and context hashes, bound candidate scans, tag embeddings by cache instance, check vector compatibility, reject unsafe responses, and share eviction logic.
- The live gateway and administrator cache warming still call the legacy cache methods. The new allowlist and versioned methods are therefore inactive in the serving path. Exact and semantic outcome telemetry, shadow-evaluation integrity, and runtime observability are still pending.
- **Exact next action on resume:** review `git diff -- sentinelgate/core/config.py sentinelgate/services/cache.py`. Wire `GatewayPipeline.execute_chat` and `/v1/cache/warm` to the versioned key and lookup/store methods. Derive the key from the planned provider and model, protocol, normalized messages, generation options, and effective policy. Keep semantic matching opt-in and avoid storing fallback responses under the planned provider's key. Add tests for key equivalence and separation, tenant isolation, bypass, eviction and expiry, and incompatible vectors. Run Ruff, mypy, and the focused Python 3.12 cache, dashboard, tenant privacy, and inference runtime tests in an isolated source copy. Then verify genuine paraphrase reuse with the pinned ONNX suite before committing the cache milestone.
- After the cache milestone, finish 3C evaluation and observability. Phase 3D still needs the supported Python matrix, pinned ONNX, dependency audits, package checks, and reproducible before-and-after benchmarks. Docker and live-provider verification remain outstanding.

## Phase 3C checkpoint 1 — serving cache and embedding contract

- Recovered and reran `0d39f2d` in an isolated source tree. No staged or untracked work was present at recovery. `python -m pytest -q -m 'not model_integration' --cov=sentinelgate --cov-fail-under=85` passed 352 tests, 2 deselected, at 87.75% coverage. Log at `/tmp/sg-3b-recovery.log`.
- Activated the versioned identity in the serving pipeline and administrator warm route. Added deployment and policy identity, parameter validation, cache-control bypass, safe response storage, monotonic expiry, insertion bounds, and distinct hit classification. The ONNX path now loads a verified revision, validates 384-dimensional L2 float32 vectors, and has no synthetic-vector fallback. Narrow semantic matching uses reviewed wording templates and remains off by default.
- Compared `25f65d3` and `2fbf873` at `631b1b3`. Kept the parameter isolation and bounded, provenance-filtered scan patterns. The serving path uses process-local storage and a canonical full request identity. Its candidate scan excludes response bodies. No indexing dependencies were added.
- Locked Python 3.12 offline suite passed 366 tests at 87.79% coverage with 2 deselected. Log at `/tmp/sg-3c-cache-verified.log`. Added public request identity, bypass, controlled embedding collision, concurrent cache operation, expiry, and bad vector regression coverage. Mypy and Ruff passed. The real paraphrase pair scored 0.89468, so the integration fixture uses an explicit 0.89 threshold. The serving default remains 0.92.
- Next action: replace permissive shadow-evaluation output parsing and favorable-first exports with typed outcome and provenance records before lifecycle instrumentation.

## Phase 3C checkpoint 2 — evaluation outcomes and provenance

- Prior cache commit `9a9d409`. `FASTEMBED_CACHE_PATH=<verified cache> python -m pytest -q --model-integration -m model_integration` passed both pinned ONNX integration cases. The paraphrase now hits through the live gateway, while a changed entity misses.
- Replaced the dormant raw provider shadow path with an offline scoring interface and typed evaluation results. Strict judge output validation rejects malformed, partial, ambiguous and out-of-range scores. Deterministic exact matching, timeout, cancellation, abstention and execution fault behavior have separate coverage.
- SQLite records bounded metadata-only outcomes, requires dataset/model/config/rubric provenance, and detects conflicting reruns. `/v1/evals/export` pages every outcome chronologically. Legacy labels lack sound provenance and are counted separately.
- `python -m pytest -q tests/test_evaluation_integrity.py tests/test_dashboard_evals.py tests/test_tenant_privacy.py` passed 26 tests in the locked Python 3.12 environment. Log at `/tmp/sg-3c-evals.log`. Ruff, mypy and diff check passed.
- Next action: instrument bounded request, worker, stream, accounting and telemetry stages and review shutdown.

## Phase 3C checkpoint 3 — lifecycle and observability

- Prior evaluation commit `3273f59`.
- Added per-app monotonic stage histograms and bounded event dimensions for requests, cache classes, worker waits, routing, embeddings, actual provider transport attempts, streams, budget transitions, saturation and cancellation. Telemetry failures are counted and recent best-effort rows are capped. The Prometheus spend counter reads the durable attempt ledger.
- Added lifecycle cleanup covering cancellation during discovery, protected in-progress settlement from cancellation, and removed the dashboard cache benchmark's blocking legacy vector operations.
- `python -m pytest -q -m 'not model_integration' --cov=sentinelgate --cov-fail-under=85` passed 384 tests, 2 deselected, at 88.39% coverage on locked Python 3.12. Log at `/tmp/sg-3c-observability.log`. Ruff, mypy and diff check passed.
- Next action: implement and run the comparable benchmark lab, perform the critical diff review, and execute the full supported verification matrix.

## Phase 3D checkpoint 1 — critical diff review

- Recovered the interrupted review from `f0c2738`. Preserved the cache changes, two pending regressions, workload harness and learned-router ADR. The resumed index was clean.
- The review found duplicate legacy cache paths that could write to disk and compare vectors without reliable provenance. The compatibility caller now uses the same in-memory exact storage in a distinct namespace. The serving path returns 504 for an unsatisfied cache-only request without calling the provider. Added public regressions for that behavior and for fallback results never populating the primary cache identity.
- Corrected connection leaks in virtual-key and tier transactions, dashboard reports and analytics. Kept transaction boundaries intact. The primary test fixture now closes its owned client, workers and cache. These changes follow the closing-context pattern from hardening `1a84baf` and `631b1b3`.
- The recovered matrix passed 386 offline tests per interpreter on 3.11.18, 3.12.16 and 3.13.18 at 88.80% coverage before connection closure fixes. Locked 3.12 passed 386 offline tests at 88.81% after the fixes. Logs at `/tmp/sg-3d-matrix-{311,312,313}.log` and `/tmp/sg-3d-review.log`. Ruff, formatting, mypy and diff integrity passed.
- The pinned snapshot and both ONNX cases passed before the closure fix. The committed Python lock resolved. The hashed Python audit found zero advisories across 78 packages. The frontend audit found zero vulnerabilities and the existing frontend built. Two package builds matched byte-for-byte, and the installed wheel passed HTTP smoke and dependency audit. Final verification against the reviewed source is the next step.

## Phase 3D checkpoint 2 — locked matrix and package gates

- Runtime review commit `16ca89e`. Benchmark lab and learned-router ADR commit `c57ddb0`.
- Fresh `uv sync --locked --extra dev --no-install-project --python <interpreter>` environments verified Python 3.11.18, 3.12.16 and 3.13.18. Each ran `python -m pytest -q -m 'not model_integration' --cov=sentinelgate --cov-fail-under=85` with 386 passes, 2 deselected and 88.81% coverage. Logs at `/tmp/sg-3d-final-{311,312,313}.log`. Python 3.13 warnings fell from 734 to 33 after connection closure, with residual fixture SQLite warnings and the Starlette TestClient deprecation.
- `uv lock --check --offline` resolved 82 nodes. The hashed `pip-audit --disable-pip --require-hashes` scan found zero vulnerabilities across 78 active locked dependencies on each interpreter. Artifacts at `/tmp/sg-3d-final-audit-{311,312,313}.json`.
- `python scripts/prepare_embedding_model.py "$FASTEMBED_CACHE_PATH" --offline` and `python -m pytest -q --model-integration -m model_integration` passed 2 pinned ONNX cases. The real HTTP `benchmarks/bench.py --quick` loopback smoke verified the direct, proxy and exact-hit stages. Logs at `/tmp/sg-3d-final-model.log` and `/tmp/sg-3d-final-http.log`.
- Ruff lint and format checks, mypy and actionlint passed. Node 24.23.0 and npm 11.21.3 passed `npm ci --no-audit --no-fund`, the low-severity blocking audit with zero findings, and the TypeScript/Vite build. npm issued its existing optional fsevents warning.
- Repeated `bash scripts/build_distributions.sh <output>` builds at the candidate's commit epoch. Both wheel and source archives matched byte-for-byte. `bash scripts/test_package_acceptance.sh <wheel>` passed from a clean hash-locked environment, including readiness, dashboard and demo completion. The wheel audit found zero vulnerabilities across 43 auditable third-party packages. PyPI skipped the unpublished local SentinelGate distribution. Log at `/tmp/sg-3d-final-wheel.log`.
- The sequential benchmark lab is running with baseline `0d39f2d` and candidate `c57ddb0`, using 200 samples per ordinary trial, 900 sustained samples, three repeated trials, concurrency 1/10/50/100 and a fixed seed. Next action: inspect both raw artifacts, verify path classifications and recovery, and generate the comparison report. Docker, container scans and live-provider runs remain pending.

## Phase 3D checkpoint 3 — benchmark evidence and decision

- Ran `PYTHONPATH=<archive> python benchmarks/runtime_lab.py --commit <sha> --samples 200 --sustained-samples 900 --trials 3 --output <artifact>` serially against `0d39f2d` and `c57ddb0`, using the same lock, pinned BGE, Mac14,2, Python 3.12.16, seeded order and thread limits. Both 120-trial runs finished with 32,400 measured requests. Progress logs at `/tmp/sg-3d-{baseline,candidate}-lab.log`.
- Verified trial dimensions, configuration and sample denominators, expected response classifications, no upstream attempts on exact or semantic hits, visible streaming TTFT, and 96/96 recovery probes per revision. Every request at concurrency 1, 10 and 50 passed. All failures were HTTP 503 at concurrency 100. Neither run timed out.
- Generated [the comparison](benchmarks/artifacts/phase3d/comparison.md) with `python benchmarks/runtime_lab.py --compare <baseline.json.gz> <candidate.json.gz> --output <comparison.md>`. Raw results and `SHA256SUMS` are next to the comparison. Semantic and embedding latency improved at concurrency 10. Exact-hit, streaming and sustained p95 regressed at that concurrency. The direct mock control also varied and the run does not isolate causes.
- `python benchmarks/bench_hedging.py` and the historical benchmark documentation generator passed in scratch. This separate hedging workload is a simulation. The clean wheel SHA-256 is `4bfff1168d2f511840933e8381024273ccfbbf938b652ffbf5f2360b1a525214`. The normalized source archive SHA-256 is `620a593e6f00c9947240661b5798ab59279c03d86ffc4f1c90ecdd7764c7e867`.
- **GO for Phase 4 offline dataset engineering.** The next task is to choose an explicitly authorized workload, define the fixed model pair and version its corpus and grouped holdout under [ADR 0001](docs/adr/0001-learned-inference-routing.md). Live routing rollout and release verification remain pending. Docker is unavailable on this host. Linux image builds, their blocking container scans and live-provider behavior were not verified.

## Phase 4A checkpoint 1 — continuity and SQLite lifecycle

- Started on clean `v2/foundation-audit` at `86e4170`. Read the engineering guidance, roadmap, learned-router ADR and Phase 3 evidence. [Phase 3 follow-ups](docs/audit/PHASE3_FOLLOWUPS.md) tracks exact-hit and streaming regressions, concurrency-100 HTTP 503s, SQLite lifecycle, and pending Docker and live provider verification.
- `PYTHONTRACEMALLOC=4 python -m pytest -q -W always::ResourceWarning tests/test_phase2_pipeline.py::test_health_endpoint_exposes_model_status tests/test_tiers_analytics.py tests/test_dashboard_evals.py tests/test_runtime_observability.py` on locked Python 3.13.18 gave 34 passes and 16 warnings before the fix, including 15 SQLite-related warnings. Traces pointed at unmanaged fixture connections. Explicit closure was added to test transactions and the pipeline fixture. Cache schema initialization now closes the connection if it fails, and database service construction precedes cache allocation.
- The same targeted command passed 35 tests after adding the initialization-failure regression. The sole remaining warning was the existing Starlette TestClient deprecation. Logs at `/tmp/sg-4a-lifecycle-before.log` and `/tmp/sg-4a-lifecycle-after.log`. Ruff, mypy and diff integrity passed. This targeted run did not remeasure production latency or relaunch the repository-wide audit.
- Next action: freeze dataset provenance and eligibility, implement hash-verified preparation and split manifests, and reserve the held-out and subject-disjoint sets before fitting models.

## Phase 4A checkpoint 2 — verified public outcomes and frozen splits

- The SQLite lifecycle checkpoint is `2a3ec5e`. Phase 3 performance, load shedding, Docker and live checks remain tracked in [Phase 3 follow-ups](docs/audit/PHASE3_FOLLOWUPS.md).
- Registered the constrained cost–quality question, fixed hypotheses, baselines, uncertainty and evaluation gates in [the research protocol](docs/research/LEARNED_ROUTING_PROTOCOL.md). Reviewed RouterBench, RouteLLM, LLMRouterBench and RouterArena from their primary sources. RouterBench data license could not be established. The selected MIT/CC-BY-4.0 dataset has recorded exact-match outcomes for the Qwen3.5-9B and Qwen3.5-27B runs. Model weight revisions are unreported. Tokenizer revisions and December 10, 2026 public list-price estimates are pinned separately.
- [Dataset preparation](research/routing/README.md) verifies source hashes, validates and joins both outcomes, estimates costs by retokenizing recorded text, and groups source and lexical matches with a history-only shift holdout. The published manifests contain IDs and stats. Prompt, reference and label files are kept out of Git. No live provider calls were made.
- Ran `TOKENIZERS_PARALLELISM=false python -m research.routing.prepare --raw <verified directory> --output <separate directory>` twice on the locked 3.12.16 environment. `cmp` passed for every split, the dataset manifest, and the compressed partition manifest. Verified 11,759 paired requests and 11,506 groups with zero group crossings. Splits contain 6,678 train, 1,787 validation, 1,170 calibration, 1,743 test and 381 history rows. Held-out score distributions were not used.
- `python -m pytest -q tests/test_routing_dataset.py tests/test_runtime_observability.py tests/test_inference_runtime.py tests/test_evaluation_integrity.py tests/test_request_cache_contract.py` passed 48 tests. Logs at `/tmp/sg-4a-targeted.log` and `/tmp/sg-4a-prepare-final-{a,b}.log`. Ruff, mypy, lock consistency and diff check passed. Prepared files at `/tmp/sg-4a-dataset-final-a` can be regenerated from the repo.
- Next action: Phase 4B. Fit engineered, frozen-embedding and combined logistic predictors on training groups, use validation for regularization, and leave calibration and both holdouts unopened for model selection.

## Phase 4B — training implementation checkpoint

- Phase 4A frozen at `eeee591`. Implemented typed pre-decision feature views, fixed baselines, and numerical L2 logistic training. Training loads only the registered train and validation JSONL files and verifies checksums. Calibration, test, and history scores are reserved.
- `python -m pytest -q tests/test_routing_dataset.py tests/test_routing_training.py` passed 8 tests. Ruff, mypy and diff integrity passed. A hashed audit of the six relevant locked packages reported zero findings. The engineered-only experiment ran twice with `python -m research.routing.train --features engineered --dataset <prepared> --output <new directory>`. The second dataset directory held only the train and validation files. `cmp` verified identical coefficients.
- The all-view run uses the verified BGE snapshot and locked single-threaded CPU configuration. Local command starts `python -m research.routing.train --dataset /tmp/sg-4a-dataset-final-a --output /tmp/sg-4b-all`, with progress log `/tmp/sg-4b-train.log`. Before advancing, verify the three variants, publish their numerical weights and development metrics, and check prediction parity. Do not open test or shift labels during Phase 4B.

## Phase 4B — verified development models

- Training implementation commit `f389e7c`. Completed the full engineered study and a matched engineered, frozen BGE, and combined feature pilot. The full BGE workload was stopped after a measured 22.71 s probe for 64 items while it was active. This was an offline compute limit. No full embedding results are claimed.
- The bounded pilot chose 512 training and 160 validation groups without using labels, giving 515 and 163 requests. Offline encoders bucket by prompt length and use up to four threads with original request order restored. `python -m research.routing.train --train-groups 512 --validation-groups 160 --embedding-workers 4 --dataset <prepared> --output <pilot>` completed. Feature extraction took 53.06 s. Primary full engineered training used 6,678 train and 1,787 validation requests per candidate.
- Published [weights, development metrics and checksums](research/routing/artifacts/mmlu-prox-en-v1). Full engineered validation log losses were 0.6447 and 0.5961. On the matched pilot, engineered outperformed embedding and combined on log loss for both candidates. The 24-request feature timing probe's pilot embedding p95 was 206.75 ms and engineered p95 was 0.19 ms. These probes are local diagnostics.
- `python -m pytest -q tests/test_routing_dataset.py tests/test_routing_training.py` passed 10 tests. Mypy, Ruff, and diff integrity passed. Full engineered coefficients matched the earlier repeat after re-running the updated CLI. A separate pinned eight-prompt diagnostic found max absolute batch/single BGE vector difference 0.0004275. Prediction-parity validation remains required for the chosen serving format.
- Next action: calibrate the primary engineered predictors on the designated calibration partition. Freeze the quality gate, threshold and matched-cost baseline on validation before scoring test and history shift. Keep the frozen BGE views as development ablations given their measured runtime and validation results.

## Phase 4B — recovered and verified completion

- Recovered `a732712`. The full embedding run had already been stopped and had saved no vectors. The matched feature pilot completed and the full-data engineered weights were verified against the committed SHA-256 sums. No training run was restarted.
- Added opt-in persistent batch caching with provenance, shape and checksum validation, atomic publication and a bounded per-trainer cache. Length bucketing uses up to four workers while preserving request order. Added tests for warm replay without loading an embedder, mismatched scopes and corrupted vectors.
- Executed `python -m research.routing.profile_embeddings --dataset <prepared> --cache-root <new directory> --output <report>` twice internally on 64 matched validation prompts. Sequential probes took 18.84–18.85 s, cold bucketed probes 11.56–11.72 s, and warm reads 3.19–3.57 ms with exact cold/warm parity.
- Independently reproduced the fixed 25% mixture with a scalar tally of the hashed validation split. It accepted 1,236/1,787 versus always-strong's 1,244/1,787, at 21.73% lower estimated list-price cost. [Verification JSON](research/routing/artifacts/mmlu-prox-en-v1/verification/) records inputs and results.
- Focused dataset and training suites passed 12 tests. Ruff, mypy and diff integrity passed. Next action is to verify the calibration plan generated before the interruption, commit the freeze and evaluate it against untouched test and history splits.

## Phase 4C — immutable evaluation plan

- Cache and Phase 4B verification commit `20f5b0c`. Recovered the existing calibration plan and reproduced it byte-for-byte with `python -m research.routing.evaluate freeze` from a directory containing train, validation and calibration only. Calibration fits 1,170 paired observations. The selected threshold is 0.74 with calibration and 0.70 without. Baseline weights, expected-cost ordering, matched-cost mixture, grid and quality floor are frozen in [the plan](research/routing/artifacts/mmlu-prox-en-v1/evaluation/frozen-plan.json).
- The focused dataset, training and evaluation tests passed 15 cases, including whole-group bootstrap, reliability endpoints and escalation. Ruff, mypy and diff check passed. Neither test nor history outcomes informed the freeze.
- Next action: run `python -m research.routing.evaluate heldout` against the committed plan exactly as frozen. Report estimated costs, assumption limits, and every gate including failures.

## Phase 4C — verified held-out results

- Freeze commit `ab0461e` preceded the first scored test and history replay. Executed `python -m research.routing.evaluate heldout --dataset <prepared> --plan <frozen-plan.json> --output <new file>` twice with unchanged inputs and compared JSON byte-for-byte. Committed aggregate results, paired intervals, both plots and the SHA-256 manifest under `research/routing/artifacts/mmlu-prox-en-v1/evaluation/`.
- In the primary held-out test the calibrated policy scored 68.39% at $0.7199 estimated USD per 1,000. Always-strong scored 69.88% at $0.8551 and the fixed mixture scored 69.59% at $0.6834. The learned policy missed both quality gates on test and history, and the supported slice gate on test. [Results](docs/research/LEARNED_ROUTING_RESULTS.md) cover uncertainty, calibration shift and development ablations. The router remains an offline experiment.
- Built the figures with `python -m research.routing.plot_evaluation` in the separate hashed plot environment, then regenerated and compared both SVGs byte-for-byte. The plot dependency audit reported zero findings. The 15 focused tests, Ruff, mypy, lockfile consistency, checksums and diff check passed.
- Next action: export and verify the numerical serving artifact and validate feature, probability and decision parity against the frozen reference on development inputs. Document the integration and retain the deterministic gateway.

## Phase 4D — offline release candidate and decision

- Held-out report commit `2707317`. Numerical artifact and model-card commit `4361165`. Added a size-bounded JSON loader with explicit artifact identity, strict feature and numerical contracts, versioned training and calibration metadata, and checksum verification. The recommendation interface accepts an external eligibility set and monotonic deadline. There is no production wiring.
- Executed `python -m research.routing.verify_policy --dataset <development-only prepared data> --plan <frozen-plan.json> --report <heldout.json.gz> --output <new directory>` twice. Exported policy bytes matched. On 1,787 validation prompts the artifact matched every selected model and escalation disposition. Maximum probability drift was 2.22e-16. Three local in-process trials had p95 between 0.198 and 0.199 ms. This is single-request CPU timing, with concurrency and gateway overhead unmeasured.
- `python -m pytest -q -m 'not model_integration' --cov=sentinelgate --cov-fail-under=85` passed 412 tests on locked Python 3.12.16 with 2 model tests deselected, 88.87% coverage and the existing Starlette warning. `ruff check .`, `ruff format --check .`, `mypy sentinelgate research/routing`, `uv lock --check --offline`, both research checksum manifests and staged diff integrity passed. [Model card](docs/research/LEARNED_ROUTER_MODEL_CARD.md) and [integration design](docs/research/LEARNED_ROUTER_INTEGRATION.md) describe intended use, eligibility and rollback.
- Decision: no-go for learned router deployment. The scientific replay is complete and the policy failed to outperform the simple mixtures on the primary test. No live provider calls or release actions were performed. Keep the evaluated test and history partitions retired from model selection.
- Next research task for any additional iteration: register a new paired dataset and compare a development-only predictor of the incremental benefit of the strong candidate against the same fixed-mixture controls. Use fresh held-out groups for any new promotion claim. Phase 3 performance and release follow-ups remain tracked separately.

## Phase 4A-R checkpoint 1 — immutable record and source forensics

- Began on clean `b2f8114`. The original corpus and artifact Git trees are pinned in [historical-replay.json](research/routing/artifacts/phase4ar/historical-replay.json). Independently replayed the historical artifact and the original fixed mixture, and replicated the paired confidence interval with independently accumulated request-group means. Re-ran the historical locked Python 3.12 offline suite before changes. It passed 412 tests at 88.87% coverage.
- Rebuilt all split files, the dataset manifest and the partition manifest from verified public inputs with `python -m research.routing.prepare` twice, including after changing publication to stage before renaming. Every output matched the frozen bytes. The optional pinned DuckDB 2.0.1 audit environment had zero advisories. `python -m research.routing.audit_corpus` independently compared all 11,759 documents against the pinned upstream English Parquet set. It verified the reported metric against each published extraction, independently recomputed each recorded estimated cost from the token estimates and the two price dimensions, and reproduced the historical grouping.
- No paired outcomes are missing. A request has inconsistent letter and index reference metadata, and two requests repeat an option string. The 0.70 lexical sensitivity check found 39 components crossing historical splits. These findings are in [data-audit.json](research/routing/artifacts/phase4ar/data-audit.json). The original artifacts and outcome labels are unchanged.
- The locked focused routing tests passed 35 cases during this milestone. Next, finish and verify the development-only analysis, nested manifests, bounded profile and the revised protocol. Do not fit a new router in Phase 4A-R.
