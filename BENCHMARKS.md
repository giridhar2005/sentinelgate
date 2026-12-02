# SentinelGate Systems Performance Benchmarks

> **Methodology Notice:** All HTTP metrics below are captured using a real HTTP harness (`benchmarks/bench.py`) executing against an in-process Uvicorn gateway over loopback sockets (`127.0.0.1`) with `httpx.AsyncClient` connection pooling. Tail latency hedging metrics derive from a controlled mock provider simulation (`benchmarks/bench_hedging.py`). Every number below matches the raw committed JSON artifacts exactly.

### Test Runner & Environment
- **Git Commit SHA:** `74f1aae0bf8e4fd0656e427e4e11dd3f53fef3a0`
- **Benchmark Date:** `2026-12-02 03:38 UTC`
- **Runner Environment:** GitHub Actions CI Runner
- **Operating System:** `Linux` (x86_64)
- **Python Version:** `3.12.16`
- **Connection Pool:** `max_keepalive_connections=50, max_connections=100`

---

## 1. Raw Proxy Latency & Gateway Overhead

Measures raw HTTP round-trip latency when proxying cache-miss requests through SentinelGate compared against a direct mock upstream server returning instant completions.

| Endpoint Target | p50 (ms) | p95 (ms) | p99 (ms) | Min (ms) | Max (ms) | Throughput (req/s) |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| **Direct Mock Upstream** | 1.56 | 2.58 | 4.20 | 1.28 | 4.68 | 569.7 |
| **SentinelGate Proxy** | 15.94 | 23.27 | 27.77 | 13.94 | 29.19 | 57.3 |
| **Net Gateway Overhead** | **+14.38** | **+20.69** | **+23.57** | **+12.66** | - | - |

---

## 2. Semantic Cache Hit Latency Across Concurrency

Measures semantic vector lookup and SQLite WAL cache retrieval latency under varying concurrent client workloads.

| Concurrency Level | p50 (ms) | p95 (ms) | p99 (ms) | Min (ms) | Max (ms) | Throughput (req/s) |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| **Concurrency c = 1** | 4.89 | 9.06 | 9.74 | 4.29 | 9.85 | 174.3 |
| **Concurrency c = 10** | 40.85 | 54.32 | 55.41 | 19.31 | 55.43 | 227.3 |
| **Concurrency c = 50** | 180.36 | 264.09 | 272.27 | 36.36 | 272.36 | 178.1 |

---

## 3. Pre-Execution Agent Tool Firewall Inspection Overhead

Measures deterministic lexical parsing, AST analysis (`sqlglot`), and IP SSRF validation in `AgentToolGuard.inspect_tool_call`.

| Security Subsystem | p50 (ms) | p95 (ms) | p99 (ms) | Min (ms) | Max (ms) | Inspection Rate (calls/s) |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| **Agent Tool & MCP Firewall** | **0.20** | **2.75** | **3.47** | 0.09 | 16.85 | **1,302.3** |

---

## 4. Speculative Latency Hedging Tail Latency Reduction

> **Simulation Parameters:** Modeled with a simulated mock provider exhibiting bimodal upstream latency (5.0% probability of ~2000ms delay vs 400ms baseline). Hedge triggered at SLA deadline `450ms`, racing primary against fast fallback (45ms).

| Execution Strategy | p50 (ms) | p90 (ms) | p95 (ms) | p99 (ms) |
| :--- | :---: | :---: | :---: | :---: |
| **Unhedged Baseline** | 400.9 | 418.3 | 498.5 | **2029.3** |
| **Speculative Hedged (`delay=450ms`)** | 402.7 | 419.9 | 424.1 | **506.1** |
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
