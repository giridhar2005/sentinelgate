# Phase X.3 — test matrix and regression recovery

**Checkpoint:** X.3 test-only review following `fb3b7a7` / `81e179d` on `v2/foundation-audit`.  
**Scope:** reconcile test selection, run the supported interpreter matrix, exercise isolated research dependencies and pinned ONNX inference, inspect high-risk coverage, and audit benchmark/test reliability. No production source changes were made in X.3.

## Test-selection reconciliation

The default project environment intentionally does not install research-only SciPy and scikit-learn. The seven resulting skips are all explicit `pytest.importorskip` decisions: five SciPy dependent tests/collection and two scikit-learn dependent tests. In addition, the two ONNX model tests are marked `model_integration` and are excluded by the default offline command. These are environment/test-selection conditions, not hidden failures. A separate research environment installed the existing hash-locked research requirements without changing production dependencies and ran the entire research overlay without skips.

The prior checkpoint's 599 passed / 7 skipped / 2 deselected was the pre-X.2 count. X.2 adds configuration and tracing regression tests and updates six stale integration fixtures to the current configuration schema. The resulting offline count is 610 passed before optional research extras are installed; with the archived research extras, the additional previously skipped research cases execute and the overlay reports 628 passed.

## Reproducible matrix

All environments ran against this checkout and the committed `uv.lock`; `HF_HUB_OFFLINE=1` was used for test execution.

| Environment | Command / dependencies | Result |
|---|---|---|
| CPython 3.11.18, macOS arm64 | isolated venv; locked `--extra dev` requirements | 610 passed, 7 optional SciPy/sklearn skips, 2 model tests deselected |
| CPython 3.12.16, project environment | `uv run --locked pytest -m 'not model_integration' --cov=sentinelgate --cov-report=term --cov-fail-under=85 -q` | 610 passed, 7 optional SciPy/sklearn skips, 2 deselected; **89.32% line coverage** |
| CPython 3.12.16, isolated research environment | locked dev requirements plus `research/routing/requirements-benefit.txt` and `requirements-nonlinear.txt` | **628 passed, 2 model tests deselected, zero skips** |
| CPython 3.13.18, macOS arm64 | isolated venv; locked `--extra dev` requirements | 610 passed, 7 optional SciPy/sklearn skips, 2 model tests deselected |
| CPython 3.12.16, isolated research environment, branch coverage | `pytest -m 'not model_integration' --cov=sentinelgate --cov-branch --cov-report=term-missing --durations=20 -q` | **628 passed, 2 deselected; 86% combined line/branch coverage** (6,126 statements, 1,944 branches; 654 statements missed, 362 partial branches) |
| Pinned ONNX model, isolated research environment | `FASTEMBED_CACHE_PATH=/private/tmp/sentinelgate-x3-model-cache HF_HUB_OFFLINE=1 ... pytest --model-integration -m model_integration -q` | **2 passed, 628 deselected** |
| Focused security/accounting/runtime set | request boundaries, tenant privacy, atomic accounting, inference runtime, Phase 5 integration, auth, firewall, and virtual keys | **222 passed** |

The model snapshot was downloaded to `/tmp` from the pinned repository revision, then all five expected model/tokenizer file hashes were checked by `scripts/prepare_embedding_model.py`. It was not added to the repository. The model tests were then run offline. The previously absent model was an environmental prerequisite; it is now available in the task-local temporary cache.

## Test quality and coverage review

- Existing property-based tests use Hypothesis for cache identity, feature bounds, grouped statistics, allocation monotonicity, provider event framing, stream-secret redaction, and dataset split/overlap invariants. The research overlay executes these alongside the archived numerical tests.
- Security-sensitive line coverage remains strong in `core/security.py` (91%), `core/config.py` (95%), `core/database.py` (98%), `services/accounting.py` (97%), and `services/budget.py` (95%) under line coverage. Combined branch coverage is lower in request normalization and stream protocol translation; `services/request_policy.py` has 65% combined coverage and `services/router/stream_protocols.py` 64%. Those paths already have integration and malformed-input coverage, but valid/invalid schema branch pairs are the most useful remaining targeted additions. They are recorded as X.4 verification debt, not a correctness defect inferred from coverage alone.
- Several tests use fixed sleeps to simulate provider timing/stream delays. They passed the complete three-version run and the focused security/runtime set. Such tests validate lifecycle outcomes under deterministic mocks, not production latency. Existing performance harnesses maintain separate correctness fixtures: `tests/test_runtime_lab_profile.py` checks explicit cache-bypass classification and fully scoped unique request keys; Phase 6B records that the earlier finite-country workload was not unique. Historical cache-classification races remain excluded from parity claims, and provider-attempt counts are checked against persisted attempt ledgers in the financial harnesses.
- No warning filters were added or widened. Python test runs reported no warnings. The `npm ci` optional `fsevents` install-script notice remains documented in X.2. Static checks passed: Ruff, formatting, mypy, and offline lock verification. No unjustified test skip or deselection was found; the ONNX tests pass in their separate pinned-model job.

## Verification commands

```text
uv run --locked pytest -m 'not model_integration' --cov=sentinelgate --cov-report=term --cov-fail-under=85 -q
HF_HUB_OFFLINE=1 /tmp/sg-x3-py311/bin/python -m pytest -q -rs -m 'not model_integration'
HF_HUB_OFFLINE=1 /tmp/sg-x3-py313/bin/python -m pytest -q -rs -m 'not model_integration'
HF_HUB_OFFLINE=1 /tmp/sg-x3-research312/bin/python -m pytest -q -rs -m 'not model_integration'
FASTEMBED_CACHE_PATH=/private/tmp/sentinelgate-x3-model-cache HF_HUB_OFFLINE=1 /tmp/sg-x3-research312/bin/python -m pytest --model-integration -m model_integration -q
uv run --locked ruff check sentinelgate tests scripts
uv run --locked ruff format --check sentinelgate tests scripts
uv run --locked mypy sentinelgate
uv lock --check --offline
```

## X.4 focus

Use the coverage report to prioritize schema-branch tests in request normalization and stream protocol translation, and verify the full transaction, queue, cancellation, and shutdown lifecycle. Do not chase 100% coverage. Keep Phase 4C-R and Phase 5B blocked until their independent evidence gates are satisfied.
