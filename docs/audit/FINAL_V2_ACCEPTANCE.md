# SentinelGate V2 final engineering acceptance

Date: 2026-12-12
Branch: `v2/foundation-audit`
Starting checkpoint: `3c64823be39ba4806f69a0fb872e6af3b073b348`
Implementation checkpoint: `8a1691c`
Release decision: **NO-GO**. This is a locally verified engineering checkpoint, not a release candidate cleared for deployment.

## Targeted final closure from `5975aa15`

The starting worktree was verified clean at `5975aa15b7ea7038deaefb0eb97e78d3e8f9a82a`.
Source checkpoint `1c9dff2b76785199fe85012f5fe8b379205a069a` adds API contract
corrections, focused tests, checksum verification and a remote browser job.
`ea1903e4ece624f50ddc63b9d16da683c34892e8` strengthens the guided demo's
recovery and telemetry assertions. The documentation checkpoint follows.

### Findings closed or clarified

- **Historical checksums:** the earlier two-README mismatch claim was incorrect.
  Both manifest entries are `README.md` relative to their own `phase6cr/` and
  `phase6dr/` artifact directories. In each case, the original commit's bytes
  match the recorded SHA-256. The manifests were not edited. The new
  `scripts/verify_artifact_checksums.py` uses manifest-directory paths first;
  it verified all 198 entries across 26 manifests.
- **OpenAPI/API contracts:** generated docs had no custom authentication
  schemes, no body schema for the manually parsed Anthropic endpoint and no
  `text/event-stream` media type/terminal-event note for the two stream-capable
  completions. OpenAPI now documents Bearer and `x-api-key` alternatives,
  explicit public/admin/tenant route roles, the Anthropic request properties,
  JSON and SSE media types and protocol terminal events. Three focused tests
  check auth metadata, body/media contracts and route-map coverage. The
  [endpoint inventory](API_CONTRACT_INVENTORY.md) lists every routed product
  endpoint, access role, request family, response behavior and status rules.
  It also records the remaining limitation: raw JSON response handlers do not
  all expose field-level Pydantic response schemas. This is a completed audit
  with a documented schema-quality backlog, not a claim that every response
  has a machine-precise OpenAPI model.
- **Guided mock-provider flow:** one real application/API test uses in-process
  `httpx.MockTransport`: tenant authentication, one provider request followed
  by exact cache hit, 429 injection at OpenAI, Groq fallback, visible circuit
  cooldown, operator recovery, OpenAI routing recovery, zero-budget denial
  before provider dispatch, dashboard telemetry and one settled accounting row
  for each dispatched attempt. No paid provider call occurs. The test passed
  twice, including the final telemetry assertions.
- **Concurrent dashboard polling:** five concurrent sample refresh cycles
  compared six protected legacy reads per cycle with one snapshot request. All
  30 legacy plus 5 snapshot responses returned 200. Durable successful-auth
  audit rows matched the 35 requests (six vs one per cycle); provider-attempt
  rows stayed unchanged. This proves the write reduction, not a latency,
  SQLite contention or memory improvement. Durable security accountability
  remains enabled.
- **Browser:** local computer-use reports that its browser access host is
  unavailable. No local viewport, keyboard, contrast or screen-reader result
  is claimed. Added `scripts/verify_dashboard_browser.mjs`, using runner
  Chrome's built-in DevTools Protocol and Node's built-in WebSocket, and a
  browser job in `.github/workflows/native-validation.yml` for 320, 390, 768
  and 1440 px widths, overflow, named focusable controls and first Tab. The
  remote job is prepared but not run; a push authorization is required. It
  does not establish WCAG 2.2 AA conformance.
- **Git history review:** `origin/main` remains ancestor SHA
  `aafd095ff5838bb174e492c8f3ec54a33c78eb59`. The final source branch contains
  187 commits ahead at final source checkpoint `8525a4a90fb5a4704a5616852972c1fbfe53290f`
  (184 at task start plus three local commits) and no merge-base divergence.
  The scan examined 2,126 unique reachable Git objects / 1,941 unique blobs
  through source checkpoint `1c9dff2`; later commits added only demo assertions
  and documentation, which were reviewed separately. No private-key header,
  GitHub token, blob >=10 MiB or model
  weight candidate >1 MiB was found. One AWS-key-shaped test fixture and one
  provider-key-shaped sample secret file matched scanner patterns; they are
  test/sample artifacts, not production credentials. No dependency, dataset
  or model weights were added. This pattern scan is not a legal license
  opinion; upstream license receipts remain in the Phase X-R container report.

### Targeted verification

| Check | Result | Evidence / limitation |
|---|---|---|
| Focused API/demo/dashboard/accounting/auth/privacy regression selection | PASS | 192 passed in 5.02 s across six relevant test modules. The guided demo's final strengthened assertions then passed in a separate one-test rerun. |
| OpenAPI contract selection | PASS | Three checks cover auth alternatives, Anthropic request body, JSON/SSE contract and visible route-role coverage. |
| Dashboard concurrent write probe | PASS | Five paired refresh rounds; 35 responses checked; one auth event per request and no provider-attempt changes. |
| Ruff lint and format | PASS | `sentinelgate`, `tests`, and `scripts`; 132 files formatted. |
| Mypy | PASS | 61 production Python source files. |
| Frontend ESLint and production build | PASS | `npm run lint`; `npm run build` (TypeScript plus Vite). No frontend source changed. |
| Artifact checksums | PASS | `uv run --locked python scripts/verify_artifact_checksums.py`: 198/198 across 26 manifests. |
| Offline lock | PASS | `uv lock --check --offline`, 86 packages. |
| Clean wheel packaging | PASS | Built from a temporary clean source copy; exactly one dashboard HTML, JS and CSS. Wheel installed offline with `--no-deps` into an isolated target using the existing locked interpreter environment; packaged dashboard resource imported successfully. A fully new empty venv could not resolve all dependencies offline because some dependency wheels were uncached; this is not reported as a full offline dependency installation. |
| Remote workflow YAML / browser script syntax | PASS | PyYAML found browser and multi-architecture jobs; `node --check` passed. |
| Actionlint | BLOCKED | `actionlint` is unavailable; no tool was installed. |
| Remote browser/native AMD64/ARM64 runs | BLOCKED | Requires owner-authorized branch push; no remote workflow was triggered. |
| Full 3-version suite, research overlay, ONNX and security/container scans | CARRIED FORWARD / NOT REPEATED | No dependency, model, inference, cache policy, image or research artifact changed. Baseline remains 643 locked project passes, 7 optional skips and 2 model deselections per Python 3.11/3.12/3.13; research overlay baseline 652. Existing dual-architecture image scans retain 11 HIGH each. |

### Owner actions and final disposition

The consolidated [owner approval packet](OWNER_APPROVAL_PACKET.md) requests
branch-push/workflow authorization; native ARM runner confirmation;
authenticated hardened registry access or approved alternative; Phase 4C-R
data/provenance/custody/compute decisions; Phase 5B rights/reviewer/holdout
decisions; and ratification or replacement of clearly labeled proposed
production workload targets. No approval is assumed.

**Final decision: NO-GO for V2 release and GitHub synchronization.** Local
engineering work is checkpointed, but raw-response field schemas, browser run,
actionlint, 11 HIGH image findings, native architecture qualification,
Phase 4C-R independent evidence, Phase 5B reviewed response outcomes and
owner-ratified performance gates remain open. No learned routing/cache feature
was activated, no image was published, no remote write was performed and no
historical evidence was altered.

| Local checkpoint | Purpose |
|---|---|
| `5975aa15b7ea7038deaefb0eb97e78d3e8f9a82a` | Verified task starting checkpoint. |
| `1c9dff2b76785199fe85012f5fe8b379205a069a` | OpenAPI/auth/SSE fixes, regression tests, checksum verifier, browser workflow and script. |
| `ea1903e4ece624f50ddc63b9d16da683c34892e8` | Guided demo recovery and telemetry assertion. |
| `8525a4a90fb5a4704a5616852972c1fbfe53290f` | Handoff, roadmap, issue register, API inventory, owner packet and acceptance report. |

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
| Phase 7 product | PARTIAL | Snapshot polling, bounded exports, narrow-screen navigation, modal focus handling, mock-provider budget/outage recovery walkthrough, API inventory and OpenAPI auth/body/SSE contracts are implemented and locally tested. Browser qualification remains blocked; raw-response field models remain incomplete. |
| Container security and deployment | FAIL / BLOCKED | Both recorded Linux image scans still have 11 HIGH and zero CRITICAL findings; the unchanged blocking policy rejects them. Native AMD64/ARM64 workflow has not run on hosted native runners. |
| Final engineering verification | PARTIAL | Python 3.11/3.12/3.13 locked baselines, frontend checks, full mypy, Python/npm audits, offline lock, clean wheel and checksum manifests pass from prior and current evidence. Actionlint and remote browser/native runs remain blocked. |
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
| Checksum manifests | PASS | 26 manifests, 198 entries. All 198 pass when artifact-local manifest paths are resolved relative to their manifest. Both historical README bytes match their originating Git revisions; no manifest was changed. See `scripts/verify_artifact_checksums.py`. |
| Actionlint | BLOCKED | `actionlint` is not installed in this environment. No system tool was installed. |
| Trivy / container scans | FAIL (blocking policy) | Prior verified AMD64 and ARM64 scans each report 11 HIGH, zero CRITICAL. No new base image was pulled or scanned; no finding was suppressed. |
| Native AMD64/ARM64 hosted qualification | BLOCKED | Workflow exists but was not pushed or triggered. User authorization to push a reviewed validation branch and confirmation of hosted ARM64 runner availability remain required. |
| Mobile viewport / assistive technology | BLOCKED | CUA browser host returned unavailable. CSS and keyboard handling received code review/build checks only; no WCAG 2.2 AA conformance claim. |
| API contracts | PARTIAL | Complete endpoint inventory, access roles, request families, response/status descriptions, and stream protocols are recorded in `API_CONTRACT_INVENTORY.md`; OpenAPI now documents auth, Anthropic request body and SSE. Raw-response field-level schemas remain unavailable on several routes. |
| Git integrity / diff | PASS | `git diff --check`; final `git fsck --full` is recorded at final checkpoint. Read-only scan examined 185 branch commits / 2,126 objects, found no private key or GitHub token and left existing dangling objects untouched. |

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
6. Authorize the branch-only native/browser workflow run and review the resulting browser evidence; screen-reader and contrast review remain outstanding.

## Checkpoints

| Checkpoint | Purpose |
| --- | --- |
| `3c64823be39ba4806f69a0fb872e6af3b073b348` | Phase 7 implementation baseline at session start. |
| `8a1691c` | Consolidated audited dashboard snapshot, bounded exports, compact navigation, expanded modal focus loop and refreshed packaged assets. |
| See final handoff commit | This acceptance matrix, issue reconciliation, handoff and roadmap status. |
