# Phase X.8 — adversarial verification

**Status: code/test verification complete; published-image release gate BLOCKED.**
No production runtime, provider, accounting, cache, router, protocol, or frozen
research artifact changed. The sole code-tree change is deterministic test
cleanup. No independent routing outcomes or response-validity labels were
scored, no models were trained, and no paid provider was called.

## Checkpoint and frozen research

Started at X.7 checkpoint `fe1b00b1a9fb3fa165da60882a77f31f3f610201` on
`v2/foundation-audit`. Reverified the signed-ridge candidate SHA-256
`525f35c459993d72c3607007cf79be1675b07abcb054c2f0750e79a9dde4c621` and the
frozen fresh-evaluation protocol SHA-256
`ea36f3b6d48cfdd3a3bc073954af6445696ffe04b43f4d794f886cbf96d0422c`. All 24
existing `SHA256SUMS` manifests and 174 entries verify. The X.7 documents
remain separate from the historical checksum manifests; their exact hashes
are recorded in the X.7 commit.

## Test and static-verification matrix

| Environment / check | Result |
|---|---|
| CPython 3.12.16 project-only locked offline, `-W default`, non-model tests with runtime coverage | **612 passed, 7 optional-dependency skipped, 2 model tests deselected; 89.32% line coverage** |
| CPython 3.11 isolated project environment, offline, non-model tests | **612 passed, 7 optional-dependency skipped, 2 deselected; no warnings** |
| CPython 3.13 isolated project environment, offline, non-model tests | **612 passed, 7 optional-dependency skipped, 2 deselected**; initially exposed one SQLite `ResourceWarning`, then rerun with `-W error::ResourceWarning`: **612 passed**, no warning |
| CPython 3.12.16 isolated research overlay, offline, non-model tests with branch coverage | **630 passed, 2 model tests deselected; 89.32% line and 86.17% combined line/branch coverage; no warnings** |
| Pinned BGE/ONNX model integration, offline | **2 passed, 630 deselected** |
| Ruff lint and format | Passed across `sentinelgate research tests scripts` |
| mypy | Passed, 139 source modules checked |
| `uv lock --check --offline` | Passed |
| actionlint 1.7.12 | Passed; official release checksum file and binary archive matched pinned digests |
| Frontend `npm ci`, ESLint, TypeScript/Vite production build | Passed; npm emitted its existing install-scripts notice for optional `fsevents@2.3.3`, not suppressed |
| `npm audit --audit-level=info` | Zero advisories |
| pip-audit against the exported, hash-locked production requirements | No known vulnerabilities |
| Trivy 0.77.0 repository scan | Zero vulnerabilities and secrets; one MEDIUM Kubernetes policy result, KSV-0125, for GHCR not being in Trivy's configured trusted-registry set. It was not ignored or suppressed. |
| Git diff and frozen/artifact checksums | Passed |

The seven project-only skip instances are optional SciPy/scikit-learn tests;
the research overlay installs the already locked optional dependencies and
executes those cases without skips. The two `model_integration` cases are
selected and run separately, not abandoned.

### Confirmed defect fixed

CPython 3.13 emitted `ResourceWarning: unclosed database` from the
`test_cache_degrades_gracefully_to_exact_match` fixture in
`tests/test_phase2_pipeline.py`. The test initialized a `SemanticCache`, used
its in-memory SQLite connection, and did not call `close()`. Added `finally`
cleanup without changing assertions or behavior. Reproduction and acceptance:

```bash
PYTHONTRACEMALLOC=10 HF_HUB_OFFLINE=1 \
  /tmp/sg-x3-py313/bin/python -W error::ResourceWarning -m pytest -q \
  tests/test_phase2_pipeline.py::test_cache_degrades_gracefully_to_exact_match \
  tests/test_phase2_pipeline.py::test_speculative_hedging_cancels_loser_task
HF_HUB_OFFLINE=1 /tmp/sg-x3-py313/bin/python -W error::ResourceWarning \
  -m pytest -q -m 'not model_integration'
```

Both commands passed; the full interpreter matrix also passed after this fix.
The `SemanticCache` production lifecycle itself was unchanged.

## Dependency and license review

The locked production Python requirement export has 45 packages; 43 apply to
the current platform and are installed in the project environment. `pip-audit`
found no known vulnerabilities. Of those installed packages, only
`py-rust-stemmers==0.1.8` lacks normalized license metadata; its installed
distribution contains an MIT `LICENSE` file naming Qdrant, so the license is
identified from package contents. Two conditional locked packages are not
installed on this macOS platform and require architecture/platform-specific
metadata review in their target build environments. Installed frontend package
metadata is present and `npm audit` reports zero advisories. This is metadata
review, not legal advice.

## Published image and container gate

The deployment still points to the immutable image digest
`ghcr.io/giridhar2005/sentinelgate@sha256:67a7640aa113f1bae5832976f1ed6fbbe996732df883b4e877b01affc4b2e313`, previously
identified as the published 0.5.0 image. With an empty Docker credential
directory, checksum-pinned Trivy 0.77.0 scanned the remote digest directly for
both `linux/amd64` and `linux/arm64`. Each architecture resolves to Debian
13.7 and produced 18 unique HIGH CVEs (16 OS-package CVEs plus two Python
packages vendored by the image's Python 3.11 setuptools), zero CRITICAL CVEs,
and no image misconfigurations or secrets. The same 18 HIGH CVEs appear on
both architectures:

`CVE-2025-69720`, `CVE-2026-107494`, `CVE-2026-119373`,
`CVE-2026-119374`, `CVE-2026-119379`, `CVE-2026-124709`,
`CVE-2026-124851`, `CVE-2026-136270`, `CVE-2026-16742`,
`CVE-2026-23949`, `CVE-2026-24049`, `CVE-2026-54369`,
`CVE-2026-76642`, `CVE-2026-78408`, `CVE-2026-78409`,
`CVE-2026-85091`, `CVE-2026-9538`.

Examples with reported fixes include Debian `libc6` 2.41-12+deb13u4 (fixed
2.41-12+deb13u6), OpenSSL 3.5.7-1~deb13u3 (fixed 3.5.10-1~deb13u1), zlib,
and the vendored `jaraco.context` 5.3.0 / `wheel` 0.45.1 (reported fixed in
6.1.0 / 0.46.2). Other findings had no fixed version in the scan database.
Trivy's HIGH/CRITICAL gate therefore **fails for the currently referenced
published image**; it must not be described as clean or release-qualified.
The scan identified the old image's base/runtime contents, not a build of the
current checkout: its Python version and creation metadata differ from the
current Dockerfile's pinned Python 3.12 base.

No Docker, BuildKit, Podman, nerdctl, or buildah runtime is installed here.
Therefore there is no local image build, app smoke test, restricted-container
run, digest refresh, or release. Do not point production at an arbitrary tag or
an unbuilt digest. A release maintainer needs to build current source on the
approved multi-architecture workflow, scan both architectures, resolve the
HIGH findings to the blocking threshold, run non-root/read-only-root health,
readiness, persistence and shutdown smoke tests, publish only through the
authorized workflow, and then update the digest. The medium KSV-0125 registry
trust finding requires an explicit maintainer policy decision; no registry
allowlist or scanner exception was invented.

## Scope and adversarial review

The X.1 source inventory and issue register were used to target changed and
high-risk boundaries: authentication/authorization, tenant-scoped reporting,
request/body limits, SSRF/MCP validation, streaming/tool validation, cache
identity and stale-response boundaries, worker/cancellation/shutdown, SQLite
reservations/settlement, dependency locks, workflow permissions and the frozen
research interfaces. Existing full-suite security, concurrency, accounting
and cache regression cases passed in the matrix above. X.8 made no runtime
change beyond the test resource cleanup.

Historical performance regressions remain benchmark/workload-specific as
recorded in [X.5](PHASE_X5_PERFORMANCE_CLOSURE.md); no current production
latency or throughput improvement is claimed. Phase 4C-R still lacks exact
historical model-weight provenance, an authorized compatible source, owner
ratification, independent custody and compute authorization. Phase 5B still
lacks a licensed response-level dataset and actual cached-response correctness
labels. Both remain scientific blockers.

## Checkpoint decision

X.8 source/test verification is complete. **Container/release acceptance is
blocked** by the existing published digest's HIGH scan and unavailable local
container runtime. The scan failure is retained as a release gate; it is not a
test warning to silence. No Critical CVE was reported in the scanned image.
Proceed to X.9 to reconcile statuses and issue the final hardening report, but
do not claim production-image qualification or promote either learned policy.
