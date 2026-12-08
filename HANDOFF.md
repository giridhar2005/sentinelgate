# SentinelGate v2 handoff

## Current checkpoint

- Branch: `v2/foundation-audit`.
- Baseline: `aafd095ff5838bb174e492c8f3ec54a33c78eb59`.
- Hardening reference: `origin/hardening/production-readiness` at `631b1b3b1aea30091127e862a552817742ca14aa`.
- Scope: Phase 1 only. No learned routing or dashboard redesign.
- Baseline verification: 287 Python tests passed with warm BGE, line coverage 87.91%. Cold offline run had one model-download-dependent failure. Ruff, formatting, and mypy passed. Wheel, frontend build, and mock HTTP smoke passed. `uv lock --check` reported package version drift. `pip-audit` reported 30 advisory records for the locked Python 3.12 filelock. A fresh frontend resolution reported a high Vite finding and a moderate esbuild finding.
- Baseline comparison: `git diff HEAD...origin/hardening/production-readiness -- .github/workflows Dockerfile uv.lock`. Reuse the explicit interpreter selection, locked synchronization, pinned uv setup, and fail-fast frontend build. The hardening change to the lock only updates the project version. Its Docker build still uses unlocked npm, mutable bases, and an unversioned apt upgrade. Its Trivy gate ignores unfixed findings. The runtime hardening commits are outside Phase 1.
- Local environment: macOS arm64, Node 24.23.0, npm 11.21.3, uv 0.13.10. No Docker, Podman, or Colima CLI found during the initial check.
- Next action: align Python support and package metadata, lock a patched filelock, and audit the locked runtime and development environments.
