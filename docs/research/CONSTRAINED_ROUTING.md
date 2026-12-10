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
