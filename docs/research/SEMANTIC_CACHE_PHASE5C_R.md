# Phase 5C-R: Semantic cache performance engineering

## Scope and decision

This phase profiles the existing cache and applies one bounded optimization to
repeated semantic-query embedding work. It does not expand semantic eligibility,
change cache ranking or reuse decisions, change exact-cache behavior, or train a
cache verifier. Phase 5B remains **blocked** because no independent
response-validity labels are available. The frozen routing candidate, production
routing, provider calls, and billing behavior are unchanged.

The accepted change in `sentinelgate/services/cache.py` is a per-cache-instance
LRU with capacity 64 for already computed semantic query vectors. Its key is
`(principal, model, context_hash, exact_hash, vector_space)`. It stores only an
immutable normalized 384-dimensional float32 vector (1,536 bytes of array data),
not prompt text. The memo is cleared when the cache closes. Exact lookup does not
use it. It changes only the cost of recomputing an identical eligible request's
query embedding; it cannot make a previously ineligible request eligible or
alter a selected response.

## Reproduction

All model execution used the pinned local BGE snapshot offline. Provider
responses were loopback fixtures; no paid calls or production database access
occurred.

```bash
uv sync --locked --offline --extra dev
FASTEMBED_CACHE_PATH=/path/to/verified-local-model HF_HUB_OFFLINE=1 \
  OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 \
  uv run --locked --offline python benchmarks/cache_semantic_memo.py \
    --repetitions 300 --trials 5 \
    --output /tmp/semantic_memo_profile.json
uv run --locked --offline python benchmarks/cache_sqlite_index.py \
  --repetitions 5 --reads 400 --writes 40 \
  --output /tmp/sqlite_index_ab.json
```

The full gateway comparison uses identical instrumented harness code against a
source archive from `e9298cd` and the optimized source at `8f99b53`:

```bash
FASTEMBED_CACHE_PATH=/path/to/verified-local-model HF_HUB_OFFLINE=1 \
  OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 \
  PYTHONPATH=/path/to/source-archive \
  uv run --locked --offline python benchmarks/runtime_lab.py \
    --commit e9298cdc3d869e4e50afa863052f45edc076a469 \
    --output /tmp/gateway-before.json.gz --samples 150 --trials 3 \
    --warmup-seconds 0.15 --concurrency 1 10 \
    --workloads direct_mock exact_hit semantic_hit
```

Repeat with `PYTHONPATH` set to the candidate source and commit
`8f99b5338abf85e15639309b6da8c2f4bf6c0f09`; the recorded study used two seeds
(100 and 150 requests per trial) and ran the second pair in reverse order. The
`gateway_comparison.json` records per-trial percentiles and resource measures;
the four gzip files preserve the request-level numeric samples. Samples contain
no prompts or responses.

## Performance evidence

The controlled host was an Apple M2 (8 logical CPUs), macOS 27.2 arm64, CPython
3.12.16, SQLite 3.54.1, NumPy 2.5.4, and ONNX Runtime 1.32.0. The gateway used
an in-process ASGI server, temporary SQLite database, one pinned local model,
one numerical thread setting, and loopback mocked upstreams. Each configuration
has six trial-level p95 measurements across two seeded runs. Values below are
medians of those six trial p95s; concurrent ranges were wide and are preserved
in the machine-readable artifact.

| Workload | Concurrency | Client p95 before → after (ms) | Gateway response-header p95 before → after (ms) |
| --- | ---: | ---: | ---: |
| Direct mock upstream | 1 | 11.34 → 11.46 | n/a |
| Direct mock upstream | 10 | 16.75 → 18.90 | n/a |
| Exact hit | 1 | 4.22 → 4.37 | 1.19 → 1.19 |
| Exact hit | 10 | 35.11 → 34.90 | 10.33 → 8.29 |
| Semantic hit | 1 | 12.17 → 4.29 | 8.66 → 1.23 |
| Semantic hit | 10 | 49.86 → 36.30 | 27.14 → 11.70 |

The semantic-path result is consistent across the two reversed-order runs.
However, this benchmark repeats one already eligible paraphrase, so the memo
hit rate is intentionally high and says nothing about natural query repetition
or response correctness. The direct mock workload varied substantially at
concurrency 10, and no speedup claim is made for exact hits. The response header
is a gateway timing field, not end-to-end user network latency. All local mock
measurements exclude live provider latency.

Phase 3D reports serial exact-hit median trial p95 of 5.62 ms and 5.49 ms on
its two revisions. The same current harness on the same hardware/Python family
measured 4.22 ms across six serial exact-hit trials on the pre-memo source and
4.37 ms on the candidate. The current response-header medians were 1.19 ms for
both revisions. This confirms the memo made no material exact-path change and
provides an apples-to-apples Phase 5C comparison; it does not explain the
roughly 1.4 ms difference from Phase 3D. The revisions and instrumentation
boundaries differ, so the historical gap remains unresolved rather than being
assigned to authentication, database access, serialization, or scheduling
without stage-level evidence from that earlier revision.

In the complete gateway semantic workload, measured cache lookup p95 at
concurrency one fell from 7.28 ms to 0.107 ms; at concurrency ten it fell from
11.20 ms to 1.02 ms. The wrapped embedding call fell from 7.17 ms to 0.002 ms
serially. Memoized vectors were bitwise identical to the uncached result
(maximum absolute difference 0). Five paired microbenchmark trials of 300
lookups each found median per-trial p95 of 6.82–7.04 ms uncached and
0.024–0.027 ms memoized. This excludes gateway overhead; the gateway result is
the more relevant check that the isolated change transfers to full requests.

Process high-water RSS medians were approximately 324 MiB before and 311 MiB
after in this run set. These are whole-process cumulative peaks, not isolated
memo allocation measurements, and do not establish a memory reduction. The
memo's configured payload bound is 64 × 1,536 = 98,304 vector bytes, plus
bounded Python/NumPy object overhead. CPU usage and throughput are preserved per
trial in the artifact; concurrent timing variability makes a single-throughput
claim inappropriate.

The original Phase 5A stage profiler was also rerun at exactly 1,024 entries
(40 samples per stage, 64 queued requests per worker count). Exact lookup p95
was 0.007 ms versus the earlier 0.006 ms; candidate SQL 0.676 versus 0.682 ms;
embedding 6.479 versus 6.365 ms; and 64-vector validation/scoring 0.628 versus
0.617 ms. These component measurements reproduce within local-run variation.
The profiler's complete semantic measurement is now a warmed memo-hit path
(1.318 ms p95), so it is not comparable with the Phase 5A un-memoized 7.802 ms.
The same-phase controlled uncached arm measured 7.037 ms p95, which is the
valid before-path comparison; its memoized arm measured 0.025 ms p95. The
1,024-row reproduction, including queue distributions and environment, is
`cache_profile_1024.json`.

## SQLite and vector optimization decisions

The semantic SQL query currently uses
`idx_cache_tenant_lookup(tenant_id, model, prompt_hash)` through its leading
tenant/model columns, then applies context, vector-space and expiry filters and
uses a temporary B-tree to order candidate IDs. A tested research index ordered
the scope columns and `id DESC`, removing that sort. At 1,024 rows with all
entries in one scope, read p95 fell from about 1.79 ms to 0.034 ms. That is a
stress case, not the supported semantic workload. The current eligibility
parser recognizes only two capital-city forms; the canonical context includes
the city, and duplicate exact requests replace one another. A semantic lookup
therefore has at most one alternate candidate in this contract. In the
partitioned four-candidate fixture, composite-index p95 saved about 0.007 ms,
while 1,024-row bulk insertion was about 29% slower and SQLite page use grew by
about 106 KiB. The index was rejected. No production schema changed.

A batch vectorization probe helped when scoring dozens of vectors but was
slower for the actual one-candidate case because stacking and temporary array
allocation cost more than the small dot product. It was rejected. Current
candidate selection is capped at 64; scoring takes `O(Kd)` time and `O(d)` per
candidate temporary vector view, where `K ≤ 64` and `d = 384`. The one-pass
best-score selection is `O(K)` and avoids sorting. Embedding inference remains
the dominant repeated-query cost; memoization removes it only for the same
principal-scoped request identity.

## Algorithm and resource analysis

- Canonical request serialization and SHA-256 are `O(B)` in the serialized
  request size `B`, with `O(B)` temporary serialization memory. Exact lookup
  uses the SQLite B-tree index and is expected `O(log N)` page traversal, plus
  matching-row predicates and response JSON decoding `O(R)` for response size
  `R`.
- Semantic SQL filters the indexed tenant/model prefix, visits the matching
  scope entries `M`, applies residual filters and orders candidates before
  returning at most 64. With the current schema that is approximately
  `O(log N + M + M log M)` when SQLite must sort, bounded by the 1,024-entry
  cap in this in-memory cache. The stress profile exposed the sort. The proposed
  index removes sort work but not the need to maintain additional B-tree keys.
- The vector pass validates and scores at most 64 vectors of width 384:
  `O(Kd)` time and at most a fixed 98,304 bytes of raw candidate float32 data
  if copied; `np.frombuffer` currently views SQLite blobs without copying.
- Insertion validates/serializes bounded responses (at most 64 KiB), computes
  one embedding for eligible requests, deletes duplicates/expired entries,
  evicts over-capacity IDs, and inserts into existing B-trees. Index mutation is
  `O(log N)` per index, but expiration cleanup and offset-based global eviction
  can scan up to the bounded 1,024 rows. Storage is capped at 1,024 entries and
  each stored embedding is 1,536 raw bytes, in addition to indexed metadata and
  bounded response text.
- The embedding LRU has expected `O(1)` hash/LRU operations under one short
  lock, `O(64)` entries maximum and at most 98,304 raw vector bytes. A concurrent
  cold miss may redundantly compute the same embedding before one canonical
  value is retained; memory remains bounded. This optimization does not cache
  text and is isolated to each cache instance.

SQLite's connection lock serializes use of its single in-memory connection.
Embedding computation occurs outside that lock. This phase did not alter those
concurrency or lifecycle boundaries. No queue, persistent database, ANN index,
native extension, new model or dependency was introduced.

## Verification and limits

The optimization has regression tests for memo bounds and eviction, immutable
vectors, principal scope, concurrent calls, cleanup at close, and unchanged
cache decision behavior. The current full verification and inherited Phase 5A-R
evidence are recorded in `HANDOFF.md`. The existing Starlette warning remains
visible; it is an optional `httpx2` client fallback warning, not a cache defect.

This is a local performance result on a single synthetic repeated request.
It is not a production traffic forecast, live-provider latency result, semantic
correctness evaluation, commercial savings estimate, or reason to broaden
semantic reuse. Continue exact and narrowly eligible cache behavior. Phase 5B
remains blocked until independently adjudicated response-validity labels and
owner-ratified gates exist.
