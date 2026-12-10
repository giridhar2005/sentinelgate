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
  --dataset "$scratch/prepared" --output "$scratch/development"
```

Pass `--features engineered` for the weight-free development variant. The
JSON outputs contain numerical coefficients and validation results. They
are research artifacts and the production router does not load them.
