# Phase 5D-R: Cache lifecycle, concurrency, and bounded resources

## Decision

This phase preserves the cache's existing exact and narrow semantic reuse rules,
monotonic TTL behavior, in-memory-only lifetime, global FIFO eviction, 1,024-row
cap, 64 KiB serialized-response cap, and 64-vector query memo. It adds bounded
single-flight coordination only for concurrent embedding computations with the
same fully scoped request identity. It does not coalesce SQLite lookups or
upstream model requests, and does not train or enable a learned verifier. Phase
5B remains **blocked** for lack of suitable response-level labeled evidence.

## Lifecycle state machine and concurrency invariants

```text
absent --validated response--> validated
validated --optional embedding succeeds or degrades--> prepared
prepared --delete duplicate + evict + insert transaction--> published
published --identity eligible and expires_at > now--> exact reuse
published --semantic candidate + score + final row/TTL check--> semantic reuse
published --expires_at <= now--> expired --cleanup--> absent
published --capacity pressure--> FIFO eviction --delete--> absent
any live entry --process shutdown--> database closed and all entries discarded
```

`store_request` validates the response contract, PII/secret policy, size limits,
and optional embedding before entering `_connect`. Under the cache's single
SQLite lock, duplicate deletion, capacity cleanup/eviction, and insertion share
one connection transaction. A lookup snapshots the candidate IDs and vectors
under that lock, embeds and scores outside it, then re-fetches the winning row by
ID and checks its expiry again before returning. A concurrent delete, duplicate
replacement, expiration, or eviction therefore turns the pending semantic hit
into a miss rather than returning the stale snapshot. Exact lookup is serialized
with writes and uses the same response schema.

The cache row is a single in-memory SQLite entry. There is no persistent cache
timestamp to reinterpret across process restarts; restart creates an empty
database. `created_at` and `expires_at` use `time.monotonic()` within the process.
Selection requires `expires_at > now`, and cleanup removes `expires_at <= now`,
so equality is expired. The deterministic tests exercise this boundary and
simulate a large wall-clock jump while monotonic time advances normally. The
existing config validates TTL to 1–86,400 seconds. No freshness duration was
changed.

At shutdown, the app closes admission and drains the bounded worker pool before
closing the cache. `close` marks the cache closed, closes SQLite under its lock,
clears the embedding LRU, resolves pending single-flight futures with `None`,
and prevents a finishing embedding task from republishing a vector after
shutdown. SQLite lookups, writes, response reuse, and provider billing were not
coalesced or reordered.

## Bounded single-flight for embedding work

Before coordination, the per-cache LRU safely handled warm repeats but allowed
simultaneous cold calls for one identity to all run BGE. A cold-start profile
with the pinned encoder measured 4 embedding computations for 4 simultaneous
identical identities and 16 computations for 16 identities. The accepted
implementation keeps a maximum of 64 pending identities in a map of
`concurrent.futures.Future` objects. Its key is the same tuple as the memo:
principal, model, context hash, exact request hash, and vector-space identity.
The leader computes outside the lock; followers wait on that one result. The
immutable float32 vector is then retained in the existing 64-entry LRU. If the
pending map is full, a new distinct identity computes normally; capacity
pressure does not reject a valid gateway request or grow the pending map.

The coordination is safe across tenants and models because no two distinct
scopes share a future. Failed embedding resolves the future with `None`, keeps
the existing exact-only fallback, releases all waiters, and permits a later
retry. Cancellation of the awaiting request does not cancel already-running
thread work; the bounded worker owns it through completion. Cache shutdown also
resolves waiters. The gateway's existing admission and worker limits bound the
number of active callers. No upstream/provider request is single-flighted, so
transport, retries, accounting, and billing semantics remain request-local.

With the model initialized and the memo cold for each batch, a paired direct
encoder profile (3 trials per cell, Apple M2 / CPython 3.12.16) measured:

| Workers | Coordination | Embedding calls per identical-key batch | Batch p50 (ms) | Task p95 median (ms) | Process CPU median |
| ---: | --- | ---: | ---: | ---: | ---: |
| 1 | off / on | 1 / 1 | 6.22 / 6.12 | 6.09 / 6.01 | 101.7% / 101.5% |
| 4 | off / on | 4 / 1 | 7.19 / 6.28 | 6.90 / 5.96 | 379.1% / 103.8% |
| 16 | off / on | 16 / 1 | 25.38 / 7.15 | 24.30 / 6.31 | 677.8% / 113.0% |

For complete local gateway cold bursts, the same instrumented harness compared
`e9298cd` with `1a2d5e6`, used a loopback mock provider, cleared only the
candidate's embedding memo after warmup, and ran three trials at each
concurrency for 80- and 120-request seeds. Medians over the six trial p95s were:

| Concurrency | ONNX outputs before → after per burst | Client p95 before → after (ms) | Gateway timing header before → after (ms) | Whole-process CPU before → after |
| ---: | ---: | ---: | ---: | ---: |
| 1 | 80 → 1 | 10.55 → 4.46 | 7.69 → 1.17 | 103% → 102% |
| 4 | 100 → 1 | 19.80 → 16.51 | 13.51 → 9.77 | 301% → 141% |
| 10 | 100 → 1 | 41.16 → 26.71 | 25.28 → 11.49 | 353% → 144% |

The 100-call medians combine a seed of 80 requests and a seed of 120. Every
trial completed without errors and made zero upstream calls. CPU percentage is
process CPU time divided by wall time; values above 100% indicate multiple
cores used by the gateway, mock transport, and ONNX runtime. It is not an
isolated encoder measurement. Client latency contains local HTTP and scheduler
overhead. These controlled identical-request bursts demonstrate coalesced
computation; they do not estimate how often real traffic repeats an identical
semantic identity.

## Expiration, eviction, and retained memory

The expiry profile directly populated the production in-memory SQLite schema
with expired synthetic rows, then timed the normal miss path. SQLite uses
`idx_cache_expires(expires_at)` for cleanup. Across five trials, p95 was 0.025
ms with no expired entries, 0.153 ms with 256, and 0.675 ms with 1,024. Cleanup
removed all expired rows before the miss completed. The profile does not model
sustained concurrent expiry traffic; the DB lock serializes concurrent cleanup,
so only the first request pays the full delete work.

The existing eviction is insertion-order FIFO, not LRU: a read does not mutate
row order. Before insertion, expired rows are deleted and the newest 1,023 IDs
are retained; the new row becomes entry 1,024. An exact duplicate is deleted
and reinserted, which refreshes its insertion position. Capacity is global to
the process and does not promise equal hit rates per tenant, although every
lookup and vector memo key remains tenant/principal scoped.

Deterministic 20,000-request synthetic traces at capacity 1,024 compared FIFO
with an in-memory LRU simulation. Hit ratios were FIFO/LRU: 0.8832/0.9024 for a
skewed hot-plus-tail trace; 0.2847/0.2954 for the mixed-tenant heavy-writer
trace; 0.8200/0.8200 for a hot set interrupted by a one-time scan; 0.8650/0.8655
under a working-set shift; and 0.5000/0.5000 for disjoint bursts. This is
synthetic algorithm diagnostics, not an observed cache trace. No LRU replacement
was justified without real authorized request traces: SQLite LRU would need to
mutate access order on hits under the serialized DB lock and would add writes
to the hot path. Tenant quotas or TinyLFU also lack workload evidence.

At the 1,024-entry cap, a synthetic mixed-size response fixture retained
25,009,152 bytes of serialized response JSON, 1,572,864 bytes of embedding
blobs, and 27,443,200 SQLite page bytes. The query embedding LRU held exactly
64 vectors / 98,304 float32 bytes. Response JSON was bounded at 65,536 bytes per
entry, giving a raw upper envelope of 64 MiB for response JSON plus 1.5 MiB of
384-dimensional float32 vectors, before SQLite indexes/pages and object
overhead. The whole-process RSS high-water mark changed from 315.8 to 335.8 MiB
with the ONNX model already loaded; this includes the model and is not an
isolated cache-memory estimate. `tracemalloc` excludes SQLite's native
allocations, so page bytes are reported separately. The DB is in-memory and
process-local; deleted pages may remain on SQLite's freelist for reuse until
close rather than being returned immediately to the operating system.

Gateway request buffering is separately bounded by `max_body_size_bytes`
(10 MiB default) and admission (`max_inflight_requests` 64 default, configured
up to 1,024). Operators should budget their product and account for request
parsing/copy overhead; this phase leaves those established controls unchanged.
The cache's own bounded rows do not by themselves bound total gateway request
memory.

## Complexity and reproduction

- Exact key construction serializes and SHA-256 hashes request identity in
  `O(B)` time and temporary space for serialized request size `B`. The indexed
  SQLite lookup traverses a B-tree in expected `O(log N)` page depth, then
  decodes the bounded response in `O(R)` for response size `R`.
- Candidate retrieval filters the leading tenant/model index columns, applies
  residual scope/expiry predicates, and orders matching rows. Current
  worst-case work is `O(log N + M + M log M)` for matching scope population
  `M`, bounded by the cache's 1,024 rows and 64 returned candidates. The
  reviewed composite index was rejected in Phase 5C-R because actual eligibility
  has at most one alternate candidate and realistic-scope savings did not
  justify index storage and insert cost.
- Vector validation/scoring is `O(Kd)` for `K <= 64` and `d = 384`; one-pass
  best-candidate selection is `O(K)`. The embedding model cost dominates a cold
  request and is unchanged. The single-flight map has expected `O(1)` lookup,
  publication, and removal under its lock; at most 64 identity futures are
  retained. Followers perform no encoder call.
- Expiry cleanup begins with an indexed range seek and deletes each matching row
  plus its secondary-index entries. A conservative bound is `O(log N + E log N)`
  for `E` expired rows; with the 1,024-row cap this work is bounded. FIFO eviction
  uses an indexed descending ID traversal with a bounded offset and row deletions;
  it can touch up to the cache cap, but cannot grow with process uptime.
- SQLite connection operations are serialized by one cache lock. Encoder work
  is outside that lock; the per-identity future prevents duplicate same-key
  encoder work without serializing unrelated identities. Worker and admission
  caps bound pending calls.

Run the profiles offline with the locked project environment and verified
local model:

```bash
uv sync --locked --offline --extra dev
FASTEMBED_CACHE_PATH=/path/to/verified-local-model HF_HUB_OFFLINE=1 \
  OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 \
  uv run --locked --offline python benchmarks/cache_singleflight_profile.py \
    --workers 1 4 16 --trials 3 --output /tmp/singleflight.json
FASTEMBED_CACHE_PATH=/path/to/verified-local-model HF_HUB_OFFLINE=1 \
  uv run --locked --offline python benchmarks/cache_memory_profile.py \
    --entries 1024 --output /tmp/cache-memory.json
uv run --locked --offline python benchmarks/cache_expiration_profile.py \
  --trials 5 --output /tmp/expiry.json
uv run --locked --offline python benchmarks/cache_eviction_profile.py \
  --seed 20261214 --requests 20000 --capacity 1024 --output /tmp/eviction.json
```

Machine-readable measurements, four compressed gateway runs, and artifact
checksums are in `benchmarks/artifacts/phase5dr/`. The existing
Starlette `httpx2` deprecation warning remains visible. No production traffic,
private prompts, independent response labels, paid providers, or cache
correctness outcomes were used.
