# SentinelGate Systems Performance Benchmarks

> **Methodology Notice:** All HTTP metrics below are captured using a real HTTP harness (`benchmarks/bench.py`) executing against an in-process Uvicorn gateway over loopback sockets (`127.0.0.1`) with `httpx.AsyncClient` connection pooling. Tail latency hedging metrics derive from a controlled mock provider simulation (`benchmarks/bench_hedging.py`). Every number below matches the raw committed JSON artifacts exactly.

### Test Runner & Environment
- **Git Commit SHA:** `aafd095ff5838bb174e492c8f3ec54a33c78eb59`
- **Benchmark Date:** `2026-12-13 11:43 UTC`
- **Runner Environment:** GitHub Actions CI Runner
- **Operating System:** `Linux` (x86_64)
- **Python Version:** `3.12.16`
- **Connection Pool:** `max_keepalive_connections=50, max_connections=100`

---

## 1. Raw Proxy Latency & Gateway Overhead

Measures raw HTTP round-trip latency when proxying cache-miss requests through SentinelGate compared against a direct mock upstream server returning instant completions.

| Endpoint Target | p50 (ms) | p95 (ms) | p99 (ms) | Min (ms) | Max (ms) | Throughput (req/s) |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| **Direct Mock Upstream** | 1.56 | 2.32 | 3.51 | 1.38 | 3.84 | 604.8 |
| **SentinelGate Proxy** | 18.83 | 22.79 | 32.57 | 15.13 | 35.62 | 51.1 |
| **Net Gateway Overhead** | **+17.27** | **+20.47** | **+29.06** | **+13.75** | - | - |

---

## 2. Semantic Cache Hit Latency Across Concurrency

Measures semantic vector lookup and SQLite WAL cache retrieval latency under varying concurrent client workloads.

| Concurrency Level | p50 (ms) | p95 (ms) | p99 (ms) | Min (ms) | Max (ms) | Throughput (req/s) |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| **Concurrency c = 1** | 6.57 | 9.03 | 10.23 | 4.79 | 10.56 | 155.1 |
| **Concurrency c = 10** | 46.56 | 67.55 | 68.64 | 21.45 | 69.04 | 203.7 |
| **Concurrency c = 50** | 192.74 | 296.26 | 301.87 | 35.71 | 305.67 | 159.5 |

---

## 3. Pre-Execution Agent Tool Firewall Inspection Overhead

Measures deterministic lexical parsing, AST analysis (`sqlglot`), and IP SSRF validation in `AgentToolGuard.inspect_tool_call`.

| Security Subsystem | p50 (ms) | p95 (ms) | p99 (ms) | Min (ms) | Max (ms) | Inspection Rate (calls/s) |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| **Agent Tool & MCP Firewall** | **0.20** | **2.39** | **3.05** | 0.09 | 12.57 | **1,503.1** |

---

## 4. Speculative Latency Hedging Tail Latency Reduction

> **Simulation Parameters:** Modeled with a simulated mock provider exhibiting bimodal upstream latency (5.0% probability of ~2000ms delay vs 400ms baseline). Hedge triggered at SLA deadline `450ms`, racing primary against fast fallback (45ms).

| Execution Strategy | p50 (ms) | p90 (ms) | p95 (ms) | p99 (ms) |
| :--- | :---: | :---: | :---: | :---: |
| **Unhedged Baseline** | 400.8 | 418.2 | 498.2 | **2028.7** |
| **Speculative Hedged (`delay=450ms`)** | 402.9 | 420.2 | 424.4 | **505.5** |
| **Improvement** | - | - | - | **-75.1% Tail Latency** |

---

## Reproduction Commands

To reproduce these benchmarks on your local machine or CI runner:

```bash
# 1. Run live HTTP benchmark suite (<30 seconds)
uv run python benchmarks/bench.py --quick

# 2. Run speculative hedging simulation
uv run python benchmarks/bench_hedging.py

# 3. Regenerate this document strictly from committed JSON output
uv run python scripts/generate_benchmarks_doc.py
```
