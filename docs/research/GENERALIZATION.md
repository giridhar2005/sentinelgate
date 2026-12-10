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
