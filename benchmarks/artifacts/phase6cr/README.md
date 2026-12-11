# Phase 6C local artifacts

All gateway profiles are synthetic local loopback runs against a mock provider. Each profile records the source checkpoint `271ccef`, seed, platform, worker configuration, request outcomes, and measured stage data. The `traced-*` artifacts use the research-only accounting span hooks; `off-*` artifacts are their uninstrumented pairs. The constrained-budget profiles use the benchmark's fresh per-cell disposable ledger. The `rejected-underfunded-*` profiles preserve a calibration run whose limit rejected all requests before provider dispatch; it is not used for the reported budget-contention results.

`accounting-memory.json` comes from `python benchmarks/phase6c_memory.py --iterations 1000`. `global-query-ab.json` comes from `python benchmarks/phase6c_query_ab.py --workers 4 --iterations 250 --trials 6 --rows 10000 --seed 63093`. Both use disposable databases and no model or provider. The outputs contain no prompts, responses, provider credentials, or real principal identifiers.

Verify this directory with:

```bash
cd benchmarks/artifacts/phase6cr
shasum -a 256 -c SHA256SUMS
```
