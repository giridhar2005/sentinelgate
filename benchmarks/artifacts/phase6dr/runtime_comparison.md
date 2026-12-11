# Runtime benchmark comparison

Phase 3B baseline `401bbb6` and candidate `phase6d-candidate`.
Both ran on Mac14,2 with Python 3.12.16 and macOS-27.2-arm64-arm-64bit.
The gateway, driver and simulated upstream share one process and event loop. CPU and RSS cover the entire process. RSS is its cumulative high-water mark.
Every request, including errors and timeouts, contributes to latency and throughput. Each cell shows the median across repetitions.

| Workload | Concurrency | Before p95 (ms) | After p95 (ms) | Before errors | After errors |
| --- | ---: | ---: | ---: | ---: | ---: |
| exact_hit | 1 | 3.97 | 3.91 | 0.0% | 0.0% |
| exact_hit | 4 | 16.01 | 12.59 | 0.0% | 0.0% |
| exact_hit | 16 | 67.83 | 61.73 | 0.0% | 0.0% |
| exact_hit | 32 | 76.69 | 77.05 | 0.0% | 0.0% |
| semantic_unique | 1 | 10.83 | 12.02 | 0.0% | 0.0% |
| semantic_unique | 4 | 23.72 | 23.29 | 0.0% | 0.0% |
| semantic_unique | 16 | 85.81 | 101.19 | 0.0% | 0.0% |
| semantic_unique | 32 | 98.42 | 94.07 | 0.0% | 0.0% |
| semantic_mixed | 1 | 13.92 | 14.09 | 0.0% | 0.0% |
| semantic_mixed | 4 | 20.75 | 19.82 | 0.0% | 0.0% |
| semantic_mixed | 16 | 75.54 | 74.25 | 0.0% | 0.0% |
| semantic_mixed | 32 | 56.15 | 68.53 | 0.0% | 0.0% |
| short_miss | 1 | 10.98 | 10.85 | 0.0% | 0.0% |
| short_miss | 4 | 26.09 | 31.34 | 0.0% | 0.0% |
| short_miss | 16 | 94.26 | 103.00 | 0.0% | 0.0% |
| short_miss | 32 | 96.25 | 82.34 | 0.0% | 0.0% |
| long_miss | 1 | 11.87 | 12.08 | 0.0% | 0.0% |
| long_miss | 4 | 32.08 | 25.85 | 0.0% | 0.0% |
| long_miss | 16 | 115.46 | 109.24 | 0.0% | 0.0% |
| long_miss | 32 | 118.45 | 111.51 | 0.0% | 0.0% |
| overload | 1 | 50.66 | 50.32 | 0.0% | 0.0% |
| overload | 4 | 49.54 | 50.36 | 0.0% | 0.0% |
| overload | 16 | 99.09 | 106.48 | 0.0% | 0.0% |
| overload | 32 | 103.05 | 103.55 | 0.0% | 0.0% |
| accounting_unique | 1 | 10.75 | 11.19 | 0.0% | 0.0% |
| accounting_unique | 4 | 25.63 | 22.34 | 0.0% | 0.0% |
| accounting_unique | 16 | 108.10 | 86.61 | 0.0% | 0.0% |
| accounting_unique | 32 | 111.64 | 103.24 | 0.0% | 0.0% |
| accounting_multi_tenant | 1 | 13.10 | 13.14 | 0.0% | 0.0% |
| accounting_multi_tenant | 4 | 39.73 | 36.28 | 0.0% | 0.0% |
| accounting_multi_tenant | 16 | 121.93 | 119.13 | 0.0% | 0.0% |
| accounting_multi_tenant | 32 | 118.67 | 111.73 | 0.0% | 0.0% |
| accounting_failure | 1 | 11.17 | 3.86 | 100.0% | 100.0% |
| accounting_failure | 4 | 26.75 | 29.26 | 100.0% | 100.0% |
| accounting_failure | 16 | 112.99 | 125.05 | 100.0% | 100.0% |
| accounting_failure | 32 | 129.31 | 116.74 | 100.0% | 100.0% |
| accounting_cancel | 1 | 3.83 | 3.88 | 100.0% | 100.0% |
| accounting_cancel | 4 | 28.36 | 19.69 | 100.0% | 100.0% |
| accounting_cancel | 16 | 50.67 | 58.81 | 100.0% | 100.0% |
| accounting_cancel | 32 | 59.52 | 44.58 | 100.0% | 100.0% |
| sustained | 1 | 10.90 | 10.86 | 0.0% | 0.0% |
| sustained | 4 | 25.19 | 23.94 | 0.0% | 0.0% |
| sustained | 16 | 105.60 | 118.55 | 0.0% | 0.0% |
| sustained | 32 | 148.04 | 159.76 | 0.0% | 0.0% |

Raw artifacts include per-request outcomes, cache classification and TTFT, plus trial CPU, RSS, process event-loop lag, telemetry queue depth and provider attempts.
These local measurements do not represent live model serving. The semantic workload tests a single supported paraphrase and does not estimate wrong-hit risk for other tasks.
