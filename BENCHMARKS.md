# SentinelGate Systems Performance Benchmarks

> **Methodology Notice:** All HTTP metrics below are captured using a real HTTP harness (`benchmarks/bench.py`) executing against an in-process Uvicorn gateway over loopback sockets (`127.0.0.1`) with `httpx.AsyncClient` connection pooling. Tail latency hedging metrics derive from a controlled mock provider simulation (`benchmarks/bench_hedging.py`). Every number below matches the raw committed JSON artifacts exactly.

### Test Runner & Environment
- **Git Commit SHA:** `6e2091f71fd1a85352d41ec2698ebecf9e599a68`
- **Benchmark Date:** `2026-12-03 03:36 UTC`
- **Runner Environment:** GitHub Actions CI Runner
- **Operating System:** `Linux` (x86_64)
- **Python Version:** `3.12.16`
- **Connection Pool:** `max_keepalive_connections=50, max_connections=100`

---

## 1. Raw Proxy Latency & Gateway Overhead

Measures raw HTTP round-trip latency when proxying cache-miss requests through SentinelGate compared against a direct mock upstream server returning instant completions.

| Endpoint Target | p50 (ms) | p95 (ms) | p99 (ms) | Min (ms) | Max (ms) | Throughput (req/s) |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| **Direct Mock Upstream** | 0.74 | 1.35 | 1.83 | 0.70 | 1.94 | 1,207.6 |
| **SentinelGate Proxy** | 12.65 | 25.50 | 28.02 | 10.02 | 28.53 | 68.6 |
| **Net Gateway Overhead** | **+11.91** | **+24.15** | **+26.19** | **+9.32** | - | - |

---

## 2. Semantic Cache Hit Latency Across Concurrency

Measures semantic vector lookup and SQLite WAL cache retrieval latency under varying concurrent client workloads.

| Concurrency Level | p50 (ms) | p95 (ms) | p99 (ms) | Min (ms) | Max (ms) | Throughput (req/s) |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| **Concurrency c = 1** | 3.57 | 7.84 | 14.65 | 3.16 | 16.71 | 208.2 |
| **Concurrency c = 10** | 33.54 | 80.09 | 82.06 | 14.26 | 82.08 | 236.2 |
| **Concurrency c = 50** | 141.93 | 215.80 | 236.78 | 40.80 | 237.43 | 207.5 |

---

## 3. Pre-Execution Agent Tool Firewall Inspection Overhead

Measures deterministic lexical parsing, AST analysis (`sqlglot`), and IP SSRF validation in `AgentToolGuard.inspect_tool_call`.

| Security Subsystem | p50 (ms) | p95 (ms) | p99 (ms) | Min (ms) | Max (ms) | Inspection Rate (calls/s) |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| **Agent Tool & MCP Firewall** | **0.15** | **11.53** | **18.37** | 0.05 | 31.07 | **475.9** |

---

## 4. Speculative Latency Hedging Tail Latency Reduction

> **Simulation Parameters:** Modeled with a simulated mock provider exhibiting bimodal upstream latency (5.0% probability of ~2000ms delay vs 400ms baseline). Hedge triggered at SLA deadline `450ms`, racing primary against fast fallback (45ms).

| Execution Strategy | p50 (ms) | p90 (ms) | p95 (ms) | p99 (ms) |
| :--- | :---: | :---: | :---: | :---: |
| **Unhedged Baseline** | 400.9 | 418.6 | 498.5 | **2029.3** |
| **Speculative Hedged (`delay=450ms`)** | 402.7 | 420.1 | 424.4 | **504.7** |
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
