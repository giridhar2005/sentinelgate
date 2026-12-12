# Phase X-R performance verification

The [X.5 closure matrix](PHASE_X5_PERFORMANCE_CLOSURE.md) is the source for unresolved transport ingress, SQLite writer admission, semantic-hit and short-miss tails, old Phase 3D boundaries, and worker scheduling. The 6D large-body lifetime correction is already verified. Existing gateway traces already report worker and database stages, provider attempts, throughput, tails, CPU, memory and errors. Avoid comparing unpaired percentiles or re-running unchanged sustained measurements. Phase 6E is out of scope.

## New targeted comparison

The prior single-flight comparison mixed revision and treatment. Here both arms use the current `SemanticCache` and keep its vector memo. Set the in-flight identity capacity to zero in the control process scope to isolate coordination. Each pair shares the exact same shuffled request waves. Every wave contains fresh identities with a predeclared number of identical pairs and there is a distinct warmup identity range. Use fixed synthetic 1 ms encoders, 4 and 16 worker threads, 16 waves per trial, seeds 34631 and 62983, and five alternating-order repetitions per seed. Report the two arms, paired median deltas, p50/p95/p99, measured wave-arrival skew, throughput, CPU, RSS, encoder calls and errors. No network or SQLite transaction is on this microbenchmark's timed path. Do not extrapolate from its arrival distribution to live traffic.

## Results and disposition

Ran `HF_HUB_OFFLINE=1 OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 .venv/bin/python -m benchmarks.cache_coordination_crossover --commit 0993eef --output /private/tmp/sg-xr-evidence/cache-coordination.json` using the full registration commit ID. Verified 70 pairs and all denominators, zero errors and zero provider attempts. The [paired artifact](artifacts/phase-xr/cache-coordination.json.gz) has SHA-256 `8adeaff8126979fb460c19975b213cec9635cb1f6cc4f31e4be06e996d57f515`. The following medians compare enabled coordination to the zero-capacity control, with the vector memo present in both arms.

| Workers | Duplicate pairs per wave | Encoder calls, control → enabled | Paired p95 delta | Paired throughput delta | Paired CPU-time delta |
|---:|---:|---:|---:|---:|---:|
| 4 | 0 | 64 → 64 | +0.045 ms | +0.15% | −1.16% |
| 4 | 1 | 64 → 48 | −0.092 ms | +3.22% | −8.36% |
| 4 | 2 | 64 → 32 | −0.245 ms | +12.86% | −24.58% |
| 16 | 0 | 256 → 256 | −0.104 ms | +3.83% | −3.07% |
| 16 | 1 | 256 → 240 | −0.052 ms | +3.08% | −4.82% |
| 16 | 4 | 256 → 192 | −0.080 ms | +7.78% | −10.65% |
| 16 | 8 | 256 → 128 | −0.502 ms | +21.24% | −22.41% |

Peak process RSS was 80,445,440 bytes and is a process high-water reading. Arrival skew and latency distributions remain in the per-arm records. The old unique-identity regression remains archived. This separate synchronized-wave experiment does not reproduce a material unique-identity penalty and confirms fewer encoder calls under injected overlap within its synthetic boundary. No runtime optimization was accepted. Keep the paired gateway traces as the evidence for ingress, scheduling and SQLite; there is no new production latency, throughput, or cost claim.
