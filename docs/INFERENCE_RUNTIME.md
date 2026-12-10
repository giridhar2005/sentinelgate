# Inference runtime

The gateway accepts requests into a single-host inference pipeline. The public
adapter validates input and the authenticated request owns its principal,
policy, timeout, routing decision and attempt budget. Providers and workers
share infrastructure, while request content and decisions stay request-local.

| Invariant | Why it matters |
| --- | --- |
| The resolved provider and model come from the gateway inventory. The authenticated principal owns all cache and accounting scope. | An arbitrary model alias or concurrent caller must never change whose data or spend a request can access. |
| Each paid attempt has one durable reservation before the transport sends bytes. Its final state is settled, released, or uncertain. | Retries, hedges, cancellation, and process failure can all incur provider cost. |
| The coroutine that starts work owns its cancellation and cleanup. Shared clients belong to the app lifespan. | A disconnected caller or hedge winner must leave a reconciled ledger and release transports and worker slots. |
| Streams transition from uncommitted input through bounded framing, validation, and a terminal state before downstream headers or content are emitted. | A late or split tool invocation must never bypass validation. A transport failure must not appear as a successful empty completion. |
| Downstream response commitment is one way. | Once headers are sent, a retry could replay an operation or corrupt the client protocol. |
| Request and attempt deadlines use monotonic time. Every retry spends from one request allowance. | Network timeouts alone bound idle reads and can leave a request running indefinitely. |
| Unknown usage remains unknown and is accounted for conservatively. | Synthetic usage would release budget without evidence and distort evaluation data. |
| Byte buffers, workers, queues, and metric cardinality have explicit limits. | A slow or malformed stream or overloaded worker must have bounded impact on other tenants. |
| Provider errors have safe public messages and decision codes. Durable accounting and best-effort instrumentation are separate. | Operator visibility cannot depend on saving sensitive bodies or blocking financial commits on telemetry. |

The HTTP adapters use an OpenAI-shaped internal representation for text,
function tools, usage and finish reasons. Provider translations are checked
against the published contracts. Live provider verification is separate from
fixture tests. [OpenAI chat API](https://developers.openai.com/api/reference/resources/chat/subresources/completions/methods/create/) [Anthropic streaming](https://platform.claude.com/docs/en/build-with-claude/streaming) [Gemini generation API](https://aistudio.google.com/api-reference/generate-content) [SSE framing standard](https://html.spec.whatwg.org/multipage/server-sent-events.html#parsing-an-event-stream)

## Serving cache contract

The serving cache uses a versioned SHA-256 key over the authenticated principal,
the resolved provider and model, deployment endpoint/type/revision, delivery
protocol, effective guardrail settings, ordered normalized messages, and effective
generation parameters. Optional generation fields with null values are omitted
from the upstream request. Explicit OpenAI null temperature and output limits
select the same defaults as omission. Structured schemas preserve property order.
Unsupported request options fail explicitly. Model aliases whose remote revision
changes without notice are bounded by retention. Set the provider model revision
and change it on every operator-controlled deployment update. Credentials on
the same provider entry must address interchangeable deployments.

Cacheable requests use text chat without tools or tool history. Requests with
secret or PII mappings, disabled secret inspection, user metadata, streams,
hedging, replay or explicit cache bypass skip reads and writes. Cache control
honors X-No-Cache, no-cache, no-store and conservatively bypasses max-age
directives. An only-if-cached miss returns 504 without calling a provider. The actual successful provider and model must match the cache plan.
Administrator warming is exact-only and uses the same principal, policy and
effective request defaults. Cache hits have fresh gateway IDs and zero provider
usage in operational metrics.

Each worker retains up to 1,024 entries and 64 KiB of serialized response per
entry. Expiry uses monotonic time. Lookups prune expired entries and writes
evict the oldest insertion, atomically replacing a previous entry with the same
key. Entries are process-local. Concurrent misses can each execute and incur
their own billed attempts. A cancelled storage operation can leave a completed
eligible entry if its worker had already begun. Shutdown drains those workers
and then closes the cache. Serving responses and vectors stay in memory.

Semantic reuse requires an explicit provider/model allowlist, zero temperature,
no generation overrides, and a supported single-turn wording pair. The initial
contract covers two exact English capital-city question forms with an identical
case-sensitive entity. Every differing entity, qualification, number, negation,
additional instruction or turn is ineligible for that semantic scope. Cosine
similarity is an additional gate inside this scope. Each search considers up
to 64 unexpired candidates with the same embedding contract. The fixed contract
identifies the SHA-256-verified BGE ONNX revision, 384 dimensions, L2
normalization, little-endian float32 and schema version. Invalid vectors or
inference failure degrade cache reuse to exact matches. The embeddings endpoint
returns an unavailable response when that contract cannot be satisfied.

## Evaluation records

Evaluation is an offline interface. An evaluation run supplies an opaque sample
ID, versioned dataset and configuration, scorer and rubric versions, and
resolved model names and revisions. Judge-based runs also identify the judge.
Input and response text come from an authorized dataset and are held by the
scorer. The result store accepts only versioned metadata and outcome codes.

Exact match gives 1 for identical nonempty strings and 0 for a verified
mismatch. Judge scores are ordinal preferences from 1 to 10, with 7 as a
legacy reporting threshold. Judge output must be one normally terminated text
completion containing either a JSON object with an integer score or an explicit
abstention. Malformed or interrupted output is invalid. Execution faults,
cancellation and deadline expiration are separate outcomes. Only a valid
result has a score. Judge summaries use valid judgments as their denominator
and report coverage separately. They measure judge preference. Statistical
uncertainty and calibration require held-out data.

The export lists every outcome by insertion ID, with a high-water mark and
cursor for stable pagination. Repeating the same sample and run is idempotent
and conflicting results are rejected. The store caps capacity at 100,000
records and rejects further new records explicitly. Historical shadow rows
remain available for migration review and are reported as unverified counts.
They lack reliable provenance and do not supply training labels.

## Runtime measurements

The authenticated Prometheus endpoint exposes fixed-label per-process stage
histograms and event counters. Admission starts before body parsing and
authentication and ends at the serving handler or rejection. Request admission
rejects when full. The queue stage measures time between executor submission
and worker dispatch. Routing observations measure planning invocations, while
cache lookup includes worker wait and candidate scoring. Transport attempts
start after accounting admission. Additional attempts count retries, failover
and hedge launches together, with a separate hedge-trigger counter. Reservation
and settlement timings cover the corresponding SQLite work.

Upstream TTFT starts when stream collection begins and ends on the first
observed upstream token. Client TTFT measures when a validated content event
becomes available for delivery. Completion measures ASGI request duration.
These clocks are monotonic. Metric dimensions contain no request, principal,
provider credential, prompt or response values. The new histograms and counters
reset with the process. Existing SQLite summaries describe retained telemetry.
The durable attempt ledger supplies charged spend.

The app retains up to 20,000 recent rows in each best-effort telemetry table and
bounds the in-memory write queue. Queue overflow and write failures are
counted. The separate durable audit and financial tables retain their existing
operator-managed history. Inference does not depend on metric writes. Startup
cancellation and shutdown close transports, stop the telemetry worker, drain
bounded workers and close the cache. An already-started SQLite reservation or
settlement can delay cancellation while its durable outcome is made known.

## Regression coverage

| Invariant | Executable coverage |
| --- | --- |
| An authenticated request owns its dispatch, deadline and cache scope. | [Inference lifecycle](../tests/test_inference_runtime.py), [tenant isolation](../tests/test_tenant_privacy.py) |
| Every paid attempt has one durable reservation and a reconciled terminal state or explicitly unknown charge. | [Atomic accounting](../tests/test_atomic_accounting.py) |
| A cache hit preserves effective request semantics and uses a compatible vector space. | [Cache contract](../tests/test_request_cache_contract.py), [pinned embeddings](../tests/test_embeddings.py) |
| An interrupted response cannot masquerade as a completed stream or a valid judgment. | [Provider contracts](../tests/test_provider_contracts.py), [evaluation integrity](../tests/test_evaluation_integrity.py) |
| Telemetry failures are bounded and visible. Shutdown owns cancellation and closes resources. | [Runtime observability](../tests/test_runtime_observability.py), [inference lifecycle](../tests/test_inference_runtime.py) |
