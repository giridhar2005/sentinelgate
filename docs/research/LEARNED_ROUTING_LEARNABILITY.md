# Phase 4A-R · Why the first learned router lost

**Decision.** Keep learned routing offline. There is enough development
signal to justify a future controlled comparison of incremental benefit
against a task prior and fixed mixtures. There is no fresh confirmation
of that benefit. This phase fit no new router.

## Historical baseline and data forensics

The immutable study is commit `b2f8114df2a44481f3b1d3da19344f5964162ed7`.
Its source manifest, prepared partition manifest, artifacts, plots and
negative results are preserved. Replaying the frozen numerical artifact,
drawing the historical mixture by request ID and independently
accumulating the paired group interval reproduced the test results.

| Historical test policy, 1,743 requests | Accepted | Quality | Estimated USD / 1k |
| --- | ---: | ---: | ---: |
| Always strong | 1,218 | 69.88% | 0.8551 |
| Fixed 25% cheap, historical seed | 1,213 | 69.59% | 0.6834 |
| Learned calibrated | 1,192 | 68.39% | 0.7199 |

Learned minus always-strong was −1.49 percentage points (paired 95%
interval −2.45 to −0.57). The historical locked Python 3.12 offline run
again gave 412 passes at 88.87% coverage. [Original report](LEARNED_ROUTING_RESULTS.md) ·
[Independent replay][historical]

The [forensic report][audit] checks every pinned asset, compares the
question, ordered options, reference letter and index, source identity and
subject to the independent English MMLU-ProX Parquet release, and checks
each published extraction and score against its stored letter. All 11,759
original English test questions are present for both candidates. The 70
upstream validation questions form a separate few-shot pool with zero
shared IDs or normalized question strings. The evaluation runs report
five-shot vLLM BF16 on March 14 and March 19, 2026 UTC. The named model
families, run configuration, tokenizer commits and public file digests
are known. The weight digests and upstream harness commit are unreported.
The predictions are CC BY 4.0 and the upstream benchmark release is MIT.
No prompts, completions or per-request labels were added to Git. [Prediction release](https://huggingface.co/datasets/gililior/mmlu-prox-eval-predictions/tree/7ed529332cc75dfa3700ee35cbfb802d54f779a3) ·
[Pinned MMLU-ProX release](https://huggingface.co/datasets/li-lab/MMLU-ProX/tree/8e6106a6c6ce1c5027e66cc338143cf997b2aa09) ·
[Benchmark methodology](https://aclanthology.org/2025.emnlp-main.79/)

- All 23,518 candidate outcomes are present with nonempty text. Invalid or
  out-of-range letter extraction affected 665 of the 9B and 1,244 of the
  27B outputs. A missed extraction contributes a benchmark failure.
  The stored fields cannot separate format adherence, truncation and
  incorrect content for those outcomes. There is no missingness to
  explain in this snapshot. Real provider error and missingness rates
  are unobserved.
- One question has a different answer letter and ordinal index, and two
  questions repeat option text. These defects are present upstream.
  The audit preserves the original scorer's reference and exposes the
  discrepancy. A follow-up label review must be blinded and versioned.
- At the registered lexical threshold 0.85 there are 11,506 groups,
  including 197 multi-question groups and no group crossing a split.
  The audit finds 114 repeated normalized question strings. In a
  sensitivity analysis at 0.70, 39 broader lexical components span
  historical splits. The lower threshold can overgroup differently
  scoped questions. The result makes the original independence claim
  conditional on the registered grouping rule, and paraphrases and
  templates can remain beyond either threshold.
- The corpus is a census of the pinned English benchmark test split,
  over 14 subject categories and multiple benchmark source families.
  It is a selected, mostly academic multiple-choice workload from one
  public source and one generation per candidate per question. Difficulty
  below is operational and model-pair-dependent. Neither benchmark
  overlap with model pretraining nor model stability across prompts,
  generation seeds, languages, dates or deployments is identifiable.
  The history slice is within-benchmark shift evidence from the
  original study. It is now historical.

## Paired outcomes and the exact oracle bound

| Paired result | Training (6,678) | Validation (1,787) |
| --- | ---: | ---: |
| A · both correct | 3,836 | 1,000 (55.96%) |
| B · cheap only correct | 534 | 149 (8.34%) |
| C · strong only correct | 848 | 244 (13.65%) |
| D · both fail | 1,460 | 394 (22.05%) |

Routing can alter recorded quality on 393/1,787 validation requests
(21.99%). Cheap is already sufficient on 64.30% of requests. The strong
candidate's net average advantage is 95/1,787 (5.32 points), comprising
both wins and losses. In physics the cheap model uniquely solves 39
questions and the strong model uniquely solves 26. In psychology the
counts are 3 and 21. Engineering has 60 both-failed cases among 153.
These descriptive slices do not establish repeated-generation difficulty.

The exact cost frontier starts by selecting minimum realized cost per
row, breaking cost ties in favor of correctness. Each correctness
increase then costs the gap to the other candidate for a single
currently incorrect row. With two binary outcomes every gain adds
exactly one success, so sorting these increments gives the minimum
total cost at every integer accepted-count floor. Exhaustive enumeration
on generated small instances verifies the algorithm. At always-strong
validation quality of 69.61%, hindsight can spend $0.1518 per 1,000
requests in the replay. The maximum possible quality is 77.95% at
$0.2298 per 1,000. The oracle requires realized quality and output token
counts for both alternatives. Those inputs make it a bound for this
replay and exclude it from deployable comparisons. [Frontier and subject plot][frontier] ·
[Exact frontier points and outcomes][development]

## Which quantity a router should predict

Let `a(x)` be the probability of choosing strong when the two candidates
are feasible. Define `Δ = Ys − Yc`, `τ(x) = E[Δ | X=x]`, and
`κ(x) = E[Cs − Cc | X=x]`. The expected answer quality is
`E[Yc + a(X) Δ]` and expected direct cost is `E[Cc + a(X)(Cs−Cc)]`.
For a population quality floor, the Lagrangian chooses strong where
`λ τ(x) > κ(x)`, with multiplier `λ ≥ 0`, subject to eligibility and
a frozen tie/fallback rule. If costs are constant the rule is a ranking by
benefit. A negative benefit can make the cheap model preferable even when
its absolute probability of correctness is low. When the cost order
changes the primal decision uses the full score difference.

The observed paired target is `Δ = −1, 0, +1`. Consequently
`τ = P(C|X) − P(B|X) = P(Ys=1|X) − P(Yc=1|X)`. Estimating the two
marginals, estimating paired classes, and directly regressing the signed
difference target the same conditional mean in the limit. They differ
in finite-sample variance, regularization, calibration and exposed
uncertainty. Regressing the difference is the simplest direct next
candidate. A four-class predictor exposes agreement and disagreement
probabilities but adds parameters at low support. Predicting only C
loses cheap-only harm. Ranking cheap-model failure rewards a broad
difficulty estimate that includes D. A cost-sensitive classifier
equivalently predicts the sign of observed `λΔ−(Cs−Cc)` weighted by
its magnitude, because a wrong action loses that amount in Lagrangian
utility. Such training is scenario-dependent and should follow a
separate cost-model check. [CARROT analysis](https://arxiv.org/abs/2502.03261)

Selective routing can abstain or escalate when predictions are uncertain.
A per-request calibrated correctness threshold and a population
non-inferiority margin answer different questions. Evaluation includes
abstentions as no accepted answer and every attempted model in cost.
Conservative routing can reserve strong for sparse or unsupported slices
and set thresholds against paired uncertainty on development data. It
cannot turn estimated probabilities into a correctness guarantee.
The present setup observes both alternatives under one historical
evaluation protocol. A future log with only the chosen alternative needs
a separately justified observation and evaluation design.

For a fixed cheap share, the quality gain over random assignment equals
`−Cov(I(cheap), Δ)`. This explains the difficulty estimate's limitation.
A good cheap classifier can predict both-fail requests without identifying
where selecting strong helps. A feature helps routing when it identifies
differences in expected outcomes or cost under the decision rule.

## Development evidence and failure analysis

The analysis opened only train and validation, without access to
calibration, test or history files. It used the frozen engineered
predictions, the original operating point and a subject prior estimated on
train with 100 pseudo-observations at the overall benefit. The 25% cheap
quota ranks each fixed validation batch without using its outcomes.
These diagnostic comparisons condition on the realized selections.
The original validation split was reused for model and policy
development. The intervals below describe this cohort and do not
establish confirmatory superiority.

| Validation policy | Quality | Estimated USD / 1k | Quality difference vs matched-cost expected mixture (paired 95%) |
| --- | ---: | ---: | ---: |
| Always strong | 69.61% | 0.8631 | — |
| Always cheap | 64.30% | 0.1332 | — |
| Fixed 25% cheap, seed expectation | 68.28% | 0.6806 | — |
| Fixed 25% cheap, original seed | 69.17% | 0.6756 | +0.92 pp (−0.08, +1.96) |
| Seeded random 50/50 | 66.98% | 0.4855 | +0.12 pp (−1.01, +1.21) |
| Current mapped complexity heuristic | 64.52% | 0.1358 | +0.20 pp (+0.04, +0.43) |
| Original frozen calibrated | 68.72% | 0.7187 | +0.16 pp (−0.68, +1.00) |
| Cheap confidence at 25% quota | 68.66% | 0.7368 | −0.03 pp (−0.83, +0.78) |
| Frozen marginal difference at 25% quota | 69.84% | 0.5976 | +2.16 pp (+1.08, +3.20) |
| Shrunk subject prior at 25% quota | 70.17% | 0.6104 | +2.40 pp (+1.35, +3.42) |

For matched cost and matched quality, the expected constant mixture
interpolates between the two endpoint policies. The analysis recomputes
that mixture share in each of 2,000 joint request-group resamples.
Targets beyond the mixture segment are infeasible for an exact match
and recorded as such. Conditional intervals report feasible counts.
Both last rows sit above the entire constant-mixture segment on point
quality. Their cohort-matched cheap shares by cost are 36.38% and 34.61%.
The two policies have different aggregate costs even at a 25% quota
because they select different inputs and generated lengths.

The original fixed mixture benefited from a modest average quality
gap and large price gap. The original validation draw exceeded the
constant mixture's seed-averaged quality by 0.88 points. The analytic
seed-only standard deviation was 0.48 points. On the historical test,
the expectation was 68.96% and the frozen draw achieved 69.59%.
Comparing only one lucky seed can misstate the likely mixture behavior,
and the realized historical comparison remains valid for the frozen draw.
The original learned validation policy paid more than that historical
25% mixture and lost 2.46 points of strong-only correctness while gaining
1.57 points from cheap-only requests. Its threshold did reward some real
signal, with a 0.60-point advantage at the same *cheap share*. Higher
realized cost erased most of that advantage at matched cost. The original
history replay also showed deterioration in the cheap predictor's
calibration, reinforcing the shift concern.

The frozen cheap error score had AUROC 0.418 on distinguishing B from C
among disagreements. The frozen incremental score reached 0.622 and the
subject prior 0.630. For detecting C across all examples, the incremental
score's AUROC was 0.482 and average precision 0.135 at prevalence 0.137.
Development evidence therefore supports some directional information,
with weak separation of the requests that will benefit among all
requests. Individual incremental score bins had a mean observed benefit
of −1.98 points in the lowest train-defined quintile, and 5.60 to
7.74 points in the other four. These are score strata in a reused
development cohort, with the strongest observed separation at the
low-benefit end.

Single-feature mutual information for the signed three-category target
peaked at 0.0225 bits in validation, with train-fitted quintile edges.
This is a finite-sample descriptive estimate. Pearson benefit
correlations for digit count and math indicators were around −0.07.
Word count correlated 0.818 with choice length and 0.811 with heuristic
complexity on training. Turn count was constant and the standardized
training matrix rank was 11 of 12. Exact ties among all features were
absent in validation. That does not resolve local class overlap or label
ambiguity from one response draw. SD-scaled question length shifted 3.24
training SDs for law relative to other training subjects. Directional
AUC ranged from 0.33 in philosophy to 0.69 in economics on small
within-subject disagreements. These within-benchmark checks measure
heterogeneity, with no claim of generalization to a new corpus.

The earlier matched BGE pilot used 515 training and 163 validation
requests per view. Both embedding and combined features raised
validation log loss for both correctness predictors. Learning curves
from 1,665 to 6,678 examples improved 27B log loss by about 0.0048,
while 9B log loss stayed within 0.0014. These results support testing
a different target before a larger model or encoder run. They cannot
determine whether a richer representation would predict incremental
benefit. [Frozen feature pilot][pilot] · [Signals and group comparisons][development]

## Cost and compute sensitivity

The study multiplies retokenized rendered prompt and visible output
lengths by separate integer nanodollar prices. Prices dated December 10,
2026 were 85 input and 125 output for 9B, and 260 input and 2,600 output
for 27B. Source runs were roughly nine months earlier. The artifacts
contain estimated token counts and the scenario. They contain no bill,
provider-accounted token counts, hidden reasoning cost, hardware allocation,
cache discount, provider failures or serving-overhead charge. Cost per
accepted answer uses all estimated expense over accepted answers.
[Price metadata](https://openrouter.ai/docs/api/api-reference/models/list-all-models-and-their-properties)

| Validation price scenario | Mean cheap / strong cost | Fixed 25% estimated cost change vs strong |
| --- | ---: | ---: |
| Published scenario | 0.154 | −21.14% |
| Double both cheap tariffs | 0.309 | −17.29% |
| Quadruple both cheap tariffs | 0.617 | −9.57% |
| Equal input and output tariffs across candidates, at strong rates | 0.817 | −4.58% |
| Six times both cheap tariffs | 0.926 | −1.86% |
| Eight times both cheap tariffs | 1.234 | +5.86% |

The model called cheap can cost more on individual questions or in
other pricing regimes. As tariffs converge, high switch rates may
offer little economic value. The published replay is a one-attempt
router. A cascade always pays the first attempt and adds the authorized
strong attempt when it escalates. Its expected cost is
`E[Cc] + E[I(escalation) Cs]`, and the heuristic break-even probability
`1 − E[Cc]/E[Cs]` assumes escalation independent of strong cost.
Retries and hedges require their own attempt-level ledger. A local
CPU-cost scenario would multiply CPU seconds by a stated price per
CPU-hour divided by 3,600, adjusting for resource allocation. This study
keeps compute timing and memory separate from the historical price
estimates.

On a fixed set of 32 validation prompts, four fresh processes measured
one cold and one warm pass per CPU configuration on pinned BGE.
Batch size 32 and one worker took 11.86 s cold and peaked at 747 MiB.
Batches of 8 with one, two and four workers took 4.34, 3.24 and 2.78 s,
and peaked at 451, 505 and 506 MiB. CPU work rose from 4.33 s at one
worker to 4.62 s at four while wall time fell. ONNX used one thread per
session and numerical/tokenizer threading was limited for all runs.
This compares small runs on one host. It suggests a padding and
concurrency tradeoff with diminishing improvements, without an
oversubscription claim or a serving latency estimate. Warm reads took
0.44–1.00 ms across configurations and reproduced the cold arrays
exactly within each configuration. The content-addressed batch cache
retains completed batches across interruptions. Reuse requires the
encoder, runtime, ordered inputs and batch construction to match.
No full embedding experiment was restarted. [Profile measurements][profile]

## Statistical conclusion

Paired comparisons preserve the correlation of each policy's outcome
on the same question. Independent accuracy intervals would lose that
information. The group bootstrap preserves unequal duplicate-group
sizes and the request-weighted target. It assumes different groups
represent independent draws within the defined population. Broader
lexical clusters, shared subjects and source template reuse can violate
that assumption. Original test threshold and model selections were
committed before replay. Multiple development comparisons and reuse
of validation can still favor selected specifications. Historical
test results are final and no new tuning is allowed on them.

The original calibration split had 1,170 outcomes per candidate and
1,157 groups. Two-parameter Platt calibration is feasible at that
size, but small within-subject and score-bin counts and degraded cheap
calibration on history limit precision. Absolute probability
calibration does not assess calibration of the estimated benefit.
The 1,787 validation observations correspond to an effective sample
size of roughly 1,718 under perfect dependence within the recorded
groups and independence between groups.
Future evaluation must measure paired calibration, policy selection
uncertainty and familywise slice protection. For scale, the paired
incremental-quota contrast suggests approximately 1,160 requests to
show a 2-point non-inferiority margin at zero true loss, or 4,638 at
one point of true loss, using a one-sided 5% normal approximation with
80% power and the observed cluster variance. These are planning
illustrations for one aggregate gate. Slices, multiple comparisons,
retention and comparator superiority can require more.

The most plausible explanation for the initial result is a combination
of objective mismatch, weak actionable signal in marginal confidence,
domain shifts, and a competitive cost-quality mixture. Retokenization
and a single academic source limit the conclusion's reach. The revised
[evaluation and experiment specification](LEARNED_ROUTING_PROTOCOL.md#phase-4b-r-experiment-specification)
defines the next authorized research step and how to confirm the
development finding without reusing the old test.

[historical]: ../../research/routing/artifacts/phase4ar/historical-replay.json
[audit]: ../../research/routing/artifacts/phase4ar/data-audit.json
[frontier]: ../../research/routing/artifacts/phase4ar/frontiers.svg
[development]: ../../research/routing/artifacts/phase4ar/development.json
[profile]: ../../research/routing/artifacts/phase4ar/embedding-probe.json
[pilot]: ../../research/routing/artifacts/mmlu-prox-en-v1/feature-pilot/development.json
