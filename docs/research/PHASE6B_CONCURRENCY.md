# Phase 6B — concurrent tail investigation

## Status and scope

Phase 6B is complete as a profiling and diagnostic checkpoint. No production
runtime, cache, routing, provider, authorization, accounting, or lock behavior
was changed. The only source correction is in the research benchmark: cache
misses are now labeled `bypass` only when an explicit `X-No-Cache` or supported
`Cache-Control` directive requests it. Trace and authorization headers no
longer change the recorded cache class. A regression test covers this contract.

The worktree started clean at `4369c5e`. Benchmark instrumentation is opt-in and
stores generated request IDs and timings only; it does not capture prompts or
responses. The BGE snapshot used by these experiments was fetched from its
pinned revision and verified against the repository's SHA-256 contract. No
provider API was called.

## Measurement protocol

The local mocked gateway ran on macOS 27.2, Apple arm64 (`Mac14,2`, 8 logical
CPUs), CPython 3.12.16, with the pinned BGE ONNX session configured for one
intra-op thread. The default application pool was four workers with a bounded
capacity of 128. Each cell used 60 measured requests and three trials after 48
warmup requests. The client used persistent loopback HTTP to the local Uvicorn
server; an ASGI transport arm was also measured to remove the loopback socket
and server-client boundary, with the caveat that it changes scheduling and
backpressure too. All model replies came from local fixtures.

The trace-on/off runs were counterbalanced across two seeds (`63061` off then
on; `63062` on then off). Reported ranges below are the two seed-specific
medians of three trial percentiles, not confidence intervals. With only 60
requests per trial, p99 is effectively controlled by the few largest samples.
The archived gzip files contain per-trial metrics and, for trace-on cells,
correlated request records. The worker matrix varies the application pool over
1/2/4/8 threads at concurrency 1/4/10/16/32 using two seeds. Those worker runs
used the earlier tracer revision; they remain suitable for relative pool
comparisons but are not combined with the final instrumentation-overhead run.

## Findings

### Client tail and server-side work

At concurrency 16, exact-hit HTTP p95 was 52.4–53.3 ms without tracing and
54.3–59.5 ms with tracing. p99 was 65.4–74.5 ms without tracing and
68.5–82.7 ms with tracing. Throughput was 493–521 requests/s without tracing
and 438–468 requests/s with tracing. The effect of tracing is therefore
material enough at high concurrency that traced tail values must be treated as
diagnostic, not as an uninstrumented service SLO. At concurrency 1, exact-hit
p95 stayed around 3.7–3.8 ms.

The following table gives the mean of the two seed-level medians (three trials
per seed) for untraced and traced c16 runs; it is a descriptive summary, not an
independent statistical estimate.

| Workload | Trace | p50 ms | p95 ms | p99 ms | Requests/s | Event-loop lag p95 ms | CPU % | Peak RSS MiB |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Exact hit | Off | 24.3 | 52.9 | 70.0 | 507 | 2.94 | 141 | 332 |
| Exact hit | On | 26.9 | 56.9 | 75.6 | 453 | 3.29 | 132 | 328 |
| Short miss | Off | 34.8 | 140.3 | 190.0 | 250 | 1.97 | 104 | 332 |
| Short miss | On | 35.2 | 145.5 | 233.2 | 232 | 2.36 | 100 | 328 |

The high-water RSS values include the initialized ONNX runtime and varied
between process starts; the apparent trace-on decrease is not an optimization.
Each arm completed 360/360 HTTP 200 responses across its two seeds. Exact hits
made zero provider attempts and zero embedding calls. Explicit short-miss
bypasses made one fixture provider attempt per request and zero embedding
calls. No errors or timeouts occurred in these cells.

Process context-switch counters per 60-request c16 trial had medians of 293
voluntary/7,875 involuntary for untraced exact hits and 335/9,521 for untraced
short misses; these coarse process-level counters vary across runs and do not
identify a causative thread or request. All sampled requests succeeded without
worker saturation at configured capacity 128; queue occupancy was not directly
sampled. The Phase 3D exact-hit number
cannot be directly reconciled: its measurement boundary and workload setup
differ, and no identical Phase 3D server/client harness was available here.

Correlated timestamps on the requests in the measured exact-hit tail showed
late arrival at the ASGI application: dispatch-to-ASGI-ingress p95 was about
38–41 ms at concurrency 16, while key canonicalization and SQLite cache lookup
spans were typically sub-millisecond in those records. This supports a
client/loopback/Uvicorn scheduling contribution in this harness. It does not
identify which transport or scheduling layer owns each millisecond. The
previous Phase 6A `client p95 - pipeline p95` arithmetic is not used: percentiles
from different distributions cannot be subtracted to attribute per-request
time. In particular, Phase 6A's 94.69 ms client p95, 10.55 ms pipeline p95,
and 85.86 ms arithmetic difference are retained as historical summaries only.

ASGI body-completion to auth-start was measured per request as a framework
pre-auth interval that includes body parsing/validation and scheduling. Across
360 c16 records per workload, exact-hit p50/p95/p99 was 4.21/5.36/8.55 ms and
short-miss was 1.61/4.59/5.06 ms. It is not a pure Pydantic-validation timer.

The equivalent local `ASGITransport` runs were often faster for exact hits at
concurrency 16 (p95 23.9–32.8 ms versus loopback 54.0–58.1 ms), while
short-miss p95 varied across seeds (129.3 and 159.3 ms versus loopback 148.5
and 154.6 ms). ASGITransport bypasses the socket and changes buffering,
scheduling and backpressure. This is a harness-boundary sensitivity experiment,
not a transport-only causal estimate or a production gateway measurement.

For short misses at concurrency 16, loopback p95 was 139.7–140.9 ms without
tracing and 136.2–154.7 ms with tracing; p99 was 169.8–210.2 ms and
204.9–261.4 ms respectively. Correlated per-request records place most of the
slow tail inside the pipeline, with long `budget_reservation` and
`budget_settlement` runtime-stage durations in affected requests. Provider
fixture time was only a small part of those records. These stage durations
include awaited work, queueing and database interactions; they are not direct
measurements of SQLite's writer-lock wait. The separately wrapped audit-write
operation took milliseconds in some tail requests, while cache SQL and cache
lock spans were much shorter. More granular connection/transaction/lock
instrumentation is needed before assigning the accounting delay to SQLite
contention versus event-loop scheduling or another awaited boundary.

### Instrumentation overhead

At concurrency 1 the on/off results were close: exact p95 differed by less than
0.1 ms across seeds, and short-miss p95 by less than 0.7 ms. At concurrency 16,
trace-on exact p95 was higher in both seeds by about 1.9–6.2 ms, and throughput
was lower by about 5–16%. Short-miss results changed direction across seeds:
one seed improved and the other regressed in p95 and throughput. RSS varied by
more between process launches than the small trace storage, so no reliable
memory delta is claimed. Correlated recording takes a lock to record each event
and stores per-request spans; it is explicitly disabled in the application and
not suitable for always-on production telemetry in this form.

### Worker pool, queueing, and single-flight

The four-worker configuration remained a reasonable compromise, but no pool
size dominated. At concurrency 16, exact-hit p95 medians across two seeds were
94.1/75.5/76.3/87.2 ms for 1/2/4/8 workers; throughput was
303/365/337/303 requests/s. Short-miss p95 was 112.8/124.7/135.6/160.7 ms,
with throughput 215/209/230/213 requests/s. At concurrency 32, p95 and p99
were high and noisy for every setting. Raising the pool can reduce worker queue
wait while increasing contention elsewhere; it did not provide a consistent
end-to-end improvement. Keep the production default at four pending a
representative traffic mix and direct accounting-path profile.

The historical single-flight unique-request regression remains a synthetic
result. This phase found no profiled evidence that makes a workload-dependent
bypass safe or worthwhile. The `semantic_unique` fixture cycles through a
finite set of country requests and is not a truly unique-request workload;
those results are not used as a unique-key single-flight estimate. No upstream
provider-call deduplication or cache policy was changed.

### Cache classification and invariants

The earlier cache-class mismatch was not reproduced in deterministic fixtures:
across six trials per cell, exact-hit and semantic-hit fixtures returned 60/60
expected classifications at concurrency 1/4/10/16/32, with no provider attempts
or errors. The old trace-header classification mistake is now covered by a
test. The historical mismatch remains preserved as an unexplained development
observation; these fixtures do not establish all concurrent cache-publication
parity.

Every exact-hit request made zero upstream attempts; explicit short-miss
bypass requests made the expected fixture provider attempt. Existing gateway
security, billing, tenant-isolation, cache identity, and deterministic routing
tests pass. No production source was changed, so provider selection and
accounting code paths are byte-for-byte the starting revision.

## Decision and next work

No worker-pool change, lock bypass, cache change, single-flight change, database
pragma change, or native optimization passed the end-to-end evidence gate.
Changing SQLite durability or financial ledger semantics to reduce apparent
wait would be unacceptable. The accepted change is the research harness label
correction and bounded opt-in correlated instrumentation.

Phase 6C should instrument budget reservation and settlement more deeply at
connection acquisition, transaction start, SQL execution, commit, and executor
queue boundaries, preserving durable accounting. It should use instrumented
and uninstrumented matched arms and the same per-request tail cohort. Phase 6C
may then decide whether SQLite writer serialization, executor contention, or
event-loop scheduling is actionable. Phase 6D remains large-request identity
allocation only after the higher-impact accounting path is understood.

Phase 4C-R independent routing validation and Phase 5B response-validity data
remain blocked. No additional ML model was trained and no learned routing or
semantic verification was activated.

## Reproduction

```sh
uv run --locked --offline pytest -q tests/test_runtime_lab_profile.py
FASTEMBED_CACHE_PATH=/path/to/verified/fastembed_cache uv run --locked \
  python benchmarks/runtime_lab.py --commit 4369c5e --seed 63061 \
  --samples 60 --trials 3 --warmup-seconds 0.1 --concurrency 1 16 \
  --workloads exact_hit short_miss --output /tmp/trace-off.json.gz
FASTEMBED_CACHE_PATH=/path/to/verified/fastembed_cache uv run --locked \
  python benchmarks/runtime_lab.py --commit 4369c5e --seed 63061 \
  --samples 60 --trials 3 --warmup-seconds 0.1 --concurrency 1 16 \
  --workloads exact_hit short_miss --correlated-tracing \
  --output /tmp/trace-on.json.gz
```

The full raw profiles, including counterbalanced trace arms, worker settings,
transport-boundary probes and deterministic classification fixtures, are in
[`benchmarks/artifacts/phase6br`](../../benchmarks/artifacts/phase6br/).
