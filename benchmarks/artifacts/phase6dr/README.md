# Phase 6D performance artifacts

All data are synthetic/local diagnostics. Gateway upstreams are mocked; no
customer prompts, credentials, live provider calls, or independent research
outcomes are present.

- `computational_profile.json`: three-trial canonicalization, digest, actual
  request-key construction, and ASGI body-retention profile (up to 10 CPU
  repetitions per trial; capped to 5 for 9 MiB values).
- `runtime_baseline_401bbb6.json.gz`: 88 cells from clean starting checkpoint
  `401bbb6` (1,920 requests total).
- `runtime_candidate.json.gz`: same fixed-seed workload matrix at the current
  source (1,920 requests total).
- `runtime_comparison.md`: all measured p95 cells, error rates, and harness
  notes from the repository runtime-lab summary.
- `runtime_detailed_comparison.md`: p50/p95/p99, throughput, CPU, peak RSS,
  provider-attempt and error summaries for c16/c32 focus workloads.
- `SHA256SUMS`: hashes for all other files in this directory.

Reproduce the identity/allocation run:

```bash
uv run --locked --offline --extra dev python benchmarks/phase6d_efficiency.py \
  --repetitions 10 --trials 3 \
  --output benchmarks/artifacts/phase6dr/computational_profile.json
```

The gateway profiles used the same Python 3.12.16 project lock, seed 62351,
mock provider, worker settings, sample counts and warmup. The baseline source
was extracted with `git archive 401bbb6` to a separate temporary directory.
The baseline and candidate invocation was run as follows (replace `<repo>`
with the checkout root and use a separate archive for the baseline source):

```bash
HF_HUB_OFFLINE=1 TOKENIZERS_PARALLELISM=false \
FASTEMBED_CACHE_PATH=/private/tmp/fastembed_cache \
uv run --project <repo> --locked --offline --extra dev \
python benchmarks/runtime_lab.py --commit <label> --output <profile.json.gz> \
  --samples 20 --sustained-samples 40 --trials 2 --warmup-seconds 0.05 \
  --concurrency 1 4 16 32 \
  --workloads exact_hit short_miss long_miss semantic_unique semantic_mixed \
    accounting_unique accounting_multi_tenant accounting_failure accounting_cancel \
    sustained overload
```

Run from each source tree with its own `benchmarks/runtime_lab.py`. Use the
same project lock and `--output` convention for both revisions, then run
`runtime_lab.py --compare <baseline.gz> <candidate.gz> --output <summary.md>`.
The `--commit` field labels the recorded source revision; it does not fetch or
verify that revision. The source archive selection is the reproducibility
boundary. The `runtime_comparison.md` and detailed summary are committed
outputs; the comparison command can regenerate the former from the two raw
profiles.
