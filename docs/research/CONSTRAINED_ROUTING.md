# Phase 4B-R.4 · Constrained allocation for learned routing

## Mathematical problem

For context $x$, let $A(x)$ contain only actions permitted by authentication,
tenant boundaries, policy, provider capability, deadline and hard resource
admission. For each eligible action let $Q$ be expected quality, $C$ expected
cost, $L$ latency and $R$ expected consumption of a resource. With a fixed
context distribution and stochastic kernel $\pi(a\mid x)$, solve

$$
\max_\pi E_\pi Q \quad\text{subject to}\quad
E_\pi C\le B, E_\pi Q\ge q_0, E_\pi R\le r,E_\pi \Pr(L>\ell\mid X,A)\le\alpha.
$$

At a fixed latency deadline $\ell$, the tail constraint is an expectation
of a conditional exceedance probability. This formulation assumes those
probabilities are exogenous to the policy. Shared queueing, retries and
state-dependent contention can invalidate that assumption. Hard per-request
restrictions use the action mask before optimization. A missing action can
require a declared safe fallback or explicit abstention with zero answer
credit. A cost forecast supplies no hard reservation bound.

The Lagrangian is
$E_\pi[(1+\mu)Q-\lambda C-\gamma R-\nu T]+\lambda B-\mu q_0+\gamma r+\nu\alpha$,
where $T=\Pr(L>\ell\mid X,A)$ and all multipliers are nonnegative.
For fixed multipliers, action choices maximize the integrand row by row.
Minimizing this upper bound yields the dual. A finite-support randomized
policy with fixed outcomes or expectations is a linear program. Its
feasible set is the intersection of a product of simplices and linear
halfspaces. It is feasible exactly when that intersection is nonempty.
Linear programming strong duality holds for a feasible bounded problem,
including feasible faces. A valid optimum puts positive mass only on
maximizing actions and satisfies complementary slackness. The
complementary cost-minimization problem swaps the objective and quality
constraint. Infinite distributions require suitable measurability,
integrability and closure or constraint qualifications. Deterministic
finite allocation and queue-dependent action costs need separate arguments.
[Convex Optimization](https://web.stanford.edu/~boyd/cvxbook/bv_cvxbook.pdf)

With spend alone and both actions eligible, choose strong when
$\tau(x)-\lambda\delta_c(x)>0$. If $\delta_c<0$, strong can be worthwhile
even when its predicted benefit is negative. If $\delta_c=0$, choose by
benefit. If both actions tie, choose the cheaper one by default or
randomize between a cheaper base and costly upgrade using a calibrated
boundary probability. Missing or nonfinite inputs use a declared eligible
fallback for an expectation policy. An exact hard-cap ledger admits only
actions with a conservative contract quote that fits remaining funds.

To solve the single-budget fractional problem, start from the cheapest
eligible action, break equal-cost ties by quality, and list positive-value
upgrades. Sorting their value per added unit cost solves the fractional
linear program by exchange. Capping at a partially filled ratio group
can randomize across equal ratios. This ratio is a construction on
positive **upgrades** after choosing the base, rather than a universal
score for strong versus cheap. A finite indivisible budget is a binary
knapsack. Greedy ratio choices can be suboptimal. Bounded integer DP
is exact on small cases, and a general LP independently checks the
fractional solution. For the historical paired binary oracle, every
strictly beneficial upgrade adds exactly one correct answer. Buying these
increments in ascending cost is exact at each integer quality target.
The oracle sees both realized outcomes and prices.

## Registered development experiment

Lock [the plan][plan], the R.2 signed-ridge reference and the R.3
checksummed exact-tree results before fitting cost models. Use the same
8,433 quarantined requests and five outer folds. Use the three existing
inner cells and exclude the reserved rotation. A fixed 0.1 signed ridge
fit in each inner complement supplies inner OOF benefits for decision
fitting. Outer benefits and original rank cutoffs come from archived E0.
Reuse R.3 exact boosting as a negative historical control with its
original policies. Always-cheap, always-strong, analytic mixtures, and
the original E0 rank grid share the same requests.

Fit the two models' historical estimated input and output token counts
with the training mean and standardized multivariate ridge (penalties 1
and 0.1). Clip negative predictions to zero, with train-only scaling.
Price token estimates with the pinned schedule. Select the smallest
inner pooled incremental-cost squared error, preferring the mean then
larger regularization on ties. Use an outer refit of the selected recipe.
Benefit and cost coefficients, inputs and fold identities are independent
of outer outcomes. Only the 12 E0 request coordinates enter either fit.
Observed token counts and estimated charges are targets or retrospective
evaluation data. Historical billable token accounting, retries, provider
latency and actual charges are unavailable. The source manifest pins
rendered-token estimator provenance and the December 10 list-price scenario.

Compare a fixed dual policy using constant prices and an estimated
incremental-cost policy. For each inner OOF grid point, budget the
mean cost of the specified analytic mixture at that share. Use one
multiplier and one expensive-action tie probability learned by fractional
allocation. Fixed dual scores use the registered fold configuration
throughout the outer partition. The pessimistic sensitivity subtracts
0.01 from predicted strong benefit and compares lower cheap cost to
upper strong cost using each role's inner absolute-median residual.
Its budget target uses the nominal fitted costs, and its stress-adjusted
costs are used for decision and fitting. Record any target below minimum
surrogate spend. These perturbations are scenario inputs.

Evaluate prices with the registered strong-price multipliers (one-half,
one, and two) and refit dual thresholds on inner estimates for each
scenario. Keep frozen baselines' decisions fixed. Reuse paired group
bootstrap over all grid points to estimate max quality at the E0 anchor
cost and min cost at its quality. Record point and conditional interval
with number of feasible, infeasible and total draws. Report also the
inherited strong non-inferiority floors, ridge quality, ridge +1 point,
75%, and 80%. One joint 2,000-draw bootstrap supplies feasibility rates
and exploratory intervals. Report worst subjects at the primary point,
with group counts. Require the inherited acceptance criteria for
promotion. For consideration as an optimization challenger, preserve
the R.3 matched-cost +0.50 point margin, positive paired lower bound,
non-increasing matched-quality point cost and local 2 ms p95 screen.

For sequential replay, at the primary target order each outer partition
using three pseudorandom seeds and one short-first shift. Both
controllers and static baselines receive the same predetermined random
numbers within a replay. Record exact integer costs after selecting a
single action. Feedback contains only the chosen charge, with immediate
settlement assumed. Reset state at each outer boundary. Compare static
E0, fixed dual, projected online dual at all registered rates, and pacing
at rate 1. The dual update is
$\lambda_{t+1}=\operatorname{clip}(\lambda_t+\eta(c_t-b_t),0,64)$
with spend measured in USD per 1,000 requests. The packing horizon
is known, along with the original aggregate target. Pacing replaces
$b_t$ with remaining allowance per remaining request, clipped to
[0, twice the original target]. Record final excess, worst prefix
excess, quality, changes in multipliers, cap hits, and a same-realized-
spend oracle gap. This is a hindsight allocation gap rather than online
learning regret. No guarantee of convergence or hard budget follows
from the experiment. For a separate hard-cap counterfactual, use
1.5 times predicted per-action cost rounded up (in integer nanodollars)
as a synthetic enforceable contractual cap. Attempts whose archived
cost exceeds this cap are charged their quote and receive zero answer
credit. If neither quote fits, abstain. Report rejected/truncated attempts
and conservation. Do not infer real provider cap behavior from it.
[Stochastic network optimization](https://arxiv.org/abs/1412.0791)

Profile the primary ridge, fixed dual, request-cost dual and pacing
scoring/update path. Use 16 stable label-blind samples per outer fold,
eight warmed repetitions and bounded 1/4/16 worker waves, measuring
serial stages, p50/p95/p99, execution and submission delay, cold start
and first decision, CPU time, peak RSS and artifact bytes. Evaluate
threaded admission and settlement work as an isolated kernel without a
shared controller across requests. Profile sequential controller replay
separately. Keep provider latency explicitly unknown. In the
multi-objective screen use observed quality, estimated provider price,
measured local latency/RSS, implementation parameter count and
target-violation exposure where comparable. Thin dominated operating
points without imposing invented conversion rates.

## Future cache and policy actions

Exact reuse, semantic reuse, cheap inference, strong inference and
deterministic fallback would each be an action with an eligibility
predicate, expected answer utility, cost and latency distribution.
Exact reuse needs tenant and identity equivalence, a valid freshness
window and output compatibility. Semantic reuse additionally needs
validated equivalence probability conditional on the current request,
candidate entry and verifier. Its expected quality is
$p_{eq}Q_{eq}+(1-p_{eq})Q_{wrong}$, with an independently specified
wrong-hit ceiling and evidence for both terms. Reuse risk concerns
returning the wrong stored response or crossing a boundary. Inference
risk concerns model correctness on the current request. Neither risk
relaxes authorization, privacy or accounting. Evidence must include
equivalent and confusable pairs, costs of retrieval and verification,
and full fallback paths before comparing reuse to model calls.
A bandit would additionally need logging propensities and exploration
permission, plus support and suitable feedback or regret assumptions.
No such policy is studied here.

[plan]: ../../research/routing/artifacts/phase4br4/plan.json

## Results and selection

**Retain the frozen signed-ridge policy and analytic mixture for
independent evaluation.** The request-cost policy improved cost
prediction but produced only +0.028 percentage points of incremental
quality at the E0 budget. Its interval crossed zero and the gain fell
below the +0.50-point research threshold. This exploratory comparison
provides no promotion evidence.

All 8,433 requests in 8,241 groups were evaluated. R.3 checksums and
the separate audit reconcile 472,248 independent action replays and 26
frontier comparisons. The same E0 and exact boosting primary points
replay at 70.31% and 70.58%. Exact boosting improves signed MSE from
0.205914 to 0.205091 and matched-cost quality by +0.27 points (paired
95% interval −0.14 to +0.67). R.3 serial p95 included feature
extraction at 0.438 ms for exact boosting. At 16 workers, exact
boosting took 3.34–3.80 ms p95 and ridge took 1.94–2.001 ms across
the R.3 timing runs. No nonlinear model qualified. The R.3 matched-
quality cost interval is conditional because 127 of 2,000 bootstrap
draws could not reach the ridge quality target.

### Cost forecasting and matched policies

The group-nested cost model selected L2 of 0.1 in all five folds.
There are four 13-coefficient token regressions plus a fitted
12-coordinate scaler, alongside the frozen 13-coefficient quality
scorer. The model reduced incremental-cost MAE from $0.3791 to $0.3128
per 1,000 (17.5%) and RMSE from $0.4536 to $0.3944 (13.0%).
The 90th-percentile absolute incremental error fell from $0.8214 to
$0.6945. Per-action MAE was $0.0224 for cheap and $0.3241 for strong.
The residual upper tail remains material to any strict cap.
Estimated costs apply the frozen price schedule to token estimates.
Actual provider invoices are unavailable. Input counts in the archive use the
historical tokenizer and prompt template. The deployed-input design
here estimates counts from prompt features and uses no archived
input or output counts as request-time features.

| Nominal prices, primary grid point | Quality | Estimated USD / 1,000 | Quality Δ vs E0 at common cost, pp (95% CI) | Cost Δ at common quality, USD / 1,000 | Feasible / infeasible draws |
| --- | ---: | ---: | ---: | ---: | ---: |
| Frozen E0 | 70.31% | 0.6769 | Reference | 0.0000 | 2,000 / 0 |
| Archived exact boosting | 70.58% | 0.6726 | +0.27 (−0.14, +0.67) | −0.0961 | 1,873 / 127 |
| Analytic 75%-strong mixture | 68.90% | 0.6748 | −1.39 (−1.80, −0.99) | Unreachable | 442 / 1,558 |
| Fixed dual, mean cost | 70.12% | 0.6168 | −0.03 (−0.20, +0.16) | +0.0111 | 1,851 / 149 |
| Request-cost dual | 70.32% | 0.6686 | +0.03 (−0.08, +0.18) | −0.0122 | 1,910 / 90 |
| Pessimistic scenario | 69.76% | 0.5097 | +0.07 (−0.14, +0.25) | −0.0485 | 1,522 / 478 |

The exact boosting cost interval among feasible draws was
−$0.2290 to −$0.0009. The request-cost interval was −$0.1102 to
+$0.0409. The pessimistic point cost difference was sensitive to
infeasibility despite a negative conditional interval. These
intervals describe paired historical envelope mixtures. They are
not evidence of unconditional cost savings. Always-cheap scored
65.27% at $0.1342 and always-strong scored 70.12% at $0.8549.
These endpoints are explicitly included in the analytic mixture grid.

At the exact strong-quality floor, the request-cost grid reached the
point target at $0.6032 per 1,000 and E0 at $0.6247. Their draw
feasibility counts were 1,969 and 2,000. At the absolute and relative
non-inferiority floors, the request-cost grid estimates were $0.3084
and $0.2974, with 2,000 feasible draws each. Reaching a floor with
a retrospective mixture is different from passing the one-sided
comparison for a frozen policy. No deployable-input grid reached
75%, 80%, or ridge +1 point in any nominal-price draw. The hindsight
oracle attained 78.18%. Its exact discrete frontier reached 75%
from $0.1818 and could not reach 80%. The learned–oracle gap
compares the same binary paired problem and same realized spend.
At the nominal primary point, engineering showed the deepest
request-cost slice regression versus strong, −1.69 points across
703 groups. Full slice costs and paired intervals are published.

At half and twice the strong price, the request-cost matched gains
were +0.017 and +0.043 points. Both intervals spanned zero.
The pessimistic policy shifted from −0.166 to +0.107 points across
those price scenarios, with corresponding ridge-quality feasibility
of 211 and 1,766 draws. Fresh price ratios do not justify retuning
the frozen E0 baseline. [Machine-readable frontiers and constraints][results]

### Sequential allocation

Each random-order policy has 15 fold-by-seed streams with the same
data and random draws. Short-first is a separate five-fold order
sensitivity. A request's held-out answer and cost are consulted only
after action selection. Under the three random seeds, the primary
comparison was:

| Policy | Quality | Mean spending excess per 1,000 | Streams exceeding terminal target | Mean hindsight quality gap |
| --- | ---: | ---: | ---: | ---: |
| Frozen ridge cutoff | 70.31% | +$0.0024 | 9/15 | 7.88 pp |
| Fixed request-cost dual | 70.32% | −$0.0059 | 3/15 | 7.86 pp |
| Online dual, step 0.25 | 69.13% | −$0.0995 | 0/15 | 9.05 pp |
| Online dual, step 1 | 68.73% | −$0.1316 | 0/15 | 9.45 pp |
| Online dual, step 4 | 68.49% | −$0.1496 | 0/15 | 9.69 pp |
| Pacing, step 1 | 69.06% | −$0.0779 | 0/15 | 9.12 pp |
| Synthetic hard cap | 65.18% | −$0.0520 | 0/15 | Different charge and outcome model |

The adaptive policies underspent and sacrificed quality. Mean
absolute multiplier movement increased from 0.0725 to 1.0718 as
the step increased from 0.25 to 4. Short-first order improved the
slow dual's quality to 69.68% and pacing to 69.45% with similar
underspend. A nonnegative multiplier repeatedly spending time near
zero can accumulate underspend when it cannot incentivize
strong calls on negative-benefit contexts. Prefix excursions still
occurred with several policies. Mathematical tests cover ledger conservation, known constraints
and allocation invariants. The synthetic hard-cap replay capped 3,555 attempts
across the three times the cohort was replayed, scored those
answers as incorrect, and had zero final hard-ledger breaches.
The recorded prefix pacing target is separate from the total cap.
The result describes a price-bound counterfactual. Licensed billed
provider reservation terms and enforceable upper bounds are absent.

### Optimization and compute

An independent finite-support LP confirmed the fitted fractional
reference to a maximum total objective difference of $2.58\times10^{-13}$.
The two-context certificate optimized quality to 0.615 at spend 2
and exceedance 0.08, with the resource constraint slack by 0.05.
The spend shadow price was 0.075 and the exceedance shadow price 0.5.
Minimizing spend at quality 0.61 yielded 1.9333. A target of
0.90 with a spend ceiling of 1 was infeasible. These are synthetic
exogenous action values. The historical dataset supplies no paired
provider-tail measurements for a comparable LP.

Fractional allocation and the binary oracle both sort at most one
upgrade per request, using O(n log n) time and O(n) memory. The
small-budget integer solver uses O(nB) time and O(B) memory, with
a 2,000,000-update work bound. The finite LP has n probability
variables and at most four aggregate constraints plus bounds, with
O(n) input size. Its solver runtime is problem dependent. Dual
scoring and budget updates take constant time after feature and
price inference. The multi-objective comparison uses pairwise
dominance across a bounded set of policies, O(k²d) for k points
and d measured objectives. Serial feature extraction is in the
timed path. No LP or DP runs on that path.

### Local overhead and Pareto trade-offs

The benchmark comprises 16 label-blind prompts per outer fold and
eight repetitions on an eight-logical-CPU macOS arm64 host. Each timed
request includes feature extraction, benefit scoring, any cost quote,
and decision or isolated budget-state update. Timing values are maxima
across the five fold profiles.

| Local policy | Serial p50 / p95 / p99, ms | 1 / 4 / 16 worker p95, ms | 16-worker p99, ms | Peak RSS, MiB | Model/config bytes |
| --- | ---: | ---: | ---: | ---: | ---: |
| Frozen ridge | 0.087 / 0.227 / 0.248 | 0.243 / 0.562 / 1.709 | 1.846 | 77.36 | 1,231 |
| Fixed mean-cost dual | 0.089 / 0.226 / 0.311 | 0.255 / 0.572 / 13.790 | 20.870 | 77.53 | 2,065 |
| Request-cost dual | 0.094 / 0.237 / 0.327 | 0.274 / 0.599 / 1.813 | 2.032 | 77.36 | 2,711 |
| Pacing kernel | 0.097 / 0.295 / 0.604 | 0.247 / 0.924 / 2.919 | 5.331 | 77.42 | 2,730 |

The first measurement retains a 13.790 ms mean-cost result, with
13.721 ms p95 before the worker began. The repeat measured 1.731 ms
for that pipeline and 1.861 ms for pacing at 16 workers. Ridge
measured 1.709–1.718 ms and request-cost 1.775–1.813 ms in the
two runs. Request-cost spent at most 0.124 ms CPU per request at
16 workers in the first run. The cold first route ranged from
0.196 to 0.305 ms across per-policy maxima and process start–exit
from 379 to 406 ms. Process RSS includes runtime and import overhead.

Feature scans and regular-expression matching dominate serial self
time. A request-level quote took about 0.005 ms p95. Mean cost was
precomputed as a constant. The concurrent time before worker start
for ridge and request-cost was 1.602 and 1.718 ms p95 in the first
run. These are paired timing stages with separately reported
quantiles. Worker scheduling and contention dominate those tails,
and 16 workers share eight logical CPUs. Numerical thread limit
environment variables were set to one. No runtime numerical pool
was identifiable via the threadpool probe. The warm isolated
benchmark omits gateway event-loop scheduling and provider
latency. An eligible simple fallback avoids expensive allocation
when a quote is absent or the deadline leaves insufficient time.

For 128, 512, 2,048 and 8,192 requests, offline fractional allocation
p50 was 0.041, 0.083, 0.238 and 0.892 ms. The measured fixed-policy
primary comparison included price, quality, 16-worker delay, RSS,
configuration size and descriptive matched-quality infeasibility.
Ridge, mean-cost dual and request-cost dual all lie on that partial
order's frontier. A local timing pass does not overcome misses on
the matched-quality and cost gates. [Profile][resources] ·
[Repeat profile][repeat] · [Figure][frontier]

## Independent readiness and review

Recovered the expected R.3 baseline with 477 offline tests and
88.87% coverage. The first allocation replay incorrectly put the
R.1/R.3 archive's cheap-share columns in the order of the strong-
share grid. Matching the numerical complements corrected the error
and reproduced both archived primary points. Unit tests check the
mapping at both endpoints and at the primary budget. Property tests
check the fractional optimum against hypercube edges and integer
knapsack against exhaustive subsets. Tests also perturb hidden future
costs and verify the adaptive prefix stays fixed until feedback is
available. The exact fitted cost model never reads outer output
lengths, outputs or realized costs before a decision.

The [independent protocol](FRESH_PAIRED_EVALUATION.md) and
[fixed candidate][candidate] are frozen. Paired-group Gaussian power
planning on historical residuals with the declared alternatives gave
94.82% estimated power for the aggregate gates at 5,000 groups.
Conservative provisional slice minimums were 200 each for biology,
health and law, 400 each for computer science and economics, and
2,400 for physics. This planning model requires compatible group sizes,
variance and domain composition. Physics represented about 12% of
development groups, so a cohort with the same mix could require roughly
21,000 total groups to meet the 2,400-group physics minimum. No authorized, row-aligned and
sufficiently sized paired cohort was found. Ratification, data access
and representative gateway evidence remain open. [Planning output][power]

For the confirmation latency gate, use three 60-second sustained windows
per registered concurrency after a 10-second warm-up, plus three
fresh-process first-route trials. Replay the same eligible prompt
sequence and account/eligibility configuration for ridge and the
deterministic gateway control. Record the elapsed added-routing
interval for each request, including dispatch delay up to the
routing decision. Compute p95 on these per-request intervals.
Provider work is timed separately and should use a bounded mock
during the isolated gateway-overhead test. Run a separate
production-like load with deadlines, queueing, auth and deterministic
fallback under the pinned release configuration. Freeze the host,
worker count, workload sequence and arrival schedule before
observing fresh outcomes. Retain the highest warm p95 across windows
at each registered concurrency for the 2 ms gate.

## Interview examples

- **Lagrange multiplier and cost-sensitive decision.** For expected
  benefit 0.06 and extra cost 0.2 in the study's units, a shadow
  price of 0.25 gives net utility 0.01. At 0.4 it becomes −0.02.
  `allocation.Dual` implements the two-action comparison and
  lottery at an equal-utility boundary.
- **Primal-dual and stochastic optimization.** The primal chooses
  an action with today's shadow price. If the chosen cost is 0.9
  against a 0.6 target, a rate of 0.25 adds 0.075 to the multiplier
  before projection. `allocation.Controller` updates after the
  observed charge, and the replay shows how noisy updates can
  underspend despite a stable average forecast.
- **Linear programming and resource allocation.** A fractional
  decision $p\in[0,1]$ assigns strong with probability $p$.
  Expected cost and quality are affine in $p$. With two contexts,
  `allocation_lp.solve` finds $p=(0.4,0.3)$ when spending and tail
  constraints bind and the resource constraint has slack.
- **Knapsack.** With budget 4 and items (weight, gain) of (3,5),
  (2,3), (2,3), greedy ratio picks gain 5. Taking both weight-2
  items gives gain 6. `allocation.knapsack` computes the latter
  by considering each item once, scanning capacities backwards.
- **Pareto optimality.** A policy with equal quality, lower cost
  and no worse latency dominates another. If cost drops but
  latency rises, both may survive until a constraint or explicit
  trade-off selects one. `allocation.nondominated` computes
  this partial order without pricing latency or risk arbitrarily.

[results]: ../../research/routing/artifacts/phase4br4/results.json
[resources]: ../../research/routing/artifacts/phase4br4/resources.json
[candidate]: ../../research/routing/artifacts/phase4br4/candidate.json
[power]: ../../research/routing/artifacts/phase4br4/power.json
[repeat]: ../../research/routing/artifacts/phase4br4/resources-repeat.json
[frontier]: ../../research/routing/artifacts/phase4br4/frontiers.svg
