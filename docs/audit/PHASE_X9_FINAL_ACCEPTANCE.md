# Phase X.9 — final hardening acceptance

**Engineering review: COMPLETE. Production/release acceptance: NOT GRANTED.**
The code-level, scientific-integrity, reproducibility and verification review
is reconciled at this checkpoint. The existing published image fails the
blocking HIGH vulnerability threshold and cannot be rebuilt or smoke-tested
on this host. Phase 4C-R and Phase 5B remain explicitly blocked scientific
work. This is not approval to release or deploy.

## Checkpoint chain and preserved artifacts

Branch: `v2/foundation-audit`. Verified phase checkpoints:

| Phase | Checkpoint |
|---|---|
| X.5 performance regression closure | `4b0ebc3e810a2d8aad526cc831f5eae516651016` |
| X.6 independent routing validation preparation | `283cca44be89db4d0a3b3746b499cf7d09432eac` |
| X.7 response-validity acquisition specification | `fe1b00b1a9fb3fa165da60882a77f31f3f610201` |
| X.8 adversarial verification | `cd250ee4820943800db47fe1bbbf570870294367` |
| X.9 final issue reconciliation | This report's local commit |

Signed-ridge candidate remains byte-identical at SHA-256
`525f35c459993d72c3607007cf79be1675b07abcb054c2f0750e79a9dde4c621`;
frozen evaluation protocol remains
`ea36f3b6d48cfdd3a3bc073954af6445696ffe04b43f4d794f886cbf96d0422c`. All 24
existing checksum manifests and 174 entries verify. Historical negative
findings, deterministic production routing/cache behavior, and all registered
scientific acceptance gates remain unchanged.

## Issue-register reconciliation

| Issue | Final status | Evidence / remaining work |
|---|---|---|
| X1-01 aggregate request-buffer bounds | **Fixed and verified** | X.1 bounded aggregate bytes, per-request ceiling, saturation response and cleanup tests; no regression in the full matrix. |
| X1-02 auth failure tracking bounds | **Fixed and verified** | Bounded lock-protected LRU/window state and capacity/lockout regression tests. |
| X1-03 sample-rate numerical validation | **Fixed and verified** | Finite `[0,1]` validation tests. |
| X1-04 compatibility-only configuration fields | **Deferred, documented** | Do not give no-op settings new runtime semantics during hardening. A product/config migration decision is needed for `budget.enabled`, evaluation settings and repair attempts. |
| X1-05 OTLP producer lifecycle/privacy | **Fixed and verified** | Bounded privacy-minimal spans, queue and managed export lifecycle; tests pass. |
| X1-06 frontend lint gate | **Fixed and verified** | Pinned ESLint/toolchain; lint, TypeScript and production build pass. |
| X1-07 unknown configuration keys | **Fixed and verified** | Strict extra-key validation with redacted diagnostics and compatibility tests. |
| X1-08 Phase 4C-R fresh paired router validation | **Externally blocked** | Exact historical weight revisions/digests, compatible licensed groups, owner ratification, independent custody and authorized compute remain unavailable. No fresh outcomes scored. See [X.6](PHASE_X6_INDEPENDENT_ROUTING.md). |
| X1-09 Phase 5B response-validity training | **Externally blocked** | No suitable actual cached-response validity labels with verified rights/provenance; no learned verifier trained or enabled. See [X.7](PHASE_X7_RESPONSE_VALIDITY.md). |
| X1-10 historical performance regressions | **Deferred with evidence** | Paired historical findings are noisy, workload-specific, or use incompatible boundaries; no unproven optimization accepted. See [X.5](PHASE_X5_PERFORMANCE_CLOSURE.md). |
| X4-01 shared-budget benchmark contamination | **Fixed and verified** | Corrected per-workload budget scoping and regression coverage. |
| X4-02 benchmark host provenance | **Fixed and verified** | Corrected the M4/M2 mismatch against artifact and machine inventory; historical measurements preserved. |
| X8-01 pinned published image HIGH CVEs | **Externally blocked; release gate failed** | Both amd64 and arm64 have 18 unique HIGH CVEs and zero CRITICAL. Needs an authorized rebuilt, multi-arch image, full scans, runtime smoke tests, and reviewed digest update. |
| X8-02 test SQLite connection warning | **Fixed and verified** | Test now closes cache in `finally`; full Python 3.13 run passes with `ResourceWarning` fatal. |
| X8-03 GHCR trusted-registry policy | **Owner decision required** | Trivy reports one MEDIUM KSV-0125. No allowlist or suppression was added; owner must define registry/provenance trust. |
| X8-04 Python license metadata | **Current-platform evidence verified; platform review deferred** | `py-rust-stemmers==0.1.8` includes MIT license text; two platform-conditional lock entries were not installed/reviewed on macOS. |

No Critical code defect or Critical CVE was identified by the performed checks.
One open image issue is High severity; one scanner policy result is Medium.
Performance and licensing review items are not represented as fixed defects.

## Performance regression reconciliation

The [X.5 closure matrix](PHASE_X5_PERFORMANCE_CLOSURE.md) preserves the raw
paired experiment results and earlier reports. The actionable, reproducible
synthetic regression remains single-flight coordination at 16 workers for
unique requests: throughput fell from 4,556 to 3,365 requests/s (about 26%)
and p95 rose from 5.323 to 6.555 ms (about 23%). For identical concurrent
requests, encoder calls fell 16-to-1; four-worker unique results were near
measurement noise. No safe adaptation to bypass coordination was justified
without representative duplicate-rate data, so no change was made.

The high-concurrency loopback exact-hit tail remains a harness boundary issue
with no proven source attribution: client p95 was 94.69 ms while complete
pipeline p95 was 10.55 ms; separate dispatch-to-ASGI-ingress records were
about 38–41 ms p95. Those percentiles are not request-correlated additive
components. Semantic-hit p95 at c16 was about 97 ms in the X.5 pair and moved
only about 2 ms; short-miss p95 worsened by about 17 ms, but paired directions
varied and attribution was not established. Historical Phase 5E semantic-hit
and short-miss regressions are not consistently reproduced. SQLite
`BEGIN IMMEDIATE` writer serialization and executor scheduling increase
high-contention tails, but the current traces cannot isolate busy-handler lock
wait from begin/transaction work. Historical run boundaries differ, so the
Phase 3D exact-hit discrepancy remains unresolved. No production optimization
passed the evidence/correctness gate; do not market any of these local mock
measurements as production latency.

## Scientific status

**Phase 4C-R — BLOCKED, not validated.** Candidate and protocol remain frozen.
Exact historical Qwen weight revisions/digests cannot be recovered from the
available source manifest. A rights-cleared source-disjoint cohort spanning
the six frozen subjects, owner ratification/custody, and authorized compute
remain unavailable. The frozen planning figures remain 13,125 effective
groups for marginal planning and 75,108 for conservative joint planning;
4,640 effective groups per subject slice under the frozen assumptions. One
attempt per arm at the conservative design is 150,216 paired model outputs.
No model call or outcome scoring occurred. A distinct, versioned new-model-pair
program would be research, not confirmation of the frozen candidate.

**Phase 5B — BLOCKED, not trained or evaluated.** The reviewed public cache
corpora do not establish that the actual stored response answers a new request
under known context, provenance and source rights. A paraphrase/equivalence
label or a synthetic contract is not response-validity ground truth. The
proposed two-reviewer/adjudication protocol and 600-pair feasibility cap are
not collection authorization or independent evidence. Learned semantic cache
reuse remains disabled.

## Verification commands and results

Executed in the current environment (macOS arm64):

```bash
HF_HUB_OFFLINE=1 uv run --locked --offline --extra dev pytest -q -W default -rs \
  -m 'not model_integration' --cov=sentinelgate --cov-fail-under=85
HF_HUB_OFFLINE=1 /tmp/sg-x3-py311/bin/python -W error::ResourceWarning \
  -m pytest -q -m 'not model_integration'
HF_HUB_OFFLINE=1 /tmp/sg-x3-py313/bin/python -W error::ResourceWarning \
  -m pytest -q -m 'not model_integration'
HF_HUB_OFFLINE=1 /tmp/sg-x3-research312/bin/python -m pytest -q -W default \
  -m 'not model_integration' --cov=sentinelgate --cov-branch \
  --cov-report=term --cov-fail-under=85
FASTEMBED_CACHE_PATH=/private/tmp/sentinelgate-x3-model-cache HF_HUB_OFFLINE=1 \
  /tmp/sg-x3-research312/bin/python -m pytest -q --model-integration \
  -m model_integration
uv run --locked --offline --extra dev ruff check sentinelgate research tests scripts
uv run --locked --offline --extra dev ruff format --check sentinelgate research tests scripts
uv run --locked --offline --extra dev mypy sentinelgate research/routing research/semantic_cache
uv lock --check --offline
./scripts/run_actionlint.sh -color
./scripts/run_trivy_config.sh
cd frontend && npm ci --no-audit --no-fund && npm run lint && npm run build \
  && npm audit --audit-level=info
```

Results: CPython 3.11/3.12/3.13 each **612 passed, 7 optional skips, 2 ONNX
tests deselected**; the research overlay **630 passed, 2 deselected**, zero
skips; pinned ONNX **2 passed**. Project-only line coverage is **89.32%**;
combined line/branch coverage is **86.17%**. The seven optional skips execute
in the research overlay. No Python warnings remain in final runs. npm retains
its visible notice that optional `fsevents@2.3.3` has an unapproved install
script; the build passes without allowing that script. It was not suppressed.

Ruff, format, mypy (139 modules), lock verification, frontend lint/build,
`npm audit` (zero), production `pip-audit` (zero), checksum-verified
actionlint, and the blocking repository Trivy scan passed. Repository Trivy
reported zero vulnerabilities/secrets and one MEDIUM KSV-0125 registry-trust
policy result. `uv build --offline` produced sdist and wheel; a fresh isolated
production environment installed 44 packages with `uv sync --locked --offline
--no-dev --no-editable`, `uv pip check` and CLI help succeeded, and both
archives passed integrity listing. All 24/174 historical manifest entries and
frozen candidate/protocol hashes were rechecked.

Image scan commands (remote read only, no registry credentials) and findings:

```bash
trivy image --image-src remote --skip-db-update --scanners vuln,misconfig,secret \
  --format json --output /tmp/sentinelgate-x8-pinned-image-scan.json \
  ghcr.io/giridhar2005/sentinelgate@sha256:67a7640aa113f1bae5832976f1ed6fbbe996732df883b4e877b01affc4b2e313
trivy image --image-src remote --platform linux/arm64 --skip-db-update \
  --scanners vuln,misconfig,secret --format json \
  --output /tmp/sentinelgate-x8-pinned-image-arm64.json \
  ghcr.io/giridhar2005/sentinelgate@sha256:67a7640aa113f1bae5832976f1ed6fbbe996732df883b4e877b01affc4b2e313
```

The default remote scan resolved amd64; the explicit platform scan resolved
arm64. Each reported 18 unique HIGH / zero CRITICAL. The blocking command
`trivy image ... --severity HIGH,CRITICAL --exit-code 1 <digest>` exited 1 as
required. No Docker-compatible runtime exists in this environment; build,
smoke, read-only-root, health/readiness, persistence, shutdown and release
checks remain incomplete. This is a genuine environmental/release blocker.

## Remaining requirements and Phase 6E readiness

1. Release maintainer: build current source on an authorized multi-architecture
   workflow, scan/remediate the old image's high findings, run restricted
   container smoke tests, confirm the registry trust policy, and update the
   deployment digest only after acceptance. No image was pushed from this task.
2. Research owner/custodian: ratify and source the compatible independent
   router cohort or explicitly approve a separately versioned new-pair study;
   then execute the sealed frozen protocol once.
3. Research owner: authorize the response-validity source/retention/reviewer
   plan and risk/coverage gates before any labeling pilot. Keep 5B blocked until
   actual response-level data and an untouched independent group holdout exist.
4. Continue to treat compatibility-only configuration and workload-specific
   performance findings under the decisions recorded in the issue register.

**Phase 6E readiness: NOT READY for full gateway/release qualification.**
Controlled local/mock engineering can be reviewed separately, but final
sustained-load acceptance must use a freshly built, scanned, multi-architecture
container and the documented representative workload. This session stops
before Phase 6E. Phase 4C-R and Phase 5B remain disabled/blocked regardless of
performance results.
