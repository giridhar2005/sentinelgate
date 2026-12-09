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
