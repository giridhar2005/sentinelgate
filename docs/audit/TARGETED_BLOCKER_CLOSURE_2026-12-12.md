# SentinelGate V2 targeted blocker closure

Date: 2026-12-12  
Branch: `v2/foundation-audit`  
Starting checkpoint: `68150b9426d2e4fc4d26450bbe41e801ba446f81`  
Decision: **NO-GO for release**. This pass records completed evidence and
resolves a limited dashboard API contract defect. It does not waive any
security, scientific, or performance gate.

## Evidence recovered from GitHub Actions

Read-only GitHub MCP inspection confirmed run
[`48993228335`](https://github.com/giridhar2005/sentinelgate/actions/runs/48993228335)
used exact source `68150b9426d2e4fc4d26450bbe41e801ba446f81` on
`v2/foundation-audit`.

| Evidence | AMD64 | ARM64 | Result |
|---|---|---|---|
| Exact-source build | Passed | Passed | Both native builds passed |
| Restricted runtime, ONNX, authorization and SQLite smoke | Passed | Passed | Smoke passed on both architectures |
| Trivy blocking scan | Failed | Failed | 11 unique HIGH CVE IDs, 47 package rows, zero CRITICAL; configured blocking gate remained enabled |
| CycloneDX SBOM | 132 components | 132 components | Generated and retained with the architecture artifact |
| Image config digest | `sha256:693f72a72ba0fcb7a1ee9a58aa484ca498e23b751643c9771ce666228eb3b78f` | `sha256:2360ebb6325f9c181b5ad3266183ca46c514dbbcccd1edd59c4f65ebb4783565` | Not a published registry digest |
| Artifact archive SHA-256 | `d3da6d7575e2646da5dc38a54aea47543b605b2f76783b54261b43879e5d09eb` | `6be16986cade4c0c21bfe1ccf35d32564a182bfa4c0e08537c3534ba111fb1cf` | Matches GitHub artifact metadata |

The 11 identities are CVE-2025-69720; CVE-2026-119373, CVE-2026-119374,
CVE-2026-119379; CVE-2026-16742; CVE-2026-54369; CVE-2026-76642,
CVE-2026-78408, CVE-2026-78409, CVE-2026-78410; and CVE-2026-9538.
Package families are ncurses (`libncursesw6`, `libtinfo6`, `ncurses-base`,
`ncurses-bin`), SQLite (`libsqlite3-0`), systemd/udev (`libsystemd0`,
`libudev1`), ACL (`libacl1`), util-linux (`bsdutils`, `libblkid1`,
`liblastlog2-2`, `libmount1`, `libsmartcols1`, `libuuid1`, `login`, `mount`,
`util-linux`), and `perl-base`. The scan's fixed-version fields are null.
Package-version and per-CVE detail remains in the downloaded Trivy report
associated with the run artifact and in
[`OPERATION_BREAKTHROUGH.md`](OPERATION_BREAKTHROUGH.md). No finding was
filtered, ignored, or marked accepted.

The browser job passed its preview checks at 320, 390, 768, and 1440 CSS px
with no horizontal overflow and recorded three focusable controls. The job
did **not** start the API: its dashboard log reports
`/api/dashboard/snapshot ECONNREFUSED 127.0.0.1:8000`. Thus it did not test
authenticated dashboard data or full keyboard workflows. The browser artifact
SHA-256 is `33a68437f0f9ef42c26b0996a7ca6a4c7328d84aa8be045426caae20c21bf96a`.
Local disposable-browser inspection separately confirmed an unauthenticated
snapshot returns 401, a dummy admin token loads an actual empty-state
dashboard, keyboard Tab reaches controls, and disconnect returns to the
authentication-required screen. These observations do not establish
screen-reader compatibility, contrast compliance, or WCAG 2.2 AA.

## Runtime package necessity and image alternatives

Static dependency inspection covered 144 ELF objects in the exact AMD64
artifact, including CPython, `_sqlite3`, TLS/cryptography, NumPy and ONNX
Runtime. `libncursesw.so.6`/`libtinfo.so.6` are needed only by optional
CPython `_curses`; `libuuid.so.1` only by optional `_uuid`. No inspected app,
ONNX or numerical-library ELF directly needs ACL, util-linux, systemd/udev,
or Perl. The application does directly require `libsqlite3.so.0` for
persistence and financial accounting, and TLS plus ONNX/glibc native
dependencies remain runtime requirements. Native smoke on the current images
confirms current ONNX compatibility; it does not prove an alternative image
compatible. This analysis identifies candidates for a minimal runtime but is
not sufficient evidence to remove a package or accept an image. ARM64
dependency closure must be independently checked on its exact candidate.

Alternatives investigated using official upstream documentation:

| Candidate | Assessment | Status |
|---|---|---|
| Docker Hardened Images Python 3.12 / Debian 13 | Closest glibc/CPython ABI match; official catalog documents paired dev/runtime images and a non-root runtime. Current digest and pullable package contents could not be verified without registry access. | Preferred candidate to test; no build or scan |
| Chainguard Python on Wolfi | Distinct package ecosystem with minimal runtime and dev/runtime split. Must pin exact Python, glibc variant, architecture digests and same-family native build chain; ONNX, SQLite and TLS need qualification. | Research candidate; no build or scan |
| Wolfi Python 3.12 packages | Separate glibc-oriented ecosystem, but current package recipe/runtime ABI and SQLite/OpenSSL versions require matched builder and end-to-end qualification. | Research candidate; no image built |
| Distroless Python Debian 13 | Different runtime construction; previously scanned candidate reported 19 HIGH and Python 3.13 ABI, so not a drop-in for the current Python 3.12 environment. | Rejected on prior evidence |
| Official Python slim | Existing source; precise pinned digest and current scans are captured above. | Fails unchanged HIGH gate |

No workflow was triggered and no remote write was made. DHI or another
candidate still requires current immutable digests, trusted provenance, SBOM,
same-ABI native build, ONNX/SQLite/TLS/auth/accounting/restart smoke, and
unchanged full-severity scans on both native architectures. No candidate has
been shown to pass. See official [DHI catalog](https://github.com/docker-hardened-images/catalog),
[DHI documentation](https://docs.docker.com/dhi),
[Chainguard Python](https://github.com/chainguard-images/images/blob/main/images/python/README.md),
[Wolfi Python 3.12 recipe](https://github.com/wolfi-dev/os/blob/main/python-3.12.yaml),
and [Distroless](https://github.com/GoogleContainerTools/distroless).

## Dashboard contract and browser work

`GET /api/dashboard/snapshot` now publishes a typed `DashboardSnapshot`
response schema and validates the actual response through FastAPI. Nested
payloads allow diagnostic extension fields to preserve compatibility. A
contract regression checks the OpenAPI response reference and admin
authentication boundary. The broader route inventory still identifies raw
JSON handlers that lack fully typed field-level response schemas; this change
does not claim a complete machine-readable response schema for every route.

One consolidated dashboard snapshot continues to produce exactly one durable
authentication success audit event per protected poll. Prior concurrent
comparison demonstrated one event versus six for the old six-request fan-out,
without provider-attempt changes. This is verified write-count reduction,
not a demonstrated wall-latency, SQLite-contention, or sustained-load gain.

## Research and performance blockers

### Phase 4C-R

The frozen historical signed-ridge versus analytic-mixture evaluation still
lacks a reliable run-to-exact-weight/tokenizer/configuration chain and
authorized independent cohort/custody. The maintainer inquiry in
[`OPERATION_BREAKTHROUGH.md`](OPERATION_BREAKTHROUGH.md) remains an unsent
draft. A distinct proposal is pinned in
[`new-routing-pair-v1.json`](artifacts/phase-xr/new-routing-pair-v1.json):
Qwen2.5-0.5B-Instruct at `7ae557604adf67be50417f59c2c2f167def9a775` and
Qwen2.5-1.5B at `989aa7980e4cf806f80c7fef2b1adb7bc71aa306`. Listed LFS weight
hashes are upstream metadata, not locally verified model files. The proposal
is unauthorized and has not run; it cannot validate the frozen candidate.
The six registered subjects, source rights, overlap screen, untouched
evaluation, custodianship, frozen gates and compute budget remain required.
The planning scenarios remain 13,125 effective independent requests for
marginal power and 75,108 for conservative joint power; they are not owner
approval or observed sample sizes.

### Phase 5B

SQuAD 2.0 supports a **narrow extractive-QA development study**, with
CC-BY-SA-4.0 attribution/share-alike obligations reviewed for any derivatives.
It cannot establish general natural-language semantic-cache validity.
Proposed pilot size is at most 600 response/request pairs for rubric and
workflow feasibility only. Actual cached model responses must be evaluated
against changed entities, dates, quantities, answer requirements,
unanswerable questions, incorrect answers and ambiguous cases. Independent
reviewers plus adjudication are required; group by source article, passage,
question family and derived transformations before partitioning. A
confirmatory 0-error one-sided 95% upper risk bound of 0.1% requires 2,995
independent accepted groups (4,786 for a six-way Bonferroni subgroup bound);
dependence or observed errors increase requirements. No labels, outcomes or
confirmatory evaluation have been created.

### Recovery target and 30-second circuit cooldown

The live router constructs `ProviderCircuitBreaker(... cooldown_seconds=30.0)`
and admits a single half-open probe. The historical post-outage probe delay
was 30.48 seconds. The proposed “normal p99 within 10 seconds after provider
restoration” conflicts with that fixed cooldown if measured from restoration.
Changing cooldown or adding background/concurrent probes without evidence
could raise retry amplification and duplicate financial exposure.

Safe proposal for owner ratification: retain the 30-second cooldown and
single-probe policy; define the 10-second recovery target from admission of
that ordinary authenticated, budget-reserved half-open request until service
returns to the normal p99 band. Under continuous eligible traffic, the
restoration-to-recovery envelope is then up to 40 seconds (30-second cooldown
plus at most 10 seconds after probe admission). A failed probe retains normal
reopen behavior. With no traffic, no probe is scheduled. Measure restoration,
cooldown expiry, probe admission, first success, normal latency, attempts and
settlement separately. Owner must ratify this definition or set another
target before confirmatory performance evaluation. No breaker code changed.

## Blocker closure matrix

| Requirement | Status | Evidence / outstanding action |
|---|---|---|
| Hosted exact-source builds, ONNX/auth/SQLite restricted smoke | PASS | Run `48993228335`, both native architecture smoke jobs |
| Image CVE gate | BLOCKED | Both scans have 11 HIGH IDs; require a supported patched candidate and clean dual-arch scans |
| Alternative runtime research | PARTIAL | Candidate ecosystems and ELF closure assessed; candidate build/pull/scan needs authorized remote execution and registry access |
| Authenticated dashboard interaction | PARTIAL | Disposable local auth, real empty state, keyboard controls and sign-out verified; remote browser job lacked API backend |
| Public API field-level schemas | PARTIAL | Dashboard snapshot schema added; other manually assembled/raw JSON response schemas remain incomplete |
| Phase 4C-R independent scientific validation | BLOCKED | Provenance, rights-cleared cohort, custody, ratification and compute authorization absent |
| Phase 5B independent response-validity evidence | BLOCKED | Pilot rights/reviewers/labels and sealed holdout/gates absent |
| Dashboard audit write volume | VERIFIED | Six-to-one durable auth-event reduction; no latency claim |
| Production performance acceptance | BLOCKED | Targets proposed, not ratified; 10-second recovery metric needs the explicit interpretation above |
| Release | NO-GO | Container/security, science and performance gates remain unmet |

## Owner decisions required

1. Authorize a named branch-only GitHub Actions run to build and scan an
   alternative candidate; provide owner-managed, least-privilege registry read
   access if needed. No DHI purchase is assumed; its Community offering is
   documented as free, but CI pull access and immutable digest verification
   are still required.
2. For 4C-R: either provide original run manifests/model artifacts or approve
   the separately versioned Qwen2.5 study; approve source rights and six
   subjects; appoint independent custody/review; ratify frozen gates/overlap
   protocol; authorize exact hardware and a hard compute ceiling. No paid
   compute is authorized.
3. For 5B: approve SQuAD derivative retention/attribution; name two reviewers
   and an adjudicator; approve grouped development/calibration splits and
   independent holdout custody; ratify risk, coverage, subgroup, latency and
   memory gates before confirmatory outcomes are unsealed.
4. Ratify or replace the proposed 60 request/s for 30 minutes at concurrency
   32, 99.9% admitted goodput, p99 <=500 ms, documented memory cap, zero
   duplicate settlement/unauthorized acceptance, and the recovery definition
   above. These remain proposed thresholds, not accepted requirements.

No remote workflow trigger, remote write, additional installation, paid call,
model evaluation, data collection or feature activation occurred in this
closure.
