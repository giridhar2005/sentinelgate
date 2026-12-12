# SentinelGate v2 roadmap

## Live checkpoint note — 2026-12-13

The pushed development head is `bdf3336e9570efc55e5f206aff6c28071c81df46`
(213 commits ahead of `main`). Hosted run `49018768466` passed native
AMD64/ARM64 build and restricted runtime smoke, failed the unchanged image
vulnerability gates, and failed the authenticated Chrome dashboard flow; its
30-minute performance qualification remains in progress. A local benchmark
reporting defect was found: accounting failure counters were omitted from the
serialized row. Its correction and regression coverage are pushed. Exact-source
native run `49022928369` remains pending. Candidate run `49022928370` completed
with no images: DHI username/password were both unavailable to the job and the
Chainguard Python 3.12 builder returned `not found`. Release remains NO-GO;
product work does not waive container, independent science, or ratified
performance acceptance.

## Latest final-blocker evidence — 2026-12-13

The API contract work added field-level OpenAPI response schemas for
embeddings, OpenAI completion/chunk JSON, Anthropic Messages, eval exports, MCP
JSON-RPC and per-line NDJSON. Local regression and full-suite checks pass.
Native run `49009351153` built and smoke-tested AMD64/ARM64 images and generated
SBOMs; unchanged blocking Trivy scans fail with 11 HIGH findings per
architecture. Its browser run passed authentication and viewport sizing but
failed Traffic navigation because the test selected a hidden desktop link. The
selector and keyboard activation were corrected in `3011dd5`. Exact-source run
`49012705217` passed both native builds, restricted smoke and SBOM, while its
unchanged Trivy gates failed on 11 HIGH findings per architecture. Its browser
job stopped at Actionlint due to an unused shell variable in the DHI credential
diagnostic; that variable was removed in `d592a0f` and pinned local Actionlint
passes. The `237d604` workflow path-filter fix makes candidate-workflow edits
trigger native validation; exact-source run `49016604140` is queued behind the
active holdout. The holdout on `49009351153`
completed: of 108,000 scheduled offers, 5,233 were generator drops, 102,767
were admitted, and 102,766 completed valid 200 responses. Goodput among
admitted requests passed, and the gateway rejected no requests, but p99 was
1,295.5 ms, so both the zero-drop and 500 ms p99 gates failed. Peak RSS was
421,842,944 bytes (~402 MiB), with a sampled worker queue peak of 29 at a
32-worker limit. Outage recovery passed the 10 s after-probe and 40 s from
restoration timers (3.44 s and 33.55 s) and all accounting invariants; it
failed the 500 ms recovered-traffic p99 (1,218.2 ms) and the 180-success
recovery count (172). Two probes were recorded, one each for independent
OpenAI/Groq circuits. Corrected holdout `49012705217` completed with 11,499
generator drops, 96,501 admitted, 96,497 valid 200s, p99 1,556.4 ms, 418,308,096
B peak RSS (~399 MiB), and sampled queue peak 28/32. Admitted goodput (99.996%),
zero gateway rejections, memory and accounting passed; zero-drop and latency
gates failed. Recovery reached the probe 3.53 s after admission and steady
recovery 33.65 s after provider restoration, within time limits, with accounting
passing; however, only 142/180 recovery responses succeeded and steady p99 was
1,945.3 ms. All thresholds remain unchanged. Exact-source run `49016604140` at
`237d604` started the hosted browser, but sign-in failed: the setup's
authenticated API call passed while browser snapshot calls were 401. The
harness's direct DOM setter did not update React-controlled state. It now types
the temporary token through CDP keyboard events and asserts the submit button
enables before Enter; node syntax passes. The correction will trigger a fresh
browser rerun. Run `49016604140`'s 30-minute holdout is still running.

Candidate runs `49013895597` and `49014783592` were dispatched after the owner
reported configuring DHI credentials. Both runs safely detected username
present/password absent;
DHI authentication, candidate builds, smoke, SBOM and blocking scans were
skipped. The anonymous Wolfi Python 3.12 builder tag returned `not found`. No
candidate image digest or clean scan is available. The remaining DHI step is
to make the password secret available to the repository workflow (or bind its
GitHub environment explicitly). Container scans remain blocked by 11 HIGH
CVEs per architecture; Phase 4C-R and Phase 5B independent confirmation remain
blocked. Latest pushed checkpoint is `237d6046ab9ab050e52b5a88b4781b81ebe10416`
(210 commits ahead before this documentation checkpoint); `origin/main`
remains `aafd095ff5838bb174e492c8f3ec54a33c78eb59`.

## Owner-ratified targeted qualification update — 2026-12-12

The owner authorized branch-only, zero-cost public GitHub-hosted qualification,
a bounded zero-cost Qwen2.5 feasibility study, and a SQuAD 2.0 extractive-QA
development pilot with CC BY-SA 4.0 attribution/share-alike handling. The
owner also ratified the 60 rps/30 minute/concurrency 32/goodput and p99 targets
and the recovery clock: keep the 30-second single-probe cooldown, measure the
10-second SLO after eligible half-open probe admission, and cap
restoration-to-normal at 40 seconds under continuous eligible traffic. New
workflows and scripts are prepared locally, but evidence is pending and gates
remain open until those exact hosted jobs complete. Qwen2.5 is a distinct
original-weight family pair with pinned hashes; it does not validate the frozen
historical candidate. SQuAD's automatic reference comparisons are not human
review or general semantic-cache evidence. See the latest [handoff](HANDOFF.md)
and [owner packet](docs/audit/OWNER_APPROVAL_PACKET.md).

## Targeted release-blocker closure — 2026-12-12

At source checkpoint `68150b9426d2e4fc4d26450bbe41e801ba446f81`, read-only
GitHub MCP recovery of run `48993228335` verified native AMD64/ARM64 build,
restricted smoke, ONNX/auth/SQLite and SBOM steps. Both unchanged Trivy gates
still fail on 11 HIGH IDs (47 package rows, no CRITICAL). The remote browser
job verified responsive widths and initial focus only; its API backend was
unavailable. A disposable local auth flow confirmed dashboard sign-in,
snapshot and sign-out. The dashboard snapshot now has a typed validated
OpenAPI response. Full response schemas for other raw JSON routes remain a
backlog. Package closure analysis and alternative image research did not
produce a candidate build or justify package removal. Phase 4C-R and 5B
remain evidence/authorization blocked. The 10-second recovery proposal needs
owner clarification against the fixed 30-second single-probe cooldown; the
safe proposal is 10 seconds after the admitted half-open probe, up to 40
seconds from restoration under continuous eligible traffic. Details and
evidence are in [targeted blocker closure](docs/audit/TARGETED_BLOCKER_CLOSURE_2026-12-12.md)
and [owner decisions](docs/audit/OWNER_APPROVAL_PACKET.md). Release remains
**NO-GO**.

## Operation Breakthrough (release blockers; separate Phase 7 product scope)

- Alternative image research recovered the eleven remaining HIGH advisory identities and exact current local AMD64/ARM64 digests. DHI's Python 3.12 Debian 13 runtime is the leading ABI-compatible candidate, but registry access requires authentication and returned HTTP 401 here. Distroless' previous verified candidate had 19 HIGH; Wolfi and Chainguard require exact digest, ABI, SBOM and blocking-scan verification before selection. No image or package was modified without ELF/runtime evidence. See [Operation Breakthrough](docs/audit/OPERATION_BREAKTHROUGH.md).
- Latest exact-checkpoint hosted qualification (`68e3cef3fc7035dccbed5f6f2aefa8e722d3fc1c`, run `48992595881`) passed native AMD64/ARM64 build and restricted ONNX/auth/SQLite/restart smoke, plus browser viewport/focus and actionlint. Both blocking Trivy scans recorded the same 11 HIGH CVEs (47 package records, zero CRITICAL); SBOMs each contain 132 components. ARM64 retry recovered from the earlier transient GHCR DNS error. No image publication or main change.
- Historical Phase 4C-R weight linkage remains missing. A separate Qwen3 0.6B/4B MLX 4-bit exact-revision feasibility pair is proposed, not run, and cannot validate historical evidence. Frozen statistical gates remain unchanged.
- SQuAD 2.0's official CC BY-SA 4.0 terms make a narrowly scoped extractive response-validity development study feasible with attribution and ShareAlike review. It is not general semantic-cache evidence; actual model responses, independent annotation, source-group holdout, and owner-ratified gates are still required.
- Release entry requirements remain unmet. The owner separately authorized independent Phase 7 product development on 2026-12-12; this does not waive security, science, native platform, performance, operations, or approval gates. See the [Phase 7 product report](docs/audit/PHASE7_PRODUCT_ACCEPTANCE.md).

Baseline: `aafd095ff5838bb174e492c8f3ec54a33c78eb59`. Evidence and measurements are in [the baseline audit](docs/audit/BASELINE_AUDIT.md). Operational progress is in [the handoff](HANDOFF.md).

| Phase | Work | Exit criteria |
| --- | --- | --- |
| 1. Restore a Trustworthy Build | Resolve filelock and support a patched Python matrix. Synchronize package metadata, lock Python and frontend dependencies, pin build inputs, split offline and ONNX tests, and gate releases on artifact verification and vulnerability scans. | Locked installs use the declared interpreter. Scans fail on findings under the release policy. The exact wheel and each architecture's image are smoke-tested and scanned before publication. Report local verification limits separately. |
| 2. Close trust and accounting boundaries | Enforce route scopes, remove predictable credentials, migrate to opaque principals, restrict MCP egress, minimize telemetry content, and add atomic admission and settlement. | Tests prove tenant isolation and role restrictions. Concurrent requests, retries, and disconnects leave reconcilable usage and spend records. |
| 3. Stabilize inference and measure it | Contract-test provider adapters and SSE, establish explicit model capabilities, bound work off the event loop, and ship versioned exact caching. Add stage histograms and a workload harness. | SDK and provider fixtures pass. Sustained tests report error rate, p95/p99, TTFT, throughput, memory, and per-attempt cost for identified commits and workloads. |
| 4. Build an evaluation dataset and learn routing | Use one representative workload and one cheap/strong model pair. Collect paired, de-identified outcomes. Compare always-cheap, always-strong, the rule baseline, and calibrated logistic regression using prompt features and frozen embeddings. Shadow before canary. | Publish cost–quality curves with confidence intervals, worst-slice regressions, abstention rate, overhead, and cost per accepted answer. Gate promotion on an agreed quality floor. [RouteLLM](https://arxiv.org/abs/2406.18665) |
| 5. Learn when semantic reuse is safe | Audit response-validity labels and source rights before evaluating reuse. Compare exact-only, fixed cosine, and a calibrated verifier or adaptive threshold on grouped task/template splits. | Report wrong-hit risk with confidence bounds, hit rate at a ratified error budget, verification latency, and estimated avoided inference cost. Any production expansion requires separate explicit authorization and the security/privacy gates. [vCache](https://arxiv.org/abs/2502.03771) |

## Phase 7 authorization and current progress

The owner explicitly authorized independent product development for Phase 7 on
2026-12-12. This supersedes the earlier Phase 4-only scope instruction for
product work on this branch. It does not change any release gate or permit
learned feature activation. Phase 7 product work is partially implemented:
protected snapshot polling, bounded trace exports, narrow-screen section
navigation, and dialog keyboard handling were refined at `8a1691c`. Mobile and
assistive-technology verification, the complete endpoint contract audit, and a
guided budget/outage/recovery demo remain incomplete. See the [Phase 7 product
record](docs/audit/PHASE7_PRODUCT_ACCEPTANCE.md) and [final V2 acceptance
matrix](docs/audit/FINAL_V2_ACCEPTANCE.md). Targeted closure now adds route-role
and bearer/API-key authentication documentation to OpenAPI, the Anthropic raw
body schema, JSON/SSE media types, and regression tests. A route inventory is
in `docs/audit/API_CONTRACT_INVENTORY.md`; field-level response models remain
incomplete for raw JSON handlers. A controlled mock-provider demonstration
now verifies exact reuse, budget rejection, failover, cooldown, recovery and
exact settlement. Concurrent polling tests verify six-to-one auth audit
write-count reduction without removing audit events. Local browser access is
unavailable; responsive/keyboard checks are prepared in the native validation
workflow but require owner-authorized push and a remote run. See the latest
[handoff](HANDOFF.md), [owner decisions](docs/audit/OWNER_APPROVAL_PACKET.md),
and [final acceptance matrix](docs/audit/FINAL_V2_ACCEPTANCE.md). Release gates
remain blocked.

## Final V2 engineering decision — 2026-12-12

The locked project baseline passes on Python 3.11.18, 3.12.16 and 3.13.18. The
targeted final closure from `5975aa15` added API/OpenAPI regressions, a mock
budget/outage/recovery flow, concurrent polling verification, path-correct
checksum validation, and a prepared remote browser check. Full mypy, Ruff,
frontend lint/build, offline lock, clean-copy wheel resources and 198 artifact
checksums pass. The latest checkpoint and evidence are recorded in
`HANDOFF.md` and `docs/audit/FINAL_V2_ACCEPTANCE.md`. **Release decision: NO-GO.**
The container policy still rejects 11 HIGH findings on both
architectures, native hosted qualification has not run, independent 4C-R and
5B evidence is unavailable, and production workload thresholds are not
owner-ratified. Phase 7 remains partial. No learned feature is enabled.

## Phase 1 checkpoints

1. Preserve the audit and compare the hardening branch.
2. Fix Python support, package metadata, and the vulnerable dependency resolution.
3. Lock frontend dependencies, verify the build and audit, and separate offline and model integration tests.
4. Pin and verify build artifacts, wire blocking CI and release gates, and verify locally where tools are available.

## Phase 2 checkpoints

- **2A · Authentication, authorization and tenant isolation.** Explicit route roles, configured administrator credentials, opaque virtual-key principals, header authentication, scoped reports and exports, and metadata-only persistence. Keep the serving cache bounded and in memory. Upgrade existing SQLite databases without replacing hashed virtual keys or financial history.
- **2B · Egress and accounting.** Enforce MCP destination policy at the connection boundary and add atomic spend admission and settlement across streams, retries, hedges, and disconnects.

## Phase 4 checkpoints

- **4A · Dataset and protocol.** Freeze the research question, source rights, model pair, outcome and cost contracts, and label-blind split manifest. Keep grouped test and subject-disjoint shift labels out of development.
- **4B · Features and training.** Implement pre-decision features and comparable baselines. Fit engineered, frozen embedding and combined logistic models on the training groups.
- **4C · Calibration and test.** Fit calibration separately, select policies on validation, then freeze them for paired test and shift evaluation. Publish calibration, uncertainty, cost–quality curves and ablations.
- **4D · Artifacts and serving design.** Verify a safe transparent artifact and prediction parity. Specify eligibility, shadow mode, fallback and rollback with deterministic routing as the default.
- **4A-R · Learnability and data audit.** Preserve the failed historical study. Verify the paired data, quantify disagreement and oracle headroom, and register a development-only protocol for testing signed incremental benefit. [Findings](docs/research/LEARNED_ROUTING_LEARNABILITY.md)
- **4B-R.1 · Signed-benefit learning.** Compare regularized conditional-mean, joint sign and paired marginal models against cost-matched baselines in quarantined grouped folds. Require fresh paired evidence before promotion. [Results and teaching guide](docs/research/SIGNED_BENEFIT.md)
- **4B-R.2 · Representation comparison.** Compare sparse and dense features on grouped development cohorts, measure extraction cost, and retain the engineered reference when alternatives miss the evidence or resource gates. [Results and teaching guide](docs/research/REPRESENTATION_LEARNING.md)
- **4B-R.3 · Nonlinear signed-benefit estimation.** Compare quadratic ridge, two forms of gradient boosting and compact neural objectives on the frozen engineered features. Retain E0 as the research reference based on the matched-cost quality and CPU screens. [Results and reproducibility](docs/research/NONLINEAR_BENEFIT.md)
- **4B-R.4 · Constrained stochastic allocation.** Compare fractional and integer references, cost-aware policies, causal pacing and hard-budget counterfactuals on grouped development data. Freeze the independent paired evaluation and retain signed ridge. [Optimization study](docs/research/CONSTRAINED_ROUTING.md)
- **4B-R.5 · Calibration and uncertainty-aware inference.** Compare joint and signed calibration, group conformal sets, analytical and bootstrap parameter uncertainty, and selective risk on quarantined development data. Retain E0 and the analytic mixture for independent evaluation. [Research report](docs/research/UNCERTAINTY_ROUTING.md)
- **4B-R.6 · Generalization and evidence consolidation.** Align archived cohorts, audit paired confidence and feasibility, isolate engineered feature blocks and document stress and resource limits. Keep the frozen policies for confirmation. [Generalization report](docs/research/GENERALIZATION.md)
- **4C-R · Independent paired evaluation.** Ratify the frozen gates and acquire an authorized, compatible source-disjoint paired dataset. Verify model and cohort provenance before unsealing. Apply the prespecified analysis and test the exact gateway workload before considering promotion. [Acquisition checklist](docs/research/PAIRED_DATA_ACQUISITION.md)
- **4C-R.2–4 · Confirmation preparation.** Screen historical overlap, assess cohort-specific power, and run the authorized local paired analysis after the custodian approves the sealed intake. [Execution and power guide](docs/research/CONFIRMATION_EXECUTION.md)
- **4D-R · Secure and bounded observation.** Load the frozen artifact, verify numerical parity and measure the observation path against the deterministic gateway under mocked workloads. [Serving and benchmark evidence](docs/research/OBSERVATION_SERVING.md)

## Phase 5 checkpoints

- **5A / 5A-R · Correctness, data, and performance foundations.** The existing cache contract audit, paired-response risk utilities, closed-task synthetic diagnostics, and bounded SQLite/BGE profiling are complete. No response-level independently annotated cohort exists; Phase 5B learned verifier training is blocked. Exact-cache production behavior remains authoritative and semantic reuse remains narrowly guarded. See [Phase 5A evidence](docs/research/SEMANTIC_CACHE_PHASE5A.md) and [Phase 5A-R diagnostics and profile](docs/research/SEMANTIC_CACHE_PHASE5A_R.md).
- **5B · Controlled correctness evaluation.** Begin only after response-level labels, source rights, exact model provenance, grouped partitions, and owner-ratified wrong-hit and utility gates are frozen. Compare retrieval baselines and calibrated verification on identical eligible traffic; preserve exact-only production behavior unless separate promotion approval follows.
- **5C-R · Cache performance engineering.** Reproduced a local mocked gateway baseline, rejected a composite SQLite index and vector batching because their realistic-scope gains did not justify write/storage or allocation costs, and accepted bounded principal-scoped memoization of repeated semantic query embeddings. This does not change reuse decisions; 5B remains blocked. See [Phase 5C-R profile and analysis](docs/research/SEMANTIC_CACHE_PHASE5C_R.md).
- **5D-R · Cache lifecycle and concurrency — complete.** Monotonic TTL, FIFO eviction, transactional rollback, in-memory restart semantics, and single-flight boundaries are verified. Same-key cold bursts reduce duplicate embeddings; unique high-concurrency workloads show a throughput/tail-latency regression and remain documented as a trade-off. Application worker threads, not the 64-identity map, cap actual concurrent cache computation. No provider-call coalescing or production decision change. See [Phase 5D-R lifecycle and adversarial report](docs/research/SEMANTIC_CACHE_PHASE5D_R.md) and final [handoff](HANDOFF.md).
- **5E-R · Unified request-path optimization — complete.** The audit retained bounded workers and single-flight semantics, fixed an identical double digest in non-semantic cache keys, and reran a two-seed paired local gateway matrix. Cache decisions and upstream attempts matched in every paired trial; latency results were mixed and remain descriptive. Learned cache verification is still blocked. See [Phase 5E-R report](docs/research/UNIFIED_CACHE_ROUTING_EXECUTION_PHASE5ER.md) and raw profiles in `benchmarks/artifacts/phase5er/`.
- **5F-R · Secure integration and final Phase 5 verification — complete.** Audited cache identity, lifecycle, security, operator controls, accounting, streaming and failure handling; added a warm-cache authorization regression; kept runtime semantics unchanged. Phase 5 systems engineering is complete, while Phase 5B response-validity research and Phase 4C-R independent routing validation remain blocked. See [Phase 5 final verification](docs/research/PHASE5_FINAL_VERIFICATION.md).

## Phase 6 performance engineering

- **6A · Deep profiling and bottleneck identification — complete.** A matched two-seed, local mocked-gateway matrix compared `bc610a0` and `75257ccc` at concurrency 1/4/10/16/32 over exact/semantic hits, unique/mixed traffic, two principals, short/long misses, proxy misses and streaming. It added benchmark-only authentication, pipeline, key-build, cache, embedding, runtime-stage, event-loop and request-residual profiles. The digest-reuse source delta produced mixed/noisy latency differences; no new runtime optimization was accepted. Current c16 p95 remains high and outer HTTP residual is not yet isolated. See [Phase 6A report](docs/research/PHASE6A_PERFORMANCE_BASELINE.md) and [machine-readable profiles](benchmarks/artifacts/phase6ar/).
- **6B · Deep concurrency, scheduling, and tail-latency optimization — complete.** Added benchmark-only correlated client/ASGI/auth/worker/cache/SQLite/audit/serialization spans, event-loop and queue measurements, loopback versus direct-ASGI probes, a counterbalanced trace-overhead experiment, and a 1/2/4/8-worker matrix. The high-concurrency exact tail includes substantial pre-ASGI delay in the loopback harness; short-miss tails correlate with long budget reservation/settlement spans, but SQLite lock time was not isolated. No pool or production-path change was justified. Corrected a benchmark classification bug that treated any header as explicit cache bypass. The cyclic finite-country `semantic_unique` fixture is not a true unique-key workload. See [Phase 6B report](docs/research/PHASE6B_CONCURRENCY.md) and [raw profiles](benchmarks/artifacts/phase6br/).
- **6C · Financial transaction performance and memory efficiency — complete.** Added benchmark-only reserve/finalize spans, corrected the fully scoped unique-request workload, and measured local repeated/unique/mixed, multi-principal, budget-contention, provider-failure, failover and cancellation traffic at concurrency 1/4/10/16/32. `BEGIN IMMEDIATE` and full transaction p95 rise from about 0.26/1.1 ms at c1 to 20–69/22–70 ms in high-contention c16/c32 cohorts; executor wait is also visible but generally smaller. SQLite busy waiting cannot be separated from begin execution with this instrumentation. Existing indexed plans are appropriate; no query/index or production transaction change was justified. A disposable 1,000-pair accounting profile retained about 1.5 KiB traced Python state and 400 KiB of database pages; RSS is a process high-water value and not a leak measure. Traced/untraced end-to-end differences were noisy. Production routing, cache, provider and billing semantics remain unchanged. See [Phase 6C report](docs/research/PHASE6C_FINANCIAL_PERFORMANCE.md) and checksummed [profiles](benchmarks/artifacts/phase6cr/).
- **6D · Computational efficiency and resource boundedness — complete.** Profiled large-prompt cleanup, actual `RequestCacheKey.build`, canonical JSON/SHA-256 alternatives, body buffering, and paired mocked gateway workloads. Retained exact canonicalization and one-digest reuse; rejected no-op regex and streaming-serializer candidates because CPU cost/complexity outweighed narrow allocation savings. Accepted only early release of the consumed ASGI `bytearray` after creating the identical immutable replay bytes; a 9 MiB request releases about 9 MiB per in-flight downstream request without changing replay or financial behavior. The paired c16/c32 gateway results were mixed and noisy. Added the Starlette-recommended, dev-only locked `httpx2` to resolve the TestClient deprecation. See [Phase 6D report](docs/research/PHASE6D_COMPUTATIONAL_EFFICIENCY.md) and checksummed [profiles](benchmarks/artifacts/phase6dr/).

- **6E · Sustained load and recovery reliability — local verification complete.** Recorded paced loss, admission recovery, SQLite fault injection and bounded resource ownership. Fixed charged responses lost at worker saturation, saturated inference audit writes, native ONNX telemetry defaults and retained application objects after shutdown. See the [reliability acceptance](docs/research/PHASE6E_RELIABILITY.md).
- **6F · Competitive performance and release qualification — initial mock holdout failed owner-ratified thresholds; production blocked.** The 60 RPS/30-minute/c32 run missed p99 and generator-drop limits despite passing admitted goodput and bounded memory; elapsed circuit recovery passed while steady p99 did not. A terminal-accounting-state interpretation defect in the benchmark gate was corrected and requires exact-source recheck. Both Linux images pass restricted smoke but still fail blocking Trivy scans. [Final acceptance and readiness](docs/audit/PHASE6EF_FINAL_ACCEPTANCE.md)

Performance work must use repeated identical workload arms, report p50/p95/p99 and errors, retain queue and resource measures, and avoid trading security or accounting invariants for latency. Phase 4C-R independent routing validation and Phase 5B response-level cache labels remain blockers; Phase 6 does not authorize learned model training or activation.

Phase 5B remains blocked until response-level correctness labels, source rights, model provenance, grouped partitions and owner-ratified risk gates exist. Phase 4C-R remains blocked until authorized compatible paired evaluation data and required owner decisions are available. Phase 6 performance work does not authorize cache-verifier training, semantic-cache expansion or learned routing promotion.

## Phase X — maximum hardening audit

- **X.1 · Source, architecture, and correctness audit — complete.** Re-inventoried first-party, research, frontend, tests, CI, deployment, and configuration files; independently checked frozen research hashes; bounded attacker-controlled authentication state and aggregate request-body buffering; removed blanket deprecation-warning suppression; and recorded the issue register, evidence, verification limits, and X.2 backlog in [the Phase X.1 review](docs/audit/PHASE_X1_REVIEW.md). Phase 4C-R and Phase 5B remain scientific blockers. Phase 6E is paused pending explicit continuation after this hardening checkpoint.
- **X.2 · Security, dependency, and build hardening — complete.** Added locked frontend linting, strict/redacted configuration validation, bounded privacy-minimal OTLP tracing, checksum-verified actionlint/Trivy CI checks, and Kubernetes secret/root-filesystem/seccomp/image-digest hardening. Verification is recorded in [the Phase X.2 report](docs/audit/PHASE_X2_SECURITY_HARDENING.md). The pinned image is the last published 0.5.0 digest in this checkout; Docker runtime verification and advancement to a later release digest remain pending. The X.2-time model-weight limitation was resolved by the separate X.3 pinned offline ONNX job. Phase 4C-R and Phase 5B remain blocked.
- **X.3 · Maximum testing and regression recovery — complete.** Reconciled optional SciPy/sklearn skips and model-test selection; ran locked CPython 3.11/3.12/3.13 offline suites, an isolated hashed research overlay, and pinned offline ONNX tests. Research overlay: 628 passed; ONNX: 2 passed. Overall line coverage is 89.32%, branch-enabled combined coverage 86%. Lower request normalization and stream-protocol branch coverage is recorded as targeted X.4 test debt. See [X.3 matrix and review](docs/audit/PHASE_X3_TESTING.md).
- **X.4 · Concurrency, financial, and runtime correctness — complete.** Audited worker completion, cache/single-flight lifetimes, SQLite transaction and accounting boundaries, cancellation, retries, provider failure, and authorization invariants. No production runtime defect or optimization was justified. Fixed a shared-budget leak in the synthetic runtime benchmark and added a regression test; archived the corrected 70-trial profile in `benchmarks/artifacts/phasex4/`. The research overlay passed 630 tests at 89.32% line coverage; the pinned offline ONNX tests passed separately. See [the Phase X.4 report](docs/audit/PHASE_X4_RUNTIME_CORRECTNESS.md) and updated [severity-ranked issue register](docs/audit/PHASE_X1_REVIEW.md). Historical concurrent tails remain noisy benchmark findings, not a production SLA claim. X.5 subsequently completed; Phase 4C-R and Phase 5B remain blocked.
- **X.5 · Performance regression recovery — complete.** Closed the historical regression audit against preserved paired profiles, rejected unsupported causal attributions, and accepted no production optimization. Corrected a benchmark host mislabel after reconciling the artifact (`Mac14,2`) with the system inventory (M2 MacBook Air, 8 GB). The 16-worker single-flight unique-key regression, concurrent tails, and SQLite writer-admission cost remain bounded, workload-specific engineering risks. See [the X.5 closure matrix](docs/audit/PHASE_X5_PERFORMANCE_CLOSURE.md). Continue to X.6; no Phase 6E work is authorized by the performance audit. Phase 4C-R and Phase 5B remain blocked.
- **X.6 · Independent routing validation — prepared, externally blocked.** Historical weights are not pinned; public metadata does not establish compatibility. No rights-cleared disjoint cohort, owner ratification, independent custody, or authorized compute exists. The current 8 GB M2 host cannot load the exact BF16 9B/27B pair. Power scenarios remain 13,125 effective groups for marginal planning and 75,108 for conservative joint planning, with 4,640 effective groups per confirmatory slice under the existing assumptions. No outcomes were scored. See [X.6 acquisition and power report](docs/audit/PHASE_X6_INDEPENDENT_ROUTING.md). Proceed to X.7 without changing the frozen gates.
- **X.7 · Response-validity research — preparation complete; learned training externally blocked.** Reviewed current vCache cards and FreshCache related work label-blind. No candidate establishes pair-level correctness of the actual cached response, source rights, and independent custody together. Added a versioned acquisition/annotation proposal and exact zero-error risk precision table. No large dataset download, labels, paid calls, model training, or runtime change. See [X.7 report](docs/audit/PHASE_X7_RESPONSE_VALIDITY.md) and [machine-readable acquisition proposal](research/semantic_cache/phasex7_acquisition_spec.json). Phase 5B remains BLOCKED.
- **X.8 · Adversarial verification — source/test scope complete; published-image release gate blocked.** The project matrix passed CPython 3.11/3.12/3.13 and the 630-test research overlay; pinned ONNX passed separately. Fixed an unclosed test cache connection found by Python 3.13 `ResourceWarning`. Ruff, formatting, mypy, locks, npm lint/build/audit, actionlint, checksums and Trivy repository scan passed. Remote Trivy scans of the existing pinned GHCR digest for amd64 and arm64 found 18 unique HIGH CVEs and zero CRITICAL, so the image does not meet the configured release scan gate; no container runtime is installed to rebuild/smoke-test and refresh its digest. One MEDIUM trusted-registry policy finding remains for owner decision. See [X.8 report](docs/audit/PHASE_X8_ADVERSARIAL_VERIFICATION.md) and updated [issue register](docs/audit/PHASE_X1_REVIEW.md).
- **X.9 · Final hardening acceptance — engineering review complete; release qualification NOT ACCEPTED.** Reconciled every registered finding and reverified frozen artifacts and 24/174 checksums. Python matrix, research overlay, ONNX, frontend, static analysis, lock, license evidence and repository security checks are recorded in [the final acceptance report](docs/audit/PHASE_X9_FINAL_ACCEPTANCE.md). The published immutable image still fails the HIGH vulnerability gate on both architectures; no local container runtime exists for rebuilding/smoke testing. Phase 4C-R and 5B remain scientifically blocked. **Phase 6E is not ready for full gateway/release qualification; stop here.**
- **X-R · Security and scientific recovery — local engineering verified, release NOT ACCEPTED.** Fixed repeated accounting cancellation and the MCP forwarding deadline. Both rebuilt images passed restricted runtime tests, with AMD64 under emulation. Both blocking scans still fail with 11 HIGH and zero CRITICAL. Phase 4C-R lacks exact historical run-to-weight provenance and an approved independent cohort. Phase 5B lacks rights-cleared response-level outcomes and approved holdout gates. The respective approval and acquisition packets are ready for an owner decision. Performance qualification requires a representative exact-release workload. Deterministic production routing remains active. Phase 6E is unstarted. [Decision and verification matrix](docs/audit/PHASE_XR_FINAL_ACCEPTANCE.md) · [Issue register](docs/audit/PHASE_XR_ISSUES.md)
# Final blocker execution status — 2026-12-12

The locally verified final-blocker work is recorded in
[`docs/audit/FINAL_V2_ACCEPTANCE.md`](docs/audit/FINAL_V2_ACCEPTANCE.md).
Current source verification passes the locked suite (655 passed, 7 skipped, 2
deselected; 90.14% coverage), focused response-contract tests (52 passed),
static analysis, frontend build/audit, workflow syntax, locks, and 198 artifact
checksums. New authenticated browser, hosted 60 rps performance, Qwen2.5/SQuAD
development, and minimal-runtime candidate jobs are prepared but have not run
on this source revision. The published image still has 11 HIGH findings per
architecture; Phase 4C-R and Phase 5B independent acceptance remain blocked.
No learned feature is active; release remains NO-GO.
Implementation checkpoints: `a902bae` (API response contracts) and `5fe8a46`
(hosted qualification tooling). The final documentation checkpoint and hosted
evidence status are recorded in `HANDOFF.md`.
