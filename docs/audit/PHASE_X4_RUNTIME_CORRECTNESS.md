# Phase X.4 — concurrency, financial, and runtime correctness

**Status: complete at the local X.4 verification checkpoint.** No production routing, cache, provider, or accounting implementation was changed. The only confirmed defect was in a synthetic performance harness, and it was fixed with an isolated regression test.

**Implementation / regression / raw-profile checkpoint:** `5bcb3eb447694f6bb354262bee32490807be1f16`.

## Starting state and preservation

Work continued from the verified X.3 checkpoint `745cc8d91cbed3dc457c30cc11994d6add671e73` on `v2/foundation-audit`. The frozen signed-ridge artifact remains `525f35c459993d72c3607007cf79be1675b07abcb054c2f0750e79a9dde4c621`; the independent-evaluation protocol remains `ea36f3b6d48cfdd3a3bc073954af6445696ffe04b43f4d794f886cbf96d0422c`. All 23 existing research checksum manifests / 173 entries verified before the new X.4 profile was archived. After adding its manifest there are **24 manifests and 174 entries**. Phase 4C-R and Phase 5B remain scientific blockers; no independent outcome scoring, model training, provider calls, candidate changes, or learned-cache activation occurred.

## Defect found and corrected

`benchmarks/runtime_lab.py` applied its deliberately small `$0.0039` daily budget to the shared benchmark app whenever the selected workload list contained `accounting_budget_contention`. Since all workloads in one invocation reused that app and budget ledger, unrelated cells could receive spurious HTTP 429 responses depending on which workload ran first. This was a benchmark isolation defect; it did not change gateway accounting or production configuration.

The harness now sets a nonbinding `$1,000,000,000` fixture budget for ordinary performance cells and switches to `$0.0039` only for the dedicated contention cell. It keeps the existing contention ledger reset and shared `BudgetManager` semantics. `test_budget_contention_limit_isolated_from_other_benchmark_cells` protects this boundary. The fixed run produced the expected outcomes: ordinary, multi-tenant, and admission cells returned 200; failure fixtures returned 503; cancellation fixtures returned 499; only the budget fixture returned 429 after its constrained allocation was exhausted. The budget fixture had 40 measured requests per concurrency: c1 returned 40×200, c4 35×200/5×429, c10 22×200/18×429, c16 28×200/12×429, and c32 22×200/18×429. These are mock-ledger outcomes, not provider billing evidence.

The first run with cross-workload budget leakage is invalid for performance interpretation and is excluded. Historical Phase 6C isolated accounting runs and Phase 6D runs that omitted the contention workload were not affected by the harness condition; their archived results remain intact.

## Runtime and financial review

Audited the worker admission/completion lifecycle, single-flight state, embedding memoization, SQLite connection/transaction paths, budget reservation/settlement, cancellation, retry and cache lifetime boundaries against the earlier X.1/X.3 source review and regression suite. No reproducible production defect was confirmed. In particular, `BoundedWorkers` releases its non-reentrant lock before registering the executor completion callback. A deterministic immediate-completion Future test now asserts that callback registration is outside the lock and that active-work accounting returns to zero.

The existing targeted suite covers disposable-database rollback/restart and attempt exposure (`test_phase6c_accounting_profile`), concurrent reservations/settlement and idempotent finalization (`test_atomic_accounting`), provider failure/retry/cancellation, cache single-flight/expiry/close/no-resurrection (`test_request_cache_contract`), authorization and tenant boundaries, and worker pool lifecycle (`test_inference_runtime`). The focused set passed **67 tests in each of three consecutive runs** (201 successful test executions). The broader suite passed without changes to provider choice, cache eligibility, budget semantics, or production response selection.

## Bounded synthetic workload profile

The corrected profile is archived at [runtime_workloads.json.gz](../../benchmarks/artifacts/phasex4/runtime_workloads.json.gz), bound by its adjacent SHA-256 manifest. The reproduction command is:

```bash
uv run --locked --extra dev python -m benchmarks.runtime_lab \
  --workloads accounting_unique accounting_multi_tenant accounting_budget_contention \
    accounting_failure accounting_cancel admission overload \
  --concurrency 1 4 10 16 32 --samples 20 --trials 2 --seed 71453 \
  --output /tmp/sentinelgate-x4-runtime.json
```

Environment: MacBook Air, hardware identifier `Mac14,2`, Apple M2, 8 GB host memory, macOS arm64, CPython 3.12.16, four application worker threads, worker queue capacity 128, mocked loopback upstream, in-process ASGI client. The profile artifact independently records `Mac14,2`, macOS, arm64 and eight reported CPUs; local `system_profiler` confirms Apple M2 / 8 GB. The earlier handoff mistakenly called this an M4 Pro; that host label is corrected here and in the current handoff. The artifact records the config, sample fields, seed and all 70 trials. Each cell has 20 measured requests per trial and 10 warmup requests; total measured requests: 1,400. Two trials and 40 observations per cell are too few for stable tail estimates, so the following median-of-trial percentiles are descriptive only. They are not production or SLA measurements.

| Workload | c1 p50/p95/p99 ms; req/s | c4 p50/p95/p99 ms; req/s | c10 p50/p95/p99 ms; req/s | c16 p50/p95/p99 ms; req/s | c32 p50/p95/p99 ms; req/s | Outcome / attempts per two trials |
|---|---:|---:|---:|---:|---:|---|
| Unique requests | 10.1/12.5/12.6; 99 | 10.6/15.4/18.4; 333 | 19.3/137.1/137.8; 176 | 36.9/71.7/93.2; 204 | 45.2/84.7/85.5; 237 | 200; 40 attempts/cell |
| Multi-tenant | 10.2/12.0/12.4; 97 | 15.5/28.0/45.8; 218 | 19.4/103.7/121.5; 158 | 43.9/101.2/114.2; 170 | 53.4/141.3/162.0; 118 | 200; 40 attempts/cell |
| Budget contention | 8.8/10.3/24.3; 104 | 11.6/26.7/29.4; 271 | 20.9/67.4/74.3; 258 | 32.1/69.8/89.2; 213 | 38.3/56.1/71.8; 287 | 200/429 as above; 22–40 attempts/cell |
| Provider failure | 1.3/7.9/15.0; 435 | 3.5/20.8/23.1; 579 | 22.6/60.3/68.8; 280 | 34.6/49.2/62.1; 300 | 33.9/72.1/89.6; 215 | 503; attempts 4, 15, 28, 33, 43 |
| Cancellation | 1.9/2.3/3.0; 502 | 4.3/25.6/32.8; 463 | 9.6/42.1/45.6; 393 | 16.9/47.0/63.2; 296 | 21.1/46.9/48.9; 398 | 499; 2 total upstream attempts/cell |
| Admission | 3.3/5.1/5.5; 279 | 7.3/32.6/41.2; 330 | 16.3/69.4/92.8; 202 | 31.2/71.5/75.1; 262 | 46.4/76.2/88.3; 218 | 200; 40 attempts/cell |
| Delayed “overload” fixture | 46.9/54.2/84.1; 21 | 36.7/42.0/45.7; 103 | 41.5/58.1/62.1; 198 | 49.3/95.5/100.8; 190 | 59.4/96.0/110.0; 173 | 200; 40 attempts/cell |

Across cells, sampled process CPU ranged about 35–120% (multi-core process utilization), and process peak RSS was approximately 306 MiB, a high-water measurement including the loaded ONNX/runtime stack. It is not evidence of retained-memory growth or a leak. The delayed “overload” fixture exercises delay and recovery requests, not actual admission rejection; it must not be cited as overload-rejection evidence. Cancellation can occur before provider dispatch, explaining its low attempt count. Failure attempt counts depend on mock timing and circuit-breaker state, not a guaranteed provider-call count. The full event/stage data is in the compressed artifact.

The concurrency profile shows mixed throughput and wide tails (for example unique c4 p95 15.4 ms versus c10 137.1 ms); it does not justify increasing worker counts or accepting a throughput optimization. There was no comparable X.4 before/after production revision because production code did not change. Historical single-flight and Phase 6E performance regressions remain workload-specific investigation items.

## Verification

```text
/tmp/sg-x3-research312/bin/python -m pytest -q -W default -rs -m 'not model_integration' --cov=sentinelgate --cov-report=term --cov-fail-under=85
  630 passed, 2 model-integration tests deselected; 89.32% line coverage; no warnings
/tmp/sg-x3-research312/bin/python -m pytest --model-integration -m model_integration -q
  2 passed, 630 deselected (FASTEMBED_CACHE_PATH=/private/tmp/sentinelgate-x3-model-cache, HF_HUB_OFFLINE=1)
focused runtime/accounting/cache suite, three runs
  67 passed each run
uv run --locked --no-sync ruff check .
  passed
uv run --locked --no-sync ruff format --check .
  294 files already formatted
uv run --locked --no-sync mypy sentinelgate
  no issues in 61 source files
uv lock --check --offline
  passed
git diff --check
  passed
checksum verification
  24 manifests / 174 entries passed
```

The default test invocation's two skips are the model-integration tests intentionally selected only by `--model-integration`; both passed in the separate offline pinned-model job. X.3 optional research skips do not apply in the isolated research environment. Frontend's optional `fsevents` install-script notice, Docker runtime unavailability, the last-published image digest requiring a later release update, and incomplete upstream license metadata remain documented X.2 environment/release risks. No warning was suppressed.

## Disposition and next phase

**Phase X.4 is complete; Phase X.5 and Phase 6E were not started.** The single confirmed X.4 issue was the benchmark's shared budget fixture; it is corrected and regression-tested. No production optimization was justified. The independent routing cohort (Phase 4C-R) and response-validity labels (Phase 5B) remain blocked. Remaining engineering risks are the historically variable concurrent tails/single-flight unique-request results, incomplete branch coverage in request normalization and stream protocol translation, container verification on a Docker-capable runner, and policy decisions for compatibility-only configuration fields. These are not confirmed critical defects. X.5 should begin only after owner prioritization; first resolve or explicitly accept those bounded release risks and use a larger, staged benchmark before claiming sustained-load capacity.
