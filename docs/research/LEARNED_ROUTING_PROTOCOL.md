# Learned inference routing · Phase 4 research protocol

## Question and hypotheses

Can a lightweight, CPU-executable calibrated model reduce estimated inference
cost while preserving a predefined fraction of strong-model answer quality
on unseen prompt groups?

The primary experiment replays published English multiple-choice outcomes for
Qwen3.5-9B and Qwen3.5-27B under a fixed token-price scenario. The cheap and
strong roles were selected before viewing held-out outcomes, using model scale,
a common family and the published price ordering. These names denote the two
candidates. Measure their relative accuracy using the registered baselines.

- **H1.** A per-candidate logistic predictor can find a cheaper policy than
  always-strong at the chosen quality floor.
- **H2.** It can improve the matched-cost or matched-quality frontier over an
  input-independent mixture and the deterministic SentinelGate heuristic.
- **H3.** Frozen embeddings or calibration can improve specific predictive or
  policy metrics. Report either result when they fail to help and measure shift.
- **Null.** Any observed cost reduction at the quality floor is explained by
  sampling variation or is achievable by a simpler fixed policy.

The contribution being tested is the combination of split discipline,
calibrated constrained policy and deployment-compatible CPU artifacts.
The study claims no academic priority.

## Prior work

RouterBench replays recorded model outcomes at fixed prices. Its supervised
predictors use k-nearest neighbors and an MLP with prompt embeddings. Its
predictive policy trades predicted score against cost, and its retrospective
oracle sees all outcomes. Per-task random splitting motivates our grouped
split and separate subject shift. Its cascade also illustrates how an
answer-scoring assumption changes costs and attainable quality. [RouterBench paper](https://arxiv.org/abs/2403.12031)

RouteLLM uses pairwise preferences from Chatbot Arena and augmented
preference data. It evaluates similarity-weighted ranking, matrix
factorization and neural classifiers, with random routing as a baseline.
Its win-rate threshold and call-performance metrics concern a particular
weak/strong model pair and preference or benchmark target. This study
estimates each model's correctness separately. RouteLLM's contamination
check motivates explicit deduplication of prompt groups. [RouteLLM paper](https://arxiv.org/abs/2406.18665)

LLMRouterBench reports that several modern routers struggle to reliably beat
simple baselines under a unified replay protocol. RouterArena distinguishes
training inputs from its evaluation-only benchmark and evaluates models
over broad tasks. These findings support matched-cost fixed mixtures,
paired inference and a clearly scoped evaluation. [LLMRouterBench paper](https://aclanthology.org/2026.findings-acl.1881/) · [RouterArena paper](https://openreview.net/pdf?id=9HsaIi4ngF)

## Objective and decision rule

Let `A(x)` be the set of enabled candidates that satisfy authorization,
availability, capabilities, policy, deadline and budget feasibility for
request `x`. Once a candidate is chosen, the existing accounting service
owns reservation and settlement. A router estimate never authorizes spending.

For each eligible candidate `m`, estimate `p_m(x) = P(Y_m = 1 | X = x)`
where `Y_m` is exact-match correctness under the recorded protocol. Use
`ĉ_m(x)` as an expected cost estimated from development inputs and training
outcomes. Observed output length and the replay cost of an individual
candidate are outcomes and stay outside the decision. The first policy can
use each model's mean training cost as its estimate.

At threshold `τ`, select the minimum expected-cost candidate among eligible
models with a calibrated probability at least `τ`. Break an exact cost tie
by the registered candidate order. If none qualify, explicitly record
escalation and choose the eligible strong candidate as an override where the
configured policy allows it. Otherwise abstain. A missing prediction or an
unsupported task bypasses learned routing and uses the existing deterministic
request policy. Calibration error and distribution shift can make even a
high estimated probability unreliable.

The population objective is to minimize `E[C(π(X))]` subject to
`E[Y(π(X))] ≥ max(Q_strong − 0.02, 0.97 × Q_strong)`. `Q_strong` is the
empirical always-strong accuracy on the same evaluation population. For a
served request the estimator uses that candidate's recorded outcome and
estimated list-price cost. Direct abstention counts as zero accepted answers
to prevent inflating quality via selective coverage. A chosen candidate's
missing outcome is labeled missing and shown in sensitivity bounds. The
primary paired analysis uses complete source observations and reports
missingness before applying that restriction. Failures and recorded
empty responses remain in the paired denominator.

| Quantity | Meaning |
| --- | --- |
| Predicted correctness | A calibrated conditional estimate under the registered benchmark protocol. |
| Human preference | The probability an annotator chooses one answer over another under a stated comparison. This dataset has no human preference labels. |
| Task score | A single published binary exact-match observation per model and question. |
| Quality retention | The ratio of realized policy accuracy to always-strong accuracy on the same requests. |
| Statistical uncertainty | Sampling variation estimated from request groups. It does not cover systematic price, proxy-cost or distribution bias. |

## Locked analysis plan

Use train for feature transforms and weights, validation for estimating
the policy frontier and choosing the operating point, and calibration for
the probability maps. Freeze feature settings, artifacts and thresholds
before reporting grouped test or subject-disjoint history results. No
question, reference, candidate response or observed expense enters features
through its label fields. Pre-decision inputs are the unadorned question
and choice strings. Metadata such as task category and source identity is
reserved for grouping and reporting.

Register always-cheap, always-strong, seeded 50/50 random, a constant
mixture at matched quality or cost, and the deterministic SentinelGate
complexity heuristic mapped from its simple/complex decision to the
registered pair. Also report the hindsight oracle that chooses the cheapest
correct candidate and chooses the cheapest observed candidate if neither
answer is correct. This is an analytical bound that uses outcome information.

Start with L2-regularized logistic models for engineered features, pinned
frozen BGE embeddings, and the concatenation. Compare fixed regularization,
sample-size learning curves, raw probabilities and sigmoid calibration.
Use the same training groups for a given ablation. Only add a more complex
architecture if simpler models establish a reason to do so.

Estimate intervals by resampling request groups jointly across candidates.
Use 2,000 replicates with a recorded seed and percentile 95% intervals.
Report absolute accuracy and cost differences alongside cost ratios,
cost per accepted answer, model shares, escalation and abstention, and
worst subject slices. Distinguish valid-score coverage from execution
reliability. Report Brier score, log loss, precision/recall, AUROC and
AUPRC where both labels exist. Use 10 equal-width probability bins for
expected calibration error and plot counts with reliability and risk–coverage
curves. For a test success use the lower one-sided 95% limits of paired
accuracy difference and quality retention against the registered floor,
and require at least 10% lower mean cost with a paired interval excluding
no savings. Require non-inferiority within 5 percentage points in each
pre-specified subject with at least 100 held-out request groups, reporting
simultaneous uncertainty if making a claim across slices. Measure the
router's own CPU latency and peak memory separately. The existing proposed
serving target is 2 ms p95 under realistic concurrency.

A benchmark-specific win supports another controlled study. Failure to
beat the fixed mixture, susceptibility to shift, wide intervals, or a
failed quality gate remains a reportable outcome.

## Source and validity limits

The selected release attributes the questions to MIT-licensed MMLU-ProX
and publishes predictions under CC BY 4.0. The prepared dataset retains
English questions and ordered choices, exact-match outcomes and derived
token estimates for the two recorded models. Source responses, reasoning,
references and full rendered few-shot prompts stay out of prepared outputs
and Git. The source release does not report weight commit SHAs. The
manifest records pinned evaluation files and separate tokenizer revisions
without claiming that the tokenizers prove the weight revisions. The
recorded runs use vLLM BF16, five-shot prompts and a 512-token generation
limit. [Prediction release](https://huggingface.co/datasets/gililior/mmlu-prox-eval-predictions/tree/7ed529332cc75dfa3700ee35cbfb802d54f779a3) · [MMLU-ProX license and methodology](https://huggingface.co/datasets/li-lab/MMLU-ProX) · [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)

RouterBench code carries MIT terms. Its separate data release does not
identify a dataset license in the inspected card. Exclude its data pending
an explicit use grant. LLMRouterBench's maintainers limit their benchmark
archive to noncommercial academic research and reproduction. RouterArena
is evaluation-only. Neither is used for development here. [RouterBench data card](https://huggingface.co/datasets/withmartian/routerbench) · [RouterBench code](https://github.com/withmartian/routerbench) · [LLMRouterBench clarification](https://github.com/ynulihao/LLMRouterBench/issues/5) · [RouterArena evaluation policy](https://github.com/RouteWorks/RouterArena)

Cost is a replay scenario. The current pinned tokenizer retokenizes
published rendered inputs and recorded text outputs for each model. Hidden
or omitted tokens, provider-specific accounting, actual serving overhead
and prices at the time of the source runs are not observable. The comparison
uses a dated public list-price snapshot in integer nanodollars. It never
implies a bill, live performance or a saving under another provider's
accounting. [OpenRouter model-list documentation](https://openrouter.ai/docs/api/api-reference/models/list-all-models-and-their-properties)

Questions may have appeared in model pretraining, regardless of router
split integrity. The lexical check misses paraphrases with limited
wording overlap. History is a subject shift inside the same benchmark.
The English multiple-choice score, one generation per candidate, dated
cost scenario and absence of production failure labels limit external
validity. Inputs come from the published benchmark and carry no
SentinelGate telemetry or live provider requests.
