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
