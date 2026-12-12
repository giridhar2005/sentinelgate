# Phase 7 product work — checkpoint acceptance

Date: 2026-12-12
Branch: `v2/foundation-audit`
Starting checkpoint: `b7379b6`
Implementation checkpoint: `d58cb75`
Scope: independently authorized product development. Final release refinement was not started.

## Final refinement addendum — `8a1691c`

The following refinements supersede the earlier per-requirement and verification
rows below only for the specific areas listed. The original section remains a
historical record of the `d58cb75` checkpoint.

- Dashboard refresh now uses one admin-protected snapshot API instead of seven
  protected calls. The existing authentication audit remains durable: the
  regression test verifies one `auth.success` record for each snapshot. Hidden
  tabs defer polling. This reduces audit-row write count by 85.7% per refresh;
  it does not claim faster SQLite transactions or measured latency improvement.
- JSONL and CSV trace exports enforce a 1–500 row bound. Six cases cover
  negative, zero and over-limit inputs and return 422.
- Narrow layouts now retain section navigation with keyboard-operable links and
  44px minimum height. The modal focus loop recognizes visible form and link
  controls and returns escaped focus to the dialog.
- The corrected compiled dashboard assets are packaged in the wheel. A clean
  temporary build contains one HTML entry point and one JS/CSS bundle.
- The strict locked suite passes on Python 3.11.18, 3.12.16 and 3.13.18 with
  643 passed, 7 skipped and 2 model tests deselected on each interpreter.
  Frontend lint/build, full mypy, pip-audit and npm audit pass.
- **Still incomplete:** browser access was unavailable, so mobile/tablet
  rendering, keyboard-only completion, screen-reader behavior and WCAG 2.2 AA
  were not verified. Full endpoint request/response/status/stream contract
  coverage remains partial. The guided demonstration still lacks a verified
  end-to-end budget-exhaustion and provider-outage/recovery journey. Phase 7 is
  not complete, and no inherited release blocker is cleared.
- The consolidated source and release decisions are in
  [the final V2 acceptance report](FINAL_V2_ACCEPTANCE.md). Code checkpoint:
  `8a1691c`.

## Decision and scope

The owner explicitly authorized Phase 7 product work in the 2026-12-12 request,
superseding the older `AGENTS.md` Phase 4-only product scope for this task. This
authorization does not waive release gates or authorize GitHub mutations. GitHub
MCP access was checked with read-only operations; no branch, workflow, release,
or repository mutation was performed.

This checkpoint delivers a usable React operations console, an explicit
browser-to-API authentication path, scoped telemetry presentation, source and
wheel asset delivery, and more accurate first-run documentation. It does not
claim full Phase 7 completion. Mobile interaction testing, the entire public API
contract audit, and an end-to-end demo of budget exhaustion and provider outage
remain open. Learned routing and learned cache verification stay disabled.

## Product and engineering changes

- Replaced unsupported historical marketing/performance claims in the README
  with the verified single-host architecture, deterministic routing, actual
  cache limits, accounting description, exact start commands, API examples,
  architecture diagram, and current release blockers.
- Rebuilt the dashboard around actual 24-hour request, token, spend, budget,
  latency, model, audit, provider-circuit, and readiness APIs. The UI has
  loading, auth-required, empty, stale/error, and degraded states, local recent
  request filters, responsive layouts, and dark/light themes.
- Kept the administrator bearer only in JavaScript memory. The public
  `/dashboard` route serves a static shell; data and mutation endpoints remain
  protected. The shell uses the compiled React UI ahead of the legacy template.
  Compiled assets are included in wheel package data.
- Made dashboard labels reflect what is measured: provider circuit state is
  explicitly not an upstream health probe; semantic cache availability includes
  runtime embedding/model eligibility; configured cost-avoided values remain
  estimates. Routine `auth.success` rows can be excluded from the displayed audit
  query. The security middleware still persists a success event for every
  protected request; the dashboard's multi-endpoint polling therefore adds
  database audit-write volume. That needs a separately reviewed aggregation or
  audit-volume design before calling it resolved.
- Updated key-management requests to use the in-memory admin token. The dialog
  now has labelled inputs, Escape handling, focus restoration and a basic Tab
  focus loop. Added reduced-motion, focus-visible, and narrow-screen styles.
- Corrected CLI host/port defaults to honor configuration unless explicitly
  overridden. Startup output now calls the UI a dashboard and includes the
  client authorization header outside sandbox mode.
- Updated client guidance to distinguish deterministic offline sandbox output
  from model output, document configured local runtimes, and include a streaming
  Python example. No SDK or frontend dependency was added.

## Requirement disposition

| # | Status | Result |
| --- | --- | --- |
| 1 | PASS | Audited the single dashboard app, its modal, polling hook, request helper, auth path, API inputs, and user-facing links; the served React shell was previously hidden behind the legacy template. |
| 2 | PASS | Added restrained monochrome dark/light tokens, spacing, type, focus and motion rules. No remote font or new UI package. |
| 3 | PASS | Reused the current React architecture and composed shared metric, panel, section, request-table, and dialog elements; no framework migration. |
| 4 | PASS | Rendered backend request counts, latency percentiles, cache counts, model usage, provider circuits, tokens, spend/budget, audit metadata, and readiness. |
| 5 | PASS | Implemented loading, empty, auth-required, error, stale-data and degraded readiness states; numeric values come from APIs. |
| 6 | PARTIAL | Anchored navigation, responsive percentile histogram, contextual notes, and recent-request text/outcome filters work. The APIs still expose a fixed 24-hour window. |
| 7 | PARTIAL | Added bounded ten-second recursive polling with request abort and no overlap. Each protected endpoint still records an auth-success audit event; the multi-endpoint poll creates several durable rows per refresh. No unsupported streaming integration was added. |
| 8 | PASS | Data calls use protected endpoints and backend-derived principal scope. UI does not render prompt/response text or audit detail. |
| 9 | PASS | Cost-avoided is labeled calculated/estimated; provider circuit state is not called a live health probe; embedding readiness is surfaced separately from cache config. |
| 10 | PARTIAL | README, CLI defaults and admin token panel improve first-run path. A normal authenticated API walkthrough was not completed in a clean second install. |
| 11 | PASS | Updated config/auth/provider guidance, concise error paths and integration instructions. |
| 12 | PARTIAL | The existing deterministic local sandbox supports no-cost sample requests and exact reuse; no new guided budget/outage/authorization tour was implemented. |
| 13 | PARTIAL | Reviewed the dashboard and auth API contract changes. No whole-repository contract audit was performed. |
| 14 | PASS | README and integrations docs include curl, Python SDK, Anthropic guidance, and streaming Python usage. |
| 15 | PASS | No SDK dependency added. Static shell is public while APIs retain authorization; focused regression tests cover the boundary. |
| 16 | PASS | Reviewed Python range and locked setup; packaged the UI assets for a wheel and verified the archive content. |
| 17 | PASS | No system apps, Docker Desktop, Homebrew or local MCP service installed. Existing project tools were used. |
| 18 | EXTERNALLY BLOCKED | Native validation workflow is prepared from prior work. User authorization to push a branch and hosted ARM runner availability remain outstanding; nothing was pushed or triggered. |
| 19 | PASS | Replaced unsupported README capability and benchmark claims with evidence-backed descriptions and explicit limits. |
| 20 | PARTIAL | Added a Mermaid request architecture. A full mathematical algorithm guide was not added in this checkpoint. |
| 21 | PASS | Dashboard, README and research notes separate deterministic production routing, historical evidence, estimates and unaccepted experiments. |
| 22 | PARTIAL | Static console and sandbox affordance work, but authenticated and full failure/budget journeys were not browser-verified. |
| 23 | PASS | Sandbox output is explicitly deterministic/illustrative and distinguishes it from model-generated answers and live production statistics. |
| 24 | PARTIAL | Desktop rendered and showed the actual empty state. Mobile viewport, full keyboard journey, formal accessibility contrast, and error flows remain unverified. |
| 25 | PARTIAL | Full locked project suite, frontend lint/build, Ruff, mypy, and wheel packaging passed. ONNX, prior security scans, dependency audits, and native container checks were not repeated because their code/locks/images did not change; existing blockers remain. |
| 26 | PASS | Reviewed each changed code path for auth, no-store data handling, scoped telemetry, audit filtering, dialog focus, CLI binding, and packaging. |
| 27 | PARTIAL | No provider/cache/accounting request-path implementation changed. Dashboard assets add 57.54 KiB gzip JS and 8.86 KiB gzip CSS; no end-to-end performance benchmark was run. |
| 28 | PASS | Updated the handoff, roadmap, issue register, and this acceptance report; created two local commits and no remote changes. |

| Subphase | Status | Evidence / outstanding work |
| --- | --- | --- |
| 7.1 Product and design architecture | PARTIAL | Dark/light token system, shared cards/panels, navigation, responsive CSS and accessibility affordances are implemented. No formal contrast audit or mobile browser run was available. |
| 7.2 Flagship dashboard | PARTIAL | Actual scoped backend telemetry and honest empty/degraded states are rendered. Client-side recent-request filters are implemented. There is no arbitrary time-range filter because current APIs expose a fixed 24-hour window. |
| 7.3 Real-time observability | PARTIAL | Ten-second, non-overlapping, abortable polling with stale-data handling. Request metadata omits prompt/response text. Provider values report circuit state, not connectivity. Polling creates several durable auth-success records per refresh; no consolidated snapshot endpoint or stream feed exists yet. |
| 7.4 Developer experience | PARTIAL | README, CLI config defaults, actionable auth panel and integration docs improved. Demo mode is loopback-only and uses the existing deterministic offline simulator. No complete interactive provider-outage/budget-exhaustion walkthrough was added. |
| 7.5 API and SDK quality | PARTIAL | Dashboard API shapes/status boundary and existing OpenAPI contracts were reviewed; curl, Python SDK, and streaming examples are present. A route-by-route audit of every public endpoint remains outstanding. No SDK package added. |
| 7.6 Installation experience | PASS for dashboard packaging | Locked source wheel build includes one compiled HTML/JS/CSS set. The build was not installed into a second clean environment. Existing native CI still requires external authorization to run. |
| 7.7 README and documentation | PARTIAL | README and integration/auth documents now distinguish verified, estimated, experimental, and blocked capability. Existing architecture docs and diagrams remain available; independent scientific and competitor claims are not promoted. |
| 7.8 Interactive demonstration | PARTIAL | Desktop browser rendered the real empty-data dashboard. Backend sandbox and exact-cache tests are in the locked suite. We did not submit the browser playground request or exercise its repeat button; mobile, keyboard-only full workflow, budget exhaustion, and fault-recovery journey remain unverified. |

## Verification matrix

| Check | Result | Evidence |
| --- | --- | --- |
| Locked project-only suite | PASS | `uv run --locked --offline --no-sync pytest -q -m 'not model_integration' -W error::ResourceWarning -W error::pytest.PytestUnraisableExceptionWarning` — **632 passed, 7 skipped, 2 deselected** in 13.31s. The previous 634-pass count included four dashboard route-matrix cases; `/dashboard` is now deliberately public static HTML and is tested separately for a public shell plus protected metrics. A new audit-filter test was also added, so removing four route cases and adding two focused tests explains the net reduction of two. The focused boundary regression asserts public shell, unauthenticated metrics rejection and authorized metrics access; no security assertion was relaxed. |
| Targeted auth/dashboard/audit selection | PASS | `tests/test_phase1_auth.py tests/test_dashboard_evals.py tests/test_audit_trail.py` — 156 passed before the final metrics-status assertion; final full suite covers that assertion. |
| Frontend lint | PASS | `cd frontend && npm run lint` (ESLint, zero warnings allowed). |
| Frontend TypeScript and production build | PASS | `cd frontend && npm run build`; Vite 8.4.2 emitted one JS and one CSS bundle. |
| Python lint and formatting | PASS | Ruff check and format check over `sentinelgate/` and changed tests. |
| Mypy | PASS | Changed backend modules: CLI, app, dashboard routes/API, and security; 5 source files. |
| Wheel build and bundled UI | PASS | `uv build --offline --wheel`; archive inventory contains `static/dashboard/index.html` and exactly two assets. No package install performed. |
| Diff whitespace | PASS | `git diff --check`. |
| ONNX integration | NOT RUN | No pinned model artifact was available in this local environment. This product work did not change model code or frozen research artifacts. |
| Research-overlay suite | NOT RUN | No research modules or artifacts changed. Last verified overlay remains 652 tests in the Phase 6F report. |
| Python/npm security audits, Trivy, native builds, actionlint | NOT REPEATED | No dependency lock, Dockerfile, workflow, or image changed. Carry forward the blockers and results in the Phase 6F acceptance report. |
| Mobile browser/accessibility audit | BLOCKED | Native browser access exposed a desktop viewport only; a stable mobile viewport automation surface was unavailable. |

### Dashboard artifact checksums

| Artifact | SHA-256 |
| --- | --- |
| Wheel `sentinelgate-1.0.0-py3-none-any.whl` | `876ba0e01254f9221d616093b32af12b135e3c25934e49fec4f8400e063b4c78` |
| Packaged `index.html` | `3dad79e05c52b9264674ea2364341829a9a2418fde383755015fd04d59bf4b7a` |
| Packaged CSS `index-BMcgZkCF.css` | `3278d5af4112236d52d8b5fb24c71e8aee83f572ce45fe6af61e7fc335145fbf` |
| Packaged JS `index-DlmUJYZO.js` | `620ec5cb382e57afd4cda10041d5b68772c22cf213c5331838f5114b33e60638` |

Reproduction for the frontend and package checks:

```sh
cd frontend
npm run lint
npm run build
cd ..
uv run --locked --offline --no-sync pytest -q -m 'not model_integration' \
  -W error::ResourceWarning -W error::pytest.PytestUnraisableExceptionWarning
uv run --locked --offline --no-sync ruff check sentinelgate tests
uv run --locked --offline --no-sync ruff format --check sentinelgate tests
uv run --locked --offline --no-sync mypy sentinelgate/cli.py sentinelgate/main.py \
  sentinelgate/routers/dashboard.py sentinelgate/routers/dashboard_api.py \
  sentinelgate/core/security.py
uv build --offline --wheel --out-dir /tmp/sentinelgate-phase7-wheel
```

## Remaining product and release blockers

The following release blockers are unchanged from
[Phase 6E/6F acceptance](PHASE6EF_FINAL_ACCEPTANCE.md):

- The blocking container scans still report 11 HIGH findings on each of Linux
  AMD64 and ARM64. No base image, scan policy, or deployment artifact was
  changed here.
- Native architecture qualification and registry trust/access requirements
  remain externally blocked. No remote workflow was triggered and no image was
  published.
- Phase 4C-R has no verified historical run-to-weight linkage, authorized
  source-disjoint cohort, independent custodian, or confirmatory outcomes.
- Phase 5B has no independently reviewed actual-response labels, ratified gates,
  or sealed independent evaluation data.
- Production workload thresholds still require owner ratification.
- No learned routing/cache activation or release promotion is authorized.

## Readiness

Independent Phase 7 product development: **in progress; this checkpoint
accepted for local continuation**. Final release readiness and Phase 7 final
refinement: **not accepted / not started**. Existing Phase 4C-R, Phase 5B,
container, native-platform, registry, and production workload blockers remain
unchanged. Continue from the local implementation checkpoint and complete the
open Phase 7 workflow/accessibility requirements before final product
refinement.
