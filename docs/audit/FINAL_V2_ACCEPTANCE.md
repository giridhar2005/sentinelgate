# SentinelGate V2 final engineering acceptance

Date: 2026-12-13
Branch: `v2/foundation-audit`
Starting checkpoint: `3c64823be39ba4806f69a0fb872e6af3b073b348`
Implementation checkpoint: `8a1691c`
Release decision: **NO-GO**. This is a locally verified engineering checkpoint, not a release candidate cleared for deployment.

## Latest final-blocker execution update — 2026-12-13

Starting remote branch head was `5301e8dcaf4bef3a5cee1289548053e8edc02204`;
latest pushed checkpoint is `bdf3336e9570efc55e5f206aff6c28071c81df46`
(213 commits ahead of main), and
`origin/main` remains `aafd095ff5838bb174e492c8f3ec54a33c78eb59`. Commits
`ec60ec4`, `cb11260` and `3011dd5` add typed response schemas, correct the
benchmark accounting and provider-probe invariants, and fix a browser harness
selector. Exact-source native run `49012705217` passed AMD64/ARM64 builds,
restricted runtime smoke and SBOM, but unchanged blocking Trivy scans fail on
11 HIGH findings per architecture. Its browser job found an unused variable
in the DHI credential diagnostic and stopped before Chrome startup. The
variable was removed in `d592a0f`, and Actionlint passes locally. Run
`49016604140` built and smoked both native architectures, generated SBOMs, and
failed unchanged blocking scans. Chrome launched; the gateway setup's
authenticated request returned 200, but browser dashboard requests returned
401. The first harness adjustment in `31e8fca` still failed that authenticated
flow in run `49018768466`; the precise browser-side cause remains unresolved.
A token-safe diagnostic and explicit Tab-to-submit keyboard flow are in the
current local diff. This is not evidence of a product authorization defect:
the hosted setup request and sandbox API request succeeded.
Browser diagnostic artifact `16635376851` (2,953 bytes) has SHA-256
`6445de90cadcb71937bf5fce0d3e579be9332d89fdfd9e3ed4c33a28026313fc`.
Corrected holdout `49012705217` completed with 108,000 scheduled, 11,499
generator drops, 96,501 admitted, and 96,497 valid 200 responses. Admitted
goodput was 99.996%; p99 was 1,556.4 ms, peak RSS 418,308,096 B, worker queue
peak 28/32, gateway rejections zero, and accounting invariants passed. Zero-drop
and p99 gates failed. Recovery made one probe for each provider, reached
recovery 3.53 seconds after probe admission and 33.65 seconds after restoration,
and passed accounting, but only 142/180 responses succeeded and steady p99 was
1,945.3 ms. The holdout failed unchanged criteria. Holdout
raw-data artifact 16635311906 is 185,858,171 bytes with artifact SHA-256
`d3ecd91830ad7d9869c1049f0005e996f0eb68849566777ebee45cc57d1802fd`.
The `237d604` holdout also failed its accounting invariant, but its exported row
omitted component diagnostics because the result was copied before those fields
were attached. The current local source corrects this evidence-ordering defect
and adds a regression test; it does not reclassify the earlier result as a
production accounting failure or a pass. Run `49018768466` at `31e8fca` passed
native builds and restricted smoke, failed both unchanged Trivy scans, and
failed the hosted sign-in flow. Its holdout remains in progress; no outcome is
reported yet. The reporting/browser/workflow correction commit `93a73ca` is
pushed; native run `49022928369` is pending against `93a73ca`. Candidate run
`49022928370` completed against that source without building images: neither
DHI credential was available to the workflow, and Chainguard's pinned Python
3.12 builder tag returned `not found`.
`49009351153` completed with 108,000 scheduled, 5,233 generator
drops, 102,767 admitted and 102,766 valid responses; admitted goodput passed,
but p99 (1,295.5 ms) and zero-drop targets failed. Peak RSS was 421,842,944 B;
worker queue peak 29/32; no gateway rejections and accounting invariants
passed. Recovery had one probe each for OpenAI and Groq, recovered 3.44 s after
probe admission and 33.55 s after restoration, but produced only 172 of the
required 180 successful recovery responses and a steady p99 of 1,218.2 ms.
The 10/40-second bounds and accounting passed; overall recovery qualification
failed. Targets were not changed.

After the owner reported configuring `DHI_USERNAME` and `DHI_PASSWORD`,
candidate runs `49013895597` and `49014783592` were dispatched. Both
architecture jobs still
reported the username present but password unavailable to the workflow. DHI
login, digest resolution, image build, smoke, SBOM and Trivy steps were skipped.
The anonymous Wolfi Python 3.12 builder tag returns `not found`. No candidate
image, digest or scan exists. The prior unresolved 11 HIGH findings therefore
remain. The secret must be available at the repository scope or its GitHub
environment must be explicitly bound to the job; do not transmit secret values
through chat.

Locked project suite on Python 3.11.18, 3.12.16, and 3.13.18 reports **658
passed, 9 skipped per interpreter**; coverage was not measured. Focused
benchmark profile tests report **10 passed**. Mypy passes on 64 applicable
files; Ruff and formatting checks pass; frontend ESLint, TypeScript and
production build pass; npm production audit reports zero vulnerabilities.
Pinned Actionlint 1.7.12, offline lock verification, all 198 artifact
checksums across 26 manifests, browser-script syntax and `git diff --check`
pass. Field-level raw response schemas cover embeddings, OpenAI completion and
chunk JSON, Anthropic Messages, evaluation exports, MCP JSON-RPC and NDJSON
records. Provider extensions remain allowed. The hosted browser workflow has
not yet completed its full authenticated flow. Existing Brave verified
keyboard sign-in, Traffic navigation, matching and empty request filtering,
virtual-key dialog open/Escape with focus return, keyboard sign-out, and
controlled degraded refresh against a disposable loopback SQLite instance. A
single no-credential sandbox response seeded the filter. Run `49012705217`
stopped at Actionlint before hosted browser startup; the lint defect is fixed in
`d592a0f`, but no fresh hosted browser result exists. The research project's
Linux CPU PyTorch lock cannot
be installed offline on this Apple Silicon host; no local model/data downloads
occurred.

One genuine type-check defect in the new tier response models was corrected by
validating catalog and assignment rows into their declared Pydantic item types.
The focused tests and full suite pass after that correction. No image was built
locally, no CVE was suppressed, no research labels/results were fabricated,
and learned routing/cache remain disabled. The current-source scans still show
**11 distinct HIGH CVEs per architecture**. Candidate `49013895597` produced
no image because the DHI password was not available to the workflow and the
public Wolfi Python 3.12 builder tag was not found. The ratified 30-minute
  holdout `49009351153` failed the reported performance gates; corrected
  provider-probe holdout `49012705217` is active.

Verified local implementation checkpoints: `a902bae` (API response contracts
and tests), followed by `5fe8a46` (workload harness, browser flow, image
candidates and separately locked feasibility study). The acceptance/handoff
documentation update is the final local checkpoint. The history and credential
pattern preflight covers the new diff and finds no credential/private-key
match; the new files contain no weights, private dataset or image archive.
The model/source licensing scope is Apache-2.0 for the pinned Qwen revisions
and CC BY-SA 4.0 for the SQuAD-derived pilot, with attribution and ShareAlike
preserved. Normal branch pushes and zero-cost hosted qualification are
authorized and the current source is synchronized. Release status stays
**NO-GO** pending an accessible zero-HIGH image, independent scientific
acceptance, workload gate success and completion of the authenticated browser
journey.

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
  Field-level OpenAPI response contracts now cover the raw JSON families
  previously missing them: embeddings, completion/chunk, Anthropic, evaluation,
  MCP and JSONL-line payloads. CSV and SSE remain their actual text media types;
  dynamic provider extensions remain allowed. No schema is claimed for
  transport errors the route does not own.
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
| Phase 6F performance qualification | FAIL (fresh qualification running) | Historical run `49004790040` and holdout `49009351153` both failed p99 and zero-generator-drop gates. Run `49009351153`: 108,000 scheduled, 5,233 generator drops, 102,767 admitted, 102,766 valid 200s; admitted goodput passed, p99 1,295.5 ms failed, RSS 421,842,944 B passed, worker queue peak 29/32, gateway rejections zero, accounting passed. Recovery: 2 provider-specific probes; 3.44 s after probe / 33.55 s from restoration passed; 172/180 recovered successes and 1,218.2 ms steady p99 failed; accounting passed. Corrected one-probe-per-provider run `49012705217` is active. Preserve prior 1.22 s burst p99 and 30.48 s post-outage probe. Targets unchanged. |
| Phase 7 product | PARTIAL | Snapshot polling, bounded exports, narrow-screen navigation, modal focus handling and the mock-provider budget/outage walkthrough are implemented and locally tested. Raw JSON response schemas cover embeddings, completion/chunk, Anthropic, evaluation, MCP and export-line payloads. Local Brave verified keyboard sign-in, navigation, both request filter outcomes, virtual-key dialog/Escape focus return, sign-out and degraded refresh. The exact-source hosted browser run stopped at Actionlint before Chrome startup; local fix is in `d592a0f`. No screen-reader/WCAG conformance claim. |
| Container security and deployment | FAIL / BLOCKED | Hosted exact-source AMD64/ARM64 scans each found 11 unique HIGH CVEs (47 package records), zero CRITICAL; unchanged blocking policy rejects both. Native builds and restricted smokes pass. |
| Final engineering verification | PARTIAL | Python 3.11/3.12/3.13 locked baselines, frontend checks, mypy on changed source, Python/npm audits, offline lock, wheel and checksum manifests pass from prior and current evidence. Hosted actionlint passes. Exact `8d5f5ef` Chrome run passed sign-in, viewport checks, navigation and filtering, then failed the keyboard dialog activation; a focused keyboard diagnostic/fallback is prepared. Container vulnerability gate remains failing. |
| Phase 7 completion / release | NO-GO | Exact-source keyboard/modal/degraded/sign-out browser evidence is blocked behind stale hosted run `49006257514`; inherited scientific and container security gates also remain open. |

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
| Current source wheel | PASS | `uv build --offline --wheel --out-dir /tmp/sentinelgate-final-wheel` built a wheel containing `sentinelgate/routers/api_responses.py`; SHA-256 `ee80477dedb69067738a617b619271716e9aa2f749397f2023aed12769e55584`. |
| Offline lock | PASS | `uv lock --check --offline`. Locked 86 packages. `filelock` is pinned to 4.3.3. |
| Python dependency audit | PASS | `pip-audit --disable-pip --require-hashes` against an offline exported dev lock: no known vulnerabilities. The latest public `main` daily audit used older `filelock 4.2.10` and failed on 30 advisories; this branch's patched lock audits clean. |
| npm dependency audit | PASS | `npm audit --audit-level=high`: zero vulnerabilities. |
| Dependency license verification | PASS (prior evidence) | Phase 6F checksum-bound receipts verify BSD-3-Clause `colorama`, MIT `win32-setctime`, and bundled MIT `py-rust-stemmers`. No Python or frontend lock changed in this refinement; this prior audit was not repeated. |
| Checksum manifests | PASS | 26 manifests, 198 entries. All 198 pass when artifact-local manifest paths are resolved relative to their manifest. Both historical README bytes match their originating Git revisions; no manifest was changed. See `scripts/verify_artifact_checksums.py`. |
| Actionlint | PASS | `./scripts/run_actionlint.sh -color` verifies bundled actionlint 1.7.12 and reports pass after the latest workflow-path changes. |
| Trivy / container scans | FAIL (blocking policy) | Hosted native scans on run `48991279381` each found 47 HIGH package records / 11 unique CVEs, zero CRITICAL; no HIGH fix version was available in the report. SBOM generated for both architectures; no finding suppressed. |
| Native AMD64/ARM64 hosted qualification | PARTIAL / BLOCKED | Runs `49016604140` at `237d604` and `49018768466` at `31e8fca` built/smoked both architectures; Trivy remains blocked on 11 HIGH CVEs each. Run `49016604140` Docker image IDs: AMD64 `sha256:6e150788e37a3d0fbd6596bb38d667da8f41060c70393cb985c0ce4886e9a1d5`, ARM64 `sha256:975e472eac16ac66b64a13cfe2c2ebfbb8b5f3f4aaffd9c6254835fef5fc6509`; both use `python:3.12.16-slim-trixie@sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016`. Candidate run `49022928370` against `93a73ca` confirms DHI secret availability false/false and Chainguard Python `3.12-dev` not found; no candidate image or scan exists. |
| Mobile viewport / keyboard browser check | PARTIAL | Hosted run `49009351153` passed sign-in and viewport sizing but failed Traffic navigation on a hidden desktop link. Local Brave verified sign-in, Traffic, filters, virtual-key dialog/Escape focus return, sign-out and degraded refresh. Runs `49016604140` and `49018768466` launched Chrome but dashboard requests remained unauthenticated after the harness sign-in attempt; gateway setup authentication and sandbox checks passed. A token-safe request diagnostic and Tab-to-submit keyboard flow are in the local diff; hosted authenticated browser verification remains outstanding. No screen-reader, contrast or WCAG 2.2 AA conformance is claimed. |
| API contracts | PASS (local) | `API_CONTRACT_INVENTORY.md` records endpoint roles, request families, response/status behavior and stream/file media. Field-level OpenAPI responses cover the previously untyped JSON families; provider extension fields remain extensible. Regression tests and existing route tests pass locally; exact-source hosted verification is pending. |
| Git integrity / diff | PASS | `git diff --check`; final `git fsck --full` is recorded at final checkpoint. Read-only scan examined 185 branch commits / 2,126 objects, found no private key or GitHub token and left existing dangling objects untouched. |

Hosted evidence checksums for run `49016604140`: AMD64 artifact `16634743642`
SHA-256 `a943a063c2a62c1d3be62ebe3cfaa25d344993290f9c448412b03886b64bf02d`;
ARM64 artifact `16634469830` SHA-256
`b0adea190e7915194d5cf6b8b91a508d7e06d0c709ab308b572ce66e7ee6e394`; browser
artifact `16635376851` SHA-256
`6445de90cadcb71937bf5fce0d3e579be9332d89fdfd9e3ed4c33a28026313fc`.

Run `49018768466` browser diagnostic artifact `16637010443` is 2,945 bytes,
SHA-256 `b8e74a1847ba9505a8edc88ce69f544ad40f93ca9cbec6e61f152bfd64bd1acc`.
Its captured gateway log confirms setup auth and sandbox calls returned 200,
then the browser snapshot calls returned 401. It contains no token values.

The seven skips are optional dependency/platform cases documented by the prior locked suite; the two deselections are the separately marked ONNX/model integration cases. No test was skipped to mask a failing assertion. The research-overlay result is carried forward, not represented as a fresh run.

The local short benchmark smoke could not initialize its required pinned offline
BGE encoder snapshot and stopped before issuing workload requests. No model was
downloaded and no performance result is inferred from that attempt; the exact-
source hosted holdout provisions the locked snapshot independently.

## Container, scientific, and performance blockers

- **Container:** no new base image was pulled or scanned in this pass. The latest verified images retain 11 HIGH and zero CRITICAL findings each; the unchanged blocking policy still fails. The exact local build indices are AMD64 `sha256:5508cae103e3e6aae30dbb3730c04a90a1d60df3a2476a2f2a9dd794c6fd3718` and ARM64 `sha256:bd0755548baf417aea6cd5bc6c61c99f9ae62387a27419f78492da892e0f2ed4`; the corresponding manifest digests are `sha256:11f1e4fc740d98cd7b614fbc25a909eb92f4de44eed1744da363d0d4e5457bc8` and `sha256:d791cf48f5b84125601e8d720a54ff1747ac75b8adcd9da3146ff87a20216b62`. Archive SHA-256 values are `275c78a9287643cd9a25493a0e87d90881100bbfda0524d2bfc48a5bb8b25b96` and `2d49efe48e253f864d144ca2c73b2079a7985c7e101197ca452ef6103108e222`. The same unresolved IDs are CVE-2025-69720, CVE-2026-119373, CVE-2026-119374, CVE-2026-119379, CVE-2026-16742, CVE-2026-54369, CVE-2026-76642, CVE-2026-78408, CVE-2026-78409, CVE-2026-78410 and CVE-2026-9538. Per-package records, installed versions and scanner/database evidence are preserved in [Phase X-R container findings](OPERATION_BREAKTHROUGH.md) and [the exact image artifact](../../benchmarks/artifacts/phase6f/release-images.json). No finding was suppressed. The latest GitHub `main` daily supply-chain run failed; it is not evidence that the local branch's image passed.
- **Phase 4C-R:** historical model identifiers do not establish exact weights. Require the original run manifests, immutable weight and tokenizer revisions/hashes, inference settings, authorized source-disjoint cohort, independent custody, unchanged frozen gates and owner-approved compute. A separately versioned new pair cannot be called validation of the historical candidate.
- **Phase 5B:** require rights approval, actual response-level examples, independent reviewers/adjudication, grouped partitions, sealed holdout, and ratified wrong-hit/coverage/latency/subgroup gates. SQuAD 2.0 extractive research remains a proposal only.
- **Performance:** corrected holdout `49012705217` failed zero generator-drop and p99 gates: 11,499/108,000 scheduled offers dropped, p99 1,556.4 ms, and 96,497 valid responses from 96,501 admitted. Admitted goodput was 99.996%; peak RSS 418,308,096 B; worker queue peak 28/32; no gateway rejections; accounting invariants passed. Recovery reached the probe 3.53 s after admission and steady recovery 33.65 s after restoration, and passed accounting; 142/180 success-count and 1,945.3 ms steady p99 failed. Preserve earlier 1.22 s burst p99 and 30.48 s post-outage probe. No thresholds changed.
- **Product:** the disposable mock-provider guided demo is covered by passing application tests. Existing Brave verified authenticated keyboard sign-in, navigation, filters, dialog/Escape focus return, sign-out and controlled degraded refresh. Hosted run `49016604140` passed Actionlint and launched Chrome; it exposed a harness input-state defect before dashboard entry. The script now types via CDP keyboard events and checks submit enablement; a hosted rerun is pending. The older `scripts/record_demo.py` targets retired selectors and was not run.

## GitHub synchronization and owner actions

GitHub MCP access is read-only; authenticated normal Git pushes were authorized
and used for the development branch only. At source verification, remote
[main](https://github.com/giridhar2005/sentinelgate/commit/aafd095ff5838bb174e492c8f3ec54a33c78eb59)
is unchanged at `aafd095ff5838bb174e492c8f3ec54a33c78eb59`; source commit
`237d6046ab9ab050e52b5a88b4781b81ebe10416` was 210 commits ahead. The report
checkpoint is documentation-only. No force push, main update, merge, image
publication or release occurred.

The previous history review found only known credential-shaped test/sample
fixtures and no private key, real GitHub token, sensitive data archive or
large model artifact. For the two new commits, a pre-push scan of changed files
found no private-key, GitHub-token, AWS-key or provider-key pattern. The commits
add response schemas, regression tests and report text, no licensed dataset or
model weights. This is pattern-based review, not formal legal advice.

Run `49012705217` passed native AMD64/ARM64 builds, restricted runtime smoke and
SBOM, while unchanged Trivy gates failed on 11 HIGH findings per architecture.
Its browser job stopped during Actionlint on an unused variable; the issue is
fixed in `d592a0f` and local Actionlint passes. Chrome did not start. Its
30-minute holdout failed the zero-drop, p99 and recovery-volume gates; detailed
measurements are above. Run `49016604140` passed Actionlint, built/smoked both
architectures and launched Chrome, but auth failed because the DOM setter did
not update React state. The harness now enters the temporary token through CDP
keyboard events. Its fresh holdout is still active; a fresh browser rerun is
pending the harness fix. Candidate runs `49013895597` and
`49014783592` reported
username-present/password-unavailable on both DHI jobs; DHI build, smoke, SBOM
and Trivy were skipped. Their public Wolfi Python 3.12 builder returned `not
found`. No candidate image digest, SBOM or zero-HIGH result exists.

Remaining owner/external requirements:

1. Provide accessible hardened Python 3.12 registry access or another compatible runtime, then pass unchanged AMD64/ARM64 HIGH/CRITICAL-blocking scans.
2. Complete independent Phase 4C-R acceptance: frozen historical model provenance or a separately governed successor study, licensed source-disjoint cohort, independent custody, unchanged gates and compute envelope. The eight-example development pilot is not confirmation.
3. Complete Phase 5B review: rights-cleared actual response labels, independent reviewers/adjudication, leakage-resistant sealed holdout, and ratified risk/coverage/subgroup/latency gates. Keep general learned reuse disabled.
4. Meet the already ratified workload requirements in the corrected exact-source holdout; do not relax 60 RPS, 30 minutes, c32, 99.9% admitted goodput, p99 <=500 ms, zero scheduled drops/rejections, or the 10/40-second recovery bounds.
5. Pass the fixed exact-source browser workflow through keyboard sign-in, modal, degraded refresh and sign-out. Screen-reader, contrast and full WCAG conformance remain unverified.

## Remaining-action checklist

- [x] Push reviewed development history after security/privacy/licensing preflight; verify remote branch and unchanged `main`.
- [x] Run hosted native AMD64/ARM64 builds, restricted smoke, SBOM and unchanged blocking Trivy policy on the prior source. Build/smoke pass; scans fail on 11 HIGH CVEs.
- [x] Run hosted Actionlint and responsive/initial keyboard checks; authenticated browser flow exposed the still-unverified modal activation.
- [x] Complete local response-schema, NDJSON reference, benchmark-gate, and regression-test corrections.
- [x] Inspect completed corrected holdout `49012705217`; it also fails zero-drop, p99 and recovery response-count gates.
- [x] Dispatch and inspect candidate runs `49013895597` and `49014783592`; DHI password was unavailable to the workflow, and public Wolfi Python 3.12 was not found. No image was built.
- [x] Inspect `49016604140` browser logs: Actionlint/build/startup passed; auth flow failed in the harness and returned 401s. A keyboard-entry fix is locally syntax-checked.
- [ ] Inspect the `49016604140` performance artifact when complete and rerun the fixed browser harness.
- [ ] Obtain authenticated DHI registry access or approve a technically compatible alternative with provenance/license review; remediate all HIGH findings and rebuild both architectures.
- [ ] Approve Phase 4C-R provenance/new-pair scope, rights-cleared cohort, independent custody/reviewers, frozen gates and compute ceiling; then execute only under that approval.
- [ ] Approve Phase 5B rights, reviewers/adjudicator, sealed grouped holdout and frozen risk/coverage/subgroup/latency gates; collect legitimate actual-response labels.
- [x] Ratify controlled mock workload targets; [ ] meet every target in exact-source qualification.
- [ ] Complete remaining full keyboard, screen reader, contrast and authenticated browser workflow checks; no WCAG conformance is claimed.
- [ ] Reassess release only after all applicable gates above pass. Current decision: **NO-GO**.

## Checkpoints

| Checkpoint | Purpose |
| --- | --- |
| `3c64823be39ba4806f69a0fb872e6af3b073b348` | Phase 7 implementation baseline at session start. |
| `8a1691c` | Consolidated audited dashboard snapshot, bounded exports, compact navigation, expanded modal focus loop and refreshed packaged assets. |
| `ec60ec433192228a27ebc37ee2d49e1cc39a5ef3` | Typed public JSON responses, benchmark terminal-state correction and browser keyboard diagnostics; pushed. |
| `cb11260cc253be49bb925a2c37aae28adebb8026` | Resolve NDJSON OpenAPI component references; pushed. |
| Final report commit | Current handoff, roadmap, owner packet and acceptance status. |


## GitHub synchronization and hosted qualification — 2026-12-12

Historical snapshot; the current branch and run state are in the 2026-12-13
execution update above.

- Preflight verified the clean reviewed branch at `53ed2e352ba9d1bb4c028906da83b202041a8555`, 188 commits ahead of remote `main`, and 198/198 checksum entries across 26 manifests. The two credential-shaped history matches were inspected as synthetic test/placeholders; no real secret, private key, sensitive artifact, private data or newly introduced license concern was found. Full history scan scope and limitations remain as documented above; two subsequent workflow-only commits were reviewed.
- Authorized ordinary Git push created `origin/v2/foundation-audit`; no force push, merge, main update, image publication or release. The branch advanced normally to `302ba6691e2aa7185ea43a63fb70cdeeaa99e43c`, then `4592a825e372aeced9b6b42e9f3fa601bc53cc21`. Remote main remained `aafd095ff5838bb174e492c8f3ec54a33c78eb59`; current branch is 190 commits ahead.
- Initial run `48990231466` exposed a 39-character setup-node pin and missing `v` prefix in Trivy version. These were corrected. Run `48991279381` built exact source on native AMD64 and ARM64 and passed restricted runtime smoke on both. It generated CycloneDX SBOMs with 132 components per architecture and blocking JSON Trivy reports. AMD64 image config digest: `sha256:0dd5e703970c059a0594eb569eacff46de8a144c60543b3869b30bcfe1d43221`, archive SHA-256 `8f3a56459f7004b9b7187f9344fadcaa12793f448649facafe1da84939feda11`, uploaded artifact digest `sha256:46c7d4e85e886383e81b4f68ba81af94a12fd3a9c94df316d787e628c0dae54e`. ARM64 image config digest: `sha256:515bbcef3240a450a23c3320f8a3986e083f4006a55ae00260513c5d391bd429`, archive SHA-256 `4311371acaf53752949426d41e1a4f930c15e1c82477acafa757f4502bbeae75`, uploaded artifact digest `sha256:941c94a3ab77c1ead343b8091d95bbb1aebbc489177232b14fc7b3441610e5a5`.
- Both reports contain 192 total package records (70 LOW, 59 MEDIUM, 47 HIGH, 16 UNKNOWN), zero CRITICAL, and the same 11 unique HIGH IDs: CVE-2025-69720; CVE-2026-119373, CVE-2026-119374, CVE-2026-119379; CVE-2026-16742; CVE-2026-54369; CVE-2026-76642; CVE-2026-78408, CVE-2026-78409, CVE-2026-78410; CVE-2026-9538. All 47 HIGH records have no fixed-version value in this scan result. The gate remains blocking. No package was removed or scan policy altered.
- Run `48991383574` passed setup-node, locked npm build, actionlint 1.7.12, Chrome responsive checks at 320/390/768/1440 px and initial keyboard focus. Its browser artifact records no overflow and first Tab focus on “SentinelGate dashboard home”; the API backend was absent, so this does not establish authenticated product-flow or WCAG conformance. Its AMD64 scan still failed the unchanged Trivy gate; its ARM retry failed before build due hosted-runner DNS timeout resolving `ghcr.io`. Earlier run `48991279381` provides successful native ARM build/smoke/scan evidence.
- Remote actionlint found and drove a small ShellCheck correction in the wheel checksum command and browser readiness loop. Local actionlint and `git diff --check` pass. Original push preflight tests/manifests remain applicable; workflows-only commits do not change application code, dependency locks, frozen artifacts or image build instructions.
- DHI registry credentials remain unavailable. No alternative image or newer base was built in the runs recorded in this historical section. The 11 CVEs remain release blockers. Phase 4C-R and Phase 5B remain scientifically blocked. Performance targets were subsequently ratified; the first sustained holdout failed and the corrected exact-source rerun remains pending. Release decision: **NO-GO**.


### Latest exact-checkpoint hosted evidence

Run `48992595881` executed commit `68e3cef3fc7035dccbed5f6f2aefa8e722d3fc1c`. Native AMD64 and ARM64 builds and restricted runtime smoke passed; full-severity Trivy remained blocking on 47 HIGH package findings mapped to the same 11 CVEs, with zero CRITICAL. Both SBOMs contain 132 components. AMD64: image digest `sha256:9f57333479c68f440187c0d9c7b7086800f15fabb041893acff1babfe2354c93`, archive SHA-256 `acf34ab130ee9907f800dab1a0d27bfe8d3a12c684bf8563d6796427c21ab13d`. ARM64: image digest `sha256:5e509e9025e10ef5f74411a7f5a148d49b005b3e005d427bb1cc05b5fcc40f2c`, archive SHA-256 `b71c02b9599f36de50da29733842fa917d7bb084794d4f94db77fcac3e0e8f35`. GitHub artifact ZIP digests: AMD64 `sha256:821292c240d90caacfd4f223b0b66592faa66281ffa9b1a3979cd6919c0820e2`; ARM64 `sha256:f27edfed7f965cf71a50956ba266dd63c29aee5d1b2aa8f2acd14605bde06257`; browser `sha256:a022c3ab5542d7760d57c8a55875f67dcc3eb2424cd88a49ff1062efbcd27a5b`. The same run passed actionlint and the limited Chrome check at all four viewport widths. This remains a **NO-GO** release because the vulnerability gate fails and Phase 4C-R, Phase 5B, and owner performance decisions remain unresolved.
