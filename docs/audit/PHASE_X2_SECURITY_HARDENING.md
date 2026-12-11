# Phase X.2 — security, dependency, and build hardening

**Checkpoint:** X.2 work at `v2/foundation-audit`, based on `152acc06a2273ae2b01762ece9e4c8da86a04e75`  
**Scope:** frontend checks, configuration validation, telemetry lifecycle, CI scanning, and Kubernetes runtime hardening. Production routing, learned cache behavior, and frozen research artifacts were not changed.

## Findings and changes

- Added pinned ESLint 10 flat configuration and TypeScript-aware recommended rules. Lint found and fixed unused imports/variables and two dashboard error paths which previously hid failed data loads. Virtual-key loading now shows a generic retryable error and validates the response envelope. A source review found no `dangerouslySetInnerHTML`, direct `innerHTML`, or browser storage of credentials; React text rendering remains escaped.
- Unknown configuration keys previously fell through Pydantic's default ignore behavior. All config objects now reject extras; `load_config` reports only field paths and error types, not supplied values. Existing documented compatibility keys remain accepted. Six integration tests used obsolete, undocumented `database`, `routing`, and `security` sections; they were changed to the current `cache` and `guardrails` schema rather than adding ambiguous aliases. Kubernetes config is parsed through the strict schema in a regression test. Wildcard CORS is rejected because credentialed requests are enabled.
- The OTLP recorder had no request producer. It now records method, matched route template, response status, and duration only. Local retention is bounded; optional export uses one bounded queue, one lifecycle-managed HTTP client/worker, no ambient proxy, and no redirects. The admin endpoint is authenticated and limits output. Spans omit raw paths, query strings, bodies, prompts, tenant identifiers, credentials, model identifiers, and cost. Export is opt-in by endpoint; a missing endpoint never makes an external request.
- Trivy found an admin token interpolated into a ConfigMap, a writable root filesystem, missing seccomp, optional secret injection, wildcard CORS, and an unpinned deployment image. The token now comes only from a required Kubernetes Secret; the pod drops capabilities, uses `RuntimeDefault` seccomp and a read-only root with bounded `/tmp`. The image is pinned to the verified published `0.5.0` multi-architecture manifest digest `sha256:67a7640aa113f1bae5832976f1ed6fbbe996732df883b4e877b01affc4b2e313`. It is the last tagged release in this checkout; deployment must be deliberately advanced to a later verified release digest when one is published.
- CI now runs checksum-verified actionlint and Trivy scripts. actionlint `1.7.12` and Trivy `0.77.0` release checksum manifests and host binaries are pinned by SHA-256. Workflow review found read-only default contents permissions, commit-pinned third-party actions, disabled checkout credential persistence, scoped release permissions, and no unsafe expression interpolation in shell commands. The full Trivy scan found zero high/critical findings and reported zero vulnerabilities, misconfigurations, and secrets in the scanned lockfiles, Dockerfile, and Kubernetes manifests.
- Dependency review: `npm audit --audit-level=info` and strict `pip-audit` over the locked production requirements reported no known vulnerabilities. Trivy's repository scan reported no lockfile vulnerabilities. Installed npm packages had license metadata; eight installed Python distributions lacked normalized license metadata, including one production transitive package (`py-rust-stemmers`). This is a metadata completeness/legal review limitation, not a confirmed license violation. No dependency upgrade was made for vulnerability response.

## Verification

Commands run from repository root unless noted:

```text
uv run --locked pytest -q
uv run --locked pytest -m 'not model_integration' --cov=sentinelgate --cov-report=term --cov-fail-under=85 -q
uv run --locked ruff check sentinelgate tests
uv run --locked ruff format --check sentinelgate tests
uv run --locked mypy sentinelgate
uv lock --check --offline
./scripts/run_actionlint.sh -color
./scripts/run_trivy_config.sh
git diff --check
```

In `frontend/`:

```text
npm ci
npm run lint
npm run build
npm audit --audit-level=info
```

Results: **610 passed, 9 skipped** in the full offline suite; the coverage-selected suite reported **610 passed, 7 skipped, 2 deselected, 89.32% coverage**. The two prior ONNX integration tests could not initialize because the pinned model files are absent from this host; both fail with `FileNotFoundError` when forced, while one existing integration test remains skipped. No model integration pass is claimed for this checkpoint. Python lint, formatting, typing, lock verification, actionlint, Trivy, frontend lint/build/audit passed. Clean `npm ci` reports that the optional `fsevents@2.3.3` install script is not approved by npm's current allow-scripts policy; the package is optional and the frontend build passes without running it. The warning is retained, not suppressed.

## Remaining risks

- The container image was not executed locally because Docker is unavailable. Read-only-root compatibility is statically scanned but still needs the release workflow's architecture-specific container smoke tests.
- Current GHCR image pin is the last published `0.5.0` release, not the unreleased source package version `1.0.0`. Deployment maintainers should promote a newly verified digest as a separate release action.
- License metadata is incomplete for eight Python distributions; no legal conclusion is made from package metadata alone.
- UI behavior has lint, TypeScript and production-build coverage, but this repository has no frontend component-test harness.
- Phase 4C-R independent routing evaluation and Phase 5B response-validity labels remain blocked. Frozen candidate and gates remain unchanged; no independent outcomes were scored.

## Reproduction notes

The scripts download official release assets only over HTTPS, validate a pinned digest for the checksum manifest and the selected binary archive, and cache tools outside the repository. `run_trivy_config.sh` blocks high/critical findings; its JSON report is available through `SENTINELGATE_TRIVY_REPORT`.
