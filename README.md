# SentinelGate

<p align="center">
  <img src="docs/banner.svg" alt="SentinelGate Banner" width="100%">
</p>

<p align="center">
  <a href="https://github.com/giridhar2005/sentinelgate/actions/workflows/ci.yml"><img src="https://github.com/giridhar2005/sentinelgate/actions/workflows/ci.yml/badge.svg" alt="CI Status"></a>
  <a href="https://github.com/giridhar2005/sentinelgate/actions/workflows/codeql.yml"><img src="https://github.com/giridhar2005/sentinelgate/actions/workflows/codeql.yml/badge.svg" alt="CodeQL Status"></a>
  <a href="tests/"><img src="https://img.shields.io/badge/Coverage-87%25-brightgreen.svg?style=flat-square" alt="Test Coverage 87%"></a>
  <a href="https://github.com/giridhar2005/sentinelgate/releases"><img src="https://img.shields.io/github/v/release/giridhar2005/sentinelgate?style=flat-square&color=blue&label=release" alt="Release"></a>
  <a href="https://www.python.org/"><img src="https://img.shields.io/badge/Python-3.11%20%7C%203.12%20%7C%203.13-3776AB.svg?style=flat-square&logo=python&logoColor=white" alt="Python 3.11+"></a>
  <a href="https://fastapi.tiangolo.com/"><img src="https://img.shields.io/badge/FastAPI-0.110+-009688.svg?style=flat-square&logo=fastapi&logoColor=white" alt="FastAPI"></a>
  <a href="https://www.sqlite.org/"><img src="https://img.shields.io/badge/SQLite-WAL_Mode-003B57.svg?style=flat-square&logo=sqlite&logoColor=white" alt="SQLite WAL"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/License-MIT-blue.svg?style=flat-square" alt="MIT License"></a>
  <a href="https://github.com/giridhar2005/sentinelgate/issues"><img src="https://img.shields.io/badge/PRs-welcome-brightgreen.svg?style=flat-square" alt="PRs Welcome"></a>
</p>

---

> **The zero-infrastructure LLM gateway for local agents and single-host platforms.**  
> In-process exact caching with opt-in semantic reuse, deterministic tool AST guardrails, streaming secret redaction, and speculative latency hedging — in a single lightweight Python process with zero external dependencies.

<p align="center">
  <img src="docs/demo.gif" alt="SentinelGate Operational Console & Telemetry Demo" width="100%" style="border-radius: 8px; border: 1px solid #27272A;">
</p>

---

## What is SentinelGate?

SentinelGate is an OpenAI- and Anthropic-compatible reverse proxy and LLM gateway written in Python (FastAPI, SQLite WAL, ONNX runtime). It runs as a **single embedded process with zero external infrastructure dependencies** — no Redis, no PostgreSQL, and no Celery workers.

It provides local exact caching and optional CPU embedding-based reuse, cost- and complexity-aware model routing (`model="auto"`), deterministic agent tool-call inspection, sliding-window streaming credential redaction, and speculative latency hedging.

---

## Why SentinelGate?

Most LLM proxies require heavy distributed infrastructure (Postgres clusters, Redis caches, Docker daemons) just to route requests. SentinelGate takes the opposite approach: **maximum capabilities with zero operational footprint**.

| Capability | SentinelGate | Traditional Distributed Gateways |
| :--- | :--- | :--- |
| **Operational Architecture** | **Single embedded Python process** (`uvicorn`) | Multi-container clusters (Postgres + Redis + Celery) |
| **Semantic Caching** | **In-process CPU ONNX** (`<2ms`, zero egress cost) | External Redis vector store or cloud vector DB |
| **Agent Guardrails** | **Deterministic AST inspection** (`sqlglot` + `shlex`) | Heavy regex filters or slow external LLM judges |
| **Tail Latency** | **Speculative Hedging** (-75% tail latency spikes) | Passive timeouts and retry storms |
| **Secret Protection** | **Sliding-window lookahead** across streaming chunks | Post-hoc logging scrubbers or full buffering |
| **Target Audience** | **Coding agents, single hosts, VMs, embedded edge** | Enterprise multi-team billing and cloud SaaS |

---

## Who is it for?

- 🤖 **Local Agent Developers:** Builders running coding agents (**Cursor, Cline, Claude Code, OpenHands, Continue**) who want local response caching, request observability, and token cost controls on a single machine without maintaining Redis or PostgreSQL containers.
- 🏢 **Small Teams & Internal Platforms:** Engineering teams deploying an internal LLM gateway on a single host or VM that requires a minimal operational footprint and zero external dependencies.
- ⚡ **Embedded & Edge Environments:** Systems requiring an embedded gateway with local vector similarity search running directly on CPU via ONNX models.

---

## Quickstart

### 1. Run the Gateway

You can run SentinelGate directly with Python or via Docker:

#### Option A: Local CLI (Recommended for Development)

```bash
# Clone the repository
git clone https://github.com/giridhar2005/sentinelgate.git && cd sentinelgate

# Install dependencies and CLI
pip install .

# Start the gateway in demo sandbox mode (bound to 127.0.0.1)
sentinelgate --port 8000 --demo
```

Open `http://localhost:8000/dashboard` in your browser to inspect live metrics, traces, and test agent attacks.

#### Option B: Docker

```bash
export SENTINELGATE_ADMIN_TOKEN="$(python3 -c 'import secrets; print(secrets.token_urlsafe(32))')"
docker run -d \
  -e SENTINELGATE_ADMIN_TOKEN \
  -p 8000:8000 \
  -v $(pwd)/config.yaml:/app/config.yaml \
  --name sentinelgate \
  ghcr.io/giridhar2005/sentinelgate:latest
```

---

### 2. Connect Your Client or Agent

SentinelGate is a drop-in replacement for any client expecting OpenAI or Anthropic endpoints.

Set `SENTINELGATE_CLIENT_KEY` to `demo` for the local demo or to a virtual key issued by your administrator. See [authentication and migration](docs/AUTHENTICATION.md) for production setup and dashboard access.

#### 🤖 Cursor, Cline, or Continue.dev
Configure your editor's custom OpenAI provider:
- **Base URL:** `http://localhost:8000/v1`
- **API Key:** `demo` for the loopback demo, or an issued virtual key for a configured gateway.
- **Model:** `auto` (or explicit target models such as `gpt-4o-mini`, `claude-3-5-sonnet`)

#### ⚡ Claude Code CLI
SentinelGate natively supports the Anthropic Messages protocol (`/v1/messages`):
```bash
export ANTHROPIC_BASE_URL="http://localhost:8000/v1"
export ANTHROPIC_API_KEY="$SENTINELGATE_CLIENT_KEY"
claude
```

#### 🐍 Python (OpenAI SDK)
```python
import os
from openai import OpenAI

client = OpenAI(base_url="http://localhost:8000/v1", api_key=os.environ["SENTINELGATE_CLIENT_KEY"])

response = client.chat.completions.create(
    model="auto",
    messages=[{"role": "user", "content": "Explain connection pooling in HTTP clients"}],
)
print(response.choices[0].message.content)
```

#### 🌐 cURL
```bash
curl http://localhost:8000/v1/chat/completions \
  -H "Authorization: Bearer $SENTINELGATE_CLIENT_KEY" \
  -H "Content-Type: application/json" \
  -d '{"model": "auto", "messages": [{"role": "user", "content": "Ping"}]}'
```

*For more client and IDE integrations including Ollama and LM Studio, see [docs/INTEGRATIONS.md](docs/INTEGRATIONS.md).*

---

## Request Execution Pipeline

SentinelGate processes requests through a deterministic, microsecond-latency pipeline before dispatching upstream:

<p align="center">
  <img src="docs/request-flow.svg" alt="SentinelGate Request Lifecycle Flow" width="100%">
</p>

---

## Core Capabilities

### ⚡ In-Process Semantic Caching (<2ms)
Incoming prompts are vectorized using local CPU ONNX (`BAAI/bge-small-en-v1.5`) in `<1.5ms`. The gateway evaluates cosine similarity against memory-mapped SQLite WAL cache entries (`PRAGMA mmap_size=256MB`).
- **Cache Hit:** Returns cache hits with `X-Cache: HIT`, an `X-Cache-Match` classification, and no upstream attempt.
- **Cache Miss:** Passes the request upstream, caches the result asynchronously, and returns with `X-Sentinel-Cache: MISS`.

### 🛡️ Deterministic Tool Firewall
Autonomous agents can be tricked by prompt injection into executing dangerous commands. SentinelGate inspects `tool_calls` payloads on responses with deterministic AST parsers:
- **Shell AST (`shlex`):** Blocks destructive commands (`rm -rf`, `:(){ :|:& };:`, piping curl to bash/sh).
- **SQL AST (`sqlglot`):** Blocks unauthorized schema mutations (`DROP TABLE`, unconstrained `DELETE`, `TRUNCATE`).
- **SSRF Protection:** Validates web request destinations against local loopback, private RFC1918 subnets, and cloud metadata endpoints (`169.254.169.254`).

### ⏱️ Speculative Latency Hedging (-75% Tail Latency)
Cloud LLM APIs exhibit significant latency jitter. SentinelGate dispatches a speculative hedge request to a fast secondary provider if the primary provider does not begin streaming within a deadline (`hedge_delay_ms=450`). Whichever completes first is streamed to the client; the losing request is canceled immediately.

### 🔐 Streaming Secret Redaction
When streaming responses (`text/event-stream`), API keys and sensitive tokens can be split across arbitrary SSE chunk boundaries (e.g., `sk-` in chunk 1, `proj-...` in chunk 2). SentinelGate uses a stateful sliding-window lookahead buffer to redact credentials before they reach client streams.

### 🧠 Cost & Complexity Auto-Routing (`model="auto"`)
Evaluates prompt syntax, code tokens, and reasoning indicators in `<0.5ms` to route routine utility queries to lightweight models, reserving complex prompts for frontier reasoning models.

---

## Performance & Telemetry

All performance metrics below derive from real HTTP benchmarking over loopback sockets (`benchmarks/bench.py`) and reproducible simulation runs (`benchmarks/bench_hedging.py`). Committed raw telemetry is recorded in [`benchmarks/results.json`](benchmarks/results.json) and [`benchmarks/hedging_results.json`](benchmarks/hedging_results.json). See [BENCHMARKS.md](BENCHMARKS.md) for full reproduction commands and methodology details.

### Live Gateway Latency & Throughput

See the [Phase 3 runtime lab](docs/RUNTIME_LAB.md) for current paired measurements and raw artifacts. The table below is historical.

| Systems Dimension | Measured Telemetry | Benchmark Methodology |
| :--- | :--- | :--- |
| **Direct Mock Upstream Latency** | **0.63 ms** (p50) / **1.30 ms** (p99) | Raw in-process ASGI mock provider (1,395 req/s) |
| **Gateway Proxy Latency (Cache Miss)** | **7.52 ms** (p50) / **13.32 ms** (p99) | Full pipeline proxy with auth & telemetry |
| **Net Gateway Overhead** | **+6.89 ms** (p50) / **+12.02 ms** (p99) | Gateway end-to-end minus mock baseline |
| **Exact Cache Hit (c=1)** | **1.69 ms** (p50) / **14.27 ms** (p99) | Repeated warmed prompt (391 req/s) |
| **Exact Cache Hit (c=10)** | **14.79 ms** (p50) / **46.76 ms** (p99) | Concurrent client pool (564 req/s) |
| **Exact Cache Hit (c=50)** | **53.16 ms** (p50) / **95.62 ms** (p99) | High-concurrency client pool (504 req/s) |
| **Agent Tool Firewall Inspection** | **0.10 ms** (p50) / **1.37 ms** (p99) | Lexical AST parsing & SSRF validation (2,614 calls/s) |

### Speculative Latency Hedging (Simulated Upstream)

| Execution Strategy | p50 Latency | p90 Latency | p95 Latency | p99 Latency (Tail) |
| :--- | :---: | :---: | :---: | :---: |
| Simulated Unhedged Requests | 400.9 ms | 418.5 ms | 497.9 ms | **2029.2 ms** |
| **Speculative Hedged (`hedge_delay_ms=450.0`)** | **402.7 ms** | **420.0 ms** | **424.3 ms** | **505.7 ms** |
| **Improvement** | - | - | - | **-75.1% Latency Reduction** |

*Methodology: Simulated mock provider benchmark (`benchmarks/bench_hedging.py`) modeling bimodal upstream latency (5.0% probability of ~2000ms delay vs 400ms baseline, 450ms hedge deadline, 45ms fast fallback).*

---

## Architectural Trade-Offs

SentinelGate is intentionally built as an embedded, single-process runtime. Full-featured gateways like [LiteLLM Proxy](https://docs.litellm.ai/docs/proxy/architecture) and [Portkey AI Gateway](https://docs.portkey.ai/docs/product/ai-gateway) offer broader multi-cloud provider ecosystems and enterprise control planes:

| Engineering Dimension | SentinelGate | LiteLLM Proxy ([Docs](https://docs.litellm.ai/docs/proxy/architecture)) | Portkey AI Gateway ([Docs](https://docs.portkey.ai/docs/product/ai-gateway)) |
| :--- | :--- | :--- | :--- |
| **Primary Architecture** | **Single-process embedded runtime** (FastAPI + SQLite WAL) | Standalone Python proxy or distributed multi-instance service | Open-source TypeScript proxy runtime or managed cloud SaaS |
| **External Dependencies** | **Zero** (In-process SQLite WAL + local ONNX runtime) | Zero for standalone CLI; Redis/Postgres optional for cluster state | Zero for standalone container; cloud DBs for control plane |
| **Provider Support** | Focused OpenAI-compatible backends (OpenAI, Anthropic, Groq, Ollama) | **100+ LLM providers** (Bedrock, Vertex AI, Azure, Cohere, etc.) | **250+ LLM providers** with unified multi-region routing |
| **Agent Tool & MCP Guardrail** | Built-in lexical `shlex` and `sqlglot` AST tool-call inspector | Pluggable third-party integrations (Presidio, Lakera, Aporia) | Configurable guardrails and enterprise policy rules |
| **Streaming Secret Redaction** | Stateful sliding window buffer lookahead | Middleware & callback hooks; Presidio PII plugins | Config-driven PII redaction and enterprise privacy rules |
| **Distributed Tracing** | Zero-dependency W3C `traceparent` parsing + raw OTLP JSON | OpenTelemetry SDK, Prometheus, Datadog, Langfuse | Built-in trace analytics, OpenTelemetry exporter |
| **State & Persistence** | Local SQLite database with Write-Ahead Logging (`WAL`) | Memory (single-node) or distributed Redis + PostgreSQL | Local SQLite/Redis or managed multi-region datastores |
| **Best Suited For** | **Single-host deployments, local coding agents, zero-infra edge proxies** | **Enterprise teams needing 100+ provider mappings and team billing** | **Production web apps needing hosted control planes and prompt governance** |

---

## Interactive Developer HUD

SentinelGate bundles a zero-dependency, dark-mode developer console at `/dashboard` built with native HTML, Tailwind-inspired CSS, and Alpine.js (zero node_modules required).

<p align="center">
  <img src="docs/dashboard-preview.png" alt="SentinelGate Obsidian Developer Console" width="100%" style="border-radius: 8px; border: 1px solid #27272A;">
</p>

### Developer Console Shortcuts

When using the `/dashboard` developer console, the following keyboard shortcuts are available:

| Shortcut | View | Description |
| :---: | :--- | :--- |
| <kbd>?</kbd> | **Help** | Toggle keyboard shortcut reference modal |
| <kbd>T</kbd> | **Traces** | Open live request trace stream |
| <kbd>F</kbd> | **Firewall** | Open agent firewall threat audit log |
| <kbd>B</kbd> | **Benchmarks** | Run in-process gateway benchmark |
| <kbd>R</kbd> | **Cost Model** | View estimated cost savings model |
| <kbd>Esc</kbd> | **Close** | Dismiss active drawer or modal |

---

## Repository Architecture

```
sentinelgate/
├── cli.py                     # Entrypoint CLI ('sentinelgate' command)
├── core/
│   ├── circuit.py             # Provider circuit breakers
│   ├── config.py              # Pydantic v2 configuration schema
│   ├── database.py            # SQLite WAL state engine
│   ├── security.py            # Constant-time auth & hashed virtual keys
│   └── telemetry_otlp.py      # Non-blocking OTLP trace context
├── routers/
│   ├── dashboard.py           # Obsidian HUD dashboard router
│   ├── dashboard_api.py       # HUD stats, chaos, and export endpoints
│   ├── health.py              # Health check endpoint
│   ├── mcp.py                 # Model Context Protocol reverse proxy
│   ├── metrics.py             # Prometheus RFC 0004 text exposition
│   └── v1.py                  # /v1/chat/completions & /v1/messages
├── services/
│   ├── agent_guard/           # Tool-call & MCP firewall (shell, sql, ssrf)
│   ├── budget.py              # Daily budget limits
│   ├── cache.py               # In-process exact and optional semantic cache
│   ├── discovery.py           # Local models & provider auto-discovery
│   ├── evals.py               # Background parity evals
│   ├── gateway_pipeline.py    # Unified request execution pipeline
│   ├── guardrails.py          # PII masking & prompt injection inspector
│   ├── router/                # Smart router, hedging, failover, providers
│   ├── streaming_redactor.py  # Sliding-window streaming secret redactor
│   └── telemetry_queue.py     # Asynchronous batch trace queue
├── static/                    # Dashboard CSS and JS assets
└── templates/                 # Obsidian HUD HTML template
```

---

## Documentation

- **[Performance Benchmarks (Detailed Report)](BENCHMARKS.md):** Complete methodology, concurrency breakdown, and reproduction commands.
- **[Security & Threat Model](docs/SECURITY.md):** Threat boundaries, test corpus evaluation, evasion analysis, and disclosure policy.
- **[System Architecture (RFC)](ARCHITECTURE.md):** In-process request lifecycle, SQLite WAL storage model, and concurrency design.
- **[Client & IDE Integrations](docs/INTEGRATIONS.md):** Setup instructions for Cursor, Cline, Claude Code CLI, Ollama, and SDKs.
- **[Configuration Reference](docs/CONFIGURATION.md):** Configuration schema, rate limits, virtual keys, and routing options.

---

## Roadmap

- **v0.1.0 (Current):** Single-process gateway, OpenAI `/v1/chat/completions` and Anthropic `/v1/messages` compatibility, in-process FastEmbed ONNX caching, deterministic tool guardrails, speculative latency hedging, local SQLite WAL state.
- **v0.2.0:** Tree-sitter AST parsing for multi-language tool-call validation, pluggable vector index backends for large cache indices.
- **v0.3.0:** Raft replication for multi-instance SQLite WAL clustering without external database dependencies.
- **v1.0.0:** Stable public configuration schemas, plugin architecture, and native gRPC streaming.

---

## Contributing

Contributions are welcome! Please follow these steps:

1. Fork the repository and clone your fork.
2. Install in editable mode with development dependencies:
   ```bash
   pip install -e ".[dev]"
   ```
3. Run code quality checks:
   ```bash
   ruff check .
   ruff format --check .
   pytest
   ```
4. Submit a Pull Request describing your changes.

---

## License

This project is licensed under the [MIT License](LICENSE).
