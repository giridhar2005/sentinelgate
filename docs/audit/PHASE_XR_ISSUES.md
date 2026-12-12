# Phase X-R issue register

Recovered from `e42118b` and the [X.9 acceptance record](PHASE_X9_FINAL_ACCEPTANCE.md). Severity refers to observed engineering impact. Scientific prerequisites have no vulnerability severity. Earlier reproductions, regression names and artifact references are preserved in the linked reports.

| Issue | Severity | Finding, root cause and component | Remediation and acceptance evidence | Status | Checkpoint |
|---|---|---|---|---|---|
| X1-01 | P1 | Concurrent ASGI request bodies exceeded the process payload budget. The limit applied to individual requests. | Security middleware reserves process bytes before replay and releases them on every exit. Saturation, disconnect and byte-preservation tests. | FIXED | `2e54f65` |
| X1-02 | P2 | Failed-auth IP state grew without bounds or synchronized access. | Bounded LRU and per-address window. Capacity and lockout tests. | FIXED | `2e54f65` |
| X1-03 | P2 | Evaluation sample probability lacked bounds. | Finite `[0,1]` config validation. Negative, oversized and nonfinite fixtures. | FIXED | `2e54f65` |
| X1-04 | P2 | Legacy budget, evaluation and repair fields imply capabilities the gateway does not use. | Reference documents compatibility behavior. Public migration or retirement requires owner decision. Preserve financial enforcement. | EXTERNALLY BLOCKED | `fb3b7a7` |
| X1-05 | P2 | OTLP exporter lacked an HTTP request producer. | Privacy-minimal span production, bounded export and lifecycle tests. | FIXED | `fb3b7a7` |
| X1-06 | P3 | Frontend lint referenced an absent tool and dashboard failure paths hid errors. | Locked ESLint, retryable error UI, response validation and CI lint. Frontend build and lint verification. | FIXED | `fb3b7a7` |
| X1-07 | P2 | Configuration silently accepted unknown fields. | Strict redacted validation and configuration fixtures aligned with documented schema. | FIXED | `fb3b7a7` |
| X1-08 | Scientific | Routing weight-run linkage, independent paired outcomes, custody, ratification, compute and exact gateway evidence are missing. | Require the frozen Phase 4C-R protocol or a separately approved new-pair study. | EXTERNALLY BLOCKED | `283cca4`, `e42118b` |
| X1-09 | Scientific | Equivalent prompts and diagnostic fixtures do not provide independent labels on actual reused responses. | Require licensed response-level evidence, provenance, adjudication and grouped holdout with ratified gates. | EXTERNALLY BLOCKED | `fe1b00b`, `e42118b` |
| X1-10a | P2 | Single-flight unique c16 synthetic throughput 4,556 → 3,365 req/s. Same-key encoder work fell 16 → 1. | Use representative duplicate-rate evidence and paired measurements before changing bounded coordination. | UNRESOLVED | `4b0ebc3` |
| X1-10b | P2 | Concurrent semantic-hit and short-miss tails vary by harness and trial. | Repeat only a new attributable hypothesis with matched boundaries. | UNRESOLVED | `4b0ebc3` |
| X1-10c | P2 | Exact-hit loopback delay includes pre-ASGI scheduling. Phase 3D uses different source and boundaries. | Avoid cross-run percentile subtraction. Production attribution requires a representative matched workload. | UNRESOLVED | `4b0ebc3` |
| X1-10d | P2 | SQLite writer admission serializes at `BEGIN IMMEDIATE`. Internal busy waiting is not separately measured. | Keep isolation and durable transaction ordering. Use correlated lock/scheduling evidence before changing execution. | UNRESOLVED | `401bbb6`, `4b0ebc3` |
| X1-10e | P2 | A consumed mutable buffer remained live alongside the immutable ASGI replay. | Release consumed buffer early. Byte equality and bounded resource checks. Transient copy peak remains by design. | FIXED | `4d99c2a` |
| X1-10f | P2 | Executor contention and Phase 3D high-load 503s remain workload-dependent. | Preserve bounded admission. Exact artifact and deployment-specific sustained load remain outside X-R. | UNRESOLVED | `271ccef`, `4b0ebc3` |
| X4-01 | P2 | A benchmark shared a low budget with later workload cells. | Scope the limit to the contention case. Harness regression verifies subsequent normal cells. | FIXED | `5bcb3eb` |
| X4-02 | P2 | Report mislabeled Mac14,2 as an M4 Pro. | Corrected to M2 MacBook Air from artifact and platform inventory. Timing bytes preserved. | FIXED | `4b0ebc3` |
| X8-01 | P1 | Old pinned deployment image failed Trivy with 18 HIGH and zero CRITICAL per architecture. | Build, scan and restricted-smoke current-source images before a reviewed digest update. Retain full blocking policy. | EXTERNALLY BLOCKED | `cd250ee`, `eec8bca` |
| X8-02 | P2 | Test-owned SQLite connection leaked a 3.13 `ResourceWarning`. | Test closes in `finally`. Rerun 3.13 with warnings fatal. | FIXED | `cd250ee` |
| X8-03 | P2 | Trivy MEDIUM KSV-0125 flags GHCR under scanner registry-trust policy. | Keep visible pending owner registry/provenance policy. | EXTERNALLY BLOCKED | `cd250ee` |
| X8-04 | P3 | `py-rust-stemmers` metadata incomplete. Two locked platform-specific packages absent on macOS. | MIT verified from installed license. Inspect wheel licenses for conditional dependencies separately. | UNRESOLVED | `cd250ee` |
| XR-01 | Verification | Seven project-only research skips and two split ONNX cases. Missing optional dependencies or intentionally separate marker. | Install the hash-locked research overlay and run the pinned offline ONNX selection separately. | NON-DEFECT | `745cc8d`, `cd250ee` |
| XR-02 | Verification | npm skips optional `fsevents` install script under the npm allow policy. | Retain policy and declare the optional platform notice. Lint, TypeScript and production build evidence. | NON-DEFECT | `fb3b7a7`, `cd250ee` |
| XR-03 | Documentation | X.6 prose reversed raw and effective sample counts and mislabeled joint branch planning. | Corrected prose and preserved original thresholds and planning outputs. | FIXED | `e42118b` |
| XR-04 | Verification | Lower branch coverage in request-policy and stream translation. No failed assertion established. | Exercise existing targeted and full suites. Add regression coverage when a defect is reproduced. | NON-DEFECT | `745cc8d`, `cd250ee` |
| XR-05 | P1 | Dual-architecture restricted runtime, recovery, SBOM/provenance and release verification are incomplete. | Keep per-platform build/smoke/scan evidence distinct from host tests and historical image scans. | UNRESOLVED | `eec8bca` |

The [X.1 issue register](PHASE_X1_REVIEW.md), [X.4 reproductions](PHASE_X4_RUNTIME_CORRECTNESS.md), [X.5 workload disposition](PHASE_X5_PERFORMANCE_CLOSURE.md) and [X.8 verification](PHASE_X8_ADVERSARIAL_VERIFICATION.md) contain the original commands and evidence.
