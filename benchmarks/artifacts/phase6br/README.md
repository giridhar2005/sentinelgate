# Phase 6B raw profiles

These compressed JSON files are local synthetic/mock gateway measurements for
Phase 6B. They contain no real prompts, responses, tenant identifiers, or
provider credentials. All upstream responses were local fixtures.

- `phase6b-final-trace-*`: final correlated tracing overhead arms, counterbalanced
  over seeds 63061 and 63062.
- `phase6b-final-unique-*`: corrected cache-class labeling on the existing
  finite-country `semantic_unique` workload. The workload itself is cyclic and
  must not be interpreted as unique-key traffic.
- `phase6b-workers*-s*.json.gz`: two-seed worker-count matrix from the earlier
  trace revision; compare pool settings only within these profiles.
- `phase6b-root-*`: request-correlated loopback and direct ASGI boundary probes.
- `phase6b-classification-*`: deterministic exact/semantic classification
  fixtures across concurrency levels.

All files exercise gateway source revision `4369c5e` with the locked project
environment and pinned BGE ONNX snapshot; the correlated harness implementation
is captured in commit `3b5404d`. The snapshot was verified against
`sentinelgate/services/embedding_contract.py`. Benchmark configuration,
hardware, runtime and limitations are in
[`PHASE6B_CONCURRENCY.md`](../../../docs/research/PHASE6B_CONCURRENCY.md).

Verify this directory from the repository root:

```sh
shasum -a 256 --check benchmarks/artifacts/phase6br/SHA256SUMS
```
