# Phase 6D paired runtime summary

Median of two trials per workload/concurrency cell. Local mocked gateway, Mac14,2, Python 3.12.16, concurrency 1/4/16/32; this focused table shows c16/c32. It is descriptive, not a statistical significance analysis. Process RSS is cumulative peak RSS.

| Workload | C | p50/p95/p99 ms (base → candidate) | req/s (base → candidate) | CPU % | RSS MB | Provider attempts/request | Error rate |
|---|---:|---:|---:|---:|---:|---:|---:|
| exact_hit | 16 | 45.2/67.8/73.6 → 45.0/61.7/64.7 | 223.0 → 296.4 | 84 → 112 | 341.2 → 336.8 | 0.00 → 0.00 | 0% → 0% |
| exact_hit | 32 | 66.2/76.7/79.2 → 67.5/77.1/81.2 | 230.4 → 228.2 | 103 → 101 | 344.1 → 336.9 | 0.00 → 0.00 | 0% → 0% |
| short_miss | 16 | 63.8/94.3/106.4 → 63.2/103.0/117.0 | 173.4 → 140.8 | 96 → 77 | 340.9 → 336.9 | 1.00 → 1.00 | 0% → 0% |
| short_miss | 32 | 73.6/96.2/117.8 → 68.8/82.3/88.7 | 157.3 → 216.7 | 84 → 108 | 340.7 → 336.6 | 1.00 → 1.00 | 0% → 0% |
| long_miss | 16 | 67.5/115.5/137.6 → 61.1/109.2/112.0 | 144.6 → 174.2 | 85 → 98 | 339.3 → 334.8 | 1.00 → 1.00 | 0% → 0% |
| long_miss | 32 | 82.8/118.4/137.9 → 78.7/111.5/126.2 | 136.4 → 149.8 | 87 → 91 | 344.4 → 336.9 | 1.00 → 1.00 | 0% → 0% |
| semantic_unique | 16 | 61.5/85.8/95.6 → 64.7/101.2/118.9 | 188.2 → 164.7 | 95 → 86 | 341.1 → 336.9 | 1.00 → 1.00 | 0% → 0% |
| semantic_unique | 32 | 75.2/98.4/110.4 → 75.5/94.1/103.3 | 168.0 → 182.9 | 93 → 95 | 343.7 → 336.9 | 1.00 → 1.00 | 0% → 0% |
| semantic_mixed | 16 | 51.1/75.5/81.4 → 48.0/74.2/75.4 | 227.2 → 244.6 | 135 → 157 | 344.8 → 336.9 | 0.07 → 0.07 | 0% → 0% |
| semantic_mixed | 32 | 49.4/56.1/58.3 → 58.3/68.5/72.0 | 305.1 → 259.7 | 124 → 116 | 344.7 → 336.9 | 0.00 → 0.00 | 0% → 0% |
| accounting_multi_tenant | 16 | 69.3/121.9/131.8 → 59.1/119.1/120.1 | 144.3 → 163.6 | 90 → 97 | 340.6 → 336.8 | 1.00 → 1.00 | 0% → 0% |
| accounting_multi_tenant | 32 | 82.6/118.7/139.7 → 84.4/111.7/128.5 | 131.5 → 144.6 | 86 → 96 | 340.9 → 336.9 | 1.00 → 1.00 | 0% → 0% |
| sustained | 16 | 47.0/105.6/122.6 → 47.4/118.5/139.6 | 219.2 → 209.0 | 98 → 98 | 344.1 → 336.9 | 0.75 → 0.75 | 0% → 0% |
| sustained | 32 | 107.8/148.0/166.2 → 114.4/159.8/185.3 | 208.8 → 196.2 | 101 → 98 | 341.3 → 336.8 | 0.75 → 0.75 | 0% → 0% |
| overload | 16 | 86.9/99.1/106.3 → 88.9/106.5/114.1 | 150.1 → 142.8 | 91 → 86 | 340.9 → 336.9 | 1.00 → 1.00 | 0% → 0% |
| overload | 32 | 90.2/103.0/103.7 → 92.5/103.5/110.8 | 185.4 → 171.9 | 109 → 101 | 341.1 → 336.6 | 1.00 → 1.00 | 0% → 0% |

Provider-failure and cancellation workload error rates are intentionally 100%; do not read them as ordinary traffic errors. The full runtime artifact and generated comparison include all measured cells.
