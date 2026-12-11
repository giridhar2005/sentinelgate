# Phase 6A — Gateway performance baseline and bottleneck investigation

**Status:** complete as a local diagnostic baseline; no production-path optimization accepted.  
**Reference:** start checkpoint `75257ccc2a50979a67fb0d3c625c1736c89eac57`.  
**A/B source comparison:** `bc610a0` → `75257ccc`; the only runtime source change in that interval is reuse of the already computed exact digest when the request context is the exact message list.  
**Next:** Phase 6B may take up one narrowly scoped bottleneck from the ranked backlog below. It must retain the deterministic production router and cache contracts.

## Scope and reproducibility

The benchmark uses SentinelGate's ASGI application and real local SQLite/BGE components with a local mocked upstream. It does not call a provider or persist request text in benchmark output. Each arm used seeds `62351` and `62352`, three trials per workload/concurrency pair, 60 measured requests per trial, 50 ms minimum warmup, the same temporary configuration, and shuffled workload cells in the same seeded order. The run covered 9 workloads × 5 concurrency levels × 3 trials × 60 requests × 2 seeds in each arm, or 16,200 measured HTTP requests per arm (32,400 total), in addition to warmup and setup requests.

Workloads were exact hit, semantic hit, unique semantic lookup, mixed semantic traffic, two-principal semantic traffic, short miss, long-key miss, proxy miss, and streaming. Concurrency was 1, 4, 10, 16, and 32. The gateway and mocked upstream share one host and event-loop environment; this is a local diagnostic workload, not live-provider or production traffic.

Environment: Mac14,2 (Apple M2), macOS 27.2, arm64, Python 3.12.16, 8 logical CPUs; BGE weights were already present in the offline model cache. One application initialization measurement per run ranged 309–450 ms for the baseline arm and 309–362 ms for the candidate arm (medians 383 ms and 336 ms, respectively). These are process/application initialization measurements over a warm local model snapshot, not cold disk or cold operating-system measurements. Encoder thread settings were `OMP_NUM_THREADS=1` and `OPENBLAS_NUM_THREADS=1`; network model downloads were disabled.

Reproduce from the project root with the pinned offline environment and the baseline checkout available at `/tmp/sentinelgate-5e-baseline.YFLVol`:

```sh
export FASTEMBED_CACHE_PATH=/private/tmp/sentinelgate-audit.mRIX6M/model-online-cache
export HF_HUB_OFFLINE=1 OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1
uv run --locked --offline --extra dev python -c 'import runpy,sys;sys.path.insert(0,"/tmp/sentinelgate-5e-baseline.YFLVol");sys.argv=["runtime_lab.py","--commit","bc610a0-seed62351","--output","/tmp/phase6a-before-62351.json.gz","--seed","62351","--samples","60","--trials","3","--warmup-seconds","0.05","--cold-semantic-burst","--concurrency","1","4","10","16","32","--workloads","exact_hit","semantic_hit","semantic_unique","semantic_mixed","tenant_semantic","short_miss","long_key_miss","proxy_miss","streaming"];runpy.run_path("benchmarks/runtime_lab.py",run_name="__main__")'
```

For the second seed, replace the seed and output suffix with `62352`. Run the same command without the `sys.path.insert(...)` and `runpy` wrapper for the candidate. Summarize the four gzip artifacts with:

```sh
uv run --locked --offline --extra dev python benchmarks/summarize_phase5er.py \
  --before /tmp/phase6a-before-62351.json.gz --before /tmp/phase6a-before-62352.json.gz \
  --after /tmp/phase6a-after-62351.json.gz --after /tmp/phase6a-after-62352.json.gz \
  --output /tmp/phase6a-summary.json
```

Checked-in outputs are in [`benchmarks/artifacts/phase6ar/`](../../benchmarks/artifacts/phase6ar/). Artifacts retain latency samples and stage summaries, but no prompts or responses.

## What was measured

The harness records HTTP p50/p95/p99, time to first token for streaming, application initialization, process CPU percentage, process peak RSS, event-loop lag, sampled worker and telemetry queue depth, provider attempts, cache classifications, encoder calls and runtime stage histograms. Benchmark-only wrappers separately time authentication, complete `GatewayPipeline.execute_chat`, cache-key construction, cache lookup and embedding/memo access. Existing fixed-bucket metrics provide admission, worker queue, routing, cache lookup, embedding, provider attempt, budget reservation/settlement, completion, and streaming TTFT distributions.

`HTTP − pipeline` is a residual containing authentication, framework validation and dispatch, scheduling, serialization, and loopback transport. It is not a direct measurement of any one of those. Pydantic request validation and response serialization do not currently have separate internal timers. A cache-key wrapper measures canonicalization and hashing together; it does not split individual digest operations. The existing histogram buckets are coarse upper bounds and stages overlap; stage percentiles must not be added to reconstruct request latency. The instrumentation itself adds small timing and collection overhead and is applied identically to both arms.

## Results

The full request latency is dominated by concurrency-dependent waiting in this harness. The process reports roughly 315 MiB peak RSS including Python, ONNX Runtime, model state, SQLite and the benchmark server. This is a process high-water mark, not retained-memory growth or an attribution to a particular request. The 4 ms mocked upstream delay is included in miss latency. At concurrency 1, serial exact and semantic hits avoid upstream attempts. Serial proxy misses and streaming work include upstream attempts as expected.

| Workload | Concurrency | HTTP p50 / p95 / p99 ms, baseline → candidate | Throughput req/s, baseline → candidate |
|---|---:|---:|---:|
| Exact hit | 1 | 4.15 / 4.37 / 4.50 → 4.15 / 4.60 / 5.13 | 240 → 237 |
| Exact hit | 16 | 42.06 / 93.77 / 114.30 → 40.29 / 94.69 / 130.05 | 295 → 299 |
| Semantic hit | 1 | 4.33 / 4.79 / 7.69 → 4.26 / 4.69 / 7.35 | 218 → 227 |
| Semantic hit | 16 | 45.19 / 97.33 / 121.98 → 43.82 / 95.04 / 135.38 | 265 → 283 |
| Short miss | 1 | 10.58 / 10.87 / 11.02 → 10.58 / 10.90 / 12.20 | 94 → 94 |
| Short miss | 16 | 44.15 / 118.70 / 184.17 → 42.67 / 135.69 / 195.04 | 215 → 213 |
| Proxy miss | 1 | 10.93 / 11.32 / 11.67 → 10.75 / 11.32 / 15.13 | 91 → 92 |
| Proxy miss | 16 | 48.77 / 128.92 / 186.25 → 42.89 / 139.44 / 208.46 | 205 → 210 |
| Streaming | 1 | 14.77 / 15.33 / 15.78 → 14.46 / 15.79 / 20.21 | 68 → 68 |
| Streaming | 16 | 61.06 / 114.24 / 136.66 → 56.50 / 127.52 / 216.70 | 208 → 203 |

Numbers are medians of trial percentiles and throughput across six trials per cell; they are descriptive, without inferential confidence intervals. The 16-worker rows show material tail spread. Results move both directions and the baseline/candidate do not establish a reproducible end-to-end gain. The candidate's short-miss p95 and streaming p95/p99 are worse at concurrency 16; this is retained as an unresolved tail-latency observation. No failures or timeouts were recorded in the sampled cells. Peak RSS was approximately 315 MiB in both arms and cannot isolate allocation or retained memory.

At concurrency 1, exact-hit client p95 was 4.60 ms, while the instrumented pipeline p95 was 1.18 ms and auth p95 1.00 ms. The remaining client-minus-pipeline p95 was 3.49 ms. At concurrency 16, exact-hit client p95 was 94.69 ms, pipeline p95 10.55 ms, auth p95 7.85 ms, and residual p95 85.86 ms. These are separate percentile distributions and are not additive. At concurrency 16, event-loop-lag p95 was around 4–6 ms across hit/miss cases, so it does not by itself explain the larger request tail. Driver, ASGI scheduling, admission, authentication and worker interactions need a more isolated Phase 6B experiment.

For one concurrency-1 semantic-hit trial profile, cache key p95 was 0.032 ms, cache lookup p95 0.233 ms, and observed embedding/memo access p95 0.0016 ms (warm memo). On unique semantic misses, encoder work is the largest additional CPU operation; prior verified Phase 5A measurements put BGE embedding p95 at 6.365 ms, compared with semantic SQL p95 0.682 ms at 1,024 rows. Current cache lookup p95 bucket upper bounds under concurrency 16 were up to 25 ms for the sampled semantic and proxy-miss workloads, with runtime queue/budget/completion stages also elevated. Coarse histograms cannot assign causality or add up to total tail latency.

Across six trials per workload/concurrency cell, statuses always matched. Cache classes and upstream-attempt totals matched all six trials except semantic hit at concurrency 4 and 32 and semantic unique at concurrency 10, each matching five of six. Differences were one exact-versus-miss classification in concurrent seeded-cache workloads; this is consistent with non-deterministic request/cache publication races in the benchmark, so those cells are not used as proof of cache decision parity. No provider calls occur for hit-only serial workloads; proxy and short-miss cells produced 360 attempts in each arm at concurrency 1 and 16. Full counts are in the machine-readable summary.

## Single-flight investigation

The preserved Phase 5D paired synthetic profile (`benchmarks/artifacts/phase5dr/adversarial_comparison.json`) remains the best direct same-source-revision evidence: at 16 concurrent unique identities, the single-flight version was 3,365 versus 4,556 requests/s (about 26% lower), with p95 6.555 versus 5.323 ms and p99 8.991 versus 7.559 ms. Unique requests still require distinct encoder calls; tracking and synchronizing their identities adds coordination without eliminating work. This is a synthetic direct-cache profile, not an estimate of gateway production traffic.

The current controlled same-key BGE run used three alternating enabled/bypassed trials at 1, 4, 10 and 16 worker threads. At 16 workers, same-key enabled p95 was 6.36 ms with one encoder invocation per batch; bypassed p95 was 23.47 ms and 16 encoder calls. Returned vectors were bitwise equal; pending-map entries were zero after each batch. This illustrates the trade-off: single-flight removes duplicate same-key embedding, but its unique-key coordination cost remains. Worker count in this direct harness is not the gateway's configured four cache workers. No workload-aware bypass is accepted without representative duplicate-rate evidence.

## Historical regression review and complexity

The historical Phase 5E mock runs reported 16-concurrency semantic-hit p95 of 54.94→63.48 ms and short-miss p95 of 149.13→162.05 ms over two seeds. This Phase 6A paired run did not reproduce a consistent direction: semantic-hit p95 was 97.33→95.04 ms at concurrency 16, while short miss was 118.70→135.69 ms. The materially different absolute latencies and reversed semantic-hit direction show sensitivity to harness state, cache composition and scheduling. Source inspection shows the Phase 5E runtime change only reuses an identical digest for non-semantic keys; semantic lookup does not take that branch, and the short-miss workload does not exercise it. These observations do not support attributing the historical regressions to that edit. They also do not establish that all performance regressions are gone.

The historical Phase 3D exact-hit discrepancy used different harnesses and stage boundaries. This matched Phase 6A comparison places exact-hit client p95 at 4.37–4.60 ms at concurrency 1 and 93.77–94.69 ms at 16. It cannot explain older 10-worker results causally because the servers, load generation, cache warmup and timing boundaries differed.

Complexity remains: scoped exact lookup is expected O(1) for digest-keyed primary-key lookup plus O(n) canonicalization and SHA-256 over request bytes; SQLite B-tree lookup is O(log N) page traversal. Semantic retrieval is O(Nd) to score N eligible vectors of dimension d, plus candidate SQL/index work. ONNX embedding cost depends on token length and model execution and dominates a cold semantic query in the previous measured profile. Cache insertion and bounded FIFO eviction are expected O(1) application-level operations plus SQLite index writes; expired-row cleanup is O(k log N) under the current indexed delete path for k removed rows. The direct `cProfile` sample is stored outside the repository and was diagnostic only; it identified key construction/digest work and `_request_vector`, but the profiling run was too small and startup-heavy to justify code changes.

## Decisions and limitations

- No production optimization was accepted: the only runtime delta is already committed and has no stable measured end-to-end effect in this A/B run.
- No Rust/native acceleration, external queue, new database, or heavyweight profiler was introduced.
- No security, cache-eligibility, provider, billing, response, or deterministic-routing behavior was changed.
- The 64-entry embedding LRU and 64-identity pending map are preserved. The map is not a global limit on total distinct computations; the gateway worker pool provides the actual cache-computation concurrency bound.
- Phase 4C-R independent learned-routing evaluation and Phase 5B response-validity data remain blocked. No model was trained and no learned cache/routing behavior was activated.
- The benchmark does not measure live-provider latency, full user traffic, end-to-end retained heap, or exact validation/serialization cost. It does not exceed concurrency 32 because the host has 8 logical CPUs and the gateway is single-process.

## Ranked Phase 6 backlog

| Rank | Bottleneck | Evidence | Expected benefit (estimate) | Complexity / risk | Acceptance gate |
|---:|---|---|---|---|---|
| 1 | Concurrent full-request tail and unexplained outer HTTP residual | At 16 workers hit p95 is 90–95 ms while instrumented pipeline p95 is 10–11 ms; residual p95 around 85 ms. At 32, event-loop lag p95 reaches roughly 5–14 ms depending on workload. | Largest potential tail reduction; magnitude unknown until decomposition. | Medium; risk of benchmark-specific fixes or changing admission/security ordering. | Isolate client, ASGI, auth, validation, admission, pool wait and serialization with trace-correlated timing; reproduce in repeated baseline runs and show no changes to decisions/accounting. |
| 2 | Cold semantic embedding and vector computation | Prior Phase 5A p95: BGE 6.365 ms vs SQL 0.682 ms at 1,024 entries; this phase shows unique-query embedding calls. | Reduce miss CPU/latency only if safe memoization/batching helps real duplicate workloads. | Medium; privacy, identity and memory bounds. | Same request identities and ONNX contract; repeated paired workload; full gateway p95 and bounded memory improve without changed classifications. |
| 3 | Single-flight overhead for unique identities | Direct synthetic 16-thread profile lost ~26% throughput / +1.23 ms p95, while repeated identity reduced encoder calls 16→1. | Improve unique burst throughput; could lose duplicate coalescing. | Low-to-medium; bypass decision and synchronization races. | Representative production duplicate-rate evidence plus repeated/unique/mixed A/B at configured pool size; no loss in repeated workload or resource bounds. |
| 4 | Stage-wise SQL/cache tail under concurrency | Current semantic cache lookup p95 bucket upper bounds reach 25 ms at c16/c32, despite sub-ms serial calls and prior SQL p95 0.682 ms at 1,024 rows. | Reduce database contention and tail on semantic paths. | Medium; query/order semantics and write amplification. | Profile actual supported population and SQLite waits; query-plan and cache-decision parity; end-to-end improvement, not just query microbenchmark. |
| 5 | Large-request identity CPU and temporary memory | Historical 9 MiB canonicalization/digest profile about 36 ms and 21 MiB traced peak; request cap bounds input but copies remain linear. | Improve large-prompt CPU and allocation; low benefit for typical short prompts. | Low-to-medium; risk of canonicalization identity changes. | Compare frozen byte-identical vectors/keys, stress size limits, allocate less and improve end-to-end p95 for long-key workload. |

