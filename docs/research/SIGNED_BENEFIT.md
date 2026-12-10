# Phase 4B-R.1 · Signed benefit and nested policy evaluation

This registration follows the [learnability audit](LEARNED_ROUTING_LEARNABILITY.md).
The [machine plan][plan] is frozen before scoring outer predictions.
The original test, calibration and history outcomes are not experimental
inputs. All estimates below concern the historical development pool.
No deployment decision can be supported without fresh paired evidence.

## The decision problem

Each observed pair has binary exact-match outcomes `Yc,Ys` and estimated
one-attempt costs `Cc,Cs`. Signed benefit is `D=Ys−Yc` in `{−1,0,+1}`.
For pre-inference inputs `X`, linearity of conditional expectation gives

```text
τ(x) = E[D | X=x] = P(D=+1 | x) − P(D=−1 | x)
     = P(Ys=1 | x) − P(Yc=1 | x).
```

Two correctness marginals identify their difference. They do not identify
the joint outcome distribution. If `a=P(Yc=1|x)`, `b=P(Ys=1|x)` and
`r=P(Yc=1,Ys=1|x)`, then the sign probabilities are
`(a−r, 1−a−b+2r, b−r)` with
`max(0,a+b−1) ≤ r ≤ min(a,b)`. Imagining independent model errors would
add an unjustified assumption.

For eligible actions with additive risk-neutral value
`E[Y−λC]`, `λ≥0` measures acceptable quality per unit of cost.
The strong action adds conditional utility
`τ(x)−λδc(x)`, where `δc(x)=E[Cs−Cc|x]`. Choose strong when the
difference is positive. At equality either action has the same
penalized utility; the implementation favors lower expected cost and
then cheap. When `δc=0`, only the sign of `τ` matters. With negative
incremental cost a less accurate strong model can maximize penalized
utility at some penalties; strong strictly dominates when it is
cheaper and improves quality. Avoid dividing by `δc`. This rule is
pointwise for separable expected utility, with no coupled capacity,
budget or SLA across requests and both actions feasible. A constrained
population optimum needs an appropriate multiplier and can randomize
at ties. Authorization, model eligibility, capacity and spending
enforcement are outside this offline analysis. [CARROT formulation](https://arxiv.org/abs/2502.03261)

The study chooses a model before inference. A sequential policy pays
for the cheap response, observes its output and possibly a verifier,
and then pays for any strong attempt. Its benefit is defined against
keeping the existing answer, with an updated information set
`(X, cheap response, verifier signals)`. It optimizes incremental
strong-attempt cost from that state. This direct replay contains no
validated sequential verifier, reliability or counterfactual execution
data. The observed differences concern two named, historical runs
under fixed prompts, generation and scorer. They are neither an
individual invariant across repeated generations nor causal estimates
for other models, users or tasks.

## Frozen experimental design

- Run on the existing checksum-bound 0.70 nested manifest. Separately
  link the full corpus on source identity and normalized lexical
  fingerprints without using answer or response fields. Remove every
  development component touching an original test, history or
  calibration question. Publish the label-free [quarantine][quarantine]
  and keep the earlier folds and outcomes immutable.
- Use five outer folds with calibration rotated by outer index modulo
  four. On the remaining three inner cells perform grouped 3-way
  cross-fitting. Fit preprocessing on each inner training set only.
  Choose each regularization setting by pooled signed squared error
  on inner held-out scores. Break loss ties in favor of stronger
  regularization. Refit that recipe on all three inner cells.
- Select the decision cutoffs using only the selected recipe's inner
  out-of-fold raw scores and replay costs. At each registered anchor
  the target is the analytic mean cost of the corresponding constant
  mixture. Sort by descending benefit and increase the share sent
  strong until the inner spending trajectory first reaches the target;
  use a randomized tie share at the boundary. This applies a price
  comparison to variant policies while keeping the realized output
  cost out of serving features. It is a budget-indexed replay rule
  with effectively constant expected incremental cost at selection
  time. The cost-penalized utility rule above is the general
  mathematical contract. Policies may rank below zero to cover every
  descriptive budget anchor. Freeze those cutoffs, then fit a clipped
  monotone affine calibration of benefit on the separate fourth cell.
  Calibration measures predictive reliability and has no effect on
  the preselected policy actions.
- Compare B0 always cheap, B1 always strong, B2 analytic expected
  mixture, B3 existing complexity heuristic, B4 shrunk subject prior,
  B5 paired binary logistic correctness marginals, and B6 an outcome-
  and cost-aware oracle replay. The subject field comes from benchmark
  metadata and is privileged. No current gateway feature provides that
  label. Compare a privileged subject-plus-feature ridge to assess
  request-level signal beyond the subject prior. The oracle reports
  exact minimum integer cost at each accepted count. It provides a
  ceiling and does not compete as a trained policy.
- Model A fits a ridge conditional mean of signed benefit, with
  an unpenalized intercept and clipped predictions. Model B fits
  three-class log loss with L2-penalized slopes using SciPy L-BFGS,
  stable shifted log-softmax, and half a centroid observation per
  class for absent-class stability. No class reweighting is used.
  Model C fits two L2 binary models with the existing deterministic
  Newton solver. Degenerate Bernoulli labels use a half-count
  intercept. Model D shrinks three-class subject frequencies toward
  the training-wide half-count distribution, with unseen subjects
  returning the training-wide estimate. Include an intercept-only
  conditional mean. Record convergence for iterative fits and
  standardized coefficients for interpretation.
- The primary comparison is at the inner budget of B2 with 25%
  cheap. Report raw observed quality and estimated cost with
  analytic 25% mixture, and paired comparisons at matched **realized
  evaluation cost** and matched quality using interpolated expected
  policies. Such retrospective matching describes the operating
  frontier and cannot alter outer decisions. Subject comparisons use
  linear interpolation of adjacent registered anchors at matched
  cost, without choosing anchors by outer accuracy. Unreachable
  targets remain undefined. Compute 4,000 paired group bootstrap
  draws over the post-quarantine groups. Recompute matches within
  each draw and record feasible counts. These intervals condition
  on the fitted out-of-fold policies. Fold spread describes
  variability across partitions, with overlapping training sets.
  Neither quantifies the full uncertainty of refitting the pipeline
  on another population. [Nested CV rationale](https://pubmed.ncbi.nlm.nih.gov/16504092/)
- Report every registered model and anchor, including worsening
  costs, below-baseline accuracy and the smallest slices. Do not
  select a winner, rerun thresholds or expand capacity from outer
  results within this checkpoint. Record latency and memory on the
  locked CPU environment, including engineered feature extraction,
  model prediction and numerical policy overhead. Refrain from
  embedding work for this phase.

[plan]: ../../research/routing/artifacts/phase4br1/plan.json
[quarantine]: ../../research/routing/artifacts/phase4br1/quarantine.json

## Results and decision

**Keep learned routing offline.** The registered development experiment
shows request-level signal beyond a fixed mixture. The subject-only
prior used unavailable benchmark metadata and outperformed all three
request-only models at matched cost. The privileged subject-feature
hybrid did not establish an advantage over the subject prior. No fresh
independent paired holdout was obtained.

Reconciliation reproduced the earlier 11,759 complete pairs, all
1,787 historical validation outcomes (1,000 both correct, 149 cheap
only, 244 strong only, 394 neither), 77.95% historical validation
oracle, 70.17% exploratory validation subject prior, and 39 broader
lexical components crossing old splits. The 0.70 component quarantine
for this experiment then removed 32 development requests from 30
historical groups. Protected manifests were used only for label-blind
membership. The trainer received a directory containing the hash-verified
original train and validation files and their manifest. No original
calibration, test or history outcome file was present. This left
8,433 paired requests in 8,241 nested groups, distributed over
1,676, 1,654, 1,693, 1,725 and 1,685 outer rows. There were
4,824 both-correct, 680 cheap-only, 1,089 strong-only and 1,840
both-incorrect outcomes. About 79% of signed labels were zero.

### Cost and quality

The operating point in this table is the cutoff selected for the
inner 25%-cheap mixture budget. The realized cost and fraction sent
to each model can shift when that cutoff is applied to the refit
model and a new fold. The matched-cost columns remove the realized
cost difference against the analytic mixture, or against adjacent
frozen subject-prior operating points. Costs are estimated USD per
1,000 requests, derived from recorded token estimates and the
previously pinned historical list-price scenario. They exclude
router compute and do not represent billed savings.

| Policy at the registered budget | Quality | Est. cost | Δ quality vs matched-cost mixture (paired 95% CI, pp) | Δ quality vs matched-cost subject prior (paired 95% CI, pp) |
| --- | ---: | ---: | ---: | ---: |
| Always cheap | 65.27% | 0.1342 | — | — |
| Always strong | 70.12% | 0.8549 | — | — |
| Gateway heuristic | 65.43% | 0.1380 | +0.14 (+0.04, +0.24) | +0.04 (−0.06, +0.14) |
| Expected mixture / intercept-only action | 68.90% | 0.6748 | — | −2.12 (−2.51, −1.72) |
| Signed ridge | 70.31% | 0.6769 | +1.39 (+0.97, +1.80) | −0.73 (−1.22, −0.22) |
| Multinomial | 70.37% | 0.6820 | +1.41 (+1.01, +1.82) | −0.68 (−1.17, −0.17) |
| Binary marginals | 70.37% | 0.6782 | +1.44 (+1.03, +1.85) | −0.67 (−1.16, −0.17) |
| Subject prior (privileged) | 71.08% | 0.6925 | +2.05 (+1.64, +2.46) | — |
| Ridge with subject (privileged) | 71.22% | 0.6806 | +2.28 (+1.85, +2.69) | +0.18 (−0.10, +0.45) |

The post-fit review also interpolated the frozen operating points at
the **mixture's 68.90% quality**. Estimated costs per 1,000 were
$0.4077 for signed ridge, $0.4269 for multinomial, $0.4054 for binary
marginals, $0.2831 for the subject prior and $0.2800 for the hybrid.
The ridge difference versus the mixture was −$0.2671 (paired 95%
interval −$0.3252 to −$0.1859). These are comparative frontier
estimates from outer replay. Choosing a deployment threshold this
way would consume evaluation data. In the opposite direction, an
exact quality match for the primary ridge point is outside the
expected mixture's attainable range. The oracle reaches **78.18%**
at a hindsight minimum cost of $0.2237 per 1,000. It sees both
outcomes and costs, including output length. [Frontier][frontier] ·
[Primary and all operating points][results] · [Matched-quality review][review]

For signed ridge, 83.09% went to the strong model, versus 75% under
the analytic mixture. The strong model was chosen on a different set
of requests, explaining why the replay cost still nearly matched.
Among the strong selections, 87.04% had zero or negative signed
benefit. Harmful downgrades occurred on 2.15% of all requests, versus
3.23% for the expected mixture. The cost-matched gain is measurable
but most requests still have no benefit from selecting strong.
Ridge's outer-fold quality ranged from 69.74% to 70.88%.
Engineering scored 53.38% on 710 requests, 1.69 points below
always-strong. The report includes all subject counts, scores,
decision errors and the other four folds. These comparisons do not
correct for searching the full reported table. The paired intervals
condition on the actual held-out predictions, recompute matches within
each bootstrap replicate and preserve unequal group sizes. They
do not include retraining variance, overlapping fold-training
dependence or external dataset shift.

### Prediction and interpretation

| Fit | Signed MSE, raw | Signed MSE, separate affine calibration | AUROC for direction among disagreements |
| --- | ---: | ---: | ---: |
| Intercept | 0.20750 | 0.20745 | 0.500 within every outer fold |
| Signed ridge | 0.20591 | 0.20595 | 0.607 pooled |
| Multinomial | 0.20617 | 0.20624 | 0.596 pooled |
| Binary marginals | 0.20586 | 0.20591 | 0.606 pooled |
| Subject prior | 0.20367 | 0.20341 | 0.649 pooled |
| Ridge with subject | 0.20346 | 0.20328 | 0.660 pooled |

The intercept has no request-level rank signal. Its pooled rank
can vary from chance through differences in fold means. Ridge's
direction AUROC ranged from 0.587 to 0.650 within outer folds, and
its precision-recall area for detecting strong-only outcomes over
all requests was about 0.156 at 0.129 prevalence. The predictive
separation is modest even where costs improve. Affine calibration
did not improve raw ridge, multinomial or marginal MSE. The
multinomial's sign log loss and three-class Brier sum were
0.64138 and 0.34749, versus 0.63289 and 0.34425 for the subject
prior. The marginal model reports binary proper scores and the
direct model reports conditional means. Neither returns joint sign
probabilities.

All five folds selected the strongest registered L2 value (0.1)
for ridge, multinomial and binary marginals. Across the five ridge
fits, an additional training standard deviation of digits had
median signed effect −0.0271, code indicators −0.0177, and question
length +0.0133. All three signs were stable in the request-only
fits. The multinomial centroid derivatives show why some features
behave this way. Digit count increases the model's probability of
cheap-only success more than its probability of strong-only success
(+0.0117 versus +0.0023 per SD). Longer questions lower mean
predicted correctness across the two marginals (−0.0390 per SD),
while increasing the predicted benefit of choosing strong.
Question length loses that stable signed sign once subject is
included. Correlated text features and genre composition can
explain some coefficients. None identifies an intervention on a prompt
or a causal relationship. [Coefficient ranges and calibration plot][diagnostics]

### Engineering, uncertainty and review

Ridge solves a regularized Gram system in
`O(nd²+d³)` per fit and scores in `O(d)). Multinomial evaluation
costs `O(ndK)` per objective and gradient with three classes, using
limited-memory iterations. The paired binary solver uses two Newton
fits with `O(nd²+d³)` per iteration. Subject shrinkage computes
three counts per observed subject. The recorded multinomial refits
converged in 18–20 iterations, and the binary refits in 4 and 5.
There is no feature encoder or GPU in the experiment.

On locked Python 3.12.16 with NumPy 2.5.4 and opt-in SciPy 1.18.1,
engineered extraction took 0.72 s across the 8,433 rows. Fitting
and selecting ridge across all folds took 0.029 s, the binary
marginals took 0.213 s, and multinomial took 0.867 s. Across the
five folds, ridge feature extraction plus single-request selection
had p95 of 0.217–0.257 ms. Scoring and cutoff application alone
had maximum fold p95 of 0.0116 ms. Full experiment process peak
was 260 MiB, including bootstrap and serialization. These are
single-threaded, in-process CPU measurements. They establish no
gateway concurrency or live-provider latency. [Recorded resource measurements][resources]

Two independent runs and a partial resume reproduced the
registration, OOF predictions, model parameters and aggregate
outcomes byte-for-byte. The completed run's scalar reviewer
independently evaluated 354,186 archived action probabilities,
reconstructed signed means from stored probability vectors, and
recomputed primary scalar quality and cost from the paired outcomes.
It also checked the exact oracle ceiling. The initial review
caught the intercept-only score variation across inner folds
inducing a spurious request-dependent cutoff at refit. The
correction treats constant final scores as the registered analytic
mixture. Every nonconstant model's forecasts and policy actions
matched the first run exactly. Original Phase 4 and Phase 4A-R
artifacts and production sources compare byte-for-byte against their
baseline. JSON or compressed JSON artifacts contain numerical
parameters and out-of-fold predictions keyed by opaque request IDs.
They omit question text, responses and outcome labels.
[Out-of-fold predictions][oof] · [Numerical models and training records][models]

## Short teaching guide

**Signed benefit.** On a question where both candidates get the same
answer score, moving the request buys no recorded quality even when
the question is difficult. When the answers differ, the sign tells
whether the strong choice helps or harms. The target subtracts the
cheap outcome from the strong one. This is the quantity a selector
needs to compare with additional cost.

**Conditional expectation.** The router has no future correctness
label. It can estimate the average signed difference among requests
with similar features. A predicted benefit of 0.08 means eight
additional exact matches per 100 comparable requests in expectation
under the fixed protocol. It says nothing certain about one request.
Squaring prediction error has the conditional mean as its
population minimizer. Predicting the full distribution instead adds
information about disagreement and uncertainty.

**Regularization.** Ridge adds an L2 penalty for large coefficients.
Scaling numeric columns on training data gives the penalty a comparable
meaning across feature units. The model trades some fit to individual
training examples for smaller fluctuations across datasets. Here the
request-only fits all favored the strongest tested penalty, and the
more flexible multiclass objective gave no clear routing advantage.

**Cost-sensitive selection.** Suppose strong costs enough extra that
your penalty is five points of expected quality. For a request with
cheap/strong correctness probabilities of 55% and 57%, the two-point
gain leaves cheap ahead on penalized utility. With probabilities of
80% and 92%, the twelve-point gain justifies strong. If the strong
route is cheaper, the sign of the cost difference reverses its role
in the calculation. An authorized cheaper fallback and a separate
budget check still belong to the runtime.

**Next experiment for Phase 4B-R.2.** Obtain a fresh paired cohort
and pre-register separate evaluations with and without genuinely
available task metadata. Carry signed ridge as the minimal
request-only candidate and compare it with the analytic mixture and
a subject prior only where obtaining that subject at decision time
is realistic. Freeze a budget cutoff and validate realized cost
against it, because the OOF rank cutoff did not preserve the desired
cost exactly after refitting. If the subject prior cannot be used
outside the benchmark, retain it as a privileged ceiling. Collect
fresh outcomes before tuning category proxies or testing larger
representations. A separate release date does not change these
evidence requirements.

[frontier]: ../../research/routing/artifacts/phase4br1/frontier.svg
[diagnostics]: ../../research/routing/artifacts/phase4br1/diagnostics.svg
[oof]: ../../research/routing/artifacts/phase4br1/oof.json.gz
[models]: ../../research/routing/artifacts/phase4br1/models.json.gz
[results]: ../../research/routing/artifacts/phase4br1/results.json
[review]: ../../research/routing/artifacts/phase4br1/review.json
[resources]: ../../research/routing/artifacts/phase4br1/resources.json
