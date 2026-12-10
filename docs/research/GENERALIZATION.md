# Phase 4B-R.6 · Generalization, ablation and evidence audit

## Frozen diagnostic plan

This phase consolidates archived evidence before independent validation.
The [registered plan][plan] binds the R.4 candidate, independent
protocol and dataset manifest. Use the established quarantined five-fold
development set and the R.2 dense subset only where a comparator has
the same subset membership. Original held-out evidence enters the
consolidation through the published aggregate historical replay. No
historical test, calibration or shift labels enter analysis or fitting
here. Never exchange comparators across modeling recipes, operating
points, price schedules, subsets or computational workloads.

1. Use the same three fit cells, standardization, L2 of 0.1, signed
   squared loss and inner OOF cost-cutoff method for a two-by-two
   engineered feature diagnostic. The scale block is question length,
   total option length, word count, option count and option length
   spread. The other block contains all remaining E0 coordinates.
   This includes the deterministic complexity score, which can itself
   encode length and template information. Compare intercept, scale,
   remaining form/heuristic, and both blocks. Do not retune penalties
   or thresholds in outer folds. Require exact archived full-policy
   parity within numerical tolerance. Quantify simple changes in
   held-out MSE, factorial interaction, and matched-cost and
   matched-quality policy contrasts to E0. Predeclare all four
   conditional main contrasts and the interaction for both loss
   and quality at a common budget. Use descriptive Bonferroni
   percentile intervals within each five-contrast family. Keep
   the historical cost and evaluation share.
2. Replay frozen predictions by subject, signed outcome, option count,
   prompt length (128 and 512 rendered characters), repeat group
   status, and fold-local high lexical novelty (above the 90th
   percentile of the fit-only OOV rates). Fit the registered R.2 word
   signature vocabulary only on the three fit cells. Inspect actual
   archived law/physics exclusion scores from R.3 for paired ridge
   MSE shifts on matching requests. Use aggregate R.5 exclusion
   diagnostics for conformal and Mahalanobis. Cost reoptimization
   and neural refits are excluded from these audits.
3. Probe formatting with one ASCII trailing space on each otherwise
   single-line option with no boundary whitespace, and with LF to
   CRLF normalization in raw prompt fields already containing LF
   and no CR. Keep text content, option order and option labels
   fixed. Report affected denominators, frozen-score changes and
   action switches only. These probes preserve the human-readable
   question and options while permitting model/tokenizer sensitivity.
   Neither relabel correctness nor evaluate provider costs for the
   transformed text. Record only aggregate results. Count repeat
   groups with at least two disagreements where the same harmful
   deterministic action occurs on two or more rows, and report the
   stricter all-disagreements version. These are repeated errors
   within this corpus, with no proof of persistent future errors.
4. Audit the published R.2 lexical/structural, R.3 exact boosting,
   R.4 request cost and R.5 conformal comparisons against E0.
   Verify row order, group identity, cut semantics, paired cash
   arithmetic and joint-bootstrap estimands. Replicate the
   whole-group bootstrap independently and compare against an
   IID-row sensitivity and the historical narrower group partition.
   Use the same 2,000 draws and seed for primary audit and add
   seed +1 for the registered groups. Report the proportion of draws
   where the target is feasible, conditional interval, and all-draw
   proportion where both the target is reached and its cost is at
   most E0. An unreachable target supplies no finite cost delta.
   A descriptive joint-success rate differs from a frequentist
   confidence bound. Include leave-one-subject-out point checks
   to expose concentration. Group-size effective number and a
   group-sandwich variance-equivalent row count are sensitivity
   diagnostics rather than proofs of independence.
5. Preserve the archived resource measurements, including repeats
   and unfavorable tails. Assess common cost/quality/Pareto status
   only within matching cohorts. Compare time, memory and artifact
   size within shared benchmark protocols and list incomparable
   measurements separately. No provider calls or new encoder,
   boosting or neural training are authorized by this plan.
   The 2 ms local p95 criterion and the independent gates remain in
   force.

## Learning theory

For a distribution $P$ of requests and paired correctness outcomes,
the signed squared-loss population risk is
$R_P(f)=E_P[(D-f(X))^2]$. Penalized empirical risk minimization
on training requests solves
$\hat f_{\lambda}=\arg\min_f\{n^{-1}\sum_i(D_i-f(X_i))^2+
\lambda\lVert\beta\rVert_2^2\}$, with an unpenalized intercept in
ridge. Validation estimates the risk of the fitted recipe, conditional
on the sampling and split design. The risk gap from a limited
hypothesis class is approximation error. Fitting the class to finite
data contributes estimation error. Shrinkage can increase bias and
reduce variance in correlated or weak feature directions.
The Bayes squared-loss predictor is $E[D\mid X]$. The decomposition
$R_P(f)=E_P[\operatorname{Var}(D\mid X)]+E_P[(f(X)-E[D\mid X])^2]$
does not make lower MSE identical to higher routing utility. The cost
threshold depends on ranking near a boundary and on incremental
price, and the objective evaluates one selected action per request.

Near-duplicates share contexts and often failure modes. Whole groups
are the resampling units. Even different groups can share sources,
benchmark templates and model histories. With perfectly correlated
outcomes within groups and independent groups, the effective number
for a row-weighted mean is $(\sum_g m_g)^2/\sum_g m_g^2$.
That expression measures size concentration under a model, and
supplies no evidence for source independence. An influence-based
ratio compares the IID variance estimate to a group-sandwich estimate
for a particular contrast. It can move in either direction.
Overlapping training folds also couple prediction errors.
No iid, uniform-convergence, exchangeability or causal-shift
assumption is certified by the benchmark. Nested tuning limits
within-experiment selection leakage. Repeated study selection on the
same outer rows is still exploratory. [Nested selection](https://pubmed.ncbi.nlm.nih.gov/16504092/)

Covariate shift changes $P(X)$ with shared $P(Y\mid X)$.
Label shift changes $P(Y)$ with shared $P(X\mid Y)$.
Concept shift changes $P(Y\mid X)$. Observing group or subject
differences in features, labels and held-out error does not
identify one of these mechanisms. Benchmark templates can
predict subject or generic difficulty without predicting the
conditional difference between models. A shortcut is a downstream
failure mode under changed conditions, and an action switch under
formatting only indicates sensitivity. [Covariate shift](https://www.jmlr.org/papers/v8/sugiyama07a.html) ·
[Label shift](https://proceedings.mlr.press/v80/lipton18a.html) ·
[Shortcut learning](https://www.nature.com/articles/s42256-020-00257-z)

[plan]: ../../research/routing/artifacts/phase4br6/plan.json

## From the first router to the current reference

The original router predicted separate model correctness probabilities
and selected the cheap or strong model at a validation-derived cutoff.
On the historical grouped test, its frozen calibrated policy achieved
68.39% at an estimated $0.7199 per 1,000 requests. Always strong had
69.88% at $0.8551, and the fixed seeded mixture had 69.59% at $0.6834.
The original qualification gates failed. These figures are reproduced
here from the historical report. Those data were quarantined for the
subsequent research phases. [Initial results](LEARNED_ROUTING_RESULTS.md)

The forensic study verified 11,759 paired outcomes and found 39
broader lexical components spanning the old split boundaries at
the 0.70 linkage. The restructured development work uses only 8,433
requests in 8,241 groups. The cheaper model sometimes uniquely wins,
so the signed target $D=Y_s-Y_c$ retains harmful escalations that
a strong-model correctness target would miss. Centered ridge estimates
the conditional mean of that target. The frozen 12-coordinate model
(E0) gives 70.31% expected policy quality at $0.6769 per 1,000.
The cost-matched analytic mixture contrast is **+1.39 pp** (historical
paired 95% interval +0.97 to +1.80). E0 still trails the privileged
subject prior at common cost. The 78.18% hindsight oracle uses both
outcomes and is unavailable for inference. [Forensics](LEARNED_ROUTING_LEARNABILITY.md) ·
[Signed benefit](SIGNED_BENEFIT.md)

## What the ablations isolate

| Component | Comparator and finding |
| --- | --- |
| Engineered features | The controlled 2×2 below holds the target, ridge penalty, fit partitions, scaling, cutoff procedure and pricing fixed. This measures block contribution for that recipe. |
| Lexical and structural features | The joint representation improves same-cohort quality at ridge's budget. Word-only, character-only and extended structure estimates have intervals crossing zero, so the joint result does not establish that each addition helps. Fold preprocessing and a distinct sparse penalization recipe are part of the archived comparison. |
| Dense semantic features | BGE, PCA, neighborhoods and hybrids were compared with a refit E0 and sparse controls on the same 489 requests and 480 groups. Dense variants showed no reliable gain. The smaller cohort and refitted controls prevent attributing a difference to full-cohort E0. |
| Nonlinear interactions and boosting | Quadratic interactions did not improve utility over E0. Exact boosting lowered MSE from 0.205914 to 0.205091. Its matched-cost effect is small, uncertain and below the registered +0.50 pp screen. Histogram boosting did not establish a practical advantage. |
| Neural objectives | Compact benefit-regression, signed, paired-joint and auxiliary models share inexpensive inputs and frozen folds. Their observed performance does not justify neural serving. Comparisons identify differences between whole training recipes wherever fitted sizes or objectives vary together. |
| Request-specific cost prediction | Incremental-cost MAE fell 17.5% versus the mean quote, while the dual policy gained 0.028 pp at common cost. This compares cost-aware recipes with E0 and does not identify the isolated contribution of the cost predictor under a different score or cutoff. |
| Constrained optimization | Offline feasible envelopes and fractional/knapsack references clarify constraints. Causal pacing delivered no robust promotion case. The hindsight reference accesses realized outcomes and is outside the serving decision set. |
| Probability calibration | Raw joint NLL 1.07725 beat both fitted temperature and bias variants at about 1.079. Affine and isotonic signed calibrators increased squared error. Improvement in a probability score would still require a separate policy comparison. |
| Bayesian uncertainty | Regularized parameter estimates and the group bootstrap characterize uncertainty in fitted means. The selective parameter guard produced no established downstream gain and exceeded 2 ms at 16 workers. These estimators do not quantify all predictive or shift uncertainty. |
| Group conformal prediction | The guard lowered selected harmful actions from 7.87% to 6.64% at 80.71% selection. Complete quality fell to 69.95% and the fixed-quality target was unreachable on the point frontier. This compares overall policies with fallback and selected populations that can differ. |
| Distribution-shift detection | The Mahalanobis probe detects mechanical padding, but flagged only 0.62% of physics exclusion inputs. It does not establish correctness detection under real shifts. |

The [82-row evidence ledger][ledger] separates pre-revision, full,
dense-matched, stress and future cohorts. Each row names the
experiment, revision, representation, objective, configuration,
metrics when measured, cost unit, computational protocol, limitations,
evidence checksums and promotion status. Detailed archived results
remain available in the [representation](REPRESENTATION_LEARNING.md),
[nonlinear](NONLINEAR_BENEFIT.md),
[allocation](CONSTRAINED_ROUTING.md) and [uncertainty](UNCERTAINTY_ROUTING.md)
reports.

### Matched engineered-feature factorial

| Fold-local feature block | Signed-benefit MSE | Primary quality | Estimated USD / 1,000 at primary | Quality Δ vs E0 at E0 budget, pp (paired 95%) |
| --- | ---: | ---: | ---: | ---: |
| Intercept | 0.207503 | 68.90% | 0.6748 | −1.388 (−1.804, −0.995) |
| Explicit scale | 0.207444 | 68.87% | 0.7202 | −1.216 (−1.619, −0.817) |
| Form and heuristic | 0.205911 | 70.30% | 0.6746 | −0.007 (−0.140, +0.226) |
| Full E0 | 0.205914 | 70.31% | 0.6769 | Reference |

Adding form and heuristic to explicit scale gained +1.216 pp
(five-contrast Bonferroni percentile interval +0.717 to +1.736).
Adding explicit scale to the form and heuristic block gained
+0.007 pp (−0.275 to +0.199). Adding explicit scale to intercept
alone gained +0.171 pp (+0.074 to +0.348), so “scale is useless”
would overstate the result. The interaction was −0.165 pp
(−0.502 to +0.056), and the MSE interaction was +0.000062
(−0.000347 to +0.000502). Form and heuristic includes an indirect
length proxy. This ablation cannot estimate the contribution of
all length information. The full cell retrains within each fold and
matches archived scores and actions. Evaluation outcomes play no role
in choosing those actions.
Form-only reached E0 quality in 1,880/2,000 draws. Its narrower
feature contract is a possible future diagnostic and supplies no
basis for replacing the independently frozen candidate.

## Paired confidence and feasibility audit

The same requests contribute outcomes and estimated provider spending
to each policy. For strong-action probability $p_i$, expected
correctness is $Y_{c,i}+p_iD_i$ and expected cost is
$C_{c,i}+p_i(C_{s,i}-C_{c,i})$. Estimates average over requests
after placing all policy columns on identical ordered cohort rows.
Paired resampling draws whole groups, and each ratio divides by the
number of resampled requests. That preserves row-weighted policy
quality even when group sizes differ. Fold sizes vary, so equal
weighting of fold means would change the estimand.

The audit computes both feasible convex envelopes of frozen grid
points. A randomized mixture of grid policies can interpolate
expected cost and quality. The envelope maximizes quality subject to
an expected spending cap, and minimizes cost subject to an expected
quality floor. The candidate and E0 optimize against the same target
taken from E0's designated point in each draw. Independent linear
programs checked 16 point optimizations. A separate implementation
counted sampled groups and enumerated endpoints and pairs for 8,000
primary bootstrap draws, reproducing both differences and infeasible
cases. This accounts for E0's own feasible envelope and avoids
interpolating across arbitrary adjacent points in nonmonotone grids.
R.2's original directional estimate was +0.58 pp. The historical
symmetric envelope and this audit both give +0.56 pp.
For the R.1 analytic comparator, the original 4,000 draws at seed
429001 independently reproduced +1.388 pp (+0.974 to +1.804) at
matched cost. The mixture could match E0 quality in only 849 draws
(21.225%) and could not match it pointwise. In the 849 feasible
draws E0's cost interval relative to the matched mixture was
−$0.1816 to −$0.1228 per 1,000. This conditions on the minority
of draws in which a quality-matched mixture exists.

| Archived comparison on 8,433 requests | Δ quality at E0 cost, pp (paired 95%) | Δ estimated USD / 1,000 at E0 quality (conditional paired 95%) | Reached E0 quality | Reached E0 quality at no higher cost, all draws |
| --- | ---: | ---: | ---: | ---: |
| Lexical + structural | +0.558 (+0.230, +0.881) | −0.1907 (−0.2420, −0.0775) | 2,000 / 2,000 | 99.95% |
| Exact boosting | +0.273 (−0.135, +0.675) | −0.0961 (−0.2290, −0.0009) | 1,873 / 2,000 | 91.40% |
| Request-cost dual | +0.028 (−0.076, +0.185) | −0.0122 (−0.1102, +0.0409) | 1,910 / 2,000 | 76.40% |
| Conformal guard | −0.108 (−0.452, +0.239) | Point infeasible (−0.0551, +0.0333) | 610 / 2,000 | 25.85% |

A finite cost interval describes only draws where the target is
reachable. There is no unconditional finite cost-difference estimand
for an envelope that cannot reach the target. Exact boosting's
conditional cost interval therefore gives insufficient evidence of
a saving across all draws. The last column counts infeasible draws
as failures and is a bootstrap diagnostic, with no probabilistic
promise about future policies. All compared development rows have
both recorded outcomes. This complete-cohort verification does not
justify complete-case deletion in a fresh sample. The frozen protocol
requires explicit operational failures and favorable/unfavorable
bounds when archive records are missing.

For the E0 versus fixed 75%-strong mixture influence, size concentration
under perfect within-group correlation yields about 7,957 effective
rows. The cluster-versus-IID variance ratio for the observed
influence yields about 8,394 row equivalents. The narrower historical
group map has 8,288 groups and about 8,404 influence-based equivalents.
Both are diagnostics. They cannot detect hidden dependence across
sources, models or overlapping fits. IID row resampling reduced
conformal's unreachable count from 1,390 to 1,342; the historical
groups gave 1,397 and the registered group sensitivity seed gave
1,375. Request-cost and boosting intervals still crossed zero
for quality gain at matched spending. Leave-one-subject-out matched-cost gains
for exact boosting ranged from +0.097 to +0.542 pp, and for the dual
from −0.006 to +0.068 pp. The largest selected effects can vary
with domain mix. These analyses reuse the same development rows
and fixed fitted predictions. Nominal intervals do not adjust for
all past study choices or estimate the variability of retraining.

## Generalization and shortcut checks

- On the same excluded subjects, frozen E0's archived law MSE went
  from 0.30004 to 0.32379 (paired difference +0.02374, group 95%
  interval +0.01499 to +0.03267; 721 rows). Physics MSE went from
  0.30448 to 0.31051 (+0.00603, +0.00408 to +0.00801; 970 rows).
  These compare fits with and without the subject. A shift in fit
  volume accompanies the domain exclusion, so the probe alone cannot
  identify a pure causal effect of domain membership.
- R.5 physics conformal coverage fell to 80.81%, and Mahalanobis
  flagged 0.62%. The exchangeable-group coverage assumptions do
  not extend to a held-out subject. Confidence in a fitted mean,
  prediction-set coverage and harmful-action risk are distinct.
- Frozen E0 quality was 88.20% on 161 rendered prompts up to 128
  characters, 71.38% on 4,521 medium prompts, and 68.25% on 3,751
  prompts over 512 characters. On the longest set conformal's
  fixed primary choice lost 0.96 pp relative to E0 (group 95%
  interval −1.55 to −0.38). These slices describe different request
  compositions and use fixed cutoffs at potentially different costs.
  Ten-option prompts accounted for 7,059 requests. Small slices
  produced wide or degenerate intervals, including no observed
  paired policy changes for some option counts.
- The fitting-only word vocabulary put 945 outer requests above
  the fit 90th-percentile OOV fraction. E0 quality there was 77.99%
  versus 69.34% elsewhere. OOV correlates with subject and request
  structure. The result demonstrates why an OOV threshold should
  not be interpreted as a calibrated correctness probability.
- Of 1,769 disagreeing requests, 680 were cheap-only and 1,089 were
  strong-only. E0 chose strong with average probability 71.03%
  on cheap-only wins and 83.38% on strong-only wins. Conformal
  lowered both rates to 64.41% and 76.49%. On repeated groups
  with at least two disagreements, three of ten E0 groups had
  the same deterministic harmful action on all disagreements,
  matching the exact boost count and exceeding conformal's two.
  Counts across versions capture repeated observed errors only.
- Converting raw field line breaks to CRLF changed zero primary
  decisions on 308 affected prompts. One trailing space per
  otherwise canonical option changed 11 decisions on 7,932 prompts.
  Maximum absolute score differences were 0.01625 and 0.02360.
  These probes identify feature sensitivity while preserving
  human-readable content. A model could react to whitespace,
  so their policy changes cannot be converted into quality gains or
  losses without new paired model outcomes. No such data were collected.

Neither language-shift transport nor general routing difficulty is
identified by these academic multiple-choice data. A feature can be
highly predictive of $Y_s$ and weakly predictive of $Y_s-Y_c$.
The large gap between oracle and deployable policies therefore gives
an upper bound under recorded outcomes and design, with no guarantee
that additional features can close it.

## Resource and selection decision

| Archived local protocol | Complete serial p95 | Recorded 16-worker complete p95 | Size and process memory |
| --- | ---: | ---: | --- |
| R.2 lexical + structural | 3.002 ms | Unmeasured in this protocol | Sparse fit matrices and local stage metrics in ledger |
| R.2 BGE encoder only | 251–259 ms | Unmeasured | Encoder process and model data in the original profile |
| R.3 E0 | 0.418 ms | 1.94–2.001 ms | 1,221 bytes, about 77.2 MiB RSS |
| R.3 exact boosting | 0.438 ms | 3.34–3.80 ms | 8,467 bytes, 77.52 MiB RSS maximum |
| R.4 request-cost dual | 0.237 ms | 1.775–1.813 ms | 2,711 bytes, about 77.4 MiB RSS |
| R.5 probability, conformal and parameter guards | 0.360–0.465 ms on the first profile | 2.561–3.033 ms across guards and repetitions | 19,388-byte shared bundle, up to about 78.7 MiB RSS |

Request draws, features and harness details differ across stages.
The ledger preserves first and repeat stage times, CPU measurements,
training times where recorded, and peak process rather than
model-only memory. Within the R.5 harness, the E0 control itself took
2.073–2.131 ms at 16 workers and the reused request-cost control
took 2.146–2.163 ms. It evaluates Pareto dominance within each
complete matched benchmark. Joint MLP and quadratic ridge are
dominated in the R.3 quality/cost/latency projection. The conformal
and parameter policies are dominated in the analogous R.5 projection.
Adding measured RSS and artifact size leaves ties and small resource
trade-offs among the remaining points. Policy risk measured at
different coverages and generalization under different stress tests
are incommensurate and stay out of that projection. Full-system
acceptance still uses 2 ms complete routing p95 and the frozen
independent gates.

Feature extraction dominated R.3 serial latency; isolated cutoff
p95 stayed below 0.002 ms. R.5 reports calibration at or below
0.014 ms p95, with a deterministic fallback capable of another
bounded feature-related calculation. Queueing accounted for large
concurrent tails, including a 13.790 ms first-run mean-cost R.4
result with 13.721 ms before worker execution. Both runs are evidence
and stage percentiles cannot be added to reconstruct total p95.
The R.6 replay is offline, adding no inference path. Its timed
run used 23.63 s wall and 326,516,736 bytes peak RSS on the locked
CPU environment. Archive loads are bounded to 32 MB each. Group
statistics require linear row arrays and group aggregates, with
resamples streamed in bounded blocks. With $k$ grid policies, the
scalar envelope enumerates $O(k^2)$ vertex and pair candidates per
draw; the new factorial keeps the fixed small ridge fit from R.1.
There is no new encoder, boosting or neural training.

Retain the frozen E0 candidate and 75%-strong analytic mixture for
their planned independent comparison. Ridge offers the best
combination of simplicity and documented exploratory value among
the retained candidates. Its archived concurrent results include a
borderline miss. Gateway compliance and population gains remain
unverified. The [acquisition checklist](PAIRED_DATA_ACQUISITION.md)
gives the exact next steps.

![Matched cost effects, unconditional feasibility and held-out diagnostics][figure]

[Ledger][ledger] · [Machine-readable diagnostics][results] ·
[Factorial fit records][models] · [Reproduction commands][repro]

[ledger]: ../../research/routing/artifacts/phase4br6/ledger.json
[results]: ../../research/routing/artifacts/phase4br6/results.json
[models]: ../../research/routing/artifacts/phase4br6/models.json
[figure]: ../../research/routing/artifacts/phase4br6/generalization.svg
[repro]: ../../research/routing/README.md#phase-4b-r6-research-consolidation
