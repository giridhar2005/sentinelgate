# Phase 6E reliability evidence

## 6E.1 sustained-load registration

The baseline is the clean Phase X-R checkpoint `3ce4a29`. Verified the actual Phase X-R logs, 24 historical checksum manifests with 174 entries, the frozen candidate and protocol, and both locally built image archives and their evidence hashes. The 626-per-version project matrix, 644-case overlay and two pinned ONNX results are distinct selections. The prior image gate fails on 11 HIGH advisories per architecture. Phases 4C-R and 5B await the recorded study inputs. The current branch authorization covers 6E and 6F. [Phase X-R acceptance](../audit/PHASE_XR_FINAL_ACCEPTANCE.md)

The existing Phase 6A–6D profiles supply the stage breakdown and historical performance concerns. This protocol adds paced arrivals, measured client capacity loss, validation of full streamed responses, time at a fixed offered rate, and warmed process memory samples. It reuses the existing loopback Uvicorn fixture, provider fixture, stage snapshots and percentile implementation. The hardening reference at `631b1b3` has no equivalent sustained protocol. [6A](PHASE6A_PERFORMANCE_BASELINE.md) · [6B](PHASE6B_CONCURRENCY.md) · [6C](PHASE6C_FINANCIAL_PERFORMANCE.md) · [6D](PHASE6D_COMPUTATIONAL_EFFICIENCY.md)

- Request mix per shuffled block of 40 is 14 primed exact hits, four primed-paraphrase lookups, two unique, syntax-eligible fictional capital questions, six unique short and four unique long requests, seven streams, one 512 KiB body and two repeated requests. The two virtual principals have distinct priming and tokens. Warmup uses distinct non-cache identities. Fictional inputs exercise cold cache publication and encoding with a fixed mock answer. No response-quality inference uses those inputs. Mock authorization never leaves loopback. The large request represents body transfer and accounting rather than provider context capacity.
- Run one 80-request smoke, then 320 requests at each of 1/4/10/16/32 closed-loop concurrency, with seeds 64137 and 64183 in reverse cell order. Then pace five-second cells at 60/120/220/400 arrivals per second, reversing rates for the second seed. The 60-second run offers 7,200 requests at 120/s. Client concurrency is capped at 32 for paced cells. Scheduled work that reaches the cap is counted separately as a generator drop and included in the completion denominator. A slow fixture, primary failure, dual-provider failure and low-budget cell are run after the closed-loop matrix.
- Goodput requires an intact expected response including the SSE terminator when applicable. Use elapsed time through completion or drain. Closed-loop and paced latency use submit time and scheduled arrival respectively. Preserve client dispatch lag, stream TTFT, status, cache classes, stage histograms, encoder calls and provider counts. RSS includes the same-process gateway, harness, upstream and ONNX. SQLite reserve and settlement histograms include their complete calls, with historical lock attribution in 6C. A positive load claim requires the offered denominator, acceptable tails for the stated profile and no rising unresolved backlog. A sixty-second fixed-rate observation cannot establish production capacity.
- The registered safety ceiling is 32 clients, 512 KiB per measured large body and a 150-second per-window deadline. The gateway admission defaults remain intact. The provider fixture, finite scenario settings and disposable database ensure no real provider charges. A separate overload subphase will deliberately use controlled lower admission limits to expose the rejection boundary.

Use the pinned offline environment from repository root.

```sh
export FASTEMBED_CACHE_PATH=/path/to/verified-bge-cache
export HF_HUB_OFFLINE=1 OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1
uv run --locked --offline --extra dev python scripts/prepare_embedding_model.py "$FASTEMBED_CACHE_PATH" --offline
for profile in smoke sweep soak; do
  uv run --locked --offline --extra dev python -m benchmarks.gateway_soak --profile "$profile" --output "/tmp/6e-$profile.json.gz"
done
```

### Measured smoke, sweep and soak

The checked-in [raw windows and checksum manifest](../../benchmarks/artifacts/phase6e/) use `5b02288` on the 8-core, 8 GiB Apple M2 host with CPython 3.12.16. The first harness revision at `e87691b` placed unrelated IDs after the capital question and thereby fell outside `RequestCacheKey.build`'s full-match rule. Its cold arm was invalid for encoder work. Those raw windows are held separately at `/private/tmp/sg-6-evidence/6e-{smoke,sweep,soak}.json.gz`. The corrected harness proved 360 distinct syntax-eligible cold inputs and repeated the affected profiles. Warmup, traced denominator and matching of budget events to upstream counts were independently checked. All 2xx responses validated fully, including SSE. Across nominal cells, 18,480 arrivals were offered.

| Closed-loop clients | Goodput req/s, range of two runs | p95 ms | p99 ms | Sampled peak worker queue |
|---:|---:|---:|---:|---:|
| 1 | 82–85 | 22–22 | 119–120 | 1 |
| 4 | 147–158 | 121–128 | 153–160 | 1–2 |
| 10 | 139–159 | 224–228 | 603–723 | 4–6 |
| 16 | 138–151 | 376–400 | 890–921 | 8–9 |
| 32 | 140–150 | 542–562 | 990–1,021 | 25–26 |

| Paced arrivals/s | Cells | Goodput req/s | Generator drops | Successful p95 ms |
|---:|---|---:|---:|---:|
| 60 | 2 × 5 s | 59.8–59.9 | 0/600 | 119–125 |
| 120 | 2 × 5 s | 117.5–118.3 | 0/1,200 | 165–242 |
| 220 | 2 × 5 s | 135.8–142.4 | 739/2,200 | 478–557 |
| 400 | 2 × 5 s | 140.5–141.4 | 2,545/4,000 | 480–536 |
| 120 | 1 × 60 s | 119.5 | 17/7,200 | 264 |

The 60-second run completed 7,183 successful requests without an HTTP rejection or error among dispatched jobs. p50/p99/max were 55.7/395.5/940.6 ms. It made 360 ONNX encoder calls. Process CPU averaged 105% of one core. Live RSS rose from 240 to 249 MiB in this window. Sampled worker queue reached 24 and loop lag p95 was 23.12 ms. The reservation and settlement p95 buckets both ended at 50 ms. The 220 and 400 arrival cells dropped scheduled client work before gateway admission, so their 136–142 req/s describes delivered goodput in this harness. It is not a sustainable service threshold. Latency percentiles condition on measured arrivals and are interpreted alongside loss.

The 75 ms provider delay completed 64/64 requests. Primary fault completed 64/64 via 10 primary and 64 fallback attempts. Dual failure produced 64 expected 503 responses with ten total attempts. A constrained budget returned 64 expected 429 responses with zero provider attempts. Warmup uses fresh identities but retain the initialized transport and fixtures. Prior configuration/trace effects and the physical host share apply to comparisons with historical phases.

## 6E.2 fault injection and recovery

The fault selection passed 84 tests with resource warnings fatal. It used disposable SQLite, locally mocked transports and isolated model fixtures. A safe pager limit induced real `SQLITE_FULL` during a spend write without consuming the host filesystem. Both transaction writes rolled back and the hold remained active. A subprocess exited inside a SQLite trigger during settlement. The prior committed charge survived an integrity check, both uncommitted writes rolled back and the surviving hold prevented overspending. After the test supplied its known fixture amount, repeated settlement charged exactly once. A real crash can leave a durable hold that requires provider-supported reconciliation. Automatic release would discard financial exposure.

An injected connection failure left a released, zero-charge reservation and the next request settled exactly once. Existing tests in the selection covered deadlines and uncertain charges, malformed and incomplete SSE, rollback, concurrent budget and request quota admission, worker cancellation, interrupted settlement, cache fallback and invalid model artifacts. The mixed load fault cells exercise the actual local HTTP boundary with slower responses, failover and all-provider failure. During the tested outage the breaker reduced attempted transport traffic. The first in-flight wave accounts for the attempts observed before the circuit opens.

```sh
HF_HUB_OFFLINE=1 uv run --locked --offline --extra dev pytest -q -W error::ResourceWarning \
  tests/test_reliability_storage.py tests/test_inference_runtime.py tests/test_atomic_accounting.py \
  tests/test_provider_contracts.py tests/test_request_cache_contract.py \
  tests/test_prepare_embedding_model.py tests/test_phase6c_accounting_profile.py \
  tests/test_runtime_observability.py tests/test_failover.py
```

## 6E.3 overload and worker recovery

At an intentionally configured eight-slot inference cap and 100 ms fixture delay, 40-request cells completed 40/40 at c1, c4 and c8. Only eight completed when c16 and c32 overran the cap. Each of the remaining 32 received 503 and `Retry-After: 1` before provider dispatch. At c8 goodput was 62.7–63.9/s. A gated burst confirmed that eight occupied slots rejected all 24 requests from a second principal. The requests resumed after capacity released. The first recovered response took 16.36 ms, and the complete 48-response recovery window took 245 ms with p95 44.97 ms. The complete admission experiment reconciled 328 terminal attempts and 885,600 nanodollars. Global admission does not promise per-principal fairness. Other scopes and near-limit body behavior remain covered by the aggregate-body and quota tests.

The artificial one-slot worker pool exposed two defects. At `02d3983`, 87 of 96 accepted paid requests received a 503 after settlement because required response validation was submitted as newly rejectable work. Streaming and non-streaming negative controls both reproduced the 503. `e4e92fd` uses the same semaphore-backed pool for bounded completion, with already-admitted requests waiting through the original request deadline. The guard still validates before release. Token-usage adjustment shares the completion path. Cancellation before submission frees the waiter, while native work retains capacity until its future finishes. In the first repeat all 96 clients received complete responses, but optional authentication-audit submissions were still lost on that worker. A deterministic test found the absent row. `199ca3e` admits audit work for requests already bounded by inference admission.

In the final same-config probe all 96 clients received validated responses, exactly 96 attempts settled, and all 96 authentication events persisted. Sampled executor occupancy remained at one. Goodput changed from 17.0 to 134.5/s in the deliberately saturated cell. The old p95 (499 ms) conditions on nine surviving successes. The new p95 is 296 ms across 96. These are descriptive fault-case measurements. Compare all response outcomes rather than treating the success-only p95 as a general speedup. Timeout, provider failure, cancellation and rejected-before-dispatch semantics still apply. Auditing outside inference continues to use its existing policy. [Before, intermediate and final raw runs](../../benchmarks/artifacts/phase6e/)

```sh
uv run --locked --offline --extra dev python -m benchmarks.gateway_reliability --output /tmp/overload.json.gz
HF_HUB_OFFLINE=1 uv run --locked --offline --extra dev pytest -q -W error::ResourceWarning \
  tests/test_inference_runtime.py tests/test_runtime_observability.py tests/test_audit_trail.py \
  tests/test_atomic_accounting.py tests/test_provider_contracts.py \
  tests/test_request_cache_contract.py tests/test_request_boundaries.py
```

## 6E.4 resource ownership and memory

The native Python lifecycle probe observed a non-loopback TLS connection plus native cache descriptors with ONNX Runtime telemetry enabled by default. The Docker image already set the SDK opt-out. The native loader now sets that default before FastEmbed imports the SDK. The fixture sends synthetic inputs, and the local upstream accounting counts cover all inference traffic. The socket inventory does not identify the content of the native SDK transfer. ONNX Runtime's official documentation identifies its default native uploader and process-wide opt-out. A targeted test failed before the opt-out was set, and all five embedding tests then passed including both real-model cases. Subsequent measurement ran with OS egress restricted to loopback. [ONNX Runtime 1.29.0 privacy controls](https://github.com/microsoft/onnxruntime/blob/v1.29.0/docs/Privacy.md)

With the uploader excluded, all four stopped gateways remained reachable in the first Python allocation probe. Garbage-collector references led through FastAPI's callable-classification caches and the documentation handlers' closure over the application. Module-level handlers now obtain the application from `request.app`. The regression exercised the secured OpenAPI, Swagger and ReDoc routes and checked prior-instance collection. The 167-test authorization/runtime selection passed. Each of the four apps in the repeat run was collectible.

| Measure | Before documentation fix | After |
|---|---:|---:|
| Prior applications still retained after shutdown | 4 of 4 | 0 of 4 |
| Python traced bytes after fourth cycle | 3,128,272 | 441,964 |
| OS descriptors after every shutdown | 7 | 7 |
| Async tasks remaining after every shutdown | 0 | 0 |
| Cache entries after 1,050 unique requests | 1,024 | 1,024 |
| Memo entries at unique-load peak | 64 | 64 |

The post-fix RSS was 296.6–311.4 MiB after shutdown. Peak traced Python heap reached approximately 12.2 MiB during mixed requests. Those values do not measure the same memory. Process RSS includes the shared one-thread ONNX model, native arenas, interpreter, fixture and operating-system pages. The default executor's thread pool reached a steady size at 13 Python threads and 21 native threads. Each application released its own inference worker threads, transport, cache connection and memo, telemetry task and pending work. The before/after raw artifact identifies the remaining benchmark-owned traces and allocator sites. Cancellation and process interruption are verified separately in 6E.2–6E.3.

```sh
# macOS, with the previously verified FASTEMBED_CACHE_PATH exported
HF_HUB_OFFLINE=1 HF_HUB_DISABLE_TELEMETRY=1 OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 \
sandbox-exec -p '(version 1)(allow default)(deny network-outbound)(allow network-outbound (remote ip "localhost:*"))' \
.venv/bin/python -m benchmarks.gateway_lifecycle --output /tmp/lifecycle.json.gz
```

## 6E.5 reliability acceptance

| Invariant | Local result | Evidence and boundary |
|---|---|---|
| Authentication and authorization | PASS | Locked security suite, negative docs tests and one-slot audit reconciliation. |
| Tenant isolation and quota | PASS | Two principals in every nominal cell, per-principal cache identity and atomic key quota regressions. The global gate can reject another principal while all slots are occupied. |
| Cache eligibility and selection | PASS | Exact and real pinned ONNX semantic fixtures, distinct eligible cold identities, malformed-model fallback and invalid response tests. |
| Deterministic routing and provider execution | PASS | Frozen artifact hashes, deterministic routing suite, counted fixture attempts, circuit and failover controls. |
| Reservation, settlement and rollback | PASS | Exact event and ledger reconciliation, actual SQLite full and process interruption, cancellation and idempotence tests. A crash can leave a conservative hold. |
| Graceful shutdown and restart | PASS | Four independent lifespans released all owned resources, and the database subprocess recovery preserved committed spend. |
| Deployment acceptance | BLOCKED | Exact-source container and representative qualification are Phase 6F checks. Native AMD64 infrastructure and successful blocking security scans remain required. |
| Independent learned capabilities | BLOCKED | Phase 4C-R and 5B retain their independent evidence and approval requirements. |

The locked Python 3.12.16 project suite passed 634 tests with 89.57% line coverage and `ResourceWarning` treated as an error. Seven optional research cases were skipped for the isolated overlay, and two real-model tests were selected separately. Git integrity and all 6E checksums passed. The Phase 6E acceptance decision is **PASS for the local reliability scope** and **BLOCKED for production deployment**.
