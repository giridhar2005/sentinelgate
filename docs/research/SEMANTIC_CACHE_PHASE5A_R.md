# Phase 5A-R: Response-validity and performance foundations

## Decision

Phase 5A-R produced deterministic closed-task diagnostics and a bounded local
profile of the existing cache path. It did not produce independently annotated
or production-derived response-validity evidence. Phase 5B learned cache
verification therefore remains **blocked**. Exact cache behavior, the narrow
existing semantic eligibility rule, production routing, and the frozen
Phase 4 routing artifact were not changed.

## Narrow correctness contract

For incoming request `x`, cached request `z`, and cached response `r`, first
require the existing hard eligibility predicate `E(x,z,r)` (identity,
principal/tenant, model/deployment, context, generation and output contract,
policy, expiry, and side-effect constraints). A response-level label
`Y(x,z,r)` is meaningful only after these hard gates. Similarity `s(x,z)` ranks
candidates; it does not estimate response validity without suitable labels.

The synthetic benchmark defines exact answer contracts for integer addition,
fixed unit conversion (`1 mile = 1609.344 metres`), Boolean comparisons, and a
closed synthetic entity-to-class mapping. It excludes time-dependent,
personalized, ambiguous, externally dependent, and real model-generated
answers. Labels are computed from the task contract, not an LLM judge. Pairs
derived from one task share an origin group. This checks implementation and
failure modes only; the contracts are deliberately easier than free-form
production responses.

`research/semantic_cache/response_validity_schema_v2.json` defines labels
`correct_reusable`, `incorrect`, `ambiguous`, `unsupported`, and `ineligible`,
and records source/license, model provenance, rubric, reviewer, adjudication,
and dependency keys. Confirmatory human labels require two independent blinded
reviewers, abstention for insufficient evidence, adjudication of disagreements,
and agreement reporting. The owner must authorize a bounded pilot and source
rights before collection. No restricted dataset, private customer prompt, or
provider call was used here.

## Reproduction and synthetic diagnostics

```bash
python -m pytest -q tests/test_semantic_cache_research.py
FASTEMBED_CACHE_PATH=/path/to/verified-local-model HF_HUB_OFFLINE=1 \
  python -m research.semantic_cache.diagnostics --include-bge --tasks 8 \
  --output research/semantic_cache/artifacts/diagnostic_baselines.json
FASTEMBED_CACHE_PATH=/path/to/verified-local-model HF_HUB_OFFLINE=1 \
  python benchmarks/semantic_cache_profile.py --sizes 16,64,256,1024,10000,100000 \
  --iterations 40 --queue-requests 64 \
  --output benchmarks/artifacts/phase5ar/cache_profile.json
```

The profile is a local synthetic fixture using the already verified BGE
artifact in offline mode. It saves aggregate timings and environment metadata,
not request/response text. Rows above 1,024 are direct inserts into a temporary
in-memory SQLite database solely to expose query-plan scaling; they bypass the
production cap/eviction and are not a supported deployment configuration.
Peak RSS is process high-water RSS, not an isolated cache allocation. The
concurrent batch includes Python event-loop and executor harness overhead;
per-request latency and worker-queue histograms are separately recorded. This
does not measure complete gateway or live-provider latency.

The seeded 8-task report contains 120 pairs in 32 origin groups: 56
programmatically reusable, 48 incorrect, 8 unsupported, and 8 ineligible. On
104 eligible pairs, exact request identity accepted 32 with no wrong hits
(30.8% coverage; 57.1% positive recall). Binary-token cosine thresholds 0.50,
0.75, and 0.90 accepted 88, 72, and 56 pairs, with 48, 40, and 24 wrong hits
(conditional risk 54.5%, 55.6%, and 42.9%). Existing pinned BGE cosine at 0.92
accepted 73 with 40 wrong hits (54.8% conditional risk; 70.2% coverage).
Structured contract compatibility accepted 56 with no wrong hits and full
positive recall, but it consumes generator-provided structured fields: it is
an oracle-like diagnostic, not a natural-language parser or deployable
verifier. These small synthetic denominators do not support confidence claims
about natural traffic.

The benchmark artifact is
[`diagnostic_baselines.json`](../../research/semantic_cache/artifacts/diagnostic_baselines.json).

## Runtime and data-structure findings

The runtime uses an in-process SQLite cache, an exact SHA-256 request key, and
the existing 384-dimensional float32 BGE embedding. Exact lookup is indexed;
semantic candidate retrieval fetches at most 64 rows, then checks vector length,
finite values, unit norm, and cosine similarity by a dot product. For `N`
eligible entries and dimension `d`, the candidate SQL selection and ordering
can scan/index-sort rows, while the bounded vector pass is `O(64d)` and uses
`O(64d)` transient vector storage. There is no ANN index. Each normalized
embedding occupies 1,536 bytes before SQLite row and response storage. Runtime
entry capacity is 1,024 per process; eviction is oldest-id based after expiry
cleanup. One connection lock serializes access, and embedding is computed on
the miss lookup path. Process restart discards entries.

The SQLite query plan for the semantic query uses
`idx_cache_tenant_lookup(tenant_id, model, prompt_hash)` only through its first
two columns and uses a temporary B-tree for `ORDER BY id`; tools/vector-space
and expiry are residual predicates. Exact point lookup is indexed by tenant,
model, and prompt hash. The Phase 5A-R profile measures exact, SQL, vector,
embedding, end-to-end semantic lookup, serialization, worker queue, and
population scaling separately. See the machine-readable
[`cache_profile.json`](../../benchmarks/artifacts/phase5ar/cache_profile.json)
for measurements and limitations. No index, ANN, encoder, external database,
or native acceleration was introduced.

On the recorded Apple M2 / macOS arm64 / Python 3.12.16 run (8 logical CPUs),
cold ONNX initialization was 421.5 ms; first and warm embedding calls were
12.4 ms and 6.1 ms. At the production cap (1,024 rows), exact-hit p95 was
0.006 ms, semantic SQL p95 0.682 ms, 64-vector scoring p95 0.617 ms, embedding
p95 6.365 ms, and complete semantic lookup p95 7.802 ms. At 100,000 diagnostic
rows, the database occupied 211.0 MiB of pages and process high-water RSS was
499.1 MiB; SQL p95 rose to 89.670 ms and full semantic lookup p95 to 139.955 ms.
At 1,024 rows, concurrent full-lookup request p95 was 490.2 ms / 186.4 ms /
161.5 ms for 1 / 4 / 16 workers over batches of 64; at 100,000 rows it was
5,555.3 ms / 5,275.5 ms / 5,152.8 ms. These timings include per-request
queueing and embedding, and
show that executor parallelism did not offset the serialized SQLite path and
shared CPU-bound embedder at saturation. The batch harness and worker queue
histograms are in the artifact; one local run is not a stable SLO.

Phase 3D recorded end-to-end exact-hit p95 near 5.5 ms at concurrency one;
this profile measures the cache lookup call in isolation and reports the
database exact-hit component separately. The difference cannot be causally
assigned from these runs alone: measurement boundary, cache state, database
setup, and host conditions differ. The Phase 3D result remains the gateway-level
historical record; this profile does not replace it. The historical
high-concurrency Phase 3D variation remains in the runtime lab. The new profile
is synthetic local evidence, not live production performance.

Verification emitted the existing Starlette deprecation warning at
`tests/conftest.py` import: Starlette 1.10.0 prefers the `httpx2` package and
falls back to the locked `httpx` client. The project lock does not include
`httpx2`; no warning was suppressed and dependency selection was not changed
in this cache-research phase.

## Risk and evidence requirements

For `n` independent accepted groups and zero observed errors, the exact
one-sided binomial upper bound at confidence `1-alpha` is
`1 - alpha**(1/n)`. At 95% confidence, 299 independent error-free groups are
needed for an upper bound below 1%, 2,995 below 0.1%, and 29,956 below 0.01%.
Requests sharing a source, template, answer, or model failure are not
independent groups; use predeclared groups and cluster-aware uncertainty.
Zero observed errors is not zero risk. Risk/coverage and subgroup gates require
owner ratification before confirmatory evaluation.

Existing dataset review remains unchanged: paraphrase/duplicate labels do not
establish that a cached response answers a new request; constant placeholders
cannot supply correctness; and the 3.92 GB vCache classification artifact is
not downloaded because lineage, licensing, and response-level ground truth
have not been established. Thus there is no defensible learned-model training
dataset. Suitable next work is owner-authorized response-level pilot labeling
or independent exact-cache/retrieval performance engineering; keep learned
semantic reuse disabled.
