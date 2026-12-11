# Phase 6C — financial transaction performance and memory profile

**Status: COMPLETE.** This phase audited the existing budget ledger and added research-only accounting instrumentation and reproducible workload fixtures. No production routing, accounting, cache, durability, or provider code was changed. The ledger remains the source of truth; the frozen routing artifact and Phase 4C-R / Phase 5B blockers are unchanged.

## Reproduction and environment

Checkpoint under test: `271ccef` (`271cceffdd78ed1721f58dae1454d9e1cea0eb20`). Runs used the locked environment on macOS 27.2 / arm64, Mac14,2, CPython 3.12.16, 8 logical CPUs, and the pinned BGE ONNX snapshot at `/private/tmp/fastembed_cache`. The gateway, local HTTP provider fixture, and load driver ran on the same host; provider delay was 4 ms. No external provider or paid service was called.

The paired performance matrix used 40 measured requests per trial, two trials per cell, concurrency 1/4/10/16/32, and two seeds (63091, 63092). Exact-hit, semantic-mixed, unique-accounting, multi-principal accounting, failover, provider-failure, and cancellation workloads were measured with accounting tracing off and on. The seeds counterbalanced traced/untraced order. That is four observations per cell and 160 requests per workload/concurrency/mode. The budget-contention workload was run separately with a low synthetic daily limit and a fresh disposable ledger per measured trial. These are local synthetic diagnostics, not production performance claims.

Example commands (install the already-pinned BGE snapshot first with `scripts/prepare_embedding_model.py`):

```bash
FASTEMBED_CACHE_PATH=/private/tmp/fastembed_cache uv run --locked \
  python benchmarks/runtime_lab.py --commit 271ccef \
  --output /tmp/phase6c-off.json.gz --seed 63091 --samples 40 --trials 2 \
  --warmup-seconds 0.03 --concurrency 1 4 10 16 32 \
  --workloads exact_hit semantic_mixed accounting_unique accounting_multi_tenant \
    failover accounting_failure accounting_cancel

FASTEMBED_CACHE_PATH=/private/tmp/fastembed_cache uv run --locked \
  python benchmarks/runtime_lab.py --commit 271ccef \
  --output /tmp/phase6c-traced.json.gz --seed 63091 --samples 40 --trials 2 \
  --warmup-seconds 0.03 --concurrency 1 4 10 16 32 \
  --workloads exact_hit semantic_mixed accounting_unique accounting_multi_tenant \
    failover accounting_failure accounting_cancel --accounting-tracing

uv run --locked python benchmarks/phase6c_memory.py --iterations 1000 \
  --output /tmp/phase6c-memory.json

uv run --locked python benchmarks/phase6c_query_ab.py --workers 4 \
  --iterations 250 --trials 6 --rows 10000 --seed 63093 \
  --output /tmp/phase6c-query-ab.json
```

The raw paired workload profiles and the memory output are in [`phase6cr`](../../benchmarks/artifacts/phase6cr/); their SHA-256 manifest is alongside them.

## Accounting model and invariants

`AttemptLedger.reserve` starts `BEGIN IMMEDIATE`, checks settled global spend plus outstanding reservations, applies principal and tenant quotas as needed, then inserts one `reserved` attempt in the same transaction. `finalize` starts another immediate transaction, selects only an attempt still in `reserved` state, changes its state and charge, and updates `daily_spend` before commit. The state predicate plus primary key makes a repeated settlement a no-op. A request retry has its own attempt; it does not reuse the earlier attempt identifier.

The admission invariant is:

\[
  \text{settled spend} + \text{reserved exposure} + \text{new estimate}
  \leq \text{configured limit}
\]

All terms are compared in integer nanodollars inside the transaction. WAL mode permits readers alongside a writer but SQLite still admits one writer at a time. `BEGIN IMMEDIATE` intentionally obtains write admission before reading budget state, preventing two concurrent reservations from both spending the same remaining balance. We did not change transaction mode, synchronous settings, or settlement shielding.

The full locked suite already exercises concurrent budget exhaustion and duplicate settlement. New tests add disposable-database rollback injection and restart recovery: a failed insert rolls back without publishing an attempt; an outstanding reservation persists across ledger recreation and continues to count as exposure. This conservative restart behavior is correct but there is no automated stale-reservation reconciliation policy, so an uncertain reservation can continue consuming exposure until handled by an operator or later phase.

## Transaction instrumentation and findings

The benchmark-only [`AccountingTraceProfile`](../../benchmarks/phase6c_accounting.py) records worker submission-to-start wait, connection open/acquisition, transaction body through commit/rollback, SQL command spans, commit, rollback, and reserve/finalize worker execution. It captures no bound SQL values, prompts, response content, principal IDs, or credentials. The begin span is explicitly named `accounting_sql_begin_immediate_wait_plus_execute`: SQLite does not expose its internal busy-handler waiting as a separate callback here, so that wait cannot be separated from `BEGIN IMMEDIATE` execution.

Representative pooled spans from the traced matrix (milliseconds, descriptive event percentiles across two seeds and two trials):

| Workload | Concurrency | `BEGIN IMMEDIATE` p50 / p95 / p99 | Full transaction p95 | Reserve worker queue p95 | Reserve worker execution p95 |
|---|---:|---:|---:|---:|---:|
| Unique system principal | 1 | 0.18 / 0.26 / 0.36 | 1.08 | 0.03 | 1.19 |
| Unique system principal | 16 | 1.07 / 22.59 / 64.94 | 23.50 | 0.35 | 11.43 |
| Unique system principal | 32 | 0.33 / 20.60 / 56.34 | 21.80 | 0.31 | 12.13 |
| Two virtual principals | 1 | 0.17 / 0.26 / 0.41 | 1.05 | 0.03 | 1.38 |
| Two virtual principals | 16 | 1.24 / 38.15 / 89.18 | 38.56 | 0.35 | 57.96 |
| Two virtual principals | 32 | 0.65 / 62.14 / 114.02 | 62.70 | 2.71 | 56.25 |
| Cancellation before/after dispatch | 16 | 0.16 / 37.26 / 81.98 | 37.64 | 0.22 | 60.52 |
| Cancellation before/after dispatch | 32 | 0.21 / 68.66 / 142.90 | 69.68 | 2.84 | 87.64 |

At low concurrency, connection acquisition, statements and commit are each generally sub-millisecond; the full reserve/finalize worker span is around 1 ms. At high concurrency, the tail expands in `BEGIN IMMEDIATE` and the complete transaction/worker spans. Queue wait also grows, especially at c32, but is materially smaller than the longest begin/transaction spans in the virtual-principal and cancellation cells. This supports SQLite writer admission and executor scheduling as contributors to long accounting spans. It does not isolate the exact lock-wait duration, nor establish that SQLite alone explains client latency. Percentiles are pooled across events and are not request-paired confidence intervals; do not subtract separate percentiles to infer a causal residual.

The transaction begins twice for a successful provider attempt (reservation, then settlement). Failover adds a separate attempt for each provider attempt. A one-sided provider outage that subsequently fails over has about 1.02–1.27 attempts/request in the measured cells, depending on concurrency. The `accounting_failure` fixture returns 503 for all requests; the circuit breaker opens, so provider-attempt count per request rises from about 0.05 at c1 to 0.84 at c32 rather than reaching one attempt/request. Cancellation returns synthetic 499 responses; in the untraced matrix, each 40-request trial recorded 40 reservations, 39 releases and one uncertain charge. The exact split depends on whether disconnect arrived before or after provider dispatch. These fixtures verify accounting boundaries, not a live transport's cancellation timing.

### Instrumentation overhead

The traced arm adds both accounting spans and the benchmark's correlated ASGI wrapper, so this is the combined measurement-hook overhead. Across 24 paired workload/trial comparisons per concurrency, median paired p95 change was +16.4% at c1 and +4.1%, +4.6%, +7.0%, and +5.8% at c4/c10/c16/c32. Individual deltas ranged −31% to +49% at c4, −35% to +104% at c10, −39% to +69% at c16, and −23% to +173% at c32. With only four 40-request repetitions per workload/concurrency cell, this is not a precise overhead estimate: trial noise and scheduling variation are large. Instrumented spans are diagnostic and must not be treated as production latency. Use larger repeated trials before budgeting measurement-hook overhead.

## End-to-end workload measurements

Table cells give median per-trial `p95 latency / throughput` from the untraced run. This is a loopback local test fixture with ONNX initialized, not gateway SLA evidence.

| Workload | c1 | c4 | c10 | c16 | c32 |
|---|---:|---:|---:|---:|---:|
| Exact cache hit | 4.3 ms / 240 rps | 15.7 / 386 | 40.7 / 378 | 101.9 / 263 | 165.2 / 224 |
| Unique uncached request | 11.1 / 94 | 23.3 / 225 | 83.6 / 202 | 136.6 / 194 | 194.0 / 162 |
| Two virtual principals, unique | 12.8 / 82 | 34.2 / 180 | 132.0 / 184 | 200.0 / 150 | 237.2 / 140 |
| Failover (primary 503, secondary succeeds) | 11.0 / 93 | 29.0 / 218 | 133.3 / 180 | 168.5 / 185 | 221.7 / 151 |
| Both providers fail (circuit breaker active) | 3.5 / 279 | 26.1 / 370 | 75.1 / 337 | 127.4 / 260 | 178.3 / 195 |
| Client disconnect / cancellation fixture | 3.5 / 304 | 23.6 / 409 | 72.6 / 397 | 81.2 / 366 | 89.9 / 284 |
| Small-budget contention, 200-response estimate cap | 15.3 / 83 | 24.0 / 244 | 104.6 / 196 | 171.0 / 169 | 171.6 / 192 |

The first constrained-budget calibration used an estimate cap below one request's reservation, produced 40 denials and no provider calls per cell, and therefore measured only the admission-denial path. It is preserved as a rejected calibration experiment in the raw history but excluded from the final matrix. The final fixture sets a $0.0039 daily limit on a disposable database and resets only the local ledger tables between measurement cells. At c4–c32 it admits some attempts and returns 429 for requests that cannot be reserved; at c1 it admits all 40 sequential requests because actual fixture charges remain under the limit. The exact admitted/rejected count varies with timing; the artifact includes outcomes and provider counts. This is not a suggested production budget.

At c16 exact-hit p50/p95/p99 were approximately 44/102/126 ms, with no upstream calls. Client latency rises substantially with concurrency even on exact hits, which shows this local shared-process fixture and transport/scheduling path remain part of the measurement. We do not attribute that tail to accounting: exact cache hits do not reserve budget or dispatch a provider. At c32, exact-hit p50/p95/p99 were approximately 105/165/168 ms. Full request latency includes the benchmark server and client sharing the eight-core host.

For the genuinely unique accounting workload, median per-trial p50/p95/p99 was 10.6/11.1/11.5 ms at c1, 54.3/136.6/166.6 ms at c16, and 147.1/194.0/214.2 ms at c32. Process CPU across the main untraced workload cells ranged from roughly 53% to 115%; this includes the client, gateway, fixture provider, ONNX runtime initialization and supporting threads. Whole-process RSS high-water was generally 324–329 MiB in those runs. These local aggregate metrics do not isolate accounting's CPU or memory share. The benchmark's sampled active-worker and queue metrics are preserved per trial in the machine-readable files.

## Database and algorithm audit

Observed query plans on an initialized disposable database:

- Global settled spend: indexed lookup on the `daily_spend` primary-key index (`day_key`).
- Global held reservations: `idx_attempt_global(state, day_key)` indexed search; the exact `SUM(reserved_ns)` scans matching reserved rows for that day, not the entire table.
- Per-principal monthly/daily exposure: `idx_attempt_principal(principal_id, day_key)` range search.
- Finalization lookup: primary-key search on `attempt_id`, then state check.

The schema already has global, principal and tenant indexes. The held-exposure aggregate is necessarily proportional to the number of matching outstanding reservations, \(O(R_d)\), after an index seek; scoped aggregation is \(O(\log N + k)\) for the matching date range; primary-key reserve/finalize lookups are \(O(\log N)\), plus the aggregate and writes. Each admission and settlement has bounded query count and one short transaction, but all writers serialize at the database. No redundant query or temporary sort was found in these operations.

We directly compared the current two-`SELECT` global-spend read with one statement containing equivalent scalar subqueries on a disposable 10,000-row ledger (100 reserved rows), four concurrent workers, 250 transactions/worker/trial and six paired trials per arm, with fresh database copies and reversed execution order. The current arm's median transaction p50/p95/p99 was 0.0100/0.0107/0.0126 ms and median throughput 38,534 checks/s; the combined arm measured 0.0093/0.0101/0.0118 ms and 38,588 checks/s. The roughly 0.6-microsecond p95 difference and 0.14% throughput difference are below a persuasive benefit threshold in this harness. The combined statement also does not remove `BEGIN IMMEDIATE`, inserts, scoped quota reads, or settlement work. We rejected the production query change; the reproducible runner and six paired trial outputs are in [`phase6cr`](../../benchmarks/artifacts/phase6cr/).

The accounting memory run performed 1,000 synthetic reserve/finalize pairs in a fresh model-free process and disposable database. Python traced peak growth was 6,113 bytes; after the final iteration, traced live bytes were 1,508. RSS high-water grew from 75.84 MiB to 75.99 MiB. SQLite occupied 409,600 bytes (100 × 4 KiB pages) before cleanup. These figures show little retained Python state for this sequential path; they do not measure native SQLite allocations exactly, live RSS, ONNX model memory, concurrent queue retention, or production payload memory. Runtime matrix RSS was around 324–329 MiB, dominated by process baseline and initialized ONNX/model/runtime state; the high-water values are noisy and not a measured cache/accounting delta.

## Integrity, tests, and decision

The benchmark's `accounting_unique` identity includes sequence-unique synthetic reference text in each prompt, and tests assert 512 distinct fully scoped synthetic identities. It remains explicitly separate from the finite country prompts used in `semantic_mixed`. Multi-principal cases rotate between two created virtual keys. Provider failure and cancellation fixtures disable cache use. Billing and provider calls are counted from the local fixture and runtime accounting events.

Focused tests cover timing-span boundaries and privacy, rollback after injected SQL failure, persistence of a reservation across ledger recreation, and unique workload identity. Existing `test_atomic_accounting.py` continues to cover concurrent cap enforcement, exactly-once finalization, retries, errors, cancellation, streaming, and attempt accounting.

No production optimization was accepted. Increasing connections, changing WAL durability settings, replacing `BEGIN IMMEDIATE`, adding summary counters, or combining quota queries would complicate or weaken the financial boundary without demonstrated end-to-end benefit. The measured bottleneck is a serialized SQLite write-admission path under concurrent provider traffic plus worker scheduling; transaction serialization is the safety mechanism, not an expendable cost. Revisit only if production-representative workloads establish a needed latency target and a transactionally equivalent design can be proven.

Phase 4C-R routing validation remains blocked for lack of fresh paired model evidence. Phase 5B learned-cache training remains blocked for lack of independently labeled response-validity data. No additional models were trained, no learned router/cache behavior was enabled, and no provider behavior or billing semantics changed.
