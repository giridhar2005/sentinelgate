# Learned routing results

This experiment replayed recorded responses from Qwen3.5-9B and Qwen3.5-27B
on English MMLU-ProX multiple-choice questions. Quality is mean binary exact
match against the benchmark reference. Costs use retokenized recorded inputs
and outputs at a pinned December 10, 2026 OpenRouter list-price scenario.
They are historical-run estimates under that scenario, and no inference was
billed. The [registered protocol](LEARNED_ROUTING_PROTOCOL.md) documents
provenance and the evaluation contract.

## Frozen decision and baselines

Independent validation reproduced the fixed 25% cheap mixture at 69.17%
quality versus 69.61% for always-strong, with 21.73% lower estimated cost.
The primary learned policy uses full-data engineered features, two L2
logistic predictors, separate Platt maps fitted on 1,170 calibration rows,
and a 0.74 predicted correctness threshold selected on validation. If no
candidate meets that threshold, the replay escalates to the strong model.
The raw-probability ablation uses its own frozen threshold of 0.70. Commit
`ab0461e` froze both operating points, the threshold grid and a 19.78%
cheap mixture targeted to match the learned policy's validation cost.

| Policy | Test quality | Test USD / 1k | History quality | History USD / 1k |
| --- | ---: | ---: | ---: | ---: |
| Always cheap | 66.21% | 0.1351 | 57.74% | 0.1982 |
| Always strong | 69.88% | 0.8551 | 71.92% | 0.7674 |
| Seeded random | 67.41% | 0.4999 | 66.14% | 0.4981 |
| Fixed 25% cheap mixture | 69.59% | 0.6834 | 68.50% | 0.6243 |
| Validation-matched cost mixture | 69.88% | 0.7173 | 69.03% | 0.6569 |
| Gateway complexity heuristic mapped to two candidates | 66.32% | 0.1384 | 59.58% | 0.2410 |
| Raw engineered policy | 68.39% | 0.7089 | 70.08% | 0.6604 |
| **Frozen calibrated policy** | **68.39%** | **0.7199** | **70.34%** | **0.6665** |
| Oracle with access to both outcomes and costs | 79.17% | 0.2195 | 75.07% | 0.2921 |

The held-out test contains 1,743 paired requests from 1,706 request groups.
History contains 381 requests from 325 groups. All held-out observations
had both outcomes. The learned test policy picked the cheap model 27.25%
of the time, escalated for 51.81%, and abstained on zero requests under
the registered override. It produced 1,192 exact matches at an estimated
$0.001053 per accepted answer. On history those figures were 20.47% cheap,
65.88% escalated, zero abstentions and $0.000948 per accepted answer.

## Paired comparisons and gates

Intervals use 2,000 paired bootstrap replications over request groups.
In each replication the same groups contribute to both policies.

| Split and comparison | Quality difference in percentage points (95% CI) | Cost change (95% CI) |
| --- | ---: | ---: |
| Test vs always strong | −1.49 (−2.45, −0.57) | −15.81% (−17.49%, −14.23%) |
| Test vs fixed 25% | −1.20 (−2.58, +0.06) | +5.35% (+1.97%, +8.69%) |
| Test vs matched-cost mixture | −1.49 (−2.75, −0.34) | +0.37% (−2.68%, +3.38%) |
| History vs always strong | −1.57 (−3.38, 0.00) | −13.14% (−16.25%, −10.31%) |
| History vs fixed 25% | +1.84 (−0.53, +4.29) | +6.77% (+1.53%, +12.05%) |
| History vs matched-cost mixture | +1.31 (−0.81, +3.66) | +1.47% (−3.13%, +6.13%) |

The test retained 97.87% of always-strong quality. Its one-sided lower
bound was 96.78% and the quality difference lower bound was −2.25 points.
History lower bounds were 95.80% and −3.03 points. Both splits passed
the cost gate and missed the registered 97% retention and −2 point
absolute margins. The test also failed the supported-subject guard. Its
largest observed subject drop was psychology at −5.88 points (119 groups,
simultaneous lower bound −13.45). Math and economics fell 3.79 and 2.46
points respectively, with simultaneous lower bounds below −5 points.
History is one subject and passed the wider slice guard.

The matched-cost mixture matched always-strong test quality and had a
slightly lower point cost than the primary. The fixed 25% policy had
higher observed quality and lower estimated cost on the test split. On
history the learned policy's quality advantage over those mixtures was
uncertain at the observed costs. The oracle uses unavailable
counterfactual outcomes and provides headroom for the benchmark only.

## Calibration and ablations

| Split | Predictor | Brier raw → calibrated | Log loss raw → calibrated | ECE raw → calibrated | Calibrated AUROC / AP |
| --- | --- | ---: | ---: | ---: | ---: |
| Test | 9B | 0.2143 → 0.2142 | 0.6194 → 0.6203 | 0.0309 → 0.0233 | 0.624 / 0.738 |
| Test | 27B | 0.1977 → 0.1985 | 0.5825 → 0.5839 | 0.0296 → 0.0269 | 0.650 / 0.789 |
| History | 9B | 0.2682 → 0.3004 | 0.7407 → 0.8457 | 0.1532 → 0.2230 | 0.581 / 0.648 |
| History | 27B | 0.2707 → 0.2448 | 0.7622 → 0.6913 | 0.2247 → 0.1646 | 0.593 / 0.783 |

ECE weights absolute calibration gaps over ten equal-width probability
bins by their observed row counts. A lower test ECE coexisted with
slightly higher test log loss. Calibration worsened the cheap predictor
on history, illustrating the shift limit. Its ranking also remains modest
and it estimates correctness separately for each model. A model's marginal
probability does not directly estimate which candidate will be correct on
a particular request. In test replay the raw policy matched the primary's
accepted count at lower point cost. Threshold sweeps below are descriptive
and the registered operating points remain fixed.

The training-size ablation used 1,665, 3,338 and 6,678 requests. Validation
log loss improved from 0.6009 to 0.5961 for the 27B predictor and stayed
around 0.643–0.645 for the 9B predictor. On the matched development pilot
of 515 train and 163 validation requests, the frozen BGE and combined views
both increased log loss for both candidates and added CPU overhead. Full
embedding extraction was stopped for computational cost. Architecture
comparisons are limited to these feature views with L2 logistic regression.
The benchmark is English multiple choice from one source and two related
models, with unresolved upstream weight digests. It does not establish
performance for general chat, other providers, or changed model revisions.

## Reproduction and artifacts

Verified aggregate artifacts include the [frozen plan][plan], [held-out
results][results], [cost-quality plot][frontier], [reliability and
risk–coverage plot][calibration] and [SHA-256 manifest][checksums]. The
[research README](../../research/routing/README.md) gives the locked
commands to reproduce the freeze, scored replay and figures.

**Promotion decision.** The calibrated model fails its predeclared
quality gates and loses to the simple mixtures on the primary held-out
test. Keep the deterministic gateway route and exclude these held-out
partitions from future policy selection.

[plan]: ../../research/routing/artifacts/mmlu-prox-en-v1/evaluation/frozen-plan.json
[results]: ../../research/routing/artifacts/mmlu-prox-en-v1/evaluation/heldout.json.gz
[frontier]: ../../research/routing/artifacts/mmlu-prox-en-v1/evaluation/cost-quality.svg
[calibration]: ../../research/routing/artifacts/mmlu-prox-en-v1/evaluation/calibration.svg
[checksums]: ../../research/routing/artifacts/mmlu-prox-en-v1/evaluation/SHA256SUMS
