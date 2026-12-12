# Phase 6F competitive performance and qualification

## 6F.1 competitor architecture

The [source receipt](../../benchmarks/artifacts/phase6f/competitor-sources.json) records exact release refs, peeled commit IDs, license URLs and license hashes checked December 12, 2026. Git smart-HTTP supplied the refs after the anonymous REST API exceeded its rate limit. License applies to the reviewed source component. LiteLLM has a separately licensed Enterprise directory.

| Component and reviewed release | Architecture, routing and developer experience | Cache, security, financial controls and observability |
|---|---|---|
| SentinelGate `26284c9` · MIT | Single Python ASGI worker with OpenAI/Anthropic compatibility, config-file provider adapters, deterministic heuristic routing, bounded workers, admin dashboard and local SQLite. | Principal-scoped exact reuse and narrowly eligible BGE diagnostics, default-deny roles, request/tool safeguards, transactional provider-attempt budgets, virtual-key quotas and privacy-minimal OTLP. SQLite's writer and the single process limit scaling. [Runtime contract](../INFERENCE_RUNTIME.md) |
| LiteLLM `v1.113.3` · MIT core | Python SDK and ASGI gateway, broad provider adapters, OpenAI-compatible API, load balancing, fallback and Kubernetes-oriented deployment. DB-backed administration can add PostgreSQL and Redis dependencies. | Configurable response caching and routing metrics. Exact feature scope depends on deployment and license. Standalone master-key proxy serves the candidate comparison. Managed virtual keys and spend tracking use PostgreSQL. [Pinned source](https://github.com/BerriAI/litellm/tree/a6bac0cd02848d38d8f936271e6a6aa2810706ff) · [Official quickstart](https://docs.litellm.ai/docs/proxy/docker_quick_start) |
| Portkey OSS `v1.15.2` · MIT | TypeScript fetch-oriented provider gateway with normalized client API, retry, fallback and conditional routing. Node/Docker self-hosting. | Repository distinguishes simple response caching from hosted or enterprise semantic caching, virtual-key administration, advanced observability and access controls. BYOK/provider credentials and a trusted ingress key are separate boundaries. [Pinned README](https://github.com/Portkey-AI/gateway/blob/ca7712947ec8c0887803990b746740d36011c697/README.md) |
| TensorZero `2026.6.0` · Apache-2.0 | Rust gateway and clients with provider and model configuration, function variants and experimentation. Separate UI, observability and evaluation workflows add deployment services when enabled. | Inference requests, variants and feedback support analytics and evaluation. ClickHouse is a documented observability backend. The source review did not establish equivalence with the local hard-budget or caller policy. [Pinned README](https://github.com/tensorzero/tensorzero/blob/62eb8f63e8ec62018d70420dbf1a8c5d1c026315/README.md) |
| GPTCache `0.1.44` · MIT | Python semantic cache library with embedders, evaluators, storage adapters and client-framework integrations. | Cache lookup and score operate at the library boundary. Host application owns tenant eligibility, provider transport, quota and billing. Similarity establishes a retrieval candidate. The validity of one specific response still needs its own evidence. [Pinned README](https://github.com/zilliztech/GPTCache/blob/bae7ffeef774e762d9d4e60fce70be00011188a6/README.md) · [Documentation](https://gptcache.readthedocs.io/en/latest/) |
| vLLM Router `v0.1.18` and Production Stack pinned HEAD · Apache-2.0 | Worker-facing router with static or Kubernetes discovery. Pinned routing projects document health, load, session/prefix affinity and prefilling/decoding topology. | Prefix/KV routing steers GPU inference to a worker with reusable intermediate state. Model runtime and GPU admission determine economics and tails. These are different deployment boundaries from returning a stored complete answer or policing external spend. [Pinned router](https://github.com/vllm-project/router/tree/c3a2c64cbd5eeeef31c79f681757d6f2262b1d8e) · [Production Stack](https://github.com/vllm-project/production-stack/tree/405a2fa79992754d31f754c31b1eabb7183a540e) |
| SGLang Model Gateway in SGLang `v1.0.0` · Apache-2.0 baseline | HTTP/gRPC inference routing, request scheduling, power-of-two and cache-aware policies, worker health, prefill/decode disaggregation. Broad normalized endpoints at the engine boundary. | Configurable queuing, retries, metrics and circuit breaking. GPU/KV locality and model-worker scheduling differ from response-reuse or hard third-party billing. [Official gateway documentation](https://github.com/sgl-project/sglang/blob/main/docs/docs/advanced_features/sgl_model_gateway.mdx) · [Exact SGLang source](https://github.com/sgl-project/sglang/tree/168f85b3a1d85935da845cef2dd7fdd777329db1) |

SentinelGate's demonstrated differentiation is an operator-owned single-node deployment with authorization, auditable budget holds, offline response-cache diagnostics and bounded shutdown. Multi-replica budget coordination, live-provider metering and broad deployment performance remain unqualified. The common benchmark lane is a single authenticated OpenAI-compatible proxy and fixed loopback upstream. Advanced features and deployment differences are reported separately. There is no valid cross-engine GPU overhead ranking in this environment.

## 6F.2 matched local proxy benchmark

Compare SentinelGate and official LiteLLM 1.113.3 in separate one-worker processes, plus a direct local upstream lane. Freeze the 6 paired trials and reversed Latin-square ordering, four concurrency levels (1/4/16/32), short and SSE workloads, 16 independent warmup requests and 120 measured requests per cell. Both gateway arms use one static bearer credential and reject a request without it. The same loopback HTTP client, provider fixture with 4 ms base delay, fixed model, fixture response bytes, connection cap, request IDs and tolerant full-response/SSE verification apply to all arms. Timings cover scheduling, HTTP and full response consumption. A child process gets a sanitized environment and OS loopback egress. Legacy retries, response caching and remote catalog requests are disabled in this matched lane. Record per-cell latency and goodput, sample RSS, and measure child CPU from launch through shutdown. Probe one slow upstream window and one outage/recovery path for each gateway.

The standalone LiteLLM proxy uses no PostgreSQL or Redis and has no configured per-tenant spend ledger in this run. SentinelGate retains its built-in request redaction, authorization, durable accounting and response validation. SentinelGate initializes its shared ONNX cache model, which the bypass workload never calls. LiteLLM's SSE can forward tokens during upstream generation, while SentinelGate validates the complete upstream stream before releasing it. These differences matter for CPU, memory, startup and TTFT. Portkey OSS source/package were verified and kept out of timings because a comparable standalone ingress-authentication configuration was not established. TensorZero, GPTCache and the serving routers remain architectural comparisons.

The tested PyPI macOS arm64 LiteLLM wheel SHA-256 was `fc2556c3b0cdd523ca39cc841e5a9b96f3c35adef599ebbafde313790d3b2cbc`. The 145-dependency hash-locked comparison environment reported zero known findings from `pip-audit` on the execution date. No competitor package enters the SentinelGate lock. The Portkey npm package matched its published SHA-512 SRI. [LiteLLM package](https://pypi.org/project/litellm/1.113.3/) · [Pinned Portkey entry point](https://github.com/Portkey-AI/gateway/blob/ca7712947ec8c0887803990b746740d36011c697/src/index.ts)

### Measured comparison

The [six paired trials](../../benchmarks/artifacts/phase6f/competitive.json.gz) ran at `9b83846` on the same 8 GiB Apple M2 host. All 17,280 nominal requests completed, including verification of stream termination. These are per-cell medians of six trial statistics. The bracketed intervals below resample **paired trials** 10,000 times with seed 62002 and take the 2.5th and 97.5th percentiles of the median p95 difference. Six trials support descriptive uncertainty. They give limited tail precision.

| Mode / clients | Goodput/s SentinelGate / LiteLLM / direct | p95 ms SentinelGate / LiteLLM | Paired p95 difference ms, SentinelGate minus LiteLLM |
|---|---:|---:|---:|
| JSON / 1 | 95 / 82 / 113 | 11.2 / 13.5 | −2.5 [−3.9, −1.5] |
| JSON / 4 | 258 / 137 / 639 | 25.8 / 34.2 | −10.1 [−22.8, −5.0] |
| JSON / 16 | 293 / 151 / 688 | 140.8 / 123.6 | +17.1 [−39.7, +62.7] |
| JSON / 32 | 302 / 143 / 457 | 217.9 / 334.8 | −90.4 [−210.2, −38.5] |
| SSE / 1 | 65 / 65 / 72 | 16.0 / 16.2 | −0.6 [−1.2, +2.6] |
| SSE / 4 | 221 / 121 / 429 | 23.6 / 38.3 | −15.4 [−26.2, −10.9] |
| SSE / 16 | 261 / 126 / 889 | 141.4 / 152.4 | −2.8 [−22.2, +19.0] |
| SSE / 32 | 222 / 123 / 500 | 349.3 / 325.7 | +11.9 [−49.2, +81.6] |

Direct-upstream paired median p50 overhead at c16 was 10.9/86.6 ms for JSON and 19.3/108.5 ms for SSE. This is a descriptive between-window difference. At c16, SentinelGate's JSON p99 was 229.7 ms against 136.9 ms and its SSE TTFT p95 was 140.1 ms against 115.0 ms. At c32 its SSE p99 was 481.2 ms against 339.3 ms. The higher measured goodput did not consistently produce lower tails. Median startup was 840/4,256 ms, live RSS 311/431 MiB and child-lifetime CPU 63.8/80.9% of one core. The two 75 ms slow-provider cells completed all 64 responses. Both outage probes returned eight 503s. The first successful post-outage probe was 30.48 s for SentinelGate and 0.013 s for LiteLLM. SentinelGate's registered circuit cooldown drove the recovery lag and limits traffic during a real outage. The LiteLLM standalone fixture recovered without that pause. Production overload guarantees and persistent metering differ and remain outside the cross-product claims.

```sh
uv venv --offline --python 3.12.16 /tmp/litellm-phase6f
gzip -dc benchmarks/artifacts/phase6f/litellm-requirements.txt.gz > /tmp/phase6f-litellm.txt
uv pip sync --require-hashes --only-binary :all: --python /tmp/litellm-phase6f/bin/python /tmp/phase6f-litellm.txt
mkdir -p /tmp/phase6f-competitive
# Export the verified FASTEMBED_CACHE_PATH and use the loopback sandbox from 6E.4.
python -m benchmarks.gateway_competitive --litellm /tmp/litellm-phase6f/bin/litellm \
  --scratch /tmp/phase6f-competitive --output /tmp/phase6f-competitive.json.gz
```

## 6F.3 paired runtime regression check

Compare the pre-correction production source at `02d3983` with the full corrected production source, using the same qualification harness and telemetry opt-out in both. Use exact-only, short-miss and mixed cells at c4 and c16, with 160, 160 and 280 measured requests per cell, respectively. Use seeds 65537, 65543 and 65551 and reverse arm and cell order for the middle pair. Each arm starts fresh, primes the same reusable cache keys, and generates 40 independent warmup misses per cell. Capture pinned model behavior, query and encoder counts, attempted and settled provider work, complete responses, goodput and latency. Require decision and billing parity on these nominal paths. Escalate a consistent 20% or greater p95 regression for causal follow-up. Three trial pairs give descriptive sensitivity. Historical profile percentiles have different boundaries.

Check the historical decision paths against the measurements. The earlier single-flight crossover isolates a duplicate-rate trade-off. The SQLite writer gate reflects transactional durability, and exact-hit pre-ingress delay shares the client, event-loop and operating-system boundary. Streaming waits for full validation. Canonicalization and large-body lifetime experiments already excluded speculative changes. These outcomes motivate the exact-scope comparison without modifying those paths.

The [three paired comparisons](../../benchmarks/artifacts/phase6f/) verify identical request trace hashes, full responses, cache classifications, encoder counts, provider attempts and ledger totals. Median p95 and goodput are medians of three separate trial statistics.

| Cell | p95 ms before → current | Goodput/s before → current | p95 paired range |
|---|---:|---:|---:|
| Exact c4 | 20.6 → 25.5 | 385 → 448 | +12.1% to +27.5% |
| Exact c16 | 114.0 → 83.4 | 406 → 421 | −26.8% to −5.3% |
| Short c4 | 39.7 → 34.3 | 218 → 208 | −14.2% to +23.7% |
| Short c16 | 214.2 → 222.6 | 222 → 200 | +1.0% to +18.2% |
| Mixed c4 | 128.1 → 126.7 | 150 → 158 | −5.3% to −1.0% |
| Mixed c16 | 391.5 → 315.3 | 148 → 155 | −23.3% to −1.2% |

The exact c4 and short c16 tail directions are unfavorable in all three pairs. Exact c4 crossed 20% in two pairs and retained higher median goodput. Its p95 cache-stage bucket did not rise, loop lag decreased, and peak sampled queue depth remained one. Short c16 reservation buckets improved while two settlement buckets worsened. The measurements do not uniquely attribute either regression to a component. Preserve both as open performance risks and retain the demonstrated overload and lifecycle gains. Rejected changes include removing expiry cleanup, adding profiling-driven worker capacity without a load contract, weakening stream validation and changing SQLite writer isolation. The same-source measurements did not justify changing canonicalization, the 6D body release or the prior single-flight policy.

```sh
mkdir -p /tmp/phase6f-before
git archive 02d3983 | tar -x -C /tmp/phase6f-before
# Run in the loopback sandbox from 6E.4 with ORT_DISABLE_TELEMETRY=1 in both arms.
python -m benchmarks.gateway_qualification --mode paired --seed 65537 \
  --baseline-source /tmp/phase6f-before --output /tmp/phase6f-before-65537.json.gz
python -m benchmarks.gateway_qualification --mode paired --seed 65537 \
  --output /tmp/phase6f-after-65537.json.gz
```

## 6F.4 exact-source qualification registration

The proposed local gates are preregistered here and do not constitute an owner-ratified production SLO. Run the three untouched trace seeds 66103, 66109 and 66137, each on a fresh gateway and database, with the fixed 6E mix and independent warmup. Run 320 normal c4, 320 burst c32, 1,200 paced arrivals at 60/s, and separated slow, failed and budget-denied cells. Repeat the controlled eight-slot and one-worker boundary with the same candidate. Bind measured source hashes to this registration checkpoint. Use macOS arm64 local fixture execution with OS loopback egress, then build and smoke both exact-input Linux images through the verification matrix.

- Normal, burst, sustained and slow cells require complete 200 responses for every offered identity. The fixed-rate cohort requires zero generator drops, goodput at least 58/s, p95 at most 250 ms, p99 at most 500 ms and process high-water RSS at most 600 MiB.
- Failed-provider cells require 503 for all 48 offers, at most 32 transport attempts per trial and terminal ledger entries. Budget-denied cells require 429 for all 48 offers and zero upstream attempts.
- Admission recovery must return complete results after the held gate releases, with expected pre-dispatch rejections and aligned transport and ledger counts. Under deliberate one-slot worker contention, every completed provider request must return a fully validated response, settle once and preserve its authentication audit.
- Reuse classification remains tied to the fixed identity trace and model policy. No learned-outcome score or deployment action is in scope. Production qualification also needs owner-ratified targets, a clean image gate, native supported runner evidence and a representative deployment environment.

```sh
# With the model and loopback sandbox as in 6E.4, use this exact registration source.
python -m benchmarks.gateway_qualification --mode holdout --seed 66103 --output /tmp/phase6f-holdout-66103.json.gz
```

### Exact-source local decisions

All registered local gates passed at `a946684`. The three independently generated windows completed 3,600/3,600 paced offers with no drops or errors. Goodput was 59.68–60.03/s, p95 121.92–126.31 ms and p99 155.37–172.66 ms. Observed process high-water RSS was 315.9–320.8 MiB. Each normal c4 and burst c32 window completed 320/320. Burst p99 rose to 932–1,219 ms. This passed the registered completion criterion and records a qualification limit for latency-sensitive burst traffic.

Each of the three slow cells completed 48/48 with p95 156–274 ms. The three outage cells returned 48/48 expected 503s, using 15–17 total upstream attempts each. The three exhausted-budget cells returned 48/48 expected 429s and made zero upstream attempts. Every attempted fixture request had a terminal ledger disposition. The controlled eight-slot repeat rejected all 24 forced excess requests before dispatch, and the first recovered response took 15.74 ms. The separate one-worker cell completed 96/96, preserved 96 audits and settled exactly 96 attempts. All measured arms use synthetic fixtures and exact source-hashed model-serving inputs. [Raw holdout and overload windows](../../benchmarks/artifacts/phase6f/)

**Local qualification PASS. Production qualification remains blocked.** The next decision uses restricted Linux smoke, full source and lock checks, and the existing default-deny image security gate.
