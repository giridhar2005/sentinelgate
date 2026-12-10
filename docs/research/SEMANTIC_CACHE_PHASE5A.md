# Phase 5A — semantic-cache correctness and evidence plan

**Status:** architecture and evaluation preparation complete; a general
response-validity experiment is blocked on suitable audited labels. Semantic
reuse remains restricted to the existing two-form capital-city contract and
is not enabled for general requests.

## Verified runtime behavior

The gateway cache is process-local SQLite in memory. The configured database
path is not used for response bodies. Entries are bounded to 1,024 per worker,
up to 64 KiB serialized response each, and expire on a monotonic clock. Reads
and writes share one lock; semantic candidate selection copies at most 64
embedding blobs while holding the lock, then embeds and scores outside it.
Embeddings are from the SHA-256-verified BGE-small-en-v1.5 ONNX contract
(384-dimensional little-endian float32, L2 normalized). Missing or invalid
vectors degrade to exact matching.

The ordinary exact key includes principal, resolved provider/model, protocol,
deployment endpoint/type/revision, sandbox state, ordered normalized messages,
effective generation parameters, and relevant policy/guardrail configuration.
The request pipeline does not cache streams, tools, tool history, PII/secret
mapping, disabled secret inspection, replay, hedging, explicit bypass, and
several user-supplied metadata fields. A fallback response is not stored under
the originally planned model. Only a response returned by the planned
provider/model is eligible for insertion. Exact hits get a fresh gateway ID
and zero provider usage; concurrent misses are not coalesced and may each
incur a provider attempt.

Semantic matching is narrower than a general embedding cache. An operator must
allowlist the provider/model; the request must be a single English user turn,
temperature zero, no generation overrides, and match one of two capital-city
wordings. The case-sensitive entity and all hashed context must match. The
context hash therefore prevents a France/Spain collision before similarity is
considered. Cosine similarity is an additional gate, not evidence that a
general response is correct. The pattern's tiny domain is a safety boundary,
not a semantic-correctness benchmark.

Confirmed historical engineering caveats remain: concurrent same-key misses
can duplicate upstream work; the SQLite connection is serialized by one lock;
semantic search scans up to 64 candidates linearly; embeddings are computed on
the lookup path; and process restart discards all entries. The Phase 3D
benchmark recorded exact-hit p95 at concurrency 1 of 5.62 ms (baseline) and
5.49 ms (candidate). At concurrency 10 its three exact-hit p95 trial values
were 32.3/62.0/44.9 ms and 36.0/73.4/99.1 ms. The original run showed high
host/event-loop variation and did not isolate the responsible stage. These
are historical gateway workload measurements, not a fresh Phase 5 profile.

## Formal objective

Let `x` be the incoming request, `z` the retrieved request, and `r_z` its
response. Hard eligibility `E(x,z,r_z)` is a deterministic conjunction of
authentication/principal, tenant, resolved model and deployment, context,
generation contract, response-format, policy, TTL/freshness, and side-effect
constraints. Probabilistic prediction may only be considered after `E=1`.

Let `Y(x,z,r_z) ∈ {0,1}` indicate whether a specified correctness rubric says
the response satisfies the incoming request. The response-validity probability
is `p(x,z,r_z) = P(Y=1 | x,z,r_z,E=1)`. This is different from semantic
similarity `s(x,z)`, which is only a retrieval/ranking signal, and from
functional request equivalence, which is a property of request requirements.

For a reuse with avoided inference cost `C_fresh`, retrieval/verification
overhead `C_gate`, avoided latency value `V_latency`, and loss `L_wrong` for an
invalid response, a simple expected utility is

`U_reuse = p * (C_fresh + V_latency) - (1-p) * L_wrong - C_gate`.

Reuse is economically favored only when this is positive and hard eligibility
holds. If error losses are asymmetric or request quality is multi-dimensional,
the scalar `L_wrong` is inadequate; those risks must be reported separately.
The cache coverage is `P(A=1 | E=1)`; conditional wrong-hit risk is
`P(Y=0 | A=1,E=1)`; unconditional wrong-reuse rate is
`P(A=1,Y=0 | E=1)`. Complete policy quality includes the fresh response on
every miss. A quality-constrained objective is to maximize `P(A=1 | E=1)`
subject to an upper confidence bound on wrong-hit risk no greater than a
pre-ratified `δ`, with all estimates evaluated on held-out dependency groups.

These binary outcomes reduce a rich correctness contract to one rubric. They
cannot establish factuality, safety, completeness, privacy, or user satisfaction
unless the rubric explicitly measures those properties. Similarity-only and
paraphrase-equivalence labels do not substitute for response validity.

## Retrieval versus reuse

| Stage | Question | Candidate methods | Evidence required |
| --- | --- | --- | --- |
| Identity | Is the effective request exactly the same? | Versioned SHA-256 key | Canonical request contract and key-collision tests |
| Candidate retrieval | Which old requests are worth examining? | Exact hash, lexical/TF-IDF, cosine top-k, hybrid | Recall@k, precision/rank, latency, index freshness |
| Reuse verification | Does this cached response satisfy this request? | Hard contract first; then validated rules or calibrated verifier | Response-level labels, group-isolated calibration and risk/coverage |

For normalized dense vectors, cosine retrieval is a dot product. A flat scan
over `N` entries costs `O(Nd)` time and `O(Nd)` vector storage. The current
bounded cache has at most 64 candidates per semantic lookup and 1,024 entries
per worker, so a vector index is not currently justified. At 384 float32
dimensions, vector payload alone is 1,536 bytes/entry (about 1.5 MiB for 1,024
entries); response strings and SQLite overhead dominate. ANN methods such as
HNSW trade recall, extra graph memory, update complexity, and approximate
search for scaling at larger `N`; they cannot verify answer correctness.

Exact request hashing has linear preprocessing in serialized request bytes and
constant-time indexed lookup. Sparse lexical retrieval is attractive for
number/entity-sensitive candidate generation but may miss paraphrases. Dense
embeddings improve semantic candidate recall at the cost of ONNX inference and
possible nearest-neighbor false positives. A hybrid retriever can improve
candidate recall, but acceptance still requires eligibility and a separately
validated response gate. There is no evidence yet that a larger index or a
second encoder pays for itself for SentinelGate's 1,024-entry cap.

## Wrong-hit threat model

Semantic/correctness failures: changed numbers, units, entities, dates, negation,
language, output format, assumptions, required level of detail, contradictory
instructions, paraphrase generation drift, changing facts, personalization,
stale web context, and answers that happen to be plausible but do not satisfy
the new request. High cosine similarity is not a defense against these cases.

Security/privacy failures: crossing tenant or principal boundaries; changed
authorization or system context; changed tools or tool schemas; unauthorized
reuse of private or secret-bearing output; replaying side-effecting operations;
ignoring no-store/no-cache directives; serving an expired entry; or allowing
an alias/revision/configuration change to share an entry. These are deterministic
hard-deny conditions and must never be delegated to a classifier, embedding,
judge, or confidence score.

## Public-data acquisition review

Public metadata was reviewed on 2026-12-11. Dataset availability and the
declared license are not a substitute for verifying upstream source rights,
model provenance, and the precise label construction before redistributing or
making confirmatory claims.

| Candidate | Declared provenance / license | What its labels can support | Decision |
| --- | --- | --- | --- |
| [vCache SemBenchmarkLmArena](https://huggingface.co/datasets/vCache/SemBenchmarkLmArena) | Hugging Face metadata declares Apache-2.0; derived from Chatbot Arena prompts with paraphrase sets and generated GPT-4o-mini / GPT-4.1-nano answers; about 51k rows and 3.5k `ID_Set` groups in the hosted view. Exact provider model revisions and upstream prompt rights still require verification. | Equivalence-group labels can test retrieval among paraphrase families. They do not independently judge each cached answer against each new request; long-form answers can differ in completeness and correctness. | Best broad *exploratory candidate* after provenance review and response-level relabeling. Not used in this phase. |
| [vCache SemBenchmarkClassification](https://huggingface.co/datasets/vCache/SemBenchmarkClassification) | Hosted metadata declares Apache-2.0; classification prompts from CommonsenseQA, ecommerce categorization, and Amazon Instant Video review; model outputs include Llama 3 8B/70B named columns. Hosted view is 37,836 rows / 3.92 GB, while card text describes 45k. Exact weights, upstream rights, and output/label relationship require verification. | Potentially useful for a narrow fixed-label task if ground-truth labels and response-format policy are verified. Currently visible columns do not establish that every stored response is independently correct. | Promising for a scoped future audit; no baseline claimed. Do not download the 3.92 GB artifact before the metadata, lineage, and selective-column feasibility review. |
| [vCache SemBenchmarkSearchQueries](https://huggingface.co/datasets/vCache/SemBenchmarkSearchQueries) | Hosted metadata declares Apache-2.0; 150k ORCAS-derived search queries and `id_set` clusters. | A third-party 2026 audit reports the `response_llama_3_8b` field is a constant placeholder, so it cannot support response-validity tests. Cluster equivalence is not a correct-answer label. | Excluded from response-validity evaluation; candidate-only clustering diagnostics only after source/license audit. |
| [GLUE QQP mirror](https://huggingface.co/datasets/nyu-mll/glue/tree/270145bb4a47a3c381e7606a6c5335a5543da6e8/qqp) | Hugging Face reports license `other`; it derives from Quora question-pair data. | Duplicate-question label only. Does not contain the cached response contract. | Do not redistribute/use until rights clarified; may inform hard-negative methodology only. |
| [GPTCache](https://github.com/zilliztech/gptcache) | MIT-licensed software. | Implementation comparator for embedding retrieval and cache integration, not a response-validity dataset or correctness guarantee. | Related system; inspect pinned versions before any code reuse. |

Additional related work: [vCache (ICLR 2026)](https://openreview.net/forum?id=zF0A0xw3HZ)
learns per-entry similarity decisions from correctness feedback and reports
user-selected error budgets under its stated sampling assumptions. Its results
do not automatically transfer to SentinelGate's policy, request stream, cache
contract, labels, or dependence structure. Static cosine thresholds are a
retrieval heuristic, not a statistical risk guarantee. The benchmark literature
itself records label and dataset caveats; every source must be audited at the
field level before use. Related-work review found established semantic-cache
systems and correctness-aware methods, so SentinelGate makes no novelty claim.

## Dataset contract and labeling protocol

The research-only schema is versioned and metadata-first. Each pair must bind a
pair ID, incoming request ID, cached-response ID, source dataset and revision,
license, relationship class, domain, dependency-group key, model/provider and
exact revision when known, generation-configuration digest, context identifiers,
label (`true`, `false`, or missing), label method, annotator/judge rubric and
version. Prompt/response text stays in the separately permissioned local
payload; public reports contain opaque IDs and aggregate metrics. Missing or
inferred labels remain missing/inferred and are never recoded as human truth.

For response validity, blinded annotators see the incoming request, relevant
system/context contract, cached response, and a frozen rubric. They label
whether the response is acceptable for that incoming request (not whether the
two prompts sound alike), record dimension-specific failures, and abstain when
evidence is insufficient. Two independent judgments plus adjudication are
required for confirmatory labels; report agreement and abstention. Time-sensitive
tasks include the applicable as-of time/source snapshot. Synthetic transforms
and generated hard negatives are separate stress tests and cannot be pooled as
natural-traffic estimates.

Hard-negative families include value/unit/entity/date swaps, negation, output
contract changes, context changes, and instructions that ask for incompatible
detail. Before inclusion, a reviewer verifies that the transformation changes
the acceptable response set. Positive families include format-only and
meaning-preserving paraphrases; they still need the cached response to be
judged against the new request. Each transformation inherits its source,
response and template dependency keys.

## Group splits and metrics

`research.semantic_cache.evaluation.grouped_hash_split` builds deterministic
transitive components from namespaced dependency keys and assigns whole
components to train/calibration/test using SHA-256 and a frozen seed. The
caller must include request lineage, cached response, source document,
template, and near-duplicate cluster keys relevant to the design. A shared
template can intentionally merge a large fraction of a dataset; if that makes
independent splits impossible, report the limitation rather than weakening
grouping after seeing outcomes. Fit text normalization, embedding models,
thresholds, calibration, and verifiers on training/calibration partitions only.

The evaluation utility reports eligible count, accepted hits, wrong/correct
hits, conditional wrong-hit risk, unconditional wrong-reuse rate, coverage and
whole-policy quality. It rejects missing labels instead of dropping them.
Its one-sided Wilson score bound for nonzero errors is an iid request-level
approximation; with zero observed errors it uses the exact one-sided binomial
upper bound `1 - alpha^(1/n)`. Neither is cluster robust. For dependent data,
the independent unit must be a predeclared group or a cluster bootstrap must
resample groups. A 95% one-sided zero-error bound falls below 1% only after 299
independent accepted groups, below 0.1% after 2,995, and below 0.01% after
29,956. These are mathematical planning floors under independent Bernoulli
trials, not guarantees for requests sharing sources, prompts, or model errors.

Required comparisons, only after labels are suitable: no semantic reuse,
exact identity, existing fixed cosine threshold, lexical thresholds, and
existing deterministic eligibility plus retrieval gate on identical requests
and one candidate corpus. A hindsight oracle is non-deployable. Report
candidate Recall@k/precision separately from reuse correctness. Sweep thresholds
only on development groups, freeze them, then report risk-coverage curves,
complete quality, subgroup risk, misses/hits, and one-sided bounds on untouched
groups. Estimated avoided inference spend is not measured commercial savings.

## Phase 5B registration proposal

Before the first response-validity experiment, freeze the dataset file hashes,
source licenses, exact model revisions, split manifest, correctness rubric,
eligible request contract, candidates, threshold grid, calibration budget,
latency workload, and analysis script. The owner must ratify a wrong-hit risk
budget `δ` per task and the minimum benefit/coverage target. Use a one-sided
95% upper risk bound below `δ` on independent groups, with simultaneous
worst-slice checks and no retrospective threshold changes. Measure local
embedding/retrieval/verification latency, candidate recall, total request
quality, avoided calls, and process memory. Keep exact-cache behavior and
learned routing frozen. Any production semantic expansion requires separate
security/privacy review and explicit promotion authorization.

## Reproduction and limits

```bash
python -m pytest -q tests/test_semantic_cache_research.py
python -m pytest -q tests/test_cache.py tests/test_request_cache_contract.py tests/test_embeddings.py
```

The new tests use hand-constructed math examples only; they do not create an
empirical cache correctness benchmark. No response-validity dataset was
downloaded, no provider calls were made, and no commercial savings or cache
quality claims are made in Phase 5A. Historical Phase 3D latency artifacts are
retained as historical context rather than a fresh Phase 5 performance result.
