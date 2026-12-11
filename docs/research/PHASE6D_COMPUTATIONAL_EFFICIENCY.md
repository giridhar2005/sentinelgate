# Phase 6D — Computational Efficiency and Resource Boundedness

**Status: COMPLETE.** This phase accepted one narrowly scoped memory-lifecycle
change. It found no safe, worthwhile request-canonicalization or digest speedup.
The learned router and semantic cache verifier remain disabled; independent
routing validation and response-validity data remain blocked.

## Scope and integrity

Started from clean `v2/foundation-audit` checkpoint `401bbb6e23f8c843b274b25d66583ba3a621ea02`.
The frozen signed-ridge artifact remains SHA-256
`525f35c459993d72c3607007cf79be1675b07abcb054c2f0750e79a9dde4c621`; the frozen
paired-evaluation protocol remains
`ea36f3b6d48cfdd3a3bc073954af6445696ffe04b43f4d794f886cbf96d0422c`. Phase 4C-R
independent routing evaluation and Phase 5B response-validity modeling remain
blocked. No model was trained, no live provider was called, and production
provider selection and accounting rules were not changed.

The prior checkpoint had 591 offline passes and 89.18% coverage, two ONNX
integration passes, 22 checksum manifests, and 167 checksum entries. Final
verification now has 592 offline passes, 7 skips, 2 model tests deselected, and
89.18% coverage. The added boundary regression accounts for the additional
pass. The separate pinned ONNX run passed 2 tests and skipped 1 existing test.

## Findings and decision

### Canonicalization, serialization, and hashing

For an input of `n` bytes/chars, message cleanup, JSON serialization, UTF-8
encoding, and SHA-256 are linear-time operations, `O(n)`. `RequestCacheKey.build`
currently serializes the scoped request and hashes it once for the ordinary
exact/context key. A second compact digest is needed only for a semantic
canonicalization case. JSON serialization materializes a string and then
encoded bytes, so temporary space is `O(n)`; escaped Unicode can expand the
serialized representation. Existing request/body limits bound the input.

On CPython 3.12.16, macOS 27.2 arm64 (Mac14,2, 8 logical CPUs), with synthetic
ASCII requests and three paired trials, actual `RequestCacheKey.build` medians
were:

| Message characters | p50 / p95 / p99 build time (ms) | Python traced peak increment |
|---:|---:|---:|
| 32 | 0.003 / 0.003 / 0.003 | 1.0 KiB |
| 4,096 | 0.010 / 0.010 / 0.010 | 10.0 KiB |
| 65,536 | 0.123 / 0.124 / 0.124 | 145 KiB |
| 1,048,576 | 1.890 / 1.914 / 1.914 | 2.25 MiB |
| 9,437,184 | 19.759 / 20.025 / 20.025 | 20.25 MiB |

These are synthetic local measurements, not live request latency. Each row is
the median of three trial-level timing summaries; each trial uses at most ten
calls per size (five calls at 9 MiB). With those small samples, p95/p99 are
descriptive and are not population tail estimates. `tracemalloc` does not
include all native allocator or RSS effects.

The current implementation was retained. A diagnostic streaming JSON encoder
produced the same SHA-256 values in the tested fixtures, but had a small-input
cost (32 chars: about 0.002 ms for `json.dumps` versus 0.006 ms streaming) and
was slower at 9 MiB (about 18.97 versus 20.11 ms) despite reducing traced peak
from about 21.23 to 18.88 MiB. A custom serializer would add correctness
surface for a narrow allocation-only large-request case, so it was rejected.
Existing one-digest reuse was preserved.

`PromptOptimizer.optimize_text` also scales linearly, with several regex/string
passes and temporary strings. For a 9 MiB clean input, p50 was about 228.2 ms;
for a whitespace-heavy input it was about 458.4 ms. A no-op regex fast-path
candidate preserved bytes but took about 318.9 ms on the clean 9 MiB case. Its
allocation reduction did not justify this CPU regression. No optimizer change
was accepted. This remains a large-input cost bounded by request limits.

### Request-body memory lifecycle

The ASGI middleware accumulated the request in a `bytearray`, copied it to
immutable replay `bytes`, and retained both until downstream processing
completed. The accepted change clears the accumulation buffer after creating
the immutable replay body. Time and peak-copy complexity remain `O(n)` and
`O(n)` respectively; after the copy, one `O(n)` accumulation buffer is released
per in-flight request. Request bytes, chunk handling, size rejection, and
subsequent receive/disconnect semantics are unchanged.

Three counterbalanced trials compared the actual middleware to an in-script
reproduction of the pre-change 401bbb6 behavior, holding downstream at a
barrier after reading the replay body:

| Payload × concurrency | Retained Python bytes, baseline → candidate | Peak Python bytes, baseline → candidate | Median elapsed ms, baseline → candidate |
|---|---:|---:|---:|
| 1 MiB × 1 | 2.10 → 1.05 MiB | 2.10 → 2.10 MiB | 0.189 → 0.203 |
| 1 MiB × 4 | 8.01 → 4.01 MiB | 8.01 → 5.01 MiB | 0.397 → 0.426 |
| 1 MiB × 16 | 32.04 → 16.05 MiB | 32.04 → 17.04 MiB | 2.586 → 1.541 |
| 9 MiB × 1 | 18.00 → 9.00 MiB | 18.00 → 18.00 MiB | 0.837 → 0.918 |
| 9 MiB × 4 | 72.01 → 36.01 MiB | 72.01 → 45.06 MiB | 3.508 → 3.404 |

The barrier measurement supports the expected retained-memory reduction. Peak
memory still includes the replay copy; at concurrency 4 with 9 MiB bodies, the
measured traced peak fell about 27 MiB because cleared per-request buffers were
released before all concurrent bodies reached the barrier. Runtime and RSS
differences in this tiny in-process harness are descriptive, not performance
claims. A production-sized 10 MiB payload can still require multiple copies
during request parsing; there is no claim of a total process-memory cap from
this change.

### Paired gateway replay

The existing runtime lab replayed the same 11 mocked workload classes at
concurrency 1, 4, 16, and 32, with 20 samples per trial, two trials, and a
0.05-second warmup: 88 cells and 1,920 requests per revision. It included exact
hits, short/long misses, semantic unique/mixed, multi-tenant accounting,
provider-failure/cancellation, sustained, and overload workloads. Both arms ran
on the same Mac14,2/Python 3.12.16 host with mocked upstream responses. See the
full per-cell p50/p95/p99, throughput, CPU, RSS, provider attempts, and status
comparison in [`runtime_detailed_comparison.md`](../../benchmarks/artifacts/phase6dr/runtime_detailed_comparison.md)
and raw samples in the adjacent gzip files. The original harness summary is
also preserved as [`runtime_comparison.md`](../../benchmarks/artifacts/phase6dr/runtime_comparison.md).

Results were mixed at concurrency 16 and 32. For example, exact-hit p95 at c16
was 67.8 → 61.7 ms, while c32 was 76.7 → 77.1 ms. At c16 semantic-unique p95
was 85.8 → 101.2 ms; at c32 semantic-mixed p95 was 56.2 → 68.5 ms. At c32
sustained traffic p95 was 148.0 → 159.8 ms and p99 166.2 → 185.3 ms. These
latency differences are noisy and the request body workloads were small, so
they do not measure the body-buffer change. The code delta does not touch these
execution paths. The synthetic accounting-failure and cancellation cells
intentionally return errors; their 100% expected error rates are not gateway
regressions. Four failure cells had small changes in mock-server attempt
counts despite all requests returning the same expected 503 status, so this
harness does not establish provider-attempt parity under failure timing.
Deterministic provider, billing, cache, authorization, and request-boundary
tests remain the correctness evidence.

RSS in the gateway replay is a process high-water measurement and varies by a
few MiB across runs; the candidate's lower observed high-water mark is not
attributed to this change. CPU percentages sometimes exceed 100% because the
process can use multiple cores. The mock upstream and gateway share one process;
these are not production/provider latency measurements. The complete raw
artifacts preserve all p50/p95/p99 and error data rather than selecting only
favorable cells.

## Warning investigation

Starlette 1.10.0 explicitly falls back to legacy `httpx` in `TestClient` and
emits a deprecation warning when `httpx2` is absent. Starlette's release notes
and TestClient documentation state that `httpx2` is supported/recommended;
the exact `httpx2==2.18.1` release supports Python 3.11+ and is BSD-3-Clause.
It was added only to the `dev` extra, locked with hashes, and the focused
TestClient suite passed with the warning gone. See [Starlette's release
notes](https://www.starlette.io/release-notes/), [TestClient
guide](https://www.starlette.io/testclient/), and [the pinned PyPI
release](https://pypi.org/project/httpx2/2.18.1/). Runtime dependencies are
unchanged.

## Verification and reproduction

```bash
uv run --locked --offline --extra dev python benchmarks/phase6d_efficiency.py \
  --repetitions 10 --trials 3 \
  --output benchmarks/artifacts/phase6dr/computational_profile.json

uv run --locked --offline --extra dev python -m pytest -q -m 'not model_integration' \
  --cov=sentinelgate --cov-fail-under=85

FASTEMBED_CACHE_PATH=/private/tmp/fastembed_cache uv run --locked --offline --extra dev \
  python scripts/prepare_embedding_model.py /private/tmp/fastembed_cache --offline
HF_HUB_OFFLINE=1 FASTEMBED_CACHE_PATH=/private/tmp/fastembed_cache \
  uv run --locked --offline --extra dev python -m pytest -q \
  --model-integration -m model_integration

uv run --locked --offline --extra dev ruff check .
uv run --locked --offline --extra dev ruff format --check .
uv run --locked --offline --extra dev mypy sentinelgate research/routing benchmarks
uv lock --check --offline
```

For the gateway replay, archive starting checkpoint `401bbb6`, run its
`benchmarks/runtime_lab.py` and the current script with the same fixed options
shown in the Phase 6D handoff, then pass both gzip outputs to
`runtime_lab.py --compare`. The runner is local and uses mocked upstream calls.

## Limitations and next action

There is no independent production traffic trace, no live-provider benchmark,
and no total-RSS bound derived here. Large prompt cleanup and canonical JSON
construction remain linear and can be expensive near the existing request
limit. Keep the request cap and admission controls. Phase 6E should pursue only
measured sustained-load bottlenecks and retain the 6C financial transaction
guarantees; it must not reopen Phase 4C-R or Phase 5B model blockers.
