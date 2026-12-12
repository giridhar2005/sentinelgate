# SentinelGate V2 final engineering acceptance

Date: 2026-12-12
Branch: `v2/foundation-audit`
Starting checkpoint: `3c64823be39ba4806f69a0fb872e6af3b073b348`
Implementation checkpoint: `8a1691c`
Release decision: **NO-GO**. This is a locally verified engineering checkpoint, not a release candidate cleared for deployment.

## Decision

Independent Phase 7 work was explicitly authorized. This report closes the two
confirmed local defects fixed in this pass and records the remaining product
qualification gaps. It does not override the release gates. The deterministic
router remains the production default; learned routing and learned response
reuse remain disabled.

## Consolidated acceptance matrix

| Phase / gate | Status | Evidence and remaining acceptance condition |
| --- | --- | --- |
| Phase 0 foundation | PASS | Baseline audit and recovery handoffs remain the source of historical evidence; `aafd095` is the common ancestor of local work and remote `main`. |
| Phases 1–3 production foundation | PASS | Authentication, tenant isolation, accounting, bounded work and provider/stream contracts are covered by the locked suite and prior X-R acceptance. No new defect in these paths was found in this pass. |
| Phase 4A-R–4B-R.6 research | PASS | Frozen protocol, candidate and negative results remain unchanged. Historical artifacts were not edited. |
| Phase 4C-R independent validation | BLOCKED | The historical run-to-exact-weight/tokenizer/configuration provenance and authorized independent cohort/custody are still unavailable. New-pair work remains a separately versioned proposal, not validation of the frozen candidate. |
| Phase 4D-R serving | PASS | Observation-only and disabled-by-default behavior remains verified. No learned routing activation. |
| Phase 5A-R diagnostics | PASS | Synthetic and constrained diagnostic results remain scoped to their declared domains. |
| Phase 5B response validity | BLOCKED | No authorized independently reviewed actual-response labels, sealed grouped holdout, or owner-ratified risk/coverage gates. |
| Phase 6E reliability | PASS (local) | Prior reliability report and tests remain valid; no production database or external provider was used in fault tests. Deployment qualification is separately blocked. |
| Phase 6F performance qualification | BLOCKED | Preserve the historical 1.22 s burst p99 and the 30.48 s post-outage probe. Production targets are not owner-ratified; no performance improvement is claimed in this pass. |
| Phase 7 product | PARTIAL | Snapshot polling, bounded exports, narrow-screen navigation and improved modal focus handling are implemented. Mobile/screen-reader review, all-route schema/status documentation, clean-install journey, and complete guided budget/outage demo remain incomplete. |
| Container security and deployment | FAIL / BLOCKED | Both recorded Linux image scans still have 11 HIGH and zero CRITICAL findings; the unchanged blocking policy rejects them. Native AMD64/ARM64 workflow has not run on hosted native runners. |
| Final engineering verification | PARTIAL | Python 3.11/3.12/3.13 locked suites, frontend checks, full mypy, Python/npm audits, offline lock and clean temporary wheel inventory pass. Two historical README entries in checksum manifests no longer match current documentation. |
| Phase 7 completion / release | NO-GO | The remaining product gaps and all inherited science, security, deployment and owner-approval gates prohibit completion and release acceptance. |

## Confirmed defects and changes

| Finding | Root cause | Correction | Verification | Status |
| --- | --- | --- | --- | --- |
| Dashboard audit-write amplification | The 10-second React refresh made seven protected calls. Each successful protected request correctly persisted a durable `auth.success` event, including while the tab was hidden. | Added admin-protected `/api/dashboard/snapshot`, reusing the existing scoped read handlers, and changed the UI to one snapshot request per refresh. Hidden tabs defer polling. Every refresh still creates exactly one durable auth event. | `test_dashboard_snapshot_is_admin_only_and_emits_one_auth_audit`; locked suite on three Python versions. This deterministically cuts auth audit rows per refresh from 7 to 1 (six fewer, 85.7%); no latency or SQLite contention speedup is claimed. | FIXED at `8a1691c` |
| Unbounded trace export | JSONL and CSV exports passed unchecked `limit` values to SQLite. SQLite treats negative `LIMIT` as unlimited and both handlers materialize the rows and response body. | Constrained both query parameters to `1..500`; invalid values now return 422 before database access. | Six boundary cases cover `-1`, `0`, and `501` for both formats; tenant privacy suite passes. | FIXED at `8a1691c` |
| Narrow-screen section navigation missing | Desktop links were hidden below 1180px without a compact replacement. | Added an accessible, horizontally scrollable compact section nav with 44px minimum link height. | ESLint and production build pass. Actual mobile viewport verification remains blocked by unavailable browser host. | FIXED in code; visual qualification BLOCKED |
| Modal focus loop omitted controls and failed when focus escaped | The selector covered only a subset of focusable controls and did not recover focus from outside the dialog. | Added visible-link, button, input, select, textarea and editable-element handling; focus is returned inside the dialog on Tab. | ESLint and production build pass. Full keyboard/screen-reader interaction was not available. | FIXED in code; accessibility qualification BLOCKED |

No new authentication bypass, cross-principal data leak, or financial-accounting defect was confirmed. Existing reservation, exactly-once settlement, quota, cancellation and restart guarantees remain covered by prior evidence and the current locked suite.

## Verification results

| Check | Status | Evidence |
| --- | --- | --- |
| Locked project tests, Python 3.11.18 | PASS | `643 passed, 7 skipped, 2 deselected`, strict resource/unraisable warnings. |
| Locked project tests, Python 3.12.16 | PASS | `643 passed, 7 skipped, 2 deselected`, strict resource/unraisable warnings. |
| Locked project tests, Python 3.13.18 | PASS | `643 passed, 7 skipped, 2 deselected`, strict resource/unraisable warnings. |
| Coverage | PARTIAL | Phase 6E recorded 89.57% line coverage. Coverage was not remeasured for this UI/API refinement, and branch coverage is not claimed. |
| Test-count reconciliation | PASS | Phase 7 checkpoint was 632 passes. The new snapshot route adds four dynamic auth-policy cases and one snapshot regression; six export boundary cases add six more, for 643. From 634 to 632, `/dashboard` left four dynamic protected-route cases (no token, invalid token, tenant-role probe, admin-token probe) because it is now intentionally public; two focused regressions were added (public shell with protected metrics, and audit display filtering), for net −2. The direct boundary test verifies unauthenticated shell access, unauthenticated metrics rejection and authorized metrics access. No security assertion was weakened. |
| Research overlay | PASS (prior evidence) | 652 tests in Phase 6F acceptance. Not repeated because no research source, frozen artifact, or overlay dependency changed. |
| Pinned ONNX integration | BLOCKED (not repeated) | No pinned model artifact was present for this UI/API change. The prior real-ONNX result is preserved in Phase X-R acceptance; this change did not modify inference or model code. |
| Ruff lint / format | PASS | `ruff check sentinelgate tests scripts`; `ruff format --check sentinelgate tests scripts` (130 files at final source verification). |
| Mypy | PASS | Full `mypy sentinelgate`: 61 source files. |
| Frontend ESLint | PASS | `npm run lint`, zero warnings allowed. |
| Frontend TypeScript / production build | PASS | `npm run build`, TypeScript and Vite 8.4.2. Bundles: JS 57.46 KiB gzip; CSS 8.94 KiB gzip. |
| Dashboard wheel packaging | PASS | Clean temporary source copy built a wheel with exactly one dashboard HTML, JS and CSS. Wheel SHA-256: `983a409a192e359715bd1f673ea4e6f61f5b69a74c7fb2c59749027ff28047fd`. Assets: `index.html` `060c6622…`; JS `78d89b03…`; CSS `c04f59c6…`. |
| Offline lock | PASS | `uv lock --check --offline`. Locked 86 packages. `filelock` is pinned to 4.3.3. |
| Python dependency audit | PASS | `pip-audit --disable-pip --require-hashes` against an offline exported dev lock: no known vulnerabilities. The latest public `main` daily audit used older `filelock 4.2.10` and failed on 30 advisories; this branch's patched lock audits clean. |
| npm dependency audit | PASS | `npm audit --audit-level=high`: zero vulnerabilities. |
| Dependency license verification | PASS (prior evidence) | Phase 6F checksum-bound receipts verify BSD-3-Clause `colorama`, MIT `win32-setctime`, and bundled MIT `py-rust-stemmers`. No Python or frontend lock changed in this refinement; this prior audit was not repeated. |
| Checksum manifests | PARTIAL | 26 manifests, 198 entries. 196 match. Two historical manifests (`phase6cr`, `phase6dr`) also hash the mutable root `README.md`; both README hashes differ after documented product corrections. No benchmark/research payload mismatch was found. Those historical manifests were preserved, not rewritten. |
| Actionlint | BLOCKED | `actionlint` is not installed in this environment. No system tool was installed. |
| Trivy / container scans | FAIL (blocking policy) | Prior verified AMD64 and ARM64 scans each report 11 HIGH, zero CRITICAL. No new base image was pulled or scanned; no finding was suppressed. |
| Native AMD64/ARM64 hosted qualification | BLOCKED | Workflow exists but was not pushed or triggered. User authorization to push a reviewed validation branch and confirmation of hosted ARM64 runner availability remain required. |
| Mobile viewport / assistive technology | BLOCKED | CUA browser host returned unavailable. CSS and keyboard handling received code review/build checks only; no WCAG 2.2 AA conformance claim. |
| API contracts | PARTIAL | All routed endpoints are covered by the app's explicit route-role matrix. New snapshot and export-boundary behavior has regression coverage. Full per-endpoint request/response schema, status-code and streaming contract coverage remains outstanding; generated OpenAPI still lacks complete typed responses for several raw-response routes. |
| Git integrity / diff | PASS | `git diff --check`, `git fsck --full`; it reported 12 dangling blobs and no integrity errors. All dangling objects were left untouched. |

The seven skips are optional dependency/platform cases documented by the prior locked suite; the two deselections are the separately marked ONNX/model integration cases. No test was skipped to mask a failing assertion. The research-overlay result is carried forward, not represented as a fresh run.

## Container, scientific, and performance blockers

- **Container:** no new base image was pulled or scanned in this pass. The latest verified images retain 11 HIGH and zero CRITICAL findings each; the unchanged blocking policy still fails. The exact local build indices are AMD64 `sha256:5508cae103e3e6aae30dbb3730c04a90a1d60df3a2476a2f2a9dd794c6fd3718` and ARM64 `sha256:bd0755548baf417aea6cd5bc6c61c99f9ae62387a27419f78492da892e0f2ed4`; the corresponding manifest digests are `sha256:11f1e4fc740d98cd7b614fbc25a909eb92f4de44eed1744da363d0d4e5457bc8` and `sha256:d791cf48f5b84125601e8d720a54ff1747ac75b8adcd9da3146ff87a20216b62`. Archive SHA-256 values are `275c78a9287643cd9a25493a0e87d90881100bbfda0524d2bfc48a5bb8b25b96` and `2d49efe48e253f864d144ca2c73b2079a7985c7e101197ca452ef6103108e222`. The same unresolved IDs are CVE-2025-69720, CVE-2026-119373, CVE-2026-119374, CVE-2026-119379, CVE-2026-16742, CVE-2026-54369, CVE-2026-76642, CVE-2026-78408, CVE-2026-78409, CVE-2026-78410 and CVE-2026-9538. Per-package records, installed versions and scanner/database evidence are preserved in [Phase X-R container findings](OPERATION_BREAKTHROUGH.md) and [the exact image artifact](../../benchmarks/artifacts/phase6f/release-images.json). No finding was suppressed. The latest GitHub `main` daily supply-chain run failed; it is not evidence that the local branch's image passed.
- **Phase 4C-R:** historical model identifiers do not establish exact weights. Require the original run manifests, immutable weight and tokenizer revisions/hashes, inference settings, authorized source-disjoint cohort, independent custody, unchanged frozen gates and owner-approved compute. A separately versioned new pair cannot be called validation of the historical candidate.
- **Phase 5B:** require rights approval, actual response-level examples, independent reviewers/adjudication, grouped partitions, sealed holdout, and ratified wrong-hit/coverage/latency/subgroup gates. SQuAD 2.0 extractive research remains a proposal only.
- **Performance:** preserve 1.22 s burst p99 and 30.48 s post-outage probe. No owner-ratified production workload thresholds or new paired request-path performance experiment were completed here. Consolidated dashboard request count is a deterministic write-count reduction, not a latency benchmark.
- **Product:** complete a safe guided demo with a disposable mock configuration and real application flows for client auth, exact reuse, budget rejection, provider outage/circuit recovery, security event and dashboard telemetry. Browser verification remains pending; the older `scripts/record_demo.py` targets retired selectors and was not run.

## GitHub synchronization and owner actions

Read-only GitHub MCP authentication and repository access succeeded. Remote
[main](https://github.com/giridhar2005/sentinelgate/commit/aafd095ff5838bb174e492c8f3ec54a33c78eb59)
is `aafd095ff5838bb174e492c8f3ec54a33c78eb59`; the public
[daily supply-chain audit](https://github.com/giridhar2005/sentinelgate/actions/runs/48978446729)
failed on the old dependency resolution and is not local release evidence. The verified starting local
checkpoint was 181 commits ahead and had no commits unique to `origin/main`.
The new local source and report checkpoints add two commits. Nothing was pushed,
published, merged or triggered. The connector confirmed repository write
permission, but permission was not used.

The read-only object-history scan examined 2,098 objects unique to the local
branch ancestry. Credential-shaped strings were confined to tests, sample
configuration, and legacy demonstration fixtures; no private-key block,
GitHub token, or actual production credential was identified. The scan found
no individual blob at least 10 MB and this work added no dataset or model
weights. This is a pattern-based repository review, not a formal license/legal
audit or a claim that every historical source dataset is approved. The latest
public CI status and exact remotes must be re-fetched immediately before any
future push. The current local branch is not a release-ready image source.

Owner actions required:

1. Supply authenticated registry access or approve a compatible alternative runtime, then rebuild and pass the unchanged blocking scans for both architectures.
2. Authorize a branch push for the existing non-publishing native validation workflow and confirm ARM64 runner availability.
3. Supply historical model provenance or approve a separate model-pair study; authorize rights-cleared data, independent custody, compute and costs, and freeze the applicable gates.
4. Ratify the response-validity data rights, reviewers, holdout design, and wrong-hit/coverage/subgroup criteria.
5. Ratify burst, sustained-load and outage-recovery production targets.
6. Approve the remaining guided demonstration scope and provide a browser/assistive-technology verification surface.

## Checkpoints

| Checkpoint | Purpose |
| --- | --- |
| `3c64823be39ba4806f69a0fb872e6af3b073b348` | Phase 7 implementation baseline at session start. |
| `8a1691c` | Consolidated audited dashboard snapshot, bounded exports, compact navigation, expanded modal focus loop and refreshed packaged assets. |
| See final handoff commit | This acceptance matrix, issue reconciliation, handoff and roadmap status. |
