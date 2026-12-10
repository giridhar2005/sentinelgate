# Offline routing research inputs

The [research protocol](../../docs/research/LEARNED_ROUTING_PROTOCOL.md)
records the source permissions, candidates, outcomes, decision rule and
evaluation gates. The [source manifest](source_manifest.json) pins public
inputs by release revision, exact file path, size and SHA-256. It also
records the separate December 10, 2026 list-price scenario.

From the repository root, use the existing locked Python environment.
The first command fetches about 190 MB of public benchmark files and Qwen
tokenizer assets. It uses no model weights or inference API calls. Subsequent
preparation can run offline against those verified files.

```bash
uv sync --locked --extra dev --python 3.12.16
scratch=$(mktemp -d)
TOKENIZERS_PARALLELISM=false uv run --locked --no-sync python -m research.routing.prepare \
  --download --raw "$scratch/raw" --output "$scratch/prepared"

TOKENIZERS_PARALLELISM=false uv run --locked --no-sync python -m research.routing.prepare \
  --raw "$scratch/raw" --output "$scratch/replayed"
cmp "$scratch/prepared/dataset_manifest.json" "$scratch/replayed/dataset_manifest.json"
```

Preparation verifies every file before processing. It matches the two
model runs by stable English question ID and rejects mismatching options,
duplicate candidate outcomes and invalid score types. Absent candidate
results remain null. Score and cost fields belong to outcomes. Price is
calculated from retokenized rendered inputs and recorded outputs, using
integer nanodollars per token. Responses, references and rendered prompts
are omitted. No prepared question text or label files are committed.

The default seed and history shift are frozen in the source manifest.
A connected component groups shared upstream source IDs, normalized
question matches, and question trigram Jaccard similarity of at least
0.85 for sets of at least four trigrams. Text normalization uses NFKC,
case folding and Unicode alphanumeric tokenization. The rule may group
some questions whose meaning differs, and misses paraphrases with low
token overlap. All components that touch history are assigned to shift.
Other components use a stable seeded hash and 60/15/10/15 split buckets
for train, validation, calibration and test. Bucket proportions target
groups. Realized row counts can differ.

Use train and validation for model development, calibration to fit
probability maps, and test and shift only after model and policy
selection. The dataset manifest hashes each prepared split file and
reports counts without viewing score distributions on test or shift.
The compressed partition manifest contains request IDs, group IDs,
subjects and assignments. It can be published without the benchmark
questions and is attributable to the sources in the protocol.

## Verified corpus

The two preparation runs produced identical split files and metadata.

| Split | Requests | Groups | Paired outcomes |
| --- | ---: | ---: | ---: |
| Training | 6,678 | 6,556 | 6,678 |
| Validation | 1,787 | 1,762 | 1,787 |
| Calibration | 1,170 | 1,157 | 1,170 |
| Held-out test | 1,743 | 1,706 | 1,743 |
| History shift | 381 | 325 | 381 |

[Verified dataset manifest](manifests/mmlu-prox-en-v1/dataset_manifest.json) ·
[Partition assignments](manifests/mmlu-prox-en-v1/partitions.jsonl.gz)

## Development training

Phase 4B fits separate L2 logistic models per candidate and feature view.
Engineered features count request characters, words, choices, code and
math signals, and the existing complexity score. The optional embedding
view uses the Phase 3 verified BGE snapshot. The combined view concatenates
both. The damped Newton solver fits the scaler and coefficients on
training rows. It selects among the fixed regularization grid by the
validation log loss. Calibration and holdout files are not required for
this command.

```bash
export HF_HUB_OFFLINE=1
export FASTEMBED_CACHE_PATH=/path/to/verified-bge-cache
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 TOKENIZERS_PARALLELISM=false
uv run --locked --no-sync python -m research.routing.train \
  --features engineered --dataset "$scratch/prepared" --output "$scratch/development"
uv run --locked --no-sync python -m research.routing.train \
  --dataset "$scratch/prepared" --output "$scratch/feature-pilot" \
  --train-groups 512 --validation-groups 160 --embedding-workers 4
```

The primary model uses the full development partitions and needs no
embedding weights. The feature pilot uses the same label-blind set of
groups for all three views. It sorts prompts by length within each split
to reduce embedding padding, restores request order, and uses four
offline workers. Use pilot-to-pilot metrics for feature comparisons.
The JSON outputs contain coefficients and validation results. The
production router does not load them.

### Development outcomes

The full engineered fit used 6,678 train and 1,787 validation requests per
candidate. On the matched feature pilot, every view used the same 515
training and 163 validation requests. Values below are validation log
loss, with lower values indicating better probability predictions.

| Study and feature view | Qwen3.5-9B | Qwen3.5-27B |
| --- | ---: | ---: |
| Full engineered | 0.6447 | 0.5961 |
| Pilot engineered | 0.6144 | 0.5896 |
| Pilot embedding | 0.7164 | 0.6650 |
| Pilot combined | 0.7322 | 0.6743 |

The controlled pilot favored engineered features for both candidates.
In the 24-request pilot feature timing probes, embedding and combined
features had p95 above 200 ms, compared with 0.19 ms for engineered
features. The full engineered model proceeds to calibration and
held-out evaluation. These numbers are local development diagnostics.
The full-data embedding extraction was stopped to bound compute.

[Full development artifacts](artifacts/mmlu-prox-en-v1/primary/) ·
[Feature pilot artifacts](artifacts/mmlu-prox-en-v1/feature-pilot/)

### Reusing embeddings

Pass `--feature-cache "$scratch/feature-cache"` when running an embedding
experiment. The cache binds each batch to the ordered rendered input
hashes, feature schema, BGE contract, and extraction dependency versions.
It stores checksum-verified little-endian float32 vectors. Writes are
atomic and one trainer stops adding new batches at 512 entries. A warm
hit needs no ONNX model initialization. Because the encoder can change
slightly with padding, the cache preserves batch boundaries and does
not move individual vectors between batches. Use a local research
directory for the cache.

`python -m research.routing.profile_embeddings --dataset <prepared>
--cache-root <new directory> --output <new report>` compares 64 identical
validation prompts across sequential, bucketed cold and warm runs. Across
two local probes, sequential extraction took 18.84–18.85 s, bucketed cold
extraction took 11.56–11.72 s, and warm reads took 3.19–3.57 ms. Cold and
warm matrices were byte-equivalent as arrays. This timing covers offline
feature extraction only.

An independent validation tally reproduced the fixed 25% cheap-model
mixture. It accepted 1,236 of 1,787 answers, compared with 1,244 for
always-strong, at 21.73% lower estimated list-price cost. [Verification artifacts](artifacts/mmlu-prox-en-v1/verification/)

## Frozen evaluation

The [results report](../../docs/research/LEARNED_ROUTING_RESULTS.md) includes
all registered baselines, paired intervals, calibration, subject failures
and the promotion decision. Run the freeze with development data only.
The held-out command then evaluates the committed plan. Descriptive curves
show the registered grid, which must stay separate from future model
selection on this data.

```bash
evaluation=research/routing/artifacts/mmlu-prox-en-v1/evaluation
uv run --locked --no-sync python -m research.routing.evaluate freeze \
  --dataset "$scratch/prepared" --output "$scratch/frozen-plan.json"
cmp "$evaluation/frozen-plan.json" "$scratch/frozen-plan.json"
uv run --locked --no-sync python -m research.routing.evaluate heldout \
  --dataset "$scratch/prepared" --plan "$evaluation/frozen-plan.json" \
  --output "$scratch/heldout.json"
gzip -n -9 -c "$scratch/heldout.json" > "$scratch/heldout.json.gz"
cmp "$evaluation/heldout.json.gz" "$scratch/heldout.json.gz"

uv venv --python 3.12.16 "$scratch/plots"
uv pip sync --python "$scratch/plots/bin/python" --only-binary :all: \
  --require-hashes research/routing/requirements-plots.txt
MPLCONFIGDIR="$scratch/mpl-cache" "$scratch/plots/bin/python" \
  -m research.routing.plot_evaluation --results "$scratch/heldout.json.gz" \
  --output "$scratch/figures"
```

## Numerical artifact and parity

The [model card](../../docs/research/LEARNED_ROUTER_MODEL_CARD.md) describes
the offline candidate. The [integration design](../../docs/research/LEARNED_ROUTER_INTEGRATION.md)
specifies candidate eligibility and rollback. The gateway uses the
deterministic router. The exporter consumes the frozen aggregate report
to bind its digest. The only prepared split it opens is validation.

```bash
uv run --locked --no-sync python -m research.routing.verify_policy \
  --dataset "$scratch/prepared" --plan "$evaluation/frozen-plan.json" \
  --report "$evaluation/heldout.json.gz" --output "$scratch/policy"
cmp research/routing/artifacts/mmlu-prox-en-v1/policy/policy.json \
  "$scratch/policy/policy.json"
```

The parity report compares serialized numerical predictions and individual
decisions to the frozen reference. Timing fields are environment-specific.

## Phase 4A-R forensics and learnability

The [learnability report](../../docs/research/LEARNED_ROUTING_LEARNABILITY.md)
documents the paired categories, exact oracle, feature diagnostics, price
sensitivity and the future experiment design. The historical study is
immutable. Its scalar reconciliation reads the already-observed test
solely to reproduce the frozen baseline. Run developmental analysis on
a separate directory that contains only the historical train and
validation files and the manifest.

```bash
evidence=research/routing/artifacts/phase4ar
mkdir "$scratch/development-only"
cp "$scratch/prepared/"{dataset_manifest.json,train.jsonl,validation.jsonl} \
  "$scratch/development-only/"
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 TOKENIZERS_PARALLELISM=false

uv run --locked --no-sync python -m research.routing.reconcile_baseline \
  --dataset "$scratch/prepared" --output "$scratch/historical-replay.json"
uv run --locked --no-sync python -m research.routing.phase4ar \
  --dataset "$scratch/development-only" --output "$scratch/development.json" \
  --folds "$scratch/nested-folds.json.gz"
cmp "$evidence/development.json" "$scratch/development.json"
cmp "$evidence/nested-folds.json.gz" "$scratch/nested-folds.json.gz"
MPLCONFIGDIR="$scratch/mpl-cache" "$scratch/plots/bin/python" \
  -m research.routing.plot_phase4ar --development "$scratch/development.json" \
  --output "$scratch/frontiers.svg"
cmp "$evidence/frontiers.svg" "$scratch/frontiers.svg"
```

To compare the archived prediction records against the independent
MMLU-ProX English release, install the optional Parquet reader into an
isolated target directory and fetch the two pinned public files. The
audit verifies their digests before it opens them.

```bash
uv pip install --python 3.12.16 --target "$scratch/audit-deps" \
  --require-hashes --only-binary :all: -r research/routing/requirements-audit.txt
mkdir "$scratch/upstream"
upstream=https://huggingface.co/datasets/li-lab/MMLU-ProX/resolve/8e6106a6c6ce1c5027e66cc338143cf997b2aa09/en
for split in test validation; do
  curl -fsSL "$upstream/$split-00000-of-00001.parquet" \
    -o "$scratch/upstream/$split.parquet"
done
PYTHONPATH="$scratch/audit-deps" uv run --locked --no-sync \
  python -m research.routing.audit_corpus --raw "$scratch/raw" \
  --prepared "$scratch/prepared" --upstream "$scratch/upstream" \
  --output "$scratch/data-audit.json"
cmp "$evidence/data-audit.json" "$scratch/data-audit.json"
```

Run the embedding probe with the verified BGE snapshot and with
`HF_HUB_OFFLINE=1`. Use a distinct cache path per configuration to
measure cold and warm passes. A repeat that reuses the cache path
measures resume or warm behavior. The probe records its starting and
ending entry counts. The study used `(workers, batch size)` of
`(1, 8), (1, 32), (2, 8), (4, 8)` in separate processes.

```bash
uv run --locked --no-sync python -m research.routing.profile_embedding_probe \
  --dataset "$scratch/development-only" --cache "$scratch/probe-1-8" \
  --workers 1 --batch-size 8 --output "$scratch/probe-1-8.json"
```

The [revised protocol](../../docs/research/LEARNED_ROUTING_PROTOCOL.md#phase-4b-r-experiment-specification)
requires independent paired evidence for promotion. The nested manifest
supports only exploratory development.

## Phase 4B-R.1 signed benefit

The [signed-benefit report](../../docs/research/SIGNED_BENEFIT.md) records
the registered nested analysis, mathematical rule, model fits, the
negative comparison against the privileged subject prior and its
limits. The trainer uses a development-only directory from the
preceding section. The label-blind quarantine can be reproduced from
the pinned raw archive before training.

```bash
benefit=research/routing/artifacts/phase4br1
uv run --locked --no-sync python -m research.routing.benefit_folds \
  --raw "$scratch/raw" --output "$scratch/quarantine.json"
cmp "$benefit/quarantine.json" "$scratch/quarantine.json"

uv pip install --python 3.12.16 --target "$scratch/benefit-deps" \
  --no-deps --require-hashes --only-binary :all: -r research/routing/requirements-benefit.txt
export HF_HUB_OFFLINE=1 TOKENIZERS_PARALLELISM=false
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1 MKL_NUM_THREADS=1
PYTHONPATH="$scratch/benefit-deps" uv run --locked --no-sync \
  python -m research.routing.benefit_experiment --dataset "$scratch/development-only" \
  --output "$scratch/signed-benefit"
for item in registration.json results.json models.json.gz oof.json.gz; do
  cmp "$benefit/$item" "$scratch/signed-benefit/$item"
done
uv run --locked --no-sync python -m research.routing.benefit_review \
  --dataset "$scratch/development-only" --evidence "$scratch/signed-benefit" \
  --output "$scratch/review.json"
cmp "$benefit/review.json" "$scratch/review.json"
MPLCONFIGDIR="$scratch/mpl-cache" "$scratch/plots/bin/python" \
  -m research.routing.plot_signed_benefit --results "$scratch/signed-benefit/results.json" \
  --output "$scratch/signed-benefit/figures"
```

The output directory can resume from verified per-fold checkpoints
with matching code and dependency fingerprints. Use a fresh directory
to remeasure performance. Bitwise replay was verified on the recorded
environment. Numeric comparisons on other platforms may differ in
rounding and numerical libraries. Resource timings are variable by
design. No experimental policy is wired into serving.

## Phase 4B-R.2 representation comparison

The [representation report](../../docs/research/REPRESENTATION_LEARNING.md)
separates the full sparse cohort from the matched dense subset. Both use
the registered signed-ridge objective and quarantined grouped folds. The
optional SciPy install from the signed-benefit section is reused.

```bash
export PYTHONPATH="$scratch/benefit-deps" HF_HUB_OFFLINE=1 TOKENIZERS_PARALLELISM=false
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1 MKL_NUM_THREADS=1
representation=research/routing/artifacts/phase4br2

uv run --locked --no-sync python -m research.routing.representation_experiment \
  --dataset "$scratch/development-only" --scope full --output "$scratch/repr-full"

# FASTEMBED_CACHE_PATH must point at the previously verified pinned BGE weights.
uv run --locked --no-sync python -m research.routing.representation_dense \
  --dataset "$scratch/development-only" --cache "$scratch/repr-bge" \
  --profile "$scratch/repr-encoder.json"
uv run --locked --no-sync python -m research.routing.representation_experiment \
  --dataset "$scratch/development-only" --scope dense --cache "$scratch/repr-bge" \
  --output "$scratch/repr-dense"

for scope in full dense; do
  uv run --locked --no-sync python -m research.routing.representation_review \
    --dataset "$scratch/development-only" --evidence "$scratch/repr-$scope" \
    --output "$scratch/repr-$scope/review.json"
  for item in registration.json results.json forecasts.json.gz review.json; do
    cmp "$representation/$scope/$item" "$scratch/repr-$scope/$item"
  done
done

uv run --locked --no-sync python -m research.routing.representation_tradeoffs \
  --dataset "$scratch/development-only" --evidence "$scratch/repr-full" \
  --output "$scratch/repr-full/tradeoffs.json"
uv run --locked --no-sync python -m research.routing.representation_tradeoffs \
  --dataset "$scratch/development-only" --evidence "$scratch/repr-dense" \
  --embedding-profile "$scratch/repr-encoder.json" --output "$scratch/repr-dense/tradeoffs.json"

MPLCONFIGDIR="$scratch/mpl-cache" "$scratch/plots/bin/python" \
  -m research.routing.plot_representations --full "$scratch/repr-full/results.json" \
  --dense "$scratch/repr-dense/results.json" --output "$scratch/repr-frontiers.svg"
```

Resume by rerunning the same experiment command with the same output
directory. A mismatched code, cohort, environment or vector fingerprint
fails before a fold is reused. The dense experiment only reads a validated
cache and stops on any invalid or missing batch. It cannot silently
initialize and recompute that batch. Timing and hypothetical compute
cost fields vary by host and process state. The frozen E0 serving
decision remains offline.

## Phase 4B-R.3 nonlinear benefit

The [nonlinear study](../../docs/research/NONLINEAR_BENEFIT.md) registers
seven candidate families on the same E0 features, nested cohorts and
provider-cost replay. See the dataset setup above for the pinned source
files. Use the development-only directory with `dataset_manifest.json`,
`train.jsonl` and `validation.jsonl`. No cached model weights are needed
for these experiments.

Reproduce the published evidence with locked Python 3.12 and a separate
hash-locked research overlay. The profile and independent review expect
the same experiment implementation and numerical environment.

```bash
uv sync --locked --extra dev --python 3.12
uv pip install --python .venv/bin/python --target "$scratch/nonlinear-deps" \
  --require-hashes --no-deps -r research/routing/requirements-nonlinear.txt
uv run --locked --no-sync pip-audit --disable-pip --require-hashes \
  -r research/routing/requirements-nonlinear.txt

export PYTHONPATH="$scratch/nonlinear-deps"
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1 MKL_NUM_THREADS=1
study="$scratch/development-only"
run="$scratch/nonlinear"
archive=research/routing/artifacts/phase4br3

uv run --locked --no-sync python -m research.routing.nonlinear_experiment \
  --dataset "$study" --output "$run"
uv run --locked --no-sync python -m research.routing.nonlinear_profile \
  --dataset "$study" --evidence "$run" --output "$run/resources.json"
uv run --locked --no-sync python -m research.routing.nonlinear_review \
  --dataset "$study" --evidence "$run" --resources "$run/resources.json" \
  --output "$run/review.json"
uv run --locked --no-sync python -m pytest -q tests/test_routing_nonlinear.py

(cd "$archive" && shasum -a 256 -c SHA256SUMS)
for file in registration.json fold-{0,1,2,3,4}.json.gz results.json; do
  cmp "$archive/$file" "$run/$file" || exit
done

uv venv --python 3.12 "$scratch/nonlinear-plots"
uv pip install --python "$scratch/nonlinear-plots/bin/python" --require-hashes \
  -r research/routing/requirements-plots.txt
env -u PYTHONPATH MPLCONFIGDIR="$scratch/mpl-cache" "$scratch/nonlinear-plots/bin/python" \
  -m research.routing.plot_nonlinear --evidence "$run" --output "$run"
```

Resume training from verified fold files by rerunning the training command
with the same output directory. Runtime profiles vary with machine and
scheduler load. Figures generated from the same recorded profile reproduce
on the locked plotting stack. The fold records contain model parameters,
hashes and numerical diagnostics. They omit request text, raw responses and
provider credentials. No training or model loading is invoked by the gateway.

## Phase 4B-R.4 constrained routing

The [allocation study](../../docs/research/CONSTRAINED_ROUTING.md) uses
the same development-only records and the R.3 hash-locked dependency
overlay. Use the 3.12 project environment and research overlay from the
previous section. Source-only checks do not require SciPy except for
the optional independent LP regression. The experiment requires SciPy
for that independent check and imports it only on the offline path.

```bash
export PYTHONPATH="$scratch/nonlinear-deps"
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1 MKL_NUM_THREADS=1
run="$scratch/allocation"
study="$scratch/development-only"
archive=research/routing/artifacts/phase4br4

uv run --locked --no-sync python -m research.routing.allocation_experiment \
  --dataset "$study" --output "$run" --freeze-only
cmp "$archive/candidate.json" "$run/candidate.json"
uv run --locked --no-sync python -m research.routing.allocation_experiment \
  --dataset "$study" --output "$run"
uv run --locked --no-sync python -m research.routing.allocation_profile \
  --dataset "$study" --evidence "$run" --output "$run/resources.json"
uv run --locked --no-sync python -m research.routing.allocation_power \
  --dataset "$study" --evidence "$run" --output "$run/power.json"
uv run --locked --no-sync python -m pytest -q tests/test_routing_allocation.py
(cd "$archive" && shasum -a 256 -c SHA256SUMS)
for file in candidate.json fold_models.json results.json power.json; do
  cmp "$archive/$file" "$run/$file" || exit
done

env -u PYTHONPATH MPLCONFIGDIR="$scratch/mpl-cache" "$scratch/nonlinear-plots/bin/python" \
  -m research.routing.plot_allocation --evidence "$run" --output "$run/frontiers.svg"
```

Results, fit coefficients and planning output are deterministic on the
recorded numerical environment. Timing depends on the host and workload.
Use the archived timing artifact to reproduce the published figure bytes.
The [fresh evaluation specification](../../docs/research/FRESH_PAIRED_EVALUATION.md)
identifies the missing data and the required gates before evaluating
the single frozen candidate.

## Phase 4B-R.5 calibration and uncertainty

The [uncertainty study](../../docs/research/UNCERTAINTY_ROUTING.md)
reuses the locked numerical overlay and quarantined development
directory from R.4. The separate R.4 fresh-evaluation protocol and
candidate are still frozen.

```bash
export PYTHONPATH="$scratch/nonlinear-deps"
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1 MKL_NUM_THREADS=1
study="$scratch/development-only"
run="$scratch/uncertainty"
archive=research/routing/artifacts/phase4br5

uv run --locked --no-sync python -m research.routing.uncertainty_experiment \
  --dataset "$study" --output "$run"
uv run --locked --no-sync python -m research.routing.uncertainty_profile \
  --dataset "$study" --evidence "$run" --output "$run/scalar.json" --verify-only
uv run --locked --no-sync python -m research.routing.uncertainty_profile \
  --dataset "$study" --evidence "$run" --output "$run/resources.json"
uv run --locked --no-sync python -m pytest -q tests/test_routing_uncertainty.py

(cd "$archive" && shasum -a 256 -c SHA256SUMS)
for file in registration.json fold-{0,1,2,3,4}.json.gz results.json scalar.json; do
  cmp "$archive/$file" "$run/$file" || exit
done

env -u PYTHONPATH MPLCONFIGDIR="$scratch/mpl-cache" "$scratch/nonlinear-plots/bin/python" \
  -m research.routing.plot_uncertainty --evidence "$run" --output "$run/frontiers.svg"
```

Rerun the experiment with the same directory to resume from verified
folds. Probability maps, policy decisions and fits reproduce
byte-for-byte on the recorded environment. For reproducible figure
bytes, render from the archived profile. New timing depends on the host
and scheduler. The scorer and its fallback are offline research code.

## Phase 4B-R.6 research consolidation

The [generalization report](../../docs/research/GENERALIZATION.md)
includes the ablation, archive comparisons, whole-group uncertainty,
generalization checks and resource limits. The [acquisition checklist](../../docs/research/PAIRED_DATA_ACQUISITION.md)
is a companion to the frozen independent evaluation. Neither
reproduction nor preparation requires fresh prompts or model calls.

Use the existing hash-locked R.3 numerical overlay and plot
environment. Prepare the pinned R.1 development directory with only
`dataset_manifest.json`, `train.jsonl` and `validation.jsonl`. The
archived aggregate historical report supplies old held-out metrics.
The R.6 replay never opens original held-out row files.

```bash
archive=research/routing/artifacts/phase4br6
study="$scratch/development-only"
run="$scratch/consolidation"
mkdir -p "$run"
export PYTHONPATH="$scratch/nonlinear-deps"
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1 MKL_NUM_THREADS=1
uv run --locked --no-sync python -m research.routing.generalization \
  --dataset "$study" --output "$run"
uv run --locked --no-sync python -m research.routing.evidence_ledger \
  --diagnostics "$archive/results.json" --output "$run/ledger.json"
env -u PYTHONPATH MPLCONFIGDIR="$scratch/mpl-cache" "$scratch/nonlinear-plots/bin/python" \
  -m research.routing.plot_generalization --evidence "$run/results.json" \
  --output "$run/generalization.svg"
uv run --locked --no-sync python -m pytest -q tests/test_routing_generalization.py

(cd "$archive" && shasum -a 256 -c SHA256SUMS)
for file in models.json results.json ledger.json generalization.svg; do
  cmp "$archive/$file" "$run/$file" || exit
done
```

Evidence rows point to content-addressed paths inside this repository.
Use the archived diagnostics path when assembling the canonical ledger
so that the machine-readable path remains portable. Replay writes are
atomic, idempotent for identical bytes and reject changed output in an
existing directory. Both historical benchmark repetitions are preserved,
since independently repeated timing distributions vary across hosts and
schedulers.

## Phase 4C-R label-blind intake

The custodian can rebuild the historical reference from the two pinned
Parquet files and the hash-locked DuckDB overlay described under Phase
4A-R. The projection reads question stems, subject and source identity
columns. It covers all 11,759 partition requests and 70 few-shot prompts.
The reproducible SHA-256 is
`350c475e7dccf1b648f9f1bd48147e9c614d64b743c1f4cc86dfca465f5f3519`.

```bash
PYTHONPATH="$scratch/audit-deps" uv run --locked --no-sync \
  python -m research.routing.confirmation_history \
  --upstream "$scratch/upstream" --output "$authorized_store/history-core.jsonl"
```

After ratification and authorization, the custodian prepares two UTF-8
JSONL projections and registers their SHA-256 digests in a JSON manifest.
Both projections use `request_id` (an opaque SHA-256 ID), `origin`
(canonical lineage ID), `origin_row_id` (stable within that lineage),
`subject` (frozen taxonomy), and `question` (stem). Preserve historical
`origin_row_id` values as `category:parent_id` where that upstream
convention applies. Use the same lineage ID and source row identity for
aliases and derivatives. Cohort rows add `source_id`. Historical rows
add `pool`, using the generator's values for the pinned corpus and
`other-history` for any additional previously inspected prompt families.
The custodian reconciles completeness against the historical inventory.
Generate fresh request IDs with
`confirmation_intake.cohort_request_id(origin, origin_row_id)`.
Use the same opaque ID for the prompt projection, sealed intake
manifest and paired outcome rows. Commit no private projections.

The manifest fields are `schema_version` (1), `cohort_id`, `language`
(`en`), `cohort_sha256`, `history_sha256`, `history_inventory_sha256`,
`eligibility_and_taxonomy_sha256`, and `sources`. Each source declares
`source_id`, `owner`, `revision`, `release_date` (ISO calendar date),
`lineages`, `provenance_sha256`, and `rights_sha256`. Retain the records
behind those digests in the authorized store. The custodian supplies the
registered manifest checksum through a separate trusted channel.

```bash
uv run --locked --no-sync python -m research.routing.confirmation_intake \
  --manifest "$authorized_store/manifest.json" \
  --manifest-sha256 "$registered_intake_sha256" \
  --cohort "$authorized_store/cohort-questions.jsonl" \
  --history "$authorized_store/history-questions.jsonl" \
  --output "$authorized_store/intake-report.json"
```

The screen rejects unknown columns, verifies the core historical
projection and registered digests, and quarantines complete components
that touch historical lineages or linkage. The private report includes
opaque assignments, exclusions, group sizes and per-slice count checks.
Publish only authorized aggregates. Source provenance, higher-level
dependence, compatible model and scorer revisions, and cohort-specific
power still require the checks in the [acquisition checklist](../../docs/research/PAIRED_DATA_ACQUISITION.md).
