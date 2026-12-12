# Phase X-R final release acceptance

**Release decision: NOT ACCEPTED.** Target date December 30, 2026. Both locally rebuilt images fail security acceptance. Independent routing and cache response-validity evidence remain pending. Phase 6E is unstarted.

## Confirmed defects and corrections

- Repeated cancellation could strand a durable provider reservation before dispatch or interrupt the wait for settlement. Durable SQLite work now drains through repeated cancellation. Regression cases verify released pre-dispatch reservations and exact, single settlement. No changes to isolation or pricing. [Runtime evidence](PHASE_XR_RUNTIME.md)
- The MCP proxy's per-operation timeout did not bound total forwarding time. An absolute 30-second deadline now closes the response while retaining the pinned destination, TLS and forwarding policy. [Runtime evidence](PHASE_XR_RUNTIME.md)
- Restricted Linux images exposed an ONNX SDK device-ID persistence warning and unnecessary telemetry initialization. The image now opts out through the SDK's documented control. The published image also contained outdated packaging utilities and OS packages. Current source removes runtime pip and its bundled bootstrap wheel and pins available Debian fixes. [Container evidence](PHASE_XR_CONTAINER.md)
- The earlier X.8 prose omitted one CVE present in both original reports. The new inventory records all 18. The build-backend audit now uses verified requirement hashes. A smoke-harness assertion was corrected to check kernel mount flags after QEMU reported inconsistent `statvfs` flags. [Evidence register](PHASE_XR_ISSUES.md)

The 70-pair coordination study observed half as many encoder calls with coordination enabled at 16 workers and eight duplicate pairs per wave. The paired median p95 change was −0.502 ms and the paired median throughput change was +21.24% in that synthetic cell. The older 16-worker unique-case throughput regression is preserved. The synchronized-wave comparison did not reproduce a material unique penalty. These results support retaining the current production implementation and SQLite durability. [Performance evidence](PHASE_XR_PERFORMANCE.md)

## Verification matrix

The runtime test source was `f6ebe2123d99a8894a8bd04ce18698685ce3cc71`. The later workflow-only audit correction was separately verified. Detailed local logs and full image artifacts are at `/private/tmp/sg-xr-evidence`. The project matrix and overlay were installed with uv 0.13.12 from the committed locks. The matrix, overlay and ONNX tests used `-W error::ResourceWarning`.

| Check | Result | Evidence |
|---|---|---|
| CPython 3.11.18 locked project offline | PASS | 626 passed, 7 optional research skips, 2 ONNX deselected, 89.41% line coverage. |
| CPython 3.12.16 locked project offline | PASS | 626 passed, 7 optional research skips, 2 ONNX deselected, 89.41% line coverage. |
| CPython 3.13.18 locked project offline | PASS | 626 passed, 7 optional research skips, 2 ONNX deselected, 89.41% line coverage. |
| CPython 3.12.16 hash-locked research overlay | PASS | 644 passed, 2 ONNX deselected, 89.41% line and 86.25% combined line/branch coverage. Covered 1,485 of 1,946 branches. |
| Pinned ONNX integration | PASS | Five model snapshot hashes verified offline. 2 passed, 1 optional SciPy collection skip, 632 deselected. |
| Adversarial security, accounting, cache, concurrency and stream boundaries | PASS | 245 selected tests passed in the focused run. Targeted cancellation and MCP negative controls failed on the old production source and passed on the corrected source. |
| Ruff lint | PASS | `ruff check sentinelgate research tests scripts benchmarks`. |
| Ruff formatting | PASS | 238 files checked with the same scope. |
| Mypy | PASS | 141 modules, including production, both research trees and the new benchmark. |
| Frontend ESLint | PASS | Clean locked npm installation and `npm run lint`. |
| Frontend TypeScript | PASS | `npm exec --offline -- tsc -b`. |
| Frontend production build | PASS | `npm run build` with Vite 8.4.2. |
| Python dependency audit | PASS | 43 production, 81 dev and one hash-verified build package had zero known findings on the host. Clean wheel audit found zero across installed third-party packages. |
| npm dependency audit | PASS | `npm audit --audit-level=info --json` reported zero findings. |
| Actionlint and release-gate review | PASS | Checksum-verified actionlint 1.7.12, shell syntax and static workflow checks. Native remote CI execution remains separate. |
| Trivy repository scan | PASS | Zero vulnerabilities/secrets and MEDIUM KSV-0125 for GHCR registry trust. The configured repository policy reports the finding. |
| Linux AMD64 image vulnerability gate | FAIL | 11 unique HIGH, zero CRITICAL. Release enforcement remains blocking. |
| Linux ARM64 image vulnerability gate | FAIL | 11 unique HIGH, zero CRITICAL. Release enforcement remains blocking. |
| Restricted AMD64 runtime | PASS | QEMU 10.2.3, non-root restart, health/ONNX, SQLite, auth/cache and no-charge sandbox. |
| Restricted ARM64 runtime | PASS | Native ARM64 guest, same restricted restart and invariants. |
| Per-image SBOM, local provenance and archive checksums | PASS | Both CycloneDX component inventories and local BuildKit records verified. |
| Native release CI and organizational attestations | BLOCKED | Require approved native jobs and qualifying scans. Local evidence does not include native AMD64 execution or a signature. |
| Dependency license evidence | PASS | Conditional `colorama` BSD-3-Clause and `win32-setctime` MIT verified from hash-locked wheels. `py-rust-stemmers` MIT verified from bundled text. |
| Windows runtime validation | NOT APPLICABLE | The release image matrix targets Linux AMD64 and ARM64. |
| Offline lock | PASS | `uv lock --check --offline` resolved 86 entries. |
| Wheel and source distribution | PASS | Two builds identical by `cmp`, isolated wheel CLI/HTTP tests passed. Wheel SHA-256 `92192f60369fad8f917b5567d863839b2453989f83524e0cf42c06e0f08ff257`; sdist `8d237def3fa65083b9443e9911b59af94a5e567e02270dc6fe8bf1e7073c6978`. |
| Artifact checksums and frozen model/protocol | PASS | All 24 historical manifests and 174 entries rehashed. Candidate and protocol SHA-256 unchanged. New evidence digests checked separately. |
| Git integrity and diff | PASS | Strict `git fsck`, `git diff --check`, clean final tracked worktree. Existing dangling blobs preserved. |

Project-only skips are explicit optional SciPy/scikit-learn coverage. Those tests execute in the overlay. Model tests run in their separate pinned job. The local unpublished wheel version is outside PyPI advisory coverage. npm retained the optional `fsevents` script notice. Anonymous model-fetch and Debian noninteractive setup notices came from provision/build. The local rootless runner reported helper-unit and cleanup notices. It finished both shutdowns and checks confirmed no remaining test containers or volumes. The APT signature check passed under the verified QEMU 10.2.3 after the earlier failure. Trivy's severity-source notices identify the sources used for the recorded scan. The completed Python selections reported zero warnings.

## Exact image decisions

| Platform | Current local image manifest | Restricted smoke | Published → local unique findings |
|---|---|---|---|
| Linux AMD64 | `sha256:fa32c0dfa4b46fc0e5e15b41b207b10d5fd1d29220881945f81714a01f8163ba` | PASS under emulation | HIGH 18 → 11, CRITICAL 0 → 0 |
| Linux ARM64 | `sha256:ed388cc35451ec98cec0784021c3de7087b1491381565d5d77ccf67b02641fe4` | PASS native | HIGH 18 → 11, CRITICAL 0 → 0 |

Both scans exited 1 under the existing all-severity policy. The exact historical package findings, remaining advisories, base digests, current OCI configs and indexes, scan and SBOM hashes, and in-toto references are recorded with the [container evidence](PHASE_XR_CONTAINER.md#verified-runtime-rebuild).

## Remaining decisions

| Gate | Decision and evidence still required |
|---|---|
| Container security | **FAIL.** The published digest had 18 HIGH and zero CRITICAL per architecture. Local remediated images have 11 and zero, respectively. Exact patches or a supported compatible base and fresh blocking scans are required. |
| AMD64 deployment | **BLOCKED.** Source image built and smoke-tested on QEMU. Require native approved CI, clean scan and deployment digest review. |
| ARM64 deployment | **BLOCKED.** Native VM smoke passed. Require clean native release scan and reviewed published digest. |
| Production runtime correctness | **PASS within tested local paths.** External provider and Kubernetes production qualification remain separate. |
| Financial correctness | **PASS for local atomicity and controlled dispatch.** Nonzero reserve/settle, retries, cancellation and tenant invariants were tested. No live provider billing was exercised. |
| Phase 4C-R scientific readiness | **BLOCKED.** Original weight-run linkage, licensed disjoint paired cohort, frozen-gate ratification, approved compute/cost ceiling and independent custody are pending. No independent score. [Owner approval packet](../research/PHASE_XR_ROUTING_RECOVERY.md) |
| Phase 5B scientific readiness | **BLOCKED.** Actual cached responses, licensing, annotation and untouched groups plus ratified risk/coverage/latency gates remain pending. No training or independent response-level outcomes. [Acquisition plan](../research/PHASE_XR_CACHE_RECOVERY.md) |
| Performance qualification | **BLOCKED** pending representative exact-release workload. Historical and new synthetic results remain bounded to their harnesses. |
| Phase 6E | **UNSTARTED and BLOCKED for release qualification.** Requires scoped authorization, a qualifying image and representative traffic. |
| Final release | **NOT ACCEPTED.** Preserve deterministic routing, cache policy, spending controls, vulnerability thresholds and existing frozen research. |

## Checkpoints and requirement coverage

Recovered `e42118b` after `2dc111e`. Local commits cover foundation `1f92714`, runtime package pins `1c36c46`, restricted smoke and CI records `9634159`, first dual-arch image verification `222f9cd`, routing study packet `fb1ea91`, response reference and annotation plan `720f9bb`, performance registration `0993eef` and evidence `997e96c`, runtime corrections `f6ebe21`, and hashed backend audit `f5cae43`. The closing report and handoff are recorded in the final local checkpoint.

Requirements 1–4 reconcile the foundation; 5–14 have package-level evidence, both local architectures and preserved release blockers. Requirements 15–20 and 22 have the recovered records, separate pinned study and owner packet; 21 remains externally blocked. Requirements 23–27 and the blocked pathway of 30 have the annotation and acquisition plan; 28–29 depend on authorized labels. Requirements 31–33 have paired diagnostics and a documented no-change decision. Requirements 34–38 have reproduced fixes, controlled checks and the table above. Requirements 39–40 are tracked in the master register, roadmap and handoff. No data with protected outcomes were acquired, no charges were incurred and no remote Git refs or deployment artifacts were published.
