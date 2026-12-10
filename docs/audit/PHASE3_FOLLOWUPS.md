# Phase 3 follow-ups during Phase 4

| Item | Evidence | Status |
| --- | --- | --- |
| Exact-hit latency | Median trial p95 increased from 44.90 ms to 73.41 ms at concurrency 10. | Open. Recheck the exact path with the paired harness before assessing serving overhead. |
| Streaming latency | Median trial p95 increased from 74.68 ms to 100.94 ms at concurrency 10. Client TTFT p95 increased from 68.28 ms to 94.20 ms. | Open. Track both delivery and completion latency. |
| Admission overload | All observed errors were HTTP 503 at concurrency 100 with an admission limit of 64. The candidate's 96 recovery probes succeeded. | Known operating limit. Preserve the overload contract and count rejections in future trials. |
| Python 3.13 SQLite warnings | Allocation tracing found test transactions whose context managers committed without closing their connections. Cache schema initialization also left a connection without an owner if initialization raised. | Targeted fix verified. The selected 3.13 suite went from 15 SQLite-related warnings to zero. A regression forces schema initialization failure and verifies closure. |
| Linux Docker and container scans | Phase 3 had no available Docker runtime. | Pending. |
| Live provider verification | Phase 3 used loopback fixtures. | Pending. No provider calls authorized for Phase 4 research. |

The [runtime lab](../RUNTIME_LAB.md) contains the raw Phase 3 artifacts and
comparison conditions. The comparisons observed latency changes under a
co-located load generator and gateway. They do not identify a cause.
