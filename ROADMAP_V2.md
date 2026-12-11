# SentinelGate v2 roadmap

Baseline: `aafd095ff5838bb174e492c8f3ec54a33c78eb59`. Evidence and measurements are in [the baseline audit](docs/audit/BASELINE_AUDIT.md). Operational progress is in [the handoff](HANDOFF.md).

| Phase | Work | Exit criteria |
| --- | --- | --- |
| 1. Restore a Trustworthy Build | Resolve filelock and support a patched Python matrix. Synchronize package metadata, lock Python and frontend dependencies, pin build inputs, split offline and ONNX tests, and gate releases on artifact verification and vulnerability scans. | Locked installs use the declared interpreter. Scans fail on findings under the release policy. The exact wheel and each architecture's image are smoke-tested and scanned before publication. Report local verification limits separately. |
| 2. Close trust and accounting boundaries | Enforce route scopes, remove predictable credentials, migrate to opaque principals, restrict MCP egress, minimize telemetry content, and add atomic admission and settlement. | Tests prove tenant isolation and role restrictions. Concurrent requests, retries, and disconnects leave reconcilable usage and spend records. |
| 3. Stabilize inference and measure it | Contract-test provider adapters and SSE, establish explicit model capabilities, bound work off the event loop, and ship versioned exact caching. Add stage histograms and a workload harness. | SDK and provider fixtures pass. Sustained tests report error rate, p95/p99, TTFT, throughput, memory, and per-attempt cost for identified commits and workloads. |
| 4. Build an evaluation dataset and learn routing | Use one representative workload and one cheap/strong model pair. Collect paired, de-identified outcomes. Compare always-cheap, always-strong, the rule baseline, and calibrated logistic regression using prompt features and frozen embeddings. Shadow before canary. | Publish cost–quality curves with confidence intervals, worst-slice regressions, abstention rate, overhead, and cost per accepted answer. Gate promotion on an agreed quality floor. [RouteLLM](https://arxiv.org/abs/2406.18665) |
| 5. Learn when semantic reuse is safe | Audit response-validity labels and source rights before evaluating reuse. Compare exact-only, fixed cosine, and a calibrated verifier or adaptive threshold on grouped task/template splits. | Report wrong-hit risk with confidence bounds, hit rate at a ratified error budget, verification latency, and estimated avoided inference cost. Any production expansion requires separate explicit authorization and the security/privacy gates. [vCache](https://arxiv.org/abs/2502.03771) |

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

## Phase 6 performance-engineering backlog

Prioritize measurement before implementation:

1. Diagnose concurrent queue and event-loop tail latency. Phase 5E's mocked 16-concurrency miss p95 was 149–162 ms and semantic-hit p95 55–63 ms; separate worker wait, event-loop lag, mock/provider time and cache stages.
2. Profile large eligible request-key construction and its temporary memory. The bounded 9 MiB digest microprofile fell from about 35.8 ms to 18.2 ms after duplicate-digest removal; this leaves linear serialization and hashing cost near the 10 MiB request limit.
3. Investigate pinned ONNX embedding CPU/queue contention. At the 1,024-entry synthetic profile, embedding p95 was about 6.37 ms versus SQL 0.68 ms and vector scoring 0.62 ms.
4. Reassess single-flight's unique-request overhead with the application's actual worker count and narrow eligibility. Its isolated 16-worker unique synthetic result lost about 26% throughput, while repeated cold identities reduced encoder calls 16-to-1; do not add workload-aware bypass without duplicate-rate evidence.
5. Revisit SQLite query/index work only if the production-cap query shape changes. The previously tested index cost more storage and insertion time than it saved at current candidate sizes.

Phase 5B remains blocked until response-level correctness labels, source rights, model provenance, grouped partitions and owner-ratified risk gates exist. Phase 4C-R remains blocked until authorized compatible paired evaluation data and required owner decisions are available. Phase 6 performance work does not authorize cache-verifier training, semantic-cache expansion or learned routing promotion.
