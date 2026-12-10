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
