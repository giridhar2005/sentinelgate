# SentinelGate V2 final engineering acceptance

Date: 2026-12-12
Branch: `v2/foundation-audit`
Starting checkpoint: `3c64823be39ba4806f69a0fb872e6af3b073b348`
Implementation checkpoint: `8a1691c`
Release decision: **NO-GO**. This is a locally verified engineering checkpoint, not a release candidate cleared for deployment.

## Latest final-blocker execution update — 2026-12-12

Starting remote branch head was `5301e8dcaf4bef3a5cee1289548053e8edc02204`;
`git fetch origin` confirmed the development branch still points there and
`origin/main` remains `aafd095ff5838bb174e492c8f3ec54a33c78eb59`. The current
local work adds field-level response models on additional health, dashboard,
analytics/tier, and virtual-key success paths; an authenticated Chrome workflow;
a 60 rps/30 minute open-loop qualification plus outage recovery cell; a
separate pinned Qwen2.5/SQuAD development feasibility project; and exact-source
minimal/DHI image candidate workflows. None of those new hosted workflows has
run yet; their exact-source outcomes must be recorded after branch sync.

Local verification on the current source: the locked project suite reports
**655 passed, 7 skipped, 2 deselected**, with **90.14%** statement coverage
(85% required). The two deselections remain model integration tests; seven
optional dependency cases remain skipped. The focused API/dashboard/tier/key
selection reports **52 passed**. Ruff and formatting pass for the changed
Python trees; mypy passes for all 61 production Python files. Frontend ESLint,
TypeScript/production build and `npm audit --omit=dev` pass with zero findings.
Actionlint, browser script syntax, both committed lock checks, all 198 artifact
checksums (26 manifests), `git diff --check`, and Python compilation pass.
The research project's Linux CPU PyTorch lock cannot be installed offline on
this Apple Silicon host; no local model/data downloads occurred. Its execution
is delegated to the already authorized public hosted job, not counted as a
local pass. The currently available browser bridge is unavailable; the new
authenticated browser workflow has no remote result yet.

One genuine type-check defect in the new tier response models was corrected by
validating catalog and assignment rows into their declared Pydantic item types.
The focused tests and full suite pass after that correction. No image was built
locally, no CVE was suppressed, no research labels/results were fabricated,
and learned routing/cache remain disabled. The prior current-source scans still
show **11 distinct HIGH CVEs per architecture**; exact image candidates and
scans await hosted execution. The 30-minute performance target remains
unmeasured until its hosted job completes.

Verified local implementation checkpoints: `a902bae` (API response contracts
and tests), followed by `5fe8a46` (workload harness, browser flow, image
candidates and separately locked feasibility study). The acceptance/handoff
documentation update is the final local checkpoint. The history and credential
pattern preflight covers the new diff and finds no credential/private-key
match; the new files contain no weights, private dataset or image archive.
The model/source licensing scope is Apache-2.0 for the pinned Qwen revisions
and CC BY-SA 4.0 for the SQuAD-derived pilot, with attribution and ShareAlike
preserved. The feasible normal branch push is authorized and prepared after
the documented checks. Release status stays **NO-GO** pending hosted
exact-source evidence, zero-HIGH scans, remaining dynamic API contracts, and
independent scientific acceptance.

### First exact-source hosted execution and recovery

Run `49002892548` at `28b107e5fcb62bf242a885f6c9133d789d7a4a12` completed the
separate CPU feasibility job successfully and uploaded the attributed pilot
artifact (3,721 bytes; SHA-256 `ff7226206a2493004d373b193f354d4f446068fcdfe47ba3a5d341f4e7192b8b`).
The workflow verified the pinned model license/revisions/files, installed
Python 3.12.16 and the hash-locked research dependencies, and generated the
bounded SQuAD training-source outputs. The exact response-level artifact is
retained by Actions; no reference match is treated as human review or
confirmatory evidence. The artifact content has not been independently
reanalyzed locally.

Run `49002892491` exposed three setup defects before the target experiments:
Docker rejected `PYTHON_BASE_IMAGE` because its `ARG` was declared after the
first `FROM`; the soak setup inherited `HF_HUB_OFFLINE=1` before fetching the
pinned BGE encoder; and the browser fixture set `DEMO_MODE=true`, which
intentionally admits unauthenticated loopback demo requests and therefore
invalidated the expected 401 check. Both native image builds and the 30-minute
holdout stopped before image generation/Trivy or offered traffic. Those root
causes are corrected in the next local changes: the base arg is global; the
encoder prefetch is online while the measured run stays offline; the browser
uses `DEMO_MODE` unset (auth remains enforced, no configured provider keys
select the deterministic sandbox). Run `49002892485` also stopped at the same
Docker build issue. DHI pull/build/scan steps were skipped because the
owner-managed `DHI_USERNAME`/`DHI_PASSWORD` secrets are not configured; no DHI
candidate result exists. These exact-source jobs must be rerun after the
correction; no candidate Trivy findings are available from this failed run.

Run `49003523837` at `7f2dce078738cb2ea45f4f69304e0307dcd3b845` corrected
the Python patch-version selection and BGE prefetch setup sufficiently to
complete setup, but its holdout command failed before offered traffic because
the benchmark was invoked as a script outside its importable package and the
runner selected a different locked-environment interpreter. The command now
uses `python -m benchmarks.gateway_soak` with Python 3.12.16 explicitly for
setup, execution, and gate evaluation. No performance result is inferred from
that failed run. The same run completed exact-source native AMD64/ARM64 builds
and restricted application smokes; its unchanged full-severity Trivy scans
failed on the known 11 HIGH CVEs (zero CRITICAL). Its browser job passed
authenticated sign-in and dashboard API checks, then detected two unnamed
compact controls. Their accessible names have been added. The browser flow is
being strengthened to activate navigation, filtering, dialogs, and sign-out
through keyboard events rather than DOM clicks. No full browser result is
claimed until a new exact-head run passes.

The former Debian runtime package-pruning experiment is closed as infeasible:
APT refused removing `libacl1`, `liblastlog2-2`, `libsystemd0`, and `libudev1`
because essential `coreutils`/`login` packages declare `Pre-Depends`; it did
not produce an image and no dependency metadata was altered. A Wolfi/Chainguard
same-ABI Python candidate is prepared with Python 3.12 tags and immutable base
index capture. The public `latest` image currently tracks Python 3.15 and is
therefore unsuitable for this Python 3.12 locked/native-wheel qualification.
Chainguard documents version-stream tags and an entitlement boundary for
versioned private streams. The next hosted run will test registry availability;
if unavailable, no candidate build or scan is claimed and owner-managed access
remains the only route to that candidate. DHI likewise remains skipped without
its registry credentials. The blocking Trivy policy is unchanged.

## Owner-approved final blocker execution — status at 2026-12-12

The owner authorized a normal branch-only push and free public-hosted runs,
the distinct Qwen2.5 zero-cost development feasibility study, and a SQuAD 2.0
training-source pilot subject to CC BY-SA 4.0 attribution/share-alike. The
owner ratified 60 scheduled requests/s for 30 minutes at concurrency 32,
>=99.9% admitted goodput, normal successful-response p99 <=500 ms, zero normal
cell generator drops or gateway rejection, zero duplicate/unfinalized
settlements, zero accepted unauthenticated requests, and a 1 GiB process RSS
engineering guard. The 30 s single-probe cooldown is retained; the 10 s
recovery window begins at eligible half-open probe admission, with <=40 s from
restoration under continuous eligible traffic. An 8-example per arm model
feasibility workflow, authenticated Chrome flow, 30-minute loopback benchmark,
and minimal-runtime image comparison are prepared in the working tree only;
they have not yet produced hosted evidence.

Run `48997382800` executed pushed source
`5301e8dcaf4bef3a5cee1289548053e8edc02204`: the pre-existing native AMD64 and
ARM64 image builds, restricted runtime/ONNX/auth/SQLite tests and SBOM
generation passed; both blocking Trivy scans still failed; the pre-existing
static dashboard responsive/focus job passed. The authenticated browser,
minimal-pruning/DHI candidates, research feasibility, and ratified performance
workloads were added after that run and remain pending their exact-source
hosted execution. Therefore no result is inferred from the earlier jobs.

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
| Actionlint | PASS (hosted) | Run `48991383574`, pinned actionlint 1.7.12 checksum-verified by `scripts/run_actionlint.sh`. |
| Remote browser / native AMD64 / ARM64 | PARTIAL | Browser and actionlint passed on run `48991383574`; AMD64/ARM64 native build and restricted smoke passed on run `48991279381`; blocking vulnerability scans fail on findings. The later ARM retry hit transient GHCR DNS failure. |
| Full 3-version suite, research overlay, ONNX and security/container scans | CARRIED FORWARD / NOT REPEATED | No dependency, model, inference, cache policy, image or research artifact changed. Baseline remains 643 locked project passes, 7 optional skips and 2 model deselections per Python 3.11/3.12/3.13; research overlay baseline 652. Existing dual-architecture image scans retain 11 HIGH each. |

### Owner actions and final disposition

The consolidated [owner approval packet](OWNER_APPROVAL_PACKET.md) requests
authenticated hardened registry access or approved alternative; Phase 4C-R
data/provenance/custody/compute decisions; Phase 5B rights/reviewer/holdout
decisions; and ratification or replacement of clearly labeled proposed
production workload targets. No approval is assumed.

**Final decision: NO-GO for V2 release. GitHub branch synchronization succeeded.** Local
engineering work is checkpointed, but raw-response field schemas, browser run,
actionlint, 11 HIGH image findings, native architecture qualification,
Phase 4C-R independent evidence, Phase 5B reviewed response outcomes and
owner-ratified performance gates remain open. No learned routing/cache feature
was activated, no image was published, no main update or merge was performed, and no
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
| Phase 7 product | PARTIAL | Snapshot polling, bounded exports, narrow-screen navigation, modal focus handling, mock-provider budget/outage recovery walkthrough, API inventory and OpenAPI auth/body/SSE contracts are implemented and locally tested. Remote viewport/initial-focus checks pass; authenticated browser flow, complete keyboard journey and assistive-tech review remain incomplete; raw-response field models remain incomplete. |
| Container security and deployment | FAIL / BLOCKED | Hosted exact-source AMD64/ARM64 scans each found 11 unique HIGH CVEs (47 package records), zero CRITICAL; unchanged blocking policy rejects both. Native builds and restricted smokes pass. |
| Final engineering verification | PARTIAL | Python 3.11/3.12/3.13 locked baselines, frontend checks, full mypy, Python/npm audits, offline lock, clean wheel and checksum manifests pass from prior and current evidence. Hosted actionlint and limited Chrome checks pass; vulnerability gate remains failing and full accessibility qualification is incomplete. |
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
| Trivy / container scans | FAIL (blocking policy) | Hosted native scans on run `48991279381` each found 47 HIGH package records / 11 unique CVEs, zero CRITICAL; no HIGH fix version was available in the report. SBOM generated for both architectures; no finding suppressed. |
| Native AMD64/ARM64 hosted qualification | PARTIAL / BLOCKED | Exact-source builds, restricted non-root/read-only/no-cap smoke, health/readiness, ONNX, auth, exact cache, SQLite integrity/restart, and accounting probes passed on run `48991279381`. Both architecture scans fail unchanged blocking policy due 11 HIGH CVEs. A later ARM retry on run `48991383574` failed before build on transient GHCR DNS timeout. |
| Mobile viewport / keyboard browser check | PASS (limited) | Hosted Chrome artifact from run `48991383574`: no horizontal overflow at 320/390/768/1440 px; first Tab focused the named dashboard home link. Frontend preview had no API backend and logged disconnected snapshot requests. This is not a full keyboard journey, screen-reader or WCAG 2.2 AA audit. |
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
2. Branch push and hosted ARM64 entitlement are complete; see runs `48991279381` and `48991383574`.
3. Supply historical model provenance or approve a separate model-pair study; authorize rights-cleared data, independent custody, compute and costs, and freeze the applicable gates.
4. Ratify the response-validity data rights, reviewers, holdout design, and wrong-hit/coverage/subgroup criteria.
5. Ratify burst, sustained-load and outage-recovery production targets.
6. Review the completed limited browser artifact; complete authenticated-flow, screen-reader and contrast verification before asserting accessibility qualification.

## Remaining-action checklist

- [x] Push reviewed development history after security/privacy/licensing preflight; verify remote branch and unchanged `main`.
- [x] Run hosted native AMD64/ARM64 build, restricted smoke, SBOM and unchanged blocking Trivy policy. Build/smoke pass; both image scans fail on 11 HIGH CVEs.
- [x] Run hosted actionlint and responsive/initial keyboard checks; artifact reviewed.
- [ ] Obtain authenticated DHI registry access or approve a technically compatible alternative with provenance/license review; remediate all HIGH findings and rebuild both architectures.
- [ ] Complete a fresh exact-head ARM64 retry if necessary after the recorded GHCR DNS transient.
- [ ] Approve Phase 4C-R provenance/new-pair scope, rights-cleared cohort, independent custody/reviewers, frozen gates and compute ceiling; then execute only under that approval.
- [ ] Approve Phase 5B rights, reviewers/adjudicator, sealed grouped holdout and frozen risk/coverage/subgroup/latency gates; collect legitimate actual-response labels.
- [ ] Ratify or replace proposed production workload targets and complete performance qualification.
- [ ] Complete remaining full keyboard, screen reader, contrast and authenticated browser workflow checks; no WCAG conformance is claimed.
- [ ] Reassess release only after all applicable gates above pass. Current decision: **NO-GO**.

## Checkpoints

| Checkpoint | Purpose |
| --- | --- |
| `3c64823be39ba4806f69a0fb872e6af3b073b348` | Phase 7 implementation baseline at session start. |
| `8a1691c` | Consolidated audited dashboard snapshot, bounded exports, compact navigation, expanded modal focus loop and refreshed packaged assets. |
| See final handoff commit | This acceptance matrix, issue reconciliation, handoff and roadmap status. |


## GitHub synchronization and hosted qualification — 2026-12-12

- Preflight verified the clean reviewed branch at `53ed2e352ba9d1bb4c028906da83b202041a8555`, 188 commits ahead of remote `main`, and 198/198 checksum entries across 26 manifests. The two credential-shaped history matches were inspected as synthetic test/placeholders; no real secret, private key, sensitive artifact, private data or newly introduced license concern was found. Full history scan scope and limitations remain as documented above; two subsequent workflow-only commits were reviewed.
- Authorized ordinary Git push created `origin/v2/foundation-audit`; no force push, merge, main update, image publication or release. The branch advanced normally to `302ba6691e2aa7185ea43a63fb70cdeeaa99e43c`, then `4592a825e372aeced9b6b42e9f3fa601bc53cc21`. Remote main remained `aafd095ff5838bb174e492c8f3ec54a33c78eb59`; current branch is 190 commits ahead.
- Initial run `48990231466` exposed a 39-character setup-node pin and missing `v` prefix in Trivy version. These were corrected. Run `48991279381` built exact source on native AMD64 and ARM64 and passed restricted runtime smoke on both. It generated CycloneDX SBOMs with 132 components per architecture and blocking JSON Trivy reports. AMD64 image config digest: `sha256:0dd5e703970c059a0594eb569eacff46de8a144c60543b3869b30bcfe1d43221`, archive SHA-256 `8f3a56459f7004b9b7187f9344fadcaa12793f448649facafe1da84939feda11`, uploaded artifact digest `sha256:46c7d4e85e886383e81b4f68ba81af94a12fd3a9c94df316d787e628c0dae54e`. ARM64 image config digest: `sha256:515bbcef3240a450a23c3320f8a3986e083f4006a55ae00260513c5d391bd429`, archive SHA-256 `4311371acaf53752949426d41e1a4f930c15e1c82477acafa757f4502bbeae75`, uploaded artifact digest `sha256:941c94a3ab77c1ead343b8091d95bbb1aebbc489177232b14fc7b3441610e5a5`.
- Both reports contain 192 total package records (70 LOW, 59 MEDIUM, 47 HIGH, 16 UNKNOWN), zero CRITICAL, and the same 11 unique HIGH IDs: CVE-2025-69720; CVE-2026-119373, CVE-2026-119374, CVE-2026-119379; CVE-2026-16742; CVE-2026-54369; CVE-2026-76642; CVE-2026-78408, CVE-2026-78409, CVE-2026-78410; CVE-2026-9538. All 47 HIGH records have no fixed-version value in this scan result. The gate remains blocking. No package was removed or scan policy altered.
- Run `48991383574` passed setup-node, locked npm build, actionlint 1.7.12, Chrome responsive checks at 320/390/768/1440 px and initial keyboard focus. Its browser artifact records no overflow and first Tab focus on “SentinelGate dashboard home”; the API backend was absent, so this does not establish authenticated product-flow or WCAG conformance. Its AMD64 scan still failed the unchanged Trivy gate; its ARM retry failed before build due hosted-runner DNS timeout resolving `ghcr.io`. Earlier run `48991279381` provides successful native ARM build/smoke/scan evidence.
- Remote actionlint found and drove a small ShellCheck correction in the wheel checksum command and browser readiness loop. Local actionlint and `git diff --check` pass. Original push preflight tests/manifests remain applicable; workflows-only commits do not change application code, dependency locks, frozen artifacts or image build instructions.
- DHI registry credentials remain unavailable. No alternative image or newer base was built on hosted infrastructure. The 11 CVEs remain release blockers. Phase 4C-R, Phase 5B and owner-ratified performance targets remain unapproved and unresolved. Release decision: **NO-GO**.


### Latest exact-checkpoint hosted evidence

Run `48992595881` executed commit `68e3cef3fc7035dccbed5f6f2aefa8e722d3fc1c`. Native AMD64 and ARM64 builds and restricted runtime smoke passed; full-severity Trivy remained blocking on 47 HIGH package findings mapped to the same 11 CVEs, with zero CRITICAL. Both SBOMs contain 132 components. AMD64: image digest `sha256:9f57333479c68f440187c0d9c7b7086800f15fabb041893acff1babfe2354c93`, archive SHA-256 `acf34ab130ee9907f800dab1a0d27bfe8d3a12c684bf8563d6796427c21ab13d`. ARM64: image digest `sha256:5e509e9025e10ef5f74411a7f5a148d49b005b3e005d427bb1cc05b5fcc40f2c`, archive SHA-256 `b71c02b9599f36de50da29733842fa917d7bb084794d4f94db77fcac3e0e8f35`. GitHub artifact ZIP digests: AMD64 `sha256:821292c240d90caacfd4f223b0b66592faa66281ffa9b1a3979cd6919c0820e2`; ARM64 `sha256:f27edfed7f965cf71a50956ba266dd63c29aee5d1b2aa8f2acd14605bde06257`; browser `sha256:a022c3ab5542d7760d57c8a55875f67dcc3eb2424cd88a49ff1062efbcd27a5b`. The same run passed actionlint and the limited Chrome check at all four viewport widths. This remains a **NO-GO** release because the vulnerability gate fails and Phase 4C-R, Phase 5B, and owner performance decisions remain unresolved.
