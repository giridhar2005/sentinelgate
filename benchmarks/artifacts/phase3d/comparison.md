# Runtime benchmark comparison

Phase 3B baseline `0d39f2df792425445b69f3911ba9ab0f8cab7eb4` and candidate `c57ddb0ae2f7872cc76ee8c69bb601ddd7fe75d3`.
Both ran on Mac14,2 with Python 3.12.16 and macOS-27.2-arm64-arm-64bit.
The gateway, driver and simulated upstream share one process and event loop. CPU and RSS cover the entire process. RSS is its cumulative high-water mark.
Every request, including errors and timeouts, contributes to latency and throughput. Each cell shows the median across repetitions.

| Workload | Concurrency | Before p95 (ms) | After p95 (ms) | Before errors | After errors |
| --- | ---: | ---: | ---: | ---: | ---: |
| direct_mock | 1 | 11.02 | 10.85 | 0.0% | 0.0% |
| direct_mock | 10 | 20.48 | 22.97 | 0.0% | 0.0% |
| direct_mock | 50 | 373.19 | 320.27 | 0.0% | 0.0% |
| direct_mock | 100 | 1877.82 | 1981.30 | 0.0% | 0.0% |
| proxy_miss | 1 | 12.64 | 14.55 | 0.0% | 0.0% |
| proxy_miss | 10 | 119.37 | 104.23 | 0.0% | 0.0% |
| proxy_miss | 50 | 924.06 | 825.48 | 0.0% | 0.0% |
| proxy_miss | 100 | 2229.35 | 1714.59 | 0.0% | 10.0% |
| exact_hit | 1 | 5.62 | 5.49 | 0.0% | 0.0% |
| exact_hit | 10 | 44.90 | 73.41 | 0.0% | 0.0% |
| exact_hit | 50 | 1056.31 | 1111.89 | 0.0% | 0.0% |
| exact_hit | 100 | 1246.09 | 1664.66 | 0.0% | 0.0% |
| semantic_hit | 1 | 14.09 | 14.36 | 0.0% | 0.0% |
| semantic_hit | 10 | 147.53 | 65.70 | 0.0% | 0.0% |
| semantic_hit | 50 | 2813.02 | 1675.05 | 0.0% | 0.0% |
| semantic_hit | 100 | 1571.46 | 1367.90 | 20.5% | 0.0% |
| embedding | 1 | 11.97 | 12.59 | 0.0% | 0.0% |
| embedding | 10 | 66.56 | 42.86 | 0.0% | 0.0% |
| embedding | 50 | 1237.84 | 1098.89 | 0.0% | 0.0% |
| embedding | 100 | 1728.24 | 1356.93 | 0.0% | 0.0% |
| streaming | 1 | 18.32 | 16.26 | 0.0% | 0.0% |
| streaming | 10 | 74.68 | 100.94 | 0.0% | 0.0% |
| streaming | 50 | 644.49 | 546.74 | 0.0% | 0.0% |
| streaming | 100 | 1373.24 | 1649.58 | 14.0% | 14.5% |
| admission | 1 | 11.91 | 8.60 | 0.0% | 0.0% |
| admission | 10 | 68.96 | 83.07 | 0.0% | 0.0% |
| admission | 50 | 970.34 | 622.89 | 0.0% | 0.0% |
| admission | 100 | 1281.43 | 1199.97 | 0.0% | 4.0% |
| failover | 1 | 13.12 | 13.97 | 0.0% | 0.0% |
| failover | 10 | 84.66 | 125.41 | 0.0% | 0.0% |
| failover | 50 | 520.13 | 488.17 | 0.0% | 0.0% |
| failover | 100 | 1588.07 | 1605.43 | 0.0% | 12.5% |
| overload | 1 | 51.24 | 53.23 | 0.0% | 0.0% |
| overload | 10 | 78.71 | 85.20 | 0.0% | 0.0% |
| overload | 50 | 579.32 | 575.46 | 0.0% | 0.0% |
| overload | 100 | 1227.10 | 1453.96 | 11.5% | 5.5% |
| sustained | 1 | 11.75 | 14.43 | 0.0% | 0.0% |
| sustained | 10 | 77.14 | 96.30 | 0.0% | 0.0% |
| sustained | 50 | 923.70 | 741.71 | 0.0% | 0.0% |
| sustained | 100 | 3778.99 | 3698.15 | 0.2% | 0.0% |

Raw artifacts include per-request outcomes, cache classification and TTFT, plus trial CPU, RSS, process event-loop lag, telemetry queue depth and provider attempts.
These local measurements do not represent live model serving. The semantic workload tests a single supported paraphrase and does not estimate wrong-hit risk for other tasks.
