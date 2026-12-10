# Model card · MMLU-ProX engineered router

**Identity** · `mmlu-prox-en-v1-engineered-platt`, numerical artifact schema 1.

**Disposition** · Offline research only. The candidate failed the
predeclared held-out quality gates. Serving promotion is blocked.

## Intended use

Reproduce a routing experiment for English multiple-choice inference
with 2–10 options and the registered Qwen3.5-9B and Qwen3.5-27B benchmark
runs. The predictors estimate the probability of a model's first recorded
answer matching the benchmark reference. These probabilities do not
describe human preferences, general-purpose answer quality, service
availability, or the quality floor of a live deployment.

## Training and decision policy

Two L2 logistic predictors use 12 engineered features of the question
and ordered options, including the existing SentinelGate complexity
score. The scaler and predictors were fitted on 6,678 training prompts.
Regularization was chosen with the 1,787-row validation partition.
Separate Platt maps were fitted on the 1,170-row calibration partition.
At 0.74, the policy considers the lower expected-cost candidate first.
If neither predictor clears the threshold, the frozen replay selects the
strong candidate. The [dataset protocol](LEARNED_ROUTING_PROTOCOL.md)
records the grouped partitions, source terms and exact-match scoring.

The [numerical artifact][policy] contains ordered features and
candidates, scale and regression parameters, calibration, threshold,
software versions, and hashes binding the dataset manifest, fit, freeze
and evaluated results. The linked [original fit][weights] records the
complete training configuration. The [verification report][verification]
records prediction and action parity. Two exports of the numerical
artifact were byte-identical. Validation parity covered all 1,787 rows,
with no differences in chosen candidate or override disposition and a
maximum probability difference of 2.22 × 10⁻¹⁶.

## Observed limits

On the 1,743-request test split, learned routing achieved 68.39% quality
versus 69.88% for always-strong and 69.59% for a fixed 25% cheap mixture.
The learned policy's estimated cost was 5.35% higher than the latter.
Quality floors also failed on the 381-request history shift, where the
calibrated cheap predictor's log loss increased relative to its raw
probabilities. The [results](LEARNED_ROUTING_RESULTS.md) give paired
intervals, group counts, calibration plots and subject results.

Data covers one English benchmark, two related models and one recorded
generation per candidate. Upstream model-weight digests are unknown.
Costs use a pinned historical list-price replay with retokenized text.
There are no billed inference observations or operational-quality
estimates. The artifact has no embedding dependency. The BGE comparison
was restricted to a matched development pilot after measuring CPU cost.
General chat, personalized tasks, tools, multilingual and multimodal
requests have no validated model behavior in this study.

[policy]: ../../research/routing/artifacts/mmlu-prox-en-v1/policy/policy.json
[weights]: ../../research/routing/artifacts/mmlu-prox-en-v1/primary/weights.json
[verification]: ../../research/routing/artifacts/mmlu-prox-en-v1/policy/verification.json
