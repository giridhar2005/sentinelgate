# Phase 4B-R.3 · Nonlinear signed benefit

## Registration

Freeze the [numerical plan](../../research/routing/artifacts/phase4br3/plan.json)
before comparing any candidate scores. Use the 8,433 previously inspected
requests in 8,241 eligible nested duplicate groups. The five outer folds and
three inner cells per outer fold are inherited from R.1. Reserve the inherited
rotation cell and keep protected historical calibration, test and shift labels
out of the experiment. This is exploratory estimation on reused development
data. The only predictor inputs are the twelve original E0 numerical
coordinates computed from the request question and ordered options. Subject,
identity, labels and realized prices cannot enter prediction. The training
policy may use inner-only costs to set cutoffs. Keep E0's predictions and
cutoffs frozen and check its artifact and request identities.

For paired binary correctness, $D=Y_s-Y_c\in\{-1,0,1\}$. At fixed $X$,
$E[(D-f)^2\mid X]=\operatorname{Var}(D\mid X)+(f-\tau)^2$, where
$\tau=E[D\mid X]$. For repeated training sets, the second term decomposes
into squared bias and variance of the fitted prediction. Interactions may
reduce approximation bias but add variance, particularly with correlated
coordinates and relatively few disagreement events. Group counts give a
better scale for available independent information than raw row counts.
Estimate learning curves on nested 25%, 50%, and 100% prefixes of a
label-blind training-group ordering, with locked outer models and no further
tuning. Compare fit and held-out MSE, inspecting the law and physics
subject-disjoint refits as shift diagnostics without using them to select a
configuration. Their refits use the simplest registered configuration and
exclude every training group that contains a request in the stress subject.

Use exactly two configurations per family. Choose the smallest mean pooled
inner OOF benefit MSE within each family, breaking exact ties toward fewer
parameters, shallower trees or larger ridge penalty. Refit on the three
inner cells. Fit standardization on the current fitting rows only and clip
standardized coordinates to ±8 for polynomial and neural fits. Tree fits use
raw coordinates. E0 retains its frozen preprocessing. Train costs never
supervise a benefit score. Derive the seven inherited rank cutoffs from the
winning configuration's inner OOF scores and costs, with analytic tie
randomization. Reuse those cutoffs on the outer fold. A constant final score
uses the analytic mixture, preventing between-fold intercept differences
from creating an apparent ranking.

| Family | Objective and two configurations |
| --- | --- |
| Degree-two ridge | Half mean squared error plus L2 on slopes. Include linear terms, squares and distinct pairwise products. Use penalties 0.1 and 1.0. |
| Exact-split gradient boosting | Squared loss. Fit residuals with 64 additive regression trees of depth 1 or 2, shrinkage 0.05, and at least 40 fit samples per leaf. |
| Histogram gradient boosting | Squared loss, 64 stages, 32 bins, leaf L2 of 1, and the same depths, shrinkage and minimum leaf size. |
| MLP regression | A 12→8→1 or 12→16→1 tanh network. Fit half mean squared error to $D$; clip its inference score to [−1,1]. |
| MLP signed classes | Same hidden widths, three linear logits for −1, 0, +1. Fit multiclass cross-entropy. Benefit is $p_{+1}-p_{-1}$. |
| MLP joint pair | Same hidden widths, four logits for (00, 01, 10, 11) in cheap/strong order. Use joint cross-entropy. Benefit is $p_{01}-p_{10}$. |
| MLP joint with auxiliary tasks | Fit the four-way likelihood with two additional binary correctness heads and auxiliary weight 0.25 on mean binary cross-entropy. Auxiliary heads share the representation. Use the joint head alone to score benefit so all reported outcome probabilities have consistent marginals. |

For a categorical head with logits $z$, use log-sum-exp cross-entropy
$-z_y+\log\sum_j\exp z_j$, with derivative $p_j-1[j=y]$. Binary
auxiliary losses use softplus minus $yz$ with derivative (\sigma$z$-y).
The joint likelihood retains information that the signed head pools
(`00` and `11`). It estimates more quantities than needed for the
conditional benefit and can trade sample efficiency for shared structure.
For $h=\tanh(XW+b)$, backpropagate head derivatives through $W_2^\top$
and multiply by $1-h^2$; add L2 gradients to non-bias weights. Use
Glorot uniform initialization, seeded mini-batch Adam with standard
coefficients, fixed 256 rows per batch and at most 60 epochs. Monitor
unpenalized matching objective on a deterministic 20% group split within
each training subset, with eight-epoch patience and minimum loss change
$10^{-5}$. Refit from the same initialization on the complete fitting
subset for the selected epoch count. The inner scoring cell, reserved
rotation and outer fold never supply early-stopping feedback. Report
loss trajectories and independently finite-difference the gradients.

Use the frozen E0 primary (25% cheap-reference) realized cost and quality as
common targets. Maximize quality subject to cost and minimize cost subject
to quality over convex mixtures of each policy's frozen grid. Recompute the
envelopes within 2,000 paired duplicate-group bootstrap draws. Compare
against always-cheap, always-strong, analytic mixture, deterministic
heuristic, archived privileged subject prior and cost-aware oracle.
Report probability losses where applicable, paired MSE, fold and subject
slices, disagreement results and finite-difference interaction diagnostics.
At the fit-group median background, use fit-only 25th and 75th percentiles
for each feature pair and report the mixed four-point contrast. This probes
the fitted mapping and may evaluate atypical feature combinations.

A research challenger must improve matched-cost quality by at least 0.50
percentage points with its descriptive paired lower bound above zero, avoid
a higher point cost at matched quality, and meet the mandatory 2 ms p95
routing-overhead budget. Prefer the least complex eligible non-dominated
candidate; retain E0 if none qualifies. Intervals condition on the frozen
predictions and do not include retraining or experiment-selection uncertainty.
Independent paired evidence and representative gateway measurements remain
required for any promotion.

Profile the feature, score, cutoff and combined paths on the same
deterministically sampled 16 requests per outer fold (including singleton
warm runs). In fresh processes, record import/load/first decision timing,
then warm stages, process CPU and peak RSS, bounded worker concurrency at
1, 4, and 16, and artifact size. Include submission-to-decision p95.
No feature cache or provider calls are part of this research benchmark.
Report this local screen separately from gateway event-loop and fallback
verification under representative concurrency. Consider pruning or
compression only for a quality-eligible candidate that misses the
computational screen.

Exact boosting fits a shallow tree to the current negative gradient of
squared loss. Histogram boosting searches a coarser set of candidate splits
using binned gradient aggregates. Both limit the interaction depth and
regularize by shrinkage and minimum leaf size. Compare the tabular learners
using scikit-learn in a hash-locked research overlay. The released gateway
requires no new dependency. [Gradient boosting](https://doi.org/10.1214/aos/1013203451)


For quadratic ridge, use a feature map $\phi(x)$ with 12 linear and 78
degree-two coordinates. If $Z$ is the centered matrix of these coordinates,
the unpenalized intercept is recovered from the fit means and the slopes
solve $(Z^\top Z/n+\lambda I)\beta=Z^\top(D-\bar D)/n$. In exact tree
boosting, the negative gradient of half squared loss is the current
residual $D-f_{t-1}(x)$. Histogram boosting aggregates that gradient and
the constant Hessian in fit-only bins. A node with residual sum $G$ and
count $H$ has ridge-regularized leaf update $G/(H+\lambda)$ before
shrinkage. For a per-request price penalty $\lambda_c$, the expected
incremental utility of using strong is
$\tau(x)-\lambda_c E[C_s-C_c\mid X=x]$. This study instead evaluates frozen
benefit ranks with cutoffs derived from inner costs. It does not estimate
request-specific incremental cost in the scorer.

## Results

**Retain engineered signed ridge (E0) as the frozen research reference.**
All seven candidates were trained on 8,433 paired requests across 8,241
groups, including 1,769 requests where the two model answers disagreed.
Exact-split boosting produced the largest matched-cost improvement,
+0.27 percentage points (95% paired interval −0.14 to +0.67). This
missed the +0.50-point margin and the positive lower-bound gate. E0
reproduced the R.1 operating point of 70.31% at estimated $0.6769 per
1,000. On the common-cost envelope, E0 improved over the analytic
mixture by +1.39 points (95% interval +1.02 to +1.80). R.1 used its
original asymmetric matched-cost calculation and reported +1.39 points
(+0.97 to +1.80). Both versions preserve their original calculation.

| Model | Quality at primary grid point | Estimated USD / 1,000 | Quality Δ vs E0 at common cost, pp (95% CI) | Cost Δ at common quality |
| --- | ---: | ---: | ---: | ---: |
| E0 signed ridge | 70.31% | 0.6769 | 0.00 | 0.0000 |
| Quadratic ridge | 70.22% | 0.6871 | −0.11 (−0.37, +0.19) | +0.0526 |
| Exact-split gradient boosting | 70.58% | 0.6726 | +0.27 (−0.14, +0.67) | −0.0961 |
| Histogram gradient boosting | 70.38% | 0.6762 | +0.07 (−0.29, +0.44) | −0.0314 |
| MLP regression | 70.44% | 0.6853 | +0.09 (−0.19, +0.36) | −0.0200 |
| MLP signed classes | 70.30% | 0.6415 | +0.04 (−0.17, +0.26) | −0.0278 |
| MLP joint pair | 70.40% | 0.6987 | −0.02 (−0.20, +0.16) | +0.0033 |
| MLP joint + auxiliary | 70.44% | 0.6906 | +0.05 (−0.16, +0.25) | −0.0095 |
| Privileged subject prior | 71.08% | 0.6925 | +0.73 (+0.21, +1.23) | −0.2078 |

The primary grid point uses the inherited 25%-cheap **reference cost**
target. E0 routed 83.09% of observed requests to strong. The shares in
this grid index nominal prices and the outer realized fraction can differ.
Quality at common cost and cost at common quality are computed from
separate feasible envelopes. For exact boosting, the common-quality
cost interval was −$0.2290 to −$0.0009 per 1,000, conditional on
1,873 of 2,000 bootstrap draws where the candidate attained the target.
All 2,000 draws were feasible for matched-cost quality. A second seed
gave a similar matched-cost interval (−0.14 to +0.67 pp). These are
retrospective estimated list-price comparisons on historical outcomes.

Always-cheap gave 65.27% at $0.1342 per 1,000, always-strong gave 70.12%
at $0.8549, the analytic 25%-cheap mixture gave 68.90% at $0.6748,
and the existing offline heuristic replay gave 65.43% at $0.1380.
That replay uses the deterministic complexity rule to send simple
requests to cheap and other requests to strong. The
non-deployable oracle hit 78.18% at the E0 budget and can reach that
quality from $0.2237 per 1,000 by using the known outcomes and costs.
The privileged subject prior's advantage is exploratory evidence of
domain structure and its input is unavailable to a deployable scorer.
[Provider frontiers and slice metrics][results] · [Cost–quality and latency figure][frontiers]

## Model complexity and diagnostics

| Model | Fitted complexity | Pooled signed MSE |
| --- | --- | ---: |
| E0 | 13 coefficients including intercept | 0.205914 |
| Quadratic ridge | 91 coefficients including intercept. L2 = 1 in 5/5 folds | 0.206074 |
| Exact boosting | 64 trees, depth 2 in 4/5 folds. 257–623 stored split/leaf scalars including intercept | 0.205091 |
| Histogram boosting | 64 trees, depth 2 in 4/5 folds. 257–641 stored split/leaf scalars including intercept | 0.205202 |
| MLP regression | 12→8/16→1. 113/225 parameters. Epochs 9–39 | 0.206101 |
| MLP signed | 12→8/16→3. 131/259 parameters. Epochs 7–32 | 0.205808 |
| MLP joint | 12→8/16→4. 140/276 parameters. Epochs 18–32 | 0.205809 |
| MLP joint + auxiliary | 12→8/16→6. 158/310 parameters. Epochs 16–50 | 0.205793 |

The strongest MSE improvement was exact boosting, −0.000823 versus
E0 (paired 95% interval −0.001600 to −0.000042). On disagreement
requests its primary-grid quality was 63.76% against 62.46% for E0,
a +1.30-point difference (paired interval −0.57 to +3.17) before
slice-specific cost matching. At the common cost, the overall policy
difference remained smaller and uncertain. The joint neural heads had
joint log loss 1.07725 and 1.07718 without and with auxiliary tasks,
respectively. Collapsing their probabilities to signed classes gave
0.63814 and 0.63836, compared with 0.64084 for the signed MLP and
0.63289 for the privileged subject prior. The richer distributions did
not establish better routing.

Across folds, exact boosting's mean outer MSE fell from 0.20672 at
25% of fit groups to 0.20508 at full size, while mean fit MSE rose
from 0.18759 to 0.20210. The quadratic model also narrowed its
train–outer gap while remaining behind E0 at full size. The curves
condition on the full inner pool's chosen configuration and cannot
predict the effect of retuning on a smaller dataset. Convergence
curves report actual held-group monitor losses and matched-epoch
refits. They illustrate finite-budget optimization, with no claim of a
global optimum for the neural models.

The clearest boosting interaction at the median background paired
option-length spread and digit count. The mean absolute mixed
contrast was 0.0065 for exact boosting and 0.0075 for histogram
boosting, versus numerical zero for ridge. This describes model
behavior under synthetic feature perturbations. Several original
features are correlated and the perturbations need not lie on
the joint request distribution. Law and physics stress sets
contained 721 and 970 requests. Excluding their groups increased
held-out MSE across families. For E0, law MSE rose from 0.3000 to
0.3238 and physics from 0.3045 to 0.3105. Challenger stress refits
also use the simplest registered configuration, so their differences
combine domain exclusion with possible setting changes. Per-subject
policy quality and costs are available for all baselines and candidates.
[Learning curves and convergence figure][learning] · [Model and diagnostic evidence][review]

## CPU cost

The local workload used an eight-logical-CPU macOS arm64 host and
single-thread numerical library settings. Each fold used 16
label-blind requests and eight warmed repeats. A request starts with a
constructed question/options object and ends at the policy decision.
The bounded 1-, 4-, and 16-worker waves include submission and queue
time. The table gives worst-fold p95 across the five fold models.

| Model | Feature p95, ms | Score p95, ms | Complete serial p95, ms | 1 / 4 / 16 worker p95, ms | Max JSON bytes | Max process RSS, MiB |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| E0 | 0.419 | 0.008 | 0.418 | 0.443 / 0.733 / 2.001 | 1,221 | 77.22 |
| Quadratic ridge | 0.416 | 0.017 | 0.420 | 0.435 / 0.757 / 2.092 | 2,744 | 77.19 |
| Exact boosting | 0.421 | 0.026 | 0.438 | 0.447 / 0.962 / 3.802 | 8,467 | 77.52 |
| Histogram boosting | 0.419 | 0.028 | 0.431 | 0.448 / 0.909 / 3.670 | 8,646 | 77.48 |
| MLP regression | 0.432 | 0.012 | 0.441 | 0.478 / 0.789 / 1.893 | 5,898 | 77.19 |
| MLP signed | 0.418 | 0.018 | 0.428 | 0.448 / 0.745 / 2.063 | 6,475 | 77.25 |
| MLP joint | 0.417 | 0.016 | 0.425 | 0.441 / 0.750 / 2.133 | 6,840 | 77.38 |
| MLP joint + auxiliary | 0.416 | 0.018 | 0.425 | 0.449 / 0.761 / 2.111 | 7,471 | 77.25 |

The cutoff stage stayed below 0.002 ms p95. Stage p95s are measured
separately from the complete result and cannot be summed. Feature
extraction dominated isolated serial measurements. Profiling
identified character scans and regex matching in the feature path.
The numerical tree scorer evaluates tree nodes with array gathers
using fixed tree depth and bounded temporary allocations. The wave
benchmarks show the cost of running many single-request calls under
thread scheduling in addition to the kernel time. At 16 workers,
exact boosting's highest CPU time was 0.281 ms per request (1.43
core equivalents) and E0's was 0.138 ms per request (1.01 cores).
Peak process RSS includes Python, imports, the request sample and
one loaded model.

Across candidates, maximum cold artifact load ranged from roughly
0.1 to 0.4 ms and maximum first post-load routing from roughly
0.24 to 1.16 ms. Fresh process start through exit was about
346–367 ms at the maximum across folds, including interpreter
startup, imports and worker teardown. The serial and four-worker
measurements fit the 2 ms budget, while exact and histogram boosting
exceeded it at 16 workers. A repeat of the same benchmark gave
3.34 ms for exact boosting and 3.28 ms for histogram boosting. At 16 workers, E0 ranged from
1.94 to 2.001 ms and MLP regression from 1.89 to 2.30 ms across
the two runs. Both were sensitive to local scheduling. All challengers missed the quality gate, so
no pruning, quantization or distillation study was run. The local
screen does not exercise gateway scheduling or fallback.
[Measured stages, CPU, memory, throughput and concurrency][resources] · [Repeat profile][repeat]

## Critical review and limits

An independent evaluator replayed 472,248 decisions from singleton
numeric predictions and all seven cutoffs. Maximum score difference
from recorded batch predictions was $3.33\times10^{-16}$. Independent
linear programs checked 26 model–reference frontier comparisons.
Independent whole-group counting reproduced the main exact-versus-E0
bootstrap and ran an alternative seed. Cross-checks covered class
ordering, fit-versus-scalar tree precision, frozen reference cuts,
same-cohort reachability and malformed artifacts. The locked
scikit-learn trainer's numeric trees were exported to bounded JSON
and checked against its predictions, with the portable scorer tested
independently of that library. The project-only suite runs without
the research overlay or ONNX model weights.

Bootstraps resample complete duplicate groups and recompute the
request-weighted envelope. They condition on the fitted forecasts
and prices. The study uses previously inspected prompts and outcomes,
and conditional intervals omit model-family selection, refitting
uncertainty and source or provider drift. Public multiple-choice
correctness can differ from production utility. There were no new
paired provider observations in this phase. Score tolerance and
cost matching do not verify gateway event-loop impact or fallback.

RouteLLM targets related cost and quality trade-offs using preference
data and augmentation. CARROT models price and performance together
for routing. This study contributes an auditable comparison of paired
binary correctness objectives on identical inexpensive features,
with group quarantine, retrospective fixed-policy envelopes,
and a bounded inference artifact. The comparisons establish no
cross-paper performance ranking. [RouteLLM](https://arxiv.org/abs/2406.18665) ·
[CARROT](https://arxiv.org/abs/2502.03261)

## Interview explanation

The effect of switching models is signed. If both models are correct
or both are wrong, $D=0$. If only strong succeeds, $D=+1$. If only
cheap succeeds, $D=-1$. Predicting general difficulty can miss the
difference between $P(D=+1\mid X)$ and $P(D=-1\mid X)$, which
drives the expected benefit. Regressing $D$ estimates that conditional
mean directly. A joint softmax estimates four outcome probabilities and
recovers the same target by subtracting the two disagreement outcomes.

Ridge shrinks coefficients. The polynomial model adds explicit
interactions, boosting fits residuals with small trees, and a tanh MLP
learns a hidden representation by backpropagating loss derivatives.
More flexibility can reduce approximation bias and increase estimation
variance. Testing duplicate groups together and fitting preprocessing
inside each fold prevents near-identical prompts from inflating
performance. Finally, routing quality must be compared at the same
budget. If an accuracy gain requires spending more, the trade-off
moves along the frontier and may offer no improvement.

## Next experiment

Freeze E0 and the analytic mixture before obtaining fresh independent
paired outcomes. Use disjoint source and duplicate groups, preregister
quality and spend gates, and size the new study from group-level
variance and worst-slice requirements. Only consider another complexity
ablation after there is reliable evidence that it merits the
registered latency budget. No Phase 4B-R.4 work was started.

[results]: ../../research/routing/artifacts/phase4br3/results.json
[review]: ../../research/routing/artifacts/phase4br3/review.json
[resources]: ../../research/routing/artifacts/phase4br3/resources.json
[repeat]: ../../research/routing/artifacts/phase4br3/resources-repeat.json
[frontiers]: ../../research/routing/artifacts/phase4br3/frontiers.svg
[learning]: ../../research/routing/artifacts/phase4br3/learning.svg
