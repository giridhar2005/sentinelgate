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
