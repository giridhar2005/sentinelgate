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

## Exploratory results

**Retain E0 and the analytic mixture for the already frozen independent
comparison.** The best uncertainty-aware matched-cost improvement was
the cost-stress rule's **+0.088 percentage points** (paired 95% CI
**−0.157 to +0.323**). This missed the +0.50-point evidence gate.
No uncertainty-aware challenger is eligible for external evaluation.

The worktree reproduced the R.4 baseline of 491 offline tests at 88.87%
runtime coverage. E0 replayed at 70.31% and estimated $0.6769 per 1,000.
The R.4 request-cost dual replayed at 70.32% and $0.6686, with +0.028
points at E0 cost (−0.076 to +0.185), below the same +0.50-point gate.
R.4 request-cost latency was 0.237 ms serial p95 and 1.775–1.813 ms
16-worker p95, with 2,711 bytes of model and configuration.
The prior lock checks, historical negatives, and frozen fresh
specification are preserved. Existing Starlette and Python 3.13
SQLite warnings remain visible.

### Calibration and proper scores

| Probability estimate | Joint NLL | Joint Brier | Signed NLL | Top-label ECE, 10 bins |
| --- | ---: | ---: | ---: | ---: |
| Uncalibrated joint MLP | 1.07725 | 0.57525 | 0.63814 | 1.87% |
| Temperature-scaled joint | 1.07908 | 0.57614 | 0.63915 | 2.01% |
| Regularized class bias | 1.07906 | 0.57579 | 0.63937 | 2.42% |
| Factorized ridge sigmoid | 1.11934 | 0.60226 | 0.65312 | 1.49% |
| Conditional ridge sigmoid + log length | 1.11080 | 0.59619 | 0.65021 | 1.22% |

Temperature was 1 in four folds and 0.8 in one. Its NLL difference
against the frozen joint was +0.00182 (paired 95% interval +0.00010
to +0.00344). Class-bias difference was +0.00180 (+0.00001 to
+0.00356). The lower class-conditional ECE from log length accompanied
a substantially worse proper score. With 20 bins its top-label ECE
rose from 1.22% to 2.46%. A coarser histogram can offset overconfidence
in a stratum against underconfidence elsewhere. In the 1,769 observed
disagreements, the conditional strong-win AUROC was 0.608 for the raw
joint and 0.610 for temperature. This diagnostic conditions on a
label unavailable at routing time.

Raw ridge signed MSE was 0.205914, with affine at 0.206076 and
isotonic at 0.207607. The ten-bin signed reliability errors were
0.00167, 0.00394 and 0.01163 in units of signed benefit. E0's lower
moment error supplied no identification of the four class probabilities.
The inherited uncalibrated R.1 signed classifier had signed NLL
0.64138 and signed Brier 0.34749. The inherited separate marginals
had cheap/strong Brier scores 0.21717/0.19980. Raw joint marginals
scored 0.21522/0.19801. Both historical controls keep their archived
policies and probability spaces. No additional candidate was tuned
against the outer results.

The published reliability bins retain predicted and observed
frequencies, request counts, duplicate-group counts and descriptive
group intervals. In temperature outputs, cheap-only had a mean
forecast of 7.94% versus an observed 8.06%. Both-succeed was forecast
at 58.13% versus observed 57.20%. An aggregate marginal agreement
can coexist with poor decisions on a particular request. Natural-log
loss uses a $10^{-15}$ numerical probability floor. Multiclass Brier
is the sum across classes. [Calibration and reliability evidence][results]

### Parameter, outcome and coverage diagnostics

At the median prompt the estimated discrete outcome standard
deviation was **0.4336**. Approximate uncertainty in the fitted
mean was **0.0131** under the plug-in Gaussian posterior and
**0.0124** under the grouped parameter bootstrap. Their 5th–95th
percentile ranges were 0.0103–0.0337 and 0.0090–0.0350, respectively.
These amounts are conditional on the fitted feature design and
recipe. Narrow model-parameter bands coexist with much larger
outcome dispersion and provide no bound on bias or shift.

| Conformal method | Nominal target | All-outcomes group coverage | Request coverage | Mean set size |
| --- | ---: | ---: | ---: | ---: |
| Group maximum | 95% | 95.04% | 95.11% | 2.211 |
| Group maximum | 90% | 89.77% | 89.96% | 1.748 |
| Group maximum | 80% | 79.47% | 79.78% | 1.041 |
| Naive row threshold | 90% | 89.66% | 89.85% | 1.734 |
| Group maximum, 32 groups | 90% | 94.21% | 94.31% | 2.150 |

The primary group set included **100% of agreements**, **66.57%
of strong-only outcomes**, and **28.97% of cheap-only outcomes**.
Whole-group coverage had a descriptive paired-group 95% interval
of 89.15% to 90.43%. The method used 3,375 singleton, 3,805
two-label and 1,253 three-label sets.
A near-nominal marginal estimate can be dominated by agreement.
At the 80% target the group method produced 24 empty sets. Empty
sets are routed to fallback. Larger 32-group sets illustrate
discrete order-statistic conservatism on this particular split.
Coverage pooled across reused outer folds is descriptive. The
whole-group exchangeability argument applies to a fixed split and
does not imply classwise inclusion or correct routing.

Held-out Mahalanobis flags and any-coordinate range breaches were
0.97% and 5.61%. Adding 256 newlines triggered both detectors on all
tested prompts. That synthetic shift probes a feature direction the
detector can see. Under domain exclusion, pooled-within-subject
group coverage moved from **90.68% to 89.57%** for law and
**83.52% to 80.81%** for physics. Joint log loss rose from 1.338 to
1.406 and 1.235 to 1.284, respectively. The disjoint stress probes
also fix MLP width to eight, so they do not isolate training-domain
removal from model specification in folds whose archived network
had more units. Mahalanobis flagged 8.60% of the law shift and
0.62% of the physics shift. The physics loss and coverage results
expose a detector blind spot. [Coverage and per-fold stress evidence][results]

### Decision risk and full routing utility

With a selection indicator $g$ and conditional opposite-action harm
$h$, the risk constraint is $E[gh]/E[g]\le r$ when selection is
nonempty. Equivalently $E[g(h-r)]\le0$. A Lagrangian can penalize
that expression and $E[C]-B$ while rewarding expected complete
quality and enforcing its floor. Contextual randomization gives
finite linear constraints when action forecasts and fallback
outcomes are fixed. This experiment instead searches a bounded
grid with empirical harm and predicted spend on the separate
policy set. Descriptive outer upper bounds are a statistical
screen, and eligibility or admission quotas remain hard
operational constraints outside this offline optimization.

| Primary policy | Complete quality | Estimated USD / 1,000 | Selection | Harm among selected | Risk upper 95% |
| --- | ---: | ---: | ---: | ---: | ---: |
| Frozen E0 | 70.31% | 0.6769 | 100.00% | 7.87% | 8.35% |
| R.4 request-cost | 70.32% | 0.6686 | 100.00% | 7.86% | 8.34% |
| Raw joint decision | 69.94% | 0.6132 | 100.00% | 8.24% | 8.71% |
| Probability | 70.16% | 0.6163 | 95.61% | 7.64% | 8.11% |
| Conformal | 69.95% | 0.6330 | 80.71% | 6.64% | 7.11% |
| Parameter | 70.16% | 0.6280 | 79.90% | 6.92% | 7.41% |
| Mahalanobis | 70.19% | 0.6147 | 94.78% | 7.54% | 8.02% |
| Incremental-cost stress | 70.19% | 0.6108 | 92.49% | 7.44% | 7.90% |

Always cheap, always strong, analytic mixture and heuristic had
quality 65.27%, 70.12%, 68.90% and 65.43%. The non-deployable
hindsight oracle achieved 78.18%. The two inherited R.1 probability
policies and all controls use the identical requests. Every fallback
counts the actual selected role's replay cost and correctness.
For conformal, the 1,627 fallback requests were 54.76% correct
at estimated $0.1650 per 1,000 fallback requests. Lower selective
risk can coexist with lower complete quality. E0 remains the
reference under the registered evidence margin. At fixed 50% selection, retrospective
matched-coverage risk was 5.98% for conformal (5.35–6.55), 6.04%
for probability (5.42–6.61) and 6.58% for parameter (5.87–7.27).
Coverage matching mixes frozen points and neither tunes nor
certifies the policy.

Cost-stress's matched-quality cost interval was −$0.0977 to
+$0.0515 per 1,000, conditional on 1,981 of 2,000 feasible draws.
Conformal and parameter could not attain E0 quality at the
point estimates and in 1,390 and 1,449 draws respectively.
Their conditional intervals do not supply an unconditional
comparison. Report the empirical risk upper bounds alongside
feasibility and full cost-quality. An uncertainty-aware policy can
reject different mistakes and still lose the complete budget comparison.

### Complete local inference cost

Each of the eight profiled policies used 16 label-blind requests per
fold and eight warm repetitions. Times include features, scores,
probability mapping, quote and uncertainty calculation, decision
and any heuristic fallback. Worker-wave tests include submission
and queueing. The shared validated artifact weighs **19,388 bytes** at
maximum, including both models, quote coefficients, covariance,
detector and all policy grids. All profiles load that bundle, so
their **78.4–78.7 MiB** process RSS includes the same resident
research scaffold. Separate R.4 request-cost artifacts are smaller.

| Policy | Serial p50/p95/p99, ms | First run 1/4/16-worker p95, ms | Repeat 16-worker p95, ms | First run 16-worker p99, ms |
| --- | ---: | ---: | ---: | ---: |
| Signed ridge | 0.112 / 0.328 / 0.367 | 0.347 / 0.689 / 2.073 | 2.131 | 2.121 |
| R.4 request cost | 0.109 / 0.335 / 0.350 | 0.346 / 0.705 / 2.146 | 2.163 | 2.297 |
| Raw joint | 0.129 / 0.354 / 0.363 | 0.371 / 0.802 / 2.376 | 2.473 | 2.504 |
| Probability | 0.135 / 0.360 / 0.391 | 0.376 / 0.810 / 2.584 | 2.561 | 2.767 |
| Conformal | 0.154 / 0.465 / 0.491 | 0.479 / 0.963 / 2.761 | 2.703 | 2.927 |
| Parameter | 0.171 / 0.373 / 0.491 | 0.390 / 0.942 / 3.033 | 3.020 | 3.212 |
| Mahalanobis | 0.141 / 0.361 / 0.380 | 0.375 / 0.817 / 2.603 | 2.626 | 2.723 |
| Cost-stress | 0.152 / 0.361 / 0.396 | 0.747 / 0.812 / 2.734 | 2.708 | 2.948 |

These are worst-fold values per metric, with separate quantiles for
each stage. Feature extraction alone took 0.322–0.327 ms p95 in the
first profile, and calibration cost no more than 0.014 ms p95.
Quote plus uncertainty stage p95 was 0.006 ms for conformal and
0.025 ms for parameter. The conformal decision-and-fallback stage
took 0.129 ms p95. When this path invokes the deterministic
heuristic it scans the request again. The design measures that
cost without a second provider attempt. The 16-worker conformal
queue and pre-worker p95 was 2.596 ms in the first run and 2.535
ms in repeat. One numerical thread per library was configured,
and the host had eight logical CPUs. The slopes across concurrency
are dominated by scheduling and queueing alongside the larger
per-request path. At 16 workers the conformal CPU cost was up to
0.188 ms per request. Cold first response after load was
0.212–0.332 ms in the first profile, artifact loading took up to
0.820 ms, and subprocess launch through exit took up to 380 ms.
The warm 2 ms budget applies to routing overhead.

All challengers missed the local 16-worker latency screen in
both runs. The benchmark sample differs from R.4's sample and
does not replace its measurements. It uses an isolated execution
path without gateway or provider workload. The probabilistic
primary points are nondominated when comparing observed
quality, provider cost, coverage, harm, NLL, local latency,
resident memory and bundle size jointly. The evidence and
resource gates determine selection despite those trade-offs.
[Measured stages and Pareto report][resources] · [Repeat][repeat-profile] · [Figures][figure]

## Software and critical review

The original rotation was split into 537–565 calibration groups,
537–564 conformal groups and 536–564 policy groups per fold.
The three base cells supplied 4,922–4,967 fit groups per fold.
No fold learns a parameter, nonconformity threshold or policy
setting from its outer outcomes. The scalar audit replayed all
67,464 primary decisions across the eight profiled policies with
eligibility, selection and artifact checks. Tests cover signed
class order, PAVA ties, proper loss on exact examples, class
bias gradient against independent differences, covariance on a
two-row analytical case, group membership, quantile indexing,
malformed probabilities, selection budgets, exact coverage
interpolation, and fallback costs.

PAVA sorts scores in $O(n\log n)$ and pools monotone blocks in
linear time. Binary calibration fits use at most two coordinates
and a bounded damped-Newton solver. The joint bias has four
parameters and a bounded L-BFGS solve offline. Group bootstrap
training fits at most 32 coefficient vectors of width 13. Runtime
uses the stored $13\times13$ covariance, so predictive mean
uncertainty takes one quadratic form rather than per-request
refits. Probability calibration and conformal membership operate
on four and three scalars, respectively. Mahalanobis scoring is
a twelve-coordinate quadratic form. Policy thresholds are
selected off-path. Serialized fold bundles are size-capped,
use verified SHA-256, and validate dimensions, probabilities,
and covariance before singleton scoring.

The inexpensive detectors and parameter guards neither identify
adversarial requests nor separate all uncertainty sources. Success
and failure labels are archived multiple-choice scorer outcomes.
Calibrating and selecting on disjoint groups limits leakage but
does not make the reused development cohorts confirmatory.
Report likelihood, coverage, risk and cost as separate evidence.
The present result gives no reason to freeze an additional
uncertainty-aware policy for independent testing.

The official cards identify Apache-licensed Qwen weights and gated
GPQA prompts, but provide no verified independent paired archive
with matching model revisions, scoring, group provenance and usage.
No appropriately authorized dataset was enrolled, and no new
outcomes were generated. The existing fresh comparison still needs
cohort authorization, compatibility and ratification of its gates.
[Qwen 9B](https://huggingface.co/Qwen/Qwen3.5-9B) ·
[Qwen 27B](https://huggingface.co/Qwen/Qwen3.5-27B) ·
[GPQA](https://huggingface.co/datasets/Idavidrein/gpqa)

## Interview examples

- **Conditional probability.** The factorized model multiplies
  $P(\mathrm{disagree}\mid X)$ by the conditional strong-win
  probability to obtain $p_{01}$. If those factors are 0.2 and 0.75,
  harmful downgrade risk is 0.15. All four cells sum coherently.
- **Bayesian inference and uncertainty.** The Gaussian working
  model combines data information $Z^\top Z$ and prior precision
  $\Lambda$. Their inverse times residual variance determines
  uncertainty in the fitted mean. Discrete outcome standard
  deviation can remain large when the mean estimate is precise.
  Compare parameter covariance and the discrete conditional
  variance in `uncertainty_math` and `uncertainty_calibration`.
- **Proper scores and calibration.** With probabilities 0.8 and
  0.2 on a two-way event that occurs, log loss is $-\log(0.8)$
  and summed Brier is $0.2^2+0.2^2=0.08$. Reliability asks whether
  predictions near 0.8 happen near 80% of the time. Good rankings,
  proper score, and low binned ECE can move in different directions.
- **Conformal prediction.** Sort group maximum errors and take
  the finite-sample rank. With 9 calibration groups and 90%
  nominal coverage select the 9th score. Exchangeability
  is at the group level. Correct coverage averaged over groups
  can still miss a rare class most of the time.
- **Selective classification and risk constraints.** A score can
  choose the cheapest useful allowed action or hand it to the
  fallback when risk exceeds a guard. Compare complete cost and
  quality before claiming that fewer selected errors helped.
- **OOD detection.** Mahalanobis standardizes directions by
  their training covariance. Padded prompts were easy to flag.
  Physics drift reduced coverage while producing few flags,
  so a distance threshold cannot stand in for outcome evidence.

[results]: ../../research/routing/artifacts/phase4br5/results.json
[resources]: ../../research/routing/artifacts/phase4br5/resources.json
[figure]: ../../research/routing/artifacts/phase4br5/frontiers.svg
[repeat-profile]: ../../research/routing/artifacts/phase4br5/resources-repeat.json
