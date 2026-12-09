# SentinelGate v2 roadmap

Baseline: `aafd095ff5838bb174e492c8f3ec54a33c78eb59`. Evidence and measurements are in [the baseline audit](docs/audit/BASELINE_AUDIT.md). Operational progress is in [the handoff](HANDOFF.md).

| Phase | Work | Exit criteria |
| --- | --- | --- |
| 1. Restore a Trustworthy Build | Resolve filelock and support a patched Python matrix. Synchronize package metadata, lock Python and frontend dependencies, pin build inputs, split offline and ONNX tests, and gate releases on artifact verification and vulnerability scans. | Locked installs use the declared interpreter. Scans fail on findings under the release policy. The exact wheel and each architecture's image are smoke-tested and scanned before publication. Report local verification limits separately. |
| 2. Close trust and accounting boundaries | Enforce route scopes, remove predictable credentials, migrate to opaque principals, restrict MCP egress, minimize telemetry content, and add atomic admission and settlement. | Tests prove tenant isolation and role restrictions. Concurrent requests, retries, and disconnects leave reconcilable usage and spend records. |
| 3. Stabilize inference and measure it | Contract-test provider adapters and SSE, establish explicit model capabilities, bound work off the event loop, and ship versioned exact caching. Add stage histograms and a workload harness. | SDK and provider fixtures pass. Sustained tests report error rate, p95/p99, TTFT, throughput, memory, and per-attempt cost for identified commits and workloads. |
| 4. Build an evaluation dataset and learn routing | Use one representative workload and one cheap/strong model pair. Collect paired, de-identified outcomes. Compare always-cheap, always-strong, the rule baseline, and calibrated logistic regression using prompt features and frozen embeddings. Shadow before canary. | Publish cost–quality curves with confidence intervals, worst-slice regressions, abstention rate, overhead, and cost per accepted answer. Gate promotion on an agreed quality floor. [RouteLLM](https://arxiv.org/abs/2406.18665) |
| 5. Learn when semantic reuse is safe | Label equivalent and confusable request pairs. Compare exact-only, fixed cosine, and a calibrated verifier or adaptive threshold. Split by task or template. | Report wrong-hit risk with confidence bounds, hit rate at a fixed error budget, verification latency, and net savings. Enable by task where results justify it. [vCache](https://arxiv.org/abs/2502.03771) |

## Phase 1 checkpoints

1. Preserve the audit and compare the hardening branch.
2. Fix Python support, package metadata, and the vulnerable dependency resolution.
3. Lock frontend dependencies, verify the build and audit, and separate offline and model integration tests.
4. Pin and verify build artifacts, wire blocking CI and release gates, and verify locally where tools are available.

## Phase 2 checkpoints

- **2A · Authentication, authorization and tenant isolation.** Explicit route roles, configured administrator credentials, opaque virtual-key principals, header authentication, scoped reports and exports, and metadata-only persistence. Keep the serving cache bounded and in memory. Upgrade existing SQLite databases without replacing hashed virtual keys or financial history.
- **2B · Egress and accounting.** Enforce MCP destination policy at the connection boundary and add atomic spend admission and settlement across streams, retries, hedges, and disconnects.
