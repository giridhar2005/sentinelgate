# Frozen signed-ridge observation in the gateway

The gateway supports two settings, `disabled` and `observation_only`.
Omitting the section keeps observation disabled. Independent scoring
remains blocked under the [frozen protocol](FRESH_PAIRED_EVALUATION.md).
The experiment cannot select a provider, make a second upstream call,
change accounting, or alter the response.

## Configuration and ownership

Use the repository's checksummed frozen candidate from an
operator-controlled local path. Supply read-only access to a regular
file. The loader enforces an 8 KiB bound and authorizes only the exact
candidate digest, then checks the ridge schema, feature schema,
one cutoff, 12 means, 12 positive scales, 13 finite coefficients and
finite cutoff parameters. The artifact uses binary64 arithmetic.
Corrupt or missing artifacts and invalid observer configuration generate
fixed diagnostic counters and leave the deterministic gateway available.

```yaml
routing_observation:
  mode: observation_only
  artifact_path: /run/sentinelgate/candidate.json
  artifact_sha256: 525f35c459993d72c3607007cf79be1675b07abcb054c2f0750e79a9dde4c621
```

The application owns the observer for its lifespan. One dedicated
worker takes at most one in-flight job, with no waiting backlog.
The request never awaits its output. A 2 ms monotonic deadline
discards late recommendations. Threads cannot forcibly interrupt a
running Python operation. The input character cap and fixed width
bound the work, and shutdown drains the worker. Submission failure
stops further observation until restart.

Only authenticated administrators can opt in per request via
`X-SentinelGate-Observation: mcq-en-v1` on OpenAI-style `auto` chat
at temperature zero. The observer receives one user string shaped
as a canonical multiple-choice prompt, with choices in consecutive
`A. answer`, `B. answer` form. Scores use 2–10 choices and at most
4,096 input characters. The gateway skips tenant and demo traffic,
unsupported formats, protected or scrubbed material, tool calls,
hedging, options, system prompts, `no-store` requests and cases without
the configured inbound protections. It submits after the ordinary
provider succeeds or after the first validated streaming frame.
Cache hits, authorization failures and budget rejections never reach
the observer. The feature input itself is pre-decision request data.

Only aggregate metrics enter the existing admin-only metrics endpoint.
The fixed event names report availability and candidate version,
busy/deadline/unsupported/error reasons, and comparisons to the
deterministic complexity class. Recommendation probability on a tie is
recorded as a tie count. Agreement describes the binary research
comparison with the deterministic complexity class. It does not
establish equality of deployed model identities, correctness or savings.
The observation job retains a bounded string only in memory for its
own work. It records no prompt, tenant, response, credential or
per-request join key.

## Training-serving contract

For the ordered feature vector $x$, the frozen normalized features
are $z_j=(x_j-\mu_j)/s_j$. The signed benefit estimate is
$\operatorname{clip}_{[-1,1]}(b+z^T\beta)$. The published ridge
normalization does not clip individual coordinates. Inference uses the
same 12-element binary64 arithmetic, one dot product, and a fixed
threshold. At exact equality the artifact preserves the archived
strong recommendation probability of approximately 0.7473433.

The research feature source is itself covered by the frozen confirmation
contract. The serving snapshot keeps those definitions available to the
wheel without packaging research training code. AST parity tests verify
identical engineered definitions. Property-based fixtures compare exact
feature values, scores within an absolute tolerance of 2e-15 for the
bounded examples, and equal cutoff decisions. Independent scalar
calculation and threaded tests cover array immutability and numerical
behavior. The canonical prompt parser is the intentional narrower
serving eligibility boundary. No new calibration or threshold fit occurs.

## Offline demonstration and benchmark

This command uses synthetic prompts, one loopback HTTP upstream fixture,
and the cached offline BGE snapshot already used by the gateway test
environment. It runs the same request shapes in both modes, with three
workloads and fixed-seed shuffled cell order. Run each mode in a fresh
process. Compare both orders to expose host drift.

```bash
export HF_HUB_OFFLINE=1 FASTEMBED_CACHE_PATH="$verified_bge_cache"
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1
for mode in disabled observation_only; do
  uv run --locked --no-sync python -m benchmarks.observation_gateway \
    --mode "$mode" --output "$mode.json.gz" --commit "$(git rev-parse HEAD)" \
    --seed 20261230 --samples 80 --sustained 240 --trials 2 --concurrency 1 4 16 32
done
```

The reports include exact request p50/p95/p99 and cold requests,
throughput, process CPU and peak RSS, event-loop lag, queue samples,
stream TTFT, accounting histograms, upstream attempts, and observer
stage histograms including a 2 ms bucket. Gateway request latency
includes authentication and policy enforcement. Those two durations
are not separately instrumented. The isolated CPU benchmark separates
queueing, validated feature extraction, prediction, and cutoff
decisions at 1, 4, and 16 workers. Kernel microbenchmarks and loopback
gateway runs answer different questions.

The full-gateway comparison reports noisy cell results separately
from per-observation latency. Busy drops are reported against all
offered work, rather than folded into completed percentiles. This
small synthetic workload does not qualify an exact release image
under representative live provider load. The observation-only path
is suitable for authorized offline engineering work. The independent
validation and release latency gates still govern promotion.

## Measured results

The final local comparison exercised the 4,096-character observer cap at
`e8cb0d2`. Each arm completed 704 warm gateway requests with 704 upstream
attempts and zero errors across 1, 4, 16 and 32 concurrent requests.
The enabled arm issued 670 recommendations, dropped 32 when busy, and
discarded two at the deadline. Of 672 timed executions, 654 finished
within 0.5 ms, 668 within 1 ms, and 670 within 2 ms. The histogram
therefore places the overall p95 at or below 0.5 ms for attempted
observations. Each of the twelve final warm cells also cleared the
2 ms observation p95 budget, with at least 38 of 39 attempts within
budget in the lowest-coverage timing cell. The final overall recommendation
coverage was 95.2% on this fixture. [Raw timing and checksums](../../benchmarks/artifacts/phase4dr/)

| 16 concurrent requests | Disabled p50 / p95 / p99 (ms) | Observation only p50 / p95 / p99 (ms) |
| --- | ---: | ---: |
| Chat | 46.36 / 119.48 / 153.09 | 41.53 / 122.57 / 192.92 |
| Streaming | 57.85 / 119.01 / 128.12 | 72.02 / 108.04 / 114.06 |
| Sustained | 54.47 / 99.86 / 155.83 | 34.32 / 176.72 / 379.04 |

At 16 concurrent requests, the final enabled cells achieved 167–216
requests/s and used 77–113% process CPU, where 100% is roughly one
logical core. Whole-process peak RSS was 316.0 MiB disabled and
317.0 MiB enabled, including gateway, mocked upstream, cache initialization
and the workload driver. Cold startup measured 307 and 398 ms and
cold request latency measured 25.41 and 27.99 ms, respectively.
These are separate processes and single startup samples. Earlier
crossed-order repetitions varied substantially, with both improvements
and regressions in gateway tails. The experiment does not isolate a
stable causal gateway p95 delta. The archived reports include queue,
upstream and accounting measurements to inspect those tails.

The 1,598-byte artifact initialized in 0.531 ms in the final isolated
profile. The first short-prompt decision took 0.156 ms. Warm complete
scoring p95 was 0.043 ms serial and 0.693 ms at 16 workers. The
16-worker p99 reached 4.373 ms, while the scorer itself took less
than 0.01 ms at p95. Worker scheduling and prompt feature extraction
dominate the short-prompt inference path. In the serial length sweep,
the 4,096-character p95 was 0.515 ms, while 16,384 characters
reached 1.897 ms. That leaves little headroom for scheduling, so
the gateway observer skips prompts above 4,096 characters. The
archived feature contract and candidate remain intact.

The artifacts labeled `a` and `b` are the larger crossed-order
engineering runs, with the earlier observation cap. Files labeled
`final` are the exact final implementation with 40 chat or streaming
requests and 96 sustained requests per cell, one trial per workload
and concurrency. No live provider performance was measured. Phase 5
cache research can use its own data and security gates, independently
of learned-router promotion.
