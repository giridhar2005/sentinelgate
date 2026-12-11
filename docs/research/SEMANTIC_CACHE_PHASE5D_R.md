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

The 64-entry `_embedding_inflight` map is an identity-tracking bound, not a
global compute semaphore. A distinct identity arriving while the map is full
computes without a future. In the application, cache work is submitted through
`BoundedWorkers`: its `worker_threads` setting limits simultaneously executing
cache functions (default 4, configuration range 1–32); `worker_capacity` limits
all submitted active-plus-queued operations (default 128, range 1–2,048).
With the map capacity forced to 1, a two-worker regression test observed two
simultaneous distinct embeddings, while the worker pool kept that workload to
two. Direct callers of the synchronous cache object outside this scheduler do
not inherit the application-wide compute bound; they must provide their own
bounded executor. The benchmark's executor is explicitly capped at 1, 4, or 16.

The embedding lock is held only for LRU/map lookup or publication. Encoder work
and `Future.result()` both occur outside it. SQLite `_connect` holds only the
database lock and connection transaction; no code waits on an embedding future
while holding that lock. `close()` releases the database lock before taking the
embedding lock, so there is no inverse nested lock order. Same-key followers
have no fairness ordering, but cannot occupy all production worker slots before
a leader exists: the first executing caller creates and computes its own future.
If an ONNX leader itself hangs, same-key followers remain blocked until shutdown
or the leader returns; the worker count/capacity bound the impact, but no
per-embedding timeout is imposed by this cache. Exceptions from the encoder
are intentionally logged and converted to the existing `None`/exact-only
degradation path; `finally` removes the pending identity and resolves waiters.
Cancelling an awaiting coroutine does not stop already-running thread work or
free its worker slot early. A regression test now exercises cancellation,
concurrent close calls, waiter release, late-publication prevention, and worker
slot release.

The cache uses one SQLite `:memory:` connection with `check_same_thread=False`
and serializes all use with `_lock`. Mutating operations run under the
connection context manager, which commits on success and rolls back on an
exception. A disposable-cache test injects a failing insert trigger after
duplicate deletion and confirms the previous published response survives the
rollback. There is no disk persistence or crash-recovery promise to test:
`memory_only=False` is rejected and a new process/cache starts empty. The
single-flight vector memo contains no response body, row ID, or TTL state; a
response still requires a live eligible SQL candidate and a final row/expiry
check. Tests cover principal, model, context/protocol, vector-space identity,
deletion during scoring, and a warm query embedding after its candidate is
deleted. No explicit invalidation API exists; replacement, expiry, FIFO
eviction, and process shutdown are the current invalidation transitions.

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

## Final adversarial comparison against 6ade3f2

The final verification ran five trials of 128 bounded calls per workload at
1/4/16 worker threads, with a deterministic synthetic encoder that sleeps 1 ms
per invocation. Identical profile code ran against a clean `git archive` of
`6ade3f2` and the current candidate; the artifact records both cache-module
SHA-256 values. The reported latency is the median of each trial's p50/p95/p99;
throughput is the median across trials. These are descriptive measurements,
not confidence intervals. Full trial records and a machine-readable summary are
in `benchmarks/artifacts/phase5dr/adversarial_*`.

| Workload | Workers | Encoder calls checkpoint → candidate | p50 ms checkpoint → candidate | p95 ms checkpoint → candidate | p99 ms checkpoint → candidate | Requests/s checkpoint → candidate |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Repeated identity | 4 | 4 → 1 | 0.0031 → 0.0033 | 0.0043 → 0.0045 | 1.909 → 1.456 | 23,499 → 25,327 |
| Repeated identity | 16 | 16 → 1 | 0.0028 → 0.0033 | 3.053 → 1.473 | 3.676 → 1.595 | 17,113 → 19,632 |
| Unique identities | 4 | 128 → 128 | 1.678 → 1.693 | 1.835 → 1.855 | 1.960 → 2.039 | 2,287 → 2,256 |
| Unique identities | 16 | 128 → 128 | 2.475 → 3.107 | 5.323 → 6.555 | 7.559 → 8.991 | 4,556 → 3,365 |
| Mixed (half hot, half unique) | 4 | 67 → 65 | 1.639 → 1.576 | 1.848 → 1.878 | 2.191 → 2.113 | 3,871 → 3,880 |
| Mixed (half hot, half unique) | 16 | 73 → 65 | 2.017 → 1.938 | 5.559 → 3.787 | 6.971 → 7.216 | 6,650 → 5,813 |

The 16-worker unique synthetic cell is a material regression: p50 rose 25%,
p95 rose 23%, p99 rose 19%, and throughput fell 26%. At the configured default
of four worker threads, the unique workload was near measurement noise: about
1.4% lower throughput and 1.1% higher p95. The 16-worker result is not hidden
by the repeated-key improvement. Python peak allocations at that unique cell
were 403,040 bytes before and 402,028 after; process high-water RSS was about
310 MB versus 319 MB across the separate processes, but this difference is not
attributable because it includes model/runtime initialization and cumulative
high-water state. Mixed 16-worker p99 also regressed by about 3.5% despite a
lower p95 and fewer encoder calls. No errors occurred in any profile cell.

At concurrency 1, repeated calls are already served by the existing LRU after
the first call, so single-flight provides no invocation reduction and adds a
small coordination cost. The independent pinned-ONNX cold-burst profile remains
the evidence for the intended case: 16 simultaneous same-identity calls fell
to one encoder execution. The new unique/mixed profile quantifies the opposing
cost when collisions are rare. Retaining single-flight is justified only for
the observed cold-key burst path and must be revisited if real, privacy-safe
traffic traces show mostly unique identities; no universal throughput gain is
claimed. The 1–32 worker setting is the actual in-process inference concurrency
limit; map capacity alone is not.

Request-key canonicalization was also profiled at 1 MiB and 9 MiB text sizes
(three trials per size, no input text stored): median 4.29/36.33 ms at the
checkpoint and 4.41/36.23 ms at the candidate. Maximum traced Python allocation
was 2,360,450/21,234,818 bytes, respectively, unchanged between versions. The
gateway's configured request-body limit remains 10 MiB. This confirms the
cache change did not materially alter large-key canonicalization; it does not
measure full HTTP parsing or peak gateway RSS.

Reproduce the synthetic baseline and candidate comparison from the repository
root after provisioning the pinned local ONNX cache (all inference is offline):

```bash
SENTINEL_BASE=$(mktemp -d /tmp/sentinelgate-5dr-baseline.XXXXXX)
git archive 6ade3f2 | tar -x -C "$SENTINEL_BASE"
FASTEMBED_CACHE_PATH=/path/to/verified-local-model HF_HUB_OFFLINE=1 \
  OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 \
  SENTINEL_BASE="$SENTINEL_BASE" uv run --locked --offline --extra dev python -c 'import os,runpy,sys; sys.path.insert(0,os.environ["SENTINEL_BASE"]); sys.argv=["cache_adversarial_profile.py","--revision","6ade3f2","--trials","5","--requests","128","--workers","1","4","16","--output","/tmp/cache-before.json"]; runpy.run_path("benchmarks/cache_adversarial_profile.py",run_name="__main__")'
FASTEMBED_CACHE_PATH=/path/to/verified-local-model HF_HUB_OFFLINE=1 \
  OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 \
  uv run --locked --offline --extra dev python benchmarks/cache_adversarial_profile.py \
    --revision current --trials 5 --requests 128 --workers 1 4 16 \
    --output /tmp/cache-after.json
```

The baseline import path is prepended explicitly because the locked environment
also has the editable current checkout installed. The script records the SHA-256
of the imported cache module so the comparison can be independently checked.

Provider and billing paths are unchanged in the source diff. The full gateway
and accounting regression suite passes; the local profile itself makes zero
provider calls and records no charge. This is code-path and fixture evidence,
not a claim about live upstream billing.

## Final verification status

The final locked project run after the adversarial regression additions passed
580 tests, skipped seven optional SciPy/scikit-learn tests, deselected the two
model-integration tests, and measured 89.17% runtime coverage. The separate
offline pinned-ONNX job passed both integration tests with one existing skip.
Ruff lint/format, project and routing-research mypy, standalone mypy of the new
benchmark script, offline lock verification, and `git diff --check` passed.
All repository checksum manifests are verified in the final handoff. The
existing Starlette/httpx TestClient deprecation warning remains visible; no
warning was suppressed. Frozen routing hashes, production dispatch, cache
eligibility, provider calls, and billing behavior remain unchanged. Phase 5B
still lacks a suitable response-validity cohort. **Phase 5D-R is complete for
the received requirements; stop before Phase 5E.**
