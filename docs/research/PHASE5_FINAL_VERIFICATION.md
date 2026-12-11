# Phase 5 final verification — secure cache integration

**Status:** Phase 5 systems engineering complete. Learned cache verification
and independent routing validation remain blocked. Exact caching and the
narrow existing semantic-cache contract remain unchanged; no learned verifier
or active learned router is enabled.

## Scope and findings

Verified the cache path across Phases 5A–5E: versioned request identity;
principal/model/deployment/context/generation/policy partitioning; hard
eligibility checks; exact lookup; bounded semantic candidate retrieval;
pinned-vector validation; score selection and freshness re-check; response
contract and byte-size checks; transactional in-memory publication; TTL,
expiration, FIFO cap and shutdown. Semantic query-embedding memo identities
include principal, model, context, exact prompt and vector space. The memo is
bounded to 64 immutable vectors. Same-identity concurrent embedding
single-flight is bounded to 64 tracked identities; distinct calculations
bypass tracking at that capacity but remain constrained by `BoundedWorkers`
(default 4 worker threads, 128 active-plus-queued slots). Single-flight does
not merge SQL lookups or provider calls.

Lock review found no nested database/embedding lock cycle: SQLite work is
serialized under the cache lock; candidate rows are copied before embedding;
the embedding lock is released before database publication. Cancellation does
not release a worker slot while native/thread work is still active. Failed
embedding futures release waiters, shutdown wakes waiters and prevents late
memo publication, and cache close follows worker-pool shutdown in application
lifecycle. Existing deterministic tests cover these boundaries, malformed and
nonfinite vectors, expiry during scoring, response limits, rollback,
principal isolation, generation/deployment changes, provider fallback
identity, saturation and stream exclusions.

No confirmed implementation defect was found. The only Phase 5F code addition
is an integration regression proving that an unauthenticated caller cannot
observe a warm exact-cache result: it receives 401 with no cache header and no
provider attempt, while an authorized caller still receives the cached
response. Production cache, routing, provider and billing code was not changed.

Operator controls remain explicit: exact caching is enabled by default;
`semantic_models` defaults to an empty allowlist; the threshold defaults to
0.92 and TTL to 3600 seconds. `X-No-Cache` and `Cache-Control: no-cache`,
`no-store`, or `max-age` bypass cache reads and writes. Streaming, tools,
hedging, PII/secret mappings, unsupported contexts/options, and chaos mode
bypass cache. Cache telemetry records bounded classes/counts and does not
retain prompt text. Observation-only learned routing remains disabled by
default. Documentation correctly describes cosine similarity as candidate
retrieval, not evidence of response correctness.

## Phase 5 decisions and performance trade-offs

Accepted earlier, measured changes are the bounded principal-scoped 64-vector
embedding memo and reuse of one identical cache digest for ordinary requests.
The memo reduced cold repeated embeddings, while the digest reuse preserves
the same key and avoids one redundant JSON serialization and SHA-256 pass.

Retained negative findings: the composite SQLite ordering index saved only
about 0.007 ms p95 at realistic candidate count while adding about 106 KiB and
roughly 29% bulk insertion cost; vector batching increased temporary
allocations without a convincing workload-level gain; LRU eviction did not
justify extra hit-path writes versus FIFO; 1,024-entry support does not justify
ANN or an external vector store. No native extension, extra model, or new
runtime dependency is justified.

Phase 5E paired gateway evidence is synthetic, local and mocked. At 16
concurrent requests, semantic-hit p95 was 54.94 → 63.48 ms and throughput
449 → 417 requests/s; short provider-miss p95 was 149.13 → 162.05 ms and
throughput 237 → 224 requests/s. Other cells improved or were near neutral.
The fixed paired workloads matched cache classes, status counts and provider
attempts, but the small trials have high host/event-loop variability; these
results do not prove a causal production regression or speedup. See the
[Phase 5E-R report](UNIFIED_CACHE_ROUTING_EXECUTION_PHASE5ER.md) and
[machine-readable summary](../../benchmarks/artifacts/phase5er/summary.json).

The separate Phase 5D synthetic 16-worker unique-identity test found a
single-flight trade-off: throughput 4,556 → 3,365 requests/s, p95 5.323 →
6.555 ms and p99 7.559 → 8.991 ms, while repeated cold identities reduced
encoder calls from 16 to 1. At four workers the unique result was near noise.
The app's default four-worker pool and narrow semantic eligibility differ
from that 16-worker stress profile. Without representative privacy-safe
duplicate-rate data, no workload-aware bypass is safe to select on evidence.
Keep this issue explicit for Phase 6.

## Blockers and boundaries

- Phase 5B remains **BLOCKED**: reviewed datasets do not provide licensed,
  independently verified response-validity labels for a cached response
  against a distinct incoming request. Synthetic closed-task labels are
  diagnostics only. Do not train or promote a learned verifier.
- Phase 4C-R independent routing validation remains **BLOCKED**: no suitable
  authorized compatible paired holdout is available. Keep the frozen signed
  ridge candidate, analytic mixture and registered acceptance gates intact.
- Local gateway timing uses a loopback mock provider and shared process/event
  loop; it does not demonstrate provider-backed gateway SLOs or commercial
  savings. The Starlette `httpx` TestClient deprecation warning remains.

## Phase 6 performance backlog, ranked by measured impact

1. **Concurrent queue/tail diagnosis.** Profile queue wait, event-loop lag,
   worker utilization and request-stage time separately under controlled
   4/16-worker equivalent workloads. The 16-concurrency mocked miss p95 is
   149–162 ms and semantic-hit p95 55–63 ms; first determine how much is
   shared-loop/mock contention before changing scheduling.
2. **Large eligible request-key cost.** A prior 9 MiB synthetic key profile
   fell from about 35.8 ms to 18.2 ms after digest reuse, leaving a large
   linear JSON/hash cost near the configured 10 MiB body ceiling. Profile
   memory copies and event-loop impact with bounded fixtures before considering
   a safe canonical byte representation or off-loop computation.
3. **Semantic embedding CPU/queue cost.** At the 1,024-row profile, BGE
   embedding p95 was about 6.37 ms versus semantic SQL 0.68 ms and vector
   scoring 0.62 ms. Measure contention and ONNX thread use before considering
   bounded batching or lifecycle changes; retain the pinned model contract.
4. **Single-flight unique-work overhead.** Repeat the 16-worker unique/repeated
   paired profile with the actual configured worker pool and representative
   narrow-eligibility request identities. Only consider a bypass if a safe
   pre-embedding duplicate signal is measured and same-key savings remain.
5. **SQLite semantic query cost.** Re-evaluate only if production-cap candidate
   populations/query shape change; the prior index/storage/write trade-off did
   not justify an index at the current scope. Preserve the 64-candidate bound.

No Phase 6 optimization is pre-approved; each item requires identical
workloads, repeated trials, invariant tests and complete-path measurements.

## Reproduction and verification

```bash
uv run --locked --offline --extra dev pytest -q -rs -m 'not model_integration' \
  --cov=sentinelgate --cov-fail-under=85
FASTEMBED_CACHE_PATH=/path/to/verified-local-model HF_HUB_OFFLINE=1 \
  uv run --locked --offline --extra dev pytest -q --model-integration -m model_integration
uv run --locked --offline --extra dev ruff check .
uv run --locked --offline --extra dev ruff format --check .
uv run --locked --offline --extra dev mypy sentinelgate research/routing
uv run --locked --offline --extra dev mypy --follow-imports=silent \
  benchmarks/runtime_lab.py benchmarks/summarize_phase5er.py
uv lock --check --offline
git diff --check
```

Phase 5 final locked verification passed 582 offline tests, 7 optional
SciPy/scikit-learn skips, 2 model tests deselected and 89.18% runtime
coverage; the separate pinned offline ONNX job passed 2 tests with 1 existing
skip. Ruff, formatting, typing, lock and checksum verification passed. Frozen
routing artifact SHA-256 remains
`525f35c459993d72c3607007cf79be1675b07abcb054c2f0750e79a9dde4c621`; frozen
evaluation protocol SHA-256 remains
`ea36f3b6d48cfdd3a3bc073954af6445696ffe04b43f4d794f886cbf96d0422c`.
