# Phase 4B-R.5 · Calibration, uncertainty and selective routing

## Probability and scope

Write the four class probabilities in cheap/strong order
$(p_{00},p_{01},p_{10},p_{11})$. The outcomes are both fail, strong only,
cheap only and both succeed. Cheap quality is $p_{10}+p_{11}$ and
strong quality is $p_{01}+p_{11}$. With $D=Y_s-Y_c$, the conditional
distribution of $D=(-1,0,+1)$ is $(p_{10},p_{00}+p_{11},p_{01})$.
The signed mean is $\tau=p_{01}-p_{10}$. The harmful downgrade
probability is $p_{01}$ when choosing cheap, and harmful escalation
probability is $p_{10}$ when choosing strong. For example,
$(p_{01},p_{10})=(0.12,0.02)$ and $(0.40,0.30)$ both give $\tau=0.10$,
but have different error risks. An E0 signed score estimates a moment.

The conditional outcome variance is $p_{01}+p_{10}-\tau^2$. Across
requests, $\operatorname{Var}(D)=E[\operatorname{Var}(D\mid X)]
+\operatorname{Var}(E[D\mid X])$. A Bayesian predictive decomposition
can instead condition on parameter draws at a fixed request to separate
expected outcome variance and variation of the conditional mean.
Parameter uncertainty is one form of epistemic uncertainty. The
archived single paired response per request supports estimation under
pooling assumptions across prompts. It cannot identify within-prompt
sampling variability, model-misspecification bias, provider drift or a
causal distribution-shift penalty. Cost residuals measure variability in
archived token-price estimates. A group-bootstrap interval for mean
quality concerns population averages and uses a different estimand
from predictive outcome uncertainty.

## Frozen design

Use the same 8,433 quarantined development requests, five outer folds
and original duplicate groups. Use the three R.3 base training cells
for the frozen E0 and four-logit joint MLP. Verify their archived outer
scores. Split the original calibration rotation into three disjoint
groups of approximately equal size by stable seeded hashing. Assign
ranked groups round-robin to calibration, conformal scoring and policy
selection, with all rows from each group together. Preserve historical
test, calibration and shift quarantine. Fit cost estimates on the base
training pool using the R.4 saved request-cost models. This is exploratory
reuse of all outer folds.

| Family | Registered calibrators and comparisons |
| --- | --- |
| Signed E0 | Raw signed moment, monotone affine moment and pooled-adjacent-violators isotonic moment. Moment losses only. |
| E0 probability reconstruction | Factorized sigmoid from signed score with L2 0.01, and conditional version adding log request word count with L2 0.1. Fit disagreement, strong given disagreement, and both succeed given agreement. Use a half-count smoothed constant in degenerate cells. |
| Joint MLP | Uncalibrated four-way softmax, temperature scaling on the frozen grid (including identity), and regularized four-class logit bias (L2 0.02). Calibration labels select one temperature by NLL. Use the temperature-calibrated joint distribution for all policy rules by design. |

For the ridge factorization let $a=P(Y_c\ne Y_s)$,
$b=P(Y_s=1\mid Y_c\ne Y_s)$ and $g=P(Y_c=1\mid Y_c=Y_s)$.
Compose $((1-a)(1-g),ab,a(1-b),(1-a)g)$, which is coherent even
when one conditional cell is sparse. Temperature applies to
log probabilities via $\operatorname{softmax}(\log p/T)$.
Logit bias adds one fitted constant to each class before softmax,
minimizing held calibration NLL plus a quadratic penalty.
Neither transformation invents joint probabilities from E0's raw score.
Log loss and Brier are proper distribution scores. They answer different
questions from discrimination and from utility under a spending constraint.
[Temperature scaling](https://proceedings.mlr.press/v70/guo17a.html) ·
[Proper scoring rules](https://doi.org/10.1198/016214506000001437)

Measure joint and signed NLL/Brier, both binary marginal Brier scores
and log losses, top-label and classwise ECE at 5/10/20 equal-width bins.
Use ten equal-width bins for the primary reliability table. Report
observed frequencies, predictions, row and group counts and paired
cluster-bootstrap reliability intervals. Measure signed-moment MSE,
signed reliability error, linear calibration intercept and slope,
binary Platt intercept/slope as outer diagnostics, and conditional
strong-win scores within observed disagreements. Report per-domain
diagnostics and law/physics shift probes. Secondary comparisons are
descriptive. Report the row count and behavior of rare agreement and
disagreement classes.

## Parameter and conformal uncertainty

For standardized design $Z=[1,z]$, use the signed-ridge penalty
matrix $\Lambda=n\lambda\operatorname{diag}(0,1,\ldots,1)$, with
$\lambda=0.1$. Under a homoskedastic Gaussian working likelihood and
ridge prior conditional on $\sigma^2$, the coefficient covariance is
$\sigma^2 (Z^\top Z+\Lambda)^{-1}$. Use fit residual MSE as a
plug-in variance. This approximation ignores discreteness,
heteroskedasticity and clustered dependence. Compare it with 32
group bootstrap draws using the same scaler and penalty per resampled
row. Store the coefficient covariance and use $v^\top\Sigma v$
for mean uncertainty. This avoids running multiple point models online.
The plug-in Gaussian predictive variance would add residual variance.
Report calibrated discrete outcome variance separately. Neither
approximation supplies a guarantee for the risk guard.

Use signed nonconformity $1-p(D\mid X)$ from the joint temperature
map. For group conformal take the maximum realized nonconformity
per calibration group and the order statistic at
$\lceil(m+1)(1-\alpha)\rceil$. If that index exceeds $m$, include all
classes. Include scores on the boundary. Under exchangeability of
whole calibration groups with a future group, conditional on the
independent fitted predictor, this gives finite-sample marginal
coverage of all outcomes of that future group. Sizes and composition
must be exchangeable at group level. No request-conditional,
individual-risk, or distribution-shift guarantee follows. Compare a
naive row-level diagnostic, 5/10/20% nominal miscoverage and a
32-group small-calibration control. The primary alpha is 10%.
Record simultaneous group coverage, request coverage, empirical
set sizes, empty sets, per-class recall and slice shifts.
[Conformal foundations](https://arxiv.org/abs/2411.11824) ·
[Hierarchical exchangeability](https://arxiv.org/abs/2306.06342)

Fit a standardized Mahalanobis detector with 0.1 diagonal
regularization and a fit-only 99th percentile distance cutoff. Compare
coordinate ranges from fit-only 0.5th/99.5th percentiles and report
detector flags and ensemble disagreement. Law/physics stress fits
exclude every group touching that subject from training, calibration,
conformal and policy selection and refit a width-8 joint MLP and
ridge only inside permitted groups. Feed actual held subject rows to
the stress models for forecast and coverage diagnostics. Add 256
newlines to the measured question for a structural detector probe.
Only detector behavior is assessed on transformed prompts. Do not
rescore their correctness labels. Unseen-request and shift detection
supply no correctness guarantee.

## Risk-constrained policy registration

For multiplier $\lambda$ propose strong when $\tau-\lambda\delta_c$
is positive and choose the cheaper role on ties. Use the archived
incremental-cost model and the temperature joint mean. The signed-ridge
parameter guard uses the clipped raw ridge mean with the group-bootstrap
parameter standard deviation and rejects a decision if its
$1.645$-standard-deviation interval crosses the decision threshold.
This interval is a sensitivity band. Compare probability-only,
conformal, parameter and Mahalanobis guards. Conformal requires
the absent harmful class for the proposed action. Empty sets trigger
fallback. Repeat probability-only with a 1.25 multiplier on
incremental cost (a price sensitivity, not estimated confidence).
The deterministic complexity heuristic is the fallback. Every row
uses exactly one role with recorded quality and price. Invalid or
unsupported features and probabilities trigger eligible fallback.

For each guard and each of seven mixture-share targets, search the
registered spend multiplier and harmful-probability cutoff grids
using the separate policy partition. Require at least 32 selected
requests, selected empirical harmful-action risk at most 12%, and
mean predicted cost no greater than the nominal estimated mixture
budget. Choose highest predicted complete quality among eligible
points, then greater selection coverage, lower cost and original
grid order. Use the fallback alone when infeasible and report this
case. The 12% cap limits avoidable opposite-role loss among decisions
made by the model on this exploratory workload. It does not define an
operational safety level. Report outer paired group-bootstrap risk ratio
bounds and feasibility rates separately. Tune neither calibration nor
policy using outer outcomes.

Selection coverage is the fraction handled by the learned choice.
Selective risk is the observed fraction of the selected requests
where the unchosen role would have been correct and the chosen
role incorrect. Report harmful downgrades and escalations, selected
quality, fallback quality/cost and complete quality/cost on every
eligible request. Evaluate fixed-multiplier risk-coverage grids.
Compare at fixed 50% selection coverage where achievable by a
retrospective mixture, with conditional infeasibility reported.
Compare always-cheap, always-strong, analytic mixture, deterministic
heuristic, E0, uncalibrated joint decisions, R.4 request-cost and
hindsight oracle. Use paired group-bootstrap convex envelopes for
common cost and quality. Report a multi-objective screen across
point quality, cost, measured overhead, model bytes, calibration
and harmful selection. A challenger requires +0.50 pp at matched
cost, a positive descriptive lower bound, no higher point cost
at matched quality, an outer one-sided risk upper bound at most
12%, and 2 ms local p95. The independent R.4 promotion gates
continue to govern external evaluation.

Profile identical stable 16 prompts per fold, eight repeats and
1/4/16 local worker waves. Time feature extraction, both base
scores, calibration, guard computation, policy and complete path,
keeping queue time separate from execution. Measure cold artifact
load and first route, p50/p95/p99, CPU, process RSS and serialized
state. Separate single-request numerical policy timing from the
gateway, which needs independent full-path evidence.

The frozen R.4 [fresh evaluation protocol](FRESH_PAIRED_EVALUATION.md)
and candidate remain authoritative. A future uncertainty candidate
would need its own frozen protocol before inspecting fresh outcomes.
