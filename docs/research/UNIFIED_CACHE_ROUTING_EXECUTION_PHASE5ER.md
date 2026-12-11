# Phase 5E-R: unified cache, routing and execution optimization

**Status:** complete for the authorized local engineering scope. Production
routing and cache reuse semantics are unchanged. Phase 5B remains blocked by
the absence of a suitable response-validity cohort. Stop before Phase 5F.

## Foundation and scope

Work resumed from clean `bc610a0` on `v2/foundation-audit`. The frozen signed
routing artifact is SHA-256
`525f35c459993d72c3607007cf79be1675b07abcb054c2f0750e79a9dde4c621`; the
frozen evaluation protocol is
`ea36f3b6d48cfdd3a3bc073954af6445696ffe04b43f4d794f886cbf96d0422c`. Both
remain unchanged. The baseline checkpoint had 580 passing tests, 89.17%
coverage, 18 checksum manifests and 120 entries. All prior research and
negative findings remain preserved.

The request path audited was: ASGI request/body limits and middleware;
authentication, authorization and admission; decode and normalization;
inbound security/guardrails; deterministic provider planning; cache
eligibility and request-key construction; exact lookup and, only on eligible
misses, semantic candidate lookup and embedding; bounded worker execution;
budget admission and reservation; provider attempt/failover; usage settlement;
tool/output security; eligible cache publication; telemetry and response
delivery. The benchmark exercises this local gateway path with generated
virtual principals and loopback mock providers. It does not exercise live
provider latency or production credentials.

## Algorithms and cost model

For request size `n`, canonical JSON construction and SHA-256 hashing are
`O(n)` time and `O(n)` temporary serialized memory. Exact dictionary/hash
lookup is expected `O(1)` after the digest; the SQLite lookup traverses an
index in `O(log N)` plus row decode/response serialization proportional to the
response size. A semantic request first runs the same exact lookup. On an
eligible miss, candidate selection is bounded at `K <= 64`; SQL index work is
approximately `O(log N + K)` for the actual plan, vector validation and
scoring are `O(Kd)` for `d=384`, and top-1 selection is `O(K)`. The pinned
embedding encoder dominates this path and scales with tokenized input and the
fixed ONNX model. It is not replaced or run for ineligible prompts or cache
misses without semantic candidates.

The complete request additionally pays authentication/validation and
guardrails (linear in relevant header/body/text lengths), one bounded worker
submission, accounting/database work, HTTP serialization and either a
provider round trip or a cache response. Provider retries remain individually
accounted. A queue adds waiting time, not useful service capacity. App cache
work uses the configured four worker threads and a bounded active-plus-queued
capacity; the worker pool is the actual execution cap. The 64-entry
single-flight map limits tracked identities, not all distinct concurrent work:
at capacity, distinct identities bypass coalescing but remain subject to the
worker-pool bound.

Single-flight takes one per-cache-instance lock to check/update the pending
map, creates a `Future` for a leader identity, and makes same-key waiters block
inside bounded workers. It can reduce `m` simultaneous identical encoder
calls to one, but adds lock, map and Future coordination to cold semantic
work. It does not merge SQL lookups or upstream calls. Phase 5D's dedicated
synthetic 16-worker unique workload measured p95 5.323 to 6.555 ms and
throughput 4,556 to 3,365 requests/s (five trials, 128 items); its 4-worker
unique result was near measurement noise. Same-key cold bursts reduced 16
encoder calls to one. These synthetic observations are retained as a genuine
trade-off, not generalized to ordinary gateway traffic. The production
semantic eligibility is very narrow, ordinary unique prompts bypass this
embedding path, and no representative trace establishes the duplicate rate.
No heuristic bypass was added because it would make cold duplicate benefit
depend on an unmeasured workload signal.

## Accepted source optimization

`RequestCacheKey.build` always computed the exact digest over
`[base, messages]`. For ordinary prompts `context` is the very same `messages`
object, so the context digest had identical input and output. The implementation
now assigns `context_hash = exact_hash` for that identity case and retains a
separate digest for the normalized capital-city semantic context. This removes
one full JSON encoding and SHA-256 pass (`O(n)` saved) on the common exact-key
path. It does not change either digest or eligibility. A regression test
checks expected hashes and one digest call for ordinary requests versus two
for normalized semantic requests. No provider, cache match, authorization or
billing behavior is changed.

## Paired benchmark

The clean baseline tree was exported from `bc610a0`. The candidate cache
implementation is `9e296f7`. Both were measured with the same locked CPython
3.12.16 environment on an Apple M2 Mac14,2, macOS 27.2, eight logical CPUs,
the verified local BGE ONNX snapshot, offline Hugging Face mode, and
`OMP_NUM_THREADS=1` / `OPENBLAS_NUM_THREADS=1`. The upstream fixture is a
loopback service with a 4 ms response delay; gateway, fixture and driver share
the process/event loop. Each arm used seeds 62351 and 62352, three trials per
workload/concurrency, 60 measured requests per trial, and concurrency 1, 4,
and 16. Thus each arm contains 9,720 measured requests across 27 workload
cells. The harness's warmup uses a separate fixed request identity; the
measured sequence and shuffled cell order are paired regardless of how many
warmup calls finish. The corrected harness explicitly verifies equal cache
class, status and upstream-attempt counts in every paired trial.

| Workload | Concurrency | p50 ms before → after | p95 ms before → after | p99 ms before → after | req/s before → after |
| --- | ---: | ---: | ---: | ---: | ---: |
| Exact hit | 1 | 3.73 → 3.68 | 4.07 → 4.13 | 4.20 → 4.78 | 264 → 265 |
| Exact hit | 16 | 30.26 → 25.96 | 61.85 → 59.89 | 86.28 → 74.92 | 417 → 441 |
| Semantic hit | 1 | 3.86 → 3.90 | 4.43 → 4.63 | 7.26 → 7.89 | 251 → 243 |
| Semantic hit | 16 | 27.95 → 27.44 | 54.94 → 63.48 | 70.16 → 79.57 | 449 → 417 |
| Unique semantic | 1 | 10.53 → 10.42 | 11.62 → 11.17 | 16.99 → 15.00 | 106 → 107 |
| Unique semantic | 16 | 45.80 → 46.12 | 84.97 → 81.64 | 101.74 → 96.62 | 292 → 294 |
| Mixed semantic | 1 | 4.89 → 4.42 | 13.13 → 11.68 | 15.29 → 12.26 | 133 → 147 |
| Mixed semantic | 16 | 31.52 → 32.78 | 66.61 → 68.10 | 84.35 → 80.72 | 395 → 379 |
| Long cache-key miss (4 KiB) | 1 | 11.26 → 11.14 | 13.33 → 12.54 | 20.07 → 14.48 | 87 → 88 |
| Long cache-key miss (4 KiB) | 16 | 49.25 → 42.12 | 191.42 → 172.32 | 245.79 → 232.94 | 201 → 206 |
| Short provider miss | 16 | 36.36 → 33.38 | 149.13 → 162.05 | 211.20 → 219.81 | 237 → 224 |

The table shows mixed outcomes, including a material short-miss regression at
16 concurrent requests and a semantic-hit p95 regression at 16. These are
small, noisy local trials with mocked provider delays; no confidence interval
or general speedup claim is warranted. Across all 27 cells every paired trial
had the same HTTP status counts, cache classes and upstream-attempt counts;
all requests returned successfully. Exact and semantic hit workloads made no
provider attempts. Miss workloads made the same attempts before and after.
The generated tenant-semantic workload likewise preserved tenant-scoped hit
counts and made no provider calls. No response correctness is inferred from
the fixture's fixed `Paris.` body.

The cache-key timer measured exact key construction separately. For a 4 KiB
cache-eligible miss at concurrency 1, median key p50/p95 fell from 38.07/45.89
microseconds to 32.02/40.13 microseconds; at 16 concurrent requests it fell
from 45.83/68.07 to 32.56/42.51 microseconds. The full-request p95 is dominated
by gateway scheduling and the mock-provider round trip, so the key-time change
is not a broad end-to-end latency result. For semantic prompts, two distinct
digests are still required and key timing did not improve consistently.

Median process CPU stayed workload-dependent (about 55–307% for tested cells;
values above 100% indicate multiple cores). Whole-process cumulative high-water
RSS was 306–310 MiB in the paired runs, dominated by the local ONNX/runtime
process; it cannot be attributed to this four-byte-code change. Semantic
encoder output counts matched per paired cell, and all upstream attempts
matched. Event-loop lag, process CPU, worker/telemetry queue samples and all
per-request latencies are in the machine-readable raw artifacts. The synthetic
unique semantic c16 cell recorded encoder output counts of 266 for each arm
across its six trials and showed no repeatable performance penalty from the
digest change; the historical single-flight regression remains separate.

An earlier exploratory run had a duration-dependent warmup sequence and could
measure different synthetic prompt offsets between revisions. It was rejected
for comparison, the harness was fixed, and the final retained artifacts were
regenerated. This is why trial-level cache/provider parity is included in the
summary rather than assumed.

## Execution, security, and accounting review

No shared-pool redesign or workload-sensitive coordination bypass was accepted.
The mock comparison verified provider attempt and cache-class parity across
all paired cells, while the existing cache contract tests verify principal,
model, context and normalized-vector key behavior. Authentication uses
generated per-run virtual-key principals; the benchmark stores no key tokens,
prompts or responses in output. Security policy, provider selection, tool
firewall, reservation/settlement and cache-store eligibility were not changed.
The frozen model and protocol hashes remain unchanged. The runtime path retains
the existing bounded admission and worker queue; no new dependencies or
unbounded buffers were introduced.

The benchmark validates local request processing through the mocked gateway,
not full deployment compliance: it omits external load balancers, live
provider variability and real deployment scheduling. It cannot establish
commercial savings, semantic response correctness, production latency SLOs,
or independent routing validation.

## Reproduction and verification

The raw trial artifacts contain only benchmark metrics, statuses, cache-class
counts, timings and sanitized configuration; they contain no request text,
response bodies or generated authorization tokens. Aggregate with:

```bash
uv run --locked --offline python benchmarks/summarize_phase5er.py \
  --before benchmarks/artifacts/phase5er/gateway_before_seed62351.json.gz \
  --before benchmarks/artifacts/phase5er/gateway_before_seed62352.json.gz \
  --after benchmarks/artifacts/phase5er/gateway_after_seed62351.json.gz \
  --after benchmarks/artifacts/phase5er/gateway_after_seed62352.json.gz \
  --output /tmp/phase5er-summary.json
```

To rerun gateway profiles, use `benchmarks/runtime_lab.py` with
`--samples 60 --trials 3 --warmup-seconds 0.05 --cold-semantic-burst
--concurrency 1 4 16` and the nine workload names listed in the artifact
configuration. Export `bc610a0` with `git archive` and prepend that source tree
to `sys.path` when running the baseline, since the locked environment has an
editable checkout. Use the pinned local BGE path with `HF_HUB_OFFLINE=1`; no
provider calls or network downloads are needed.

The only production-source optimization is the digest reuse described above.
Observation-only learned routing remains disabled, semantic cache reuse is
unchanged, no learned cache verifier is enabled, and Phase 4C-R independent
routing validation remains blocked pending authorized compatible paired data.
