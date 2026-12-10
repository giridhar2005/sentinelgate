# Reproducing the runtime lab

The lab uses the locked Python 3.12 environment and a locally provisioned BGE
snapshot. The provider fixtures listen on loopback and implement completion,
streaming, failover and overload behavior. The simulated provider, gateway and
driver share an event loop and process. This keeps the setup reproducible and
makes CPU, RSS and lag aggregate measurements.

Use the same harness for both revisions. Export both source archives, set
`PYTHONPATH` to the source archive being measured, and label each run with
its full commit SHA. Run serially on an otherwise quiet host.

```bash
baseline=$(git rev-parse 0d39f2d)
candidate=$(git rev-parse c57ddb0)
scratch=$(mktemp -d)
mkdir -p "$scratch/baseline" "$scratch/candidate"
git archive "$baseline" | tar -x -C "$scratch/baseline"
git archive "$candidate" | tar -x -C "$scratch/candidate"

export FASTEMBED_CACHE_PATH="$scratch/bge"
uv sync --locked --extra dev --python 3.12.16
uv run --locked --no-sync python scripts/prepare_embedding_model.py "$FASTEMBED_CACHE_PATH"
export HF_HUB_OFFLINE=1 OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1

for name in baseline candidate; do
  if [ "$name" = baseline ]; then revision="$baseline"; else revision="$candidate"; fi
  PYTHONPATH="$scratch/$name" .venv/bin/python benchmarks/runtime_lab.py \
    --commit "$revision" --samples 200 --sustained-samples 900 --trials 3 \
    --output "$scratch/$name.json.gz"
done

.venv/bin/python benchmarks/runtime_lab.py \
  --compare "$scratch/baseline.json.gz" "$scratch/candidate.json.gz" \
  --output "$scratch/comparison.md"
```

The default concurrency levels are 1, 10, 50 and 100. Each trial uses seeded
workload order, at least one warmup batch and a 150 ms warmup period. The
admission limit is 64. Requests rejected at concurrency 100 contribute to
the same totals as requests that complete. For cache tests, classify the
response path and verify that hits caused no transport attempts. The semantic
workload seeds a different wording from the query and requires an observed
semantic hit. The sustained case mixes exact hits with uncached proxy traffic.
The overload case also records eight sequential recovery requests per trial.

Each compressed JSON contains configuration, platform, revision and seed.
`sample_fields` names the positional values in each trial's `samples` array.
Percentiles apply to complete wall-clock samples across all outcomes. Status
zero represents failure before an HTTP status. Queue and worker peaks are
sampled and can miss short spikes. HTTP streaming TTFT is measured at first
visible content. Upstream TTFT is taken from the gateway timing header.

## Recorded comparison

The paired run completed 120 trials and 32,400 measured requests per revision.
Every request at concurrency 1, 10 and 50 returned HTTP 200. All unsuccessful
requests were HTTP 503 at concurrency 100, above the admission limit. No
timeouts were observed. All 96 post-overload probes per revision succeeded.
Both exact-hit and semantic-hit trials produced zero upstream requests.
The baseline returned 2,247 successful semantic hits from 2,400 requests,
and the candidate returned 2,400. The semantic path was opt-in on the
candidate and served a single verified paraphrase family.

| Concurrency 10 workload | Baseline median trial p95 | Candidate median trial p95 |
| --- | ---: | ---: |
| Direct mock control | 20.48 ms | 22.97 ms |
| Gateway cache miss | 119.37 ms | 104.23 ms |
| Exact cache hit | 44.90 ms | 73.41 ms |
| Semantic cache hit | 147.53 ms | 65.70 ms |
| Embeddings endpoint | 66.56 ms | 42.86 ms |
| Streaming completion | 74.68 ms | 100.94 ms |
| Streaming client TTFT | 68.28 ms | 94.20 ms |
| Sustained mixed load | 77.14 ms | 96.30 ms |

Exact-hit p95 at concurrency 1 was 5.62 ms on the baseline and 5.49 ms
on the candidate. At concurrency 10, the individual exact-hit p95 values were
32.3, 62.0 and 44.9 ms on the baseline and 36.0, 73.4 and 99.1 ms on the
candidate. Host and event-loop contention varied across trials. These
measurements show workload-dependent tradeoffs and do not identify the cause
of the exact-hit or streaming regressions.

[Generated comparison](../benchmarks/artifacts/phase3d/comparison.md) ·
[Baseline raw JSON](../benchmarks/artifacts/phase3d/baseline.json.gz) ·
[Candidate raw JSON](../benchmarks/artifacts/phase3d/candidate.json.gz) ·
[Artifact checksums](../benchmarks/artifacts/phase3d/SHA256SUMS)
