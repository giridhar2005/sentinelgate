# Phase 3C and 3D engineering review

The review covered the diff from `0d39f2d` to `c57ddb0`, with selected behavior
compared to hardening `631b1b3`. It was a separate self-review pass over the
implementation and its evidence.

| Reviewed surface | Finding and resolution |
| --- | --- |
| Cache identity and authorization | Serving and warm paths use the authenticated principal, effective planned deployment, configuration, policy and normalized generation request. The old cache abstraction still allowed disk storage and comparison across unverified vectors. Its compatibility methods now use the bounded in-memory exact path in a separate namespace. |
| Cache consistency | A provider fallback can succeed under a different model from the plan. Storage requires both provider and model to match the plan. The cache-only directive on an unusable or missing entry terminates before transport. Controlled collision tests cover changed entities, numeric qualifiers, negation and appended instructions. |
| Embedding integrity | The pinned snapshot hashes and vector schema guard the comparison. An offline missing or unusable vector cannot silently become a synthetic embedding. The model-dependent test confirms a paraphrase hit through HTTP request handling. |
| Resource ownership | Several `sqlite3.Connection` transaction contexts left connections open. Added explicit closure around key, spend, tier and report transactions. Cancellation during startup now cleans up application-owned resources. A worker keeps its capacity until its operation finishes. |
| Accounting | Reservations precede transport and settlement remains idempotent. Cancellation waits for the protected settlement. A cache lookup failure can take the normal reserved upstream path. An insert failure leaves the attempt's settlement intact. |
| Evaluation | The old judge behavior treated missing scores as acceptable and selected high scores on export. The new path persists every terminal outcome and its provenance. Invalid, aborted and abstained evaluations carry no score. |
| Observability | Fixed-label histograms depend on monotonic time. Recent telemetry write failure and queue saturation are counted. The financial total comes from durable attempt charges. No new runtime dependencies were needed. |
| Scientific claims | The legacy benchmark measured exact hits despite the former semantic heading. Exact and semantic workloads now have separate path evidence and include failed requests in accounting. |

Operational limits remain. Semantic cache validation covers a small, reviewed
template family and one pinned paraphrase workload. The initial learned-router
ADR defines offline data and promotion gates. Live transport behavior and
Linux container security depend on separate verification. Where upstream
usage is unavailable, charged estimates still need invoice reconciliation.
