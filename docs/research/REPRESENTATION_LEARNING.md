# Phase 4B-R.2 · Representations for signed benefit

## Registered question

The input (X) is the question and ordered multiple-choice strings
available before inference. The representation `φ(X)` is a bounded dense
vector, sparse vector, or concatenation of blocks. It excludes request
IDs, benchmark identity, subject, responses, labels, and observed costs
or output lengths. Fold metadata and subject are used only to partition
or report results. The target (D=Y_s-Y_c) is the difference between
two recorded binary correctness outcomes. Squared-error learning
targets `E[D | φ(X)]`. For this loss a sufficient representation
preserves the full-input conditional mean `E[D | X]`. Its irreducible
loss relative to the full input is the mean squared difference between
those two conditional expectations. Mapping text to fewer coordinates
can discard signal and also reduce estimation variance. Protection
against a change in prompt style, category mix, or model versions
requires a new evaluation distribution.

Overall difficulty concerns correctness shared by both models.
A representation can predict that both will fail and still offer
little guidance about switching. We test each representation with the
same signed ridge loss and inherited selection policy. CARROT supplies
a related cost and performance decision framework. TF-IDF supplies a
cheap lexical control with explicit feature vocabulary. Plug-in
information estimators are treated as biased diagnostics, particularly
in the small dense subset. [CARROT](https://arxiv.org/abs/2502.03261) ·
[Term weighting](https://doi.org/10.1016/0306-4573(88)90021-0) ·
[Information estimation](https://www.cns.nyu.edu/pub/lcv/paninski-infoEst-2003.pdf)

## Registered feature families

| Comparison | Representation and reason |
| --- | --- |
| E0 engineered | Exact Phase 4B-R.1 features, preprocessing, ridge penalty and operating points. Full-cohort parity is required. Fit the same recipe anew inside the dense subset for a fair control. |
| E1 word / character | Separate word unigram–bigram and within-word character 3–4-gram TF-IDF. Words capture recurring instructions and task vocabulary. Character units capture spelling variants and morphological cues without memorizing exact numeric values. |
| E2 structural | Original engineering plus option geometry, word diversity, numerical and mathematical patterns, formatting, code, and script/letter statistics. These may describe form or difficulty without subject metadata. |
| E3 dense | Existing pinned BGE vectors. A declared ablation adds cosine distance from the training centroid and mean top-five cosine distance to training neighbors, excluding the request's entire group. |
| E4 lexical + structural | Both lexical channels and the extended structural block. |
| E5 hybrid | E4 plus the frozen dense block. |
| E6 reduced | Training-only PCA with at most 32 dimensions on the dense block. Retain variance weighting, without whitening. |

Normalize lexical text with Unicode NFKC and case folding. Bound its
character budget and normalize decimal sequences. Keep features within
question or option boundaries. Fit document frequencies on the fit rows
only, retain at most the registered vocabulary with minimum document
frequency 2, apply `1+log((n+1)/(df+1))` with sublinear term frequency, and
L2-normalize each nonempty document channel. Choose vocabularies by
descending frequency and stable lexical signature. Hold-out words and
empty rows map to zero. Use 64-bit term signatures to store counts
compactly and never publish raw vocabulary or vectors from requests.
No bounded feature hashing ablation is planned. The bounded frequency
vocabulary provides an explicit unseen-token control without collision
pressure from a small fixed hash table. Sparse SVD is not part of the
registered main comparison. Sparse ridge already avoids densification,
and the dense PCA ablation tests whether low-rank compression helps.

Train-only z-scaling for bounded structural features and fold-local
centering with a single RMS scale for the dense block preserve their
respective geometry. Normalize each nonbaseline block to roughly the
energy of twelve standardized engineered coordinates. When two
lexical channels are combined, split the lexical weight equally in
squared norm. The penalty is 0.1 for all primary model comparisons.
Word TF-IDF at 0.01 and 1.0 is a registered regularization sensitivity,
with no selection against the outer data.

## Evaluation registration

- Preserve the [R.1 ridge reference][reference], including fold-model,
  scaler, cutoff, prediction and plan digests. On the full cohort
  compare E0, both lexical channels, E2 and E4. For the dense cohort,
  choose 96 groups per outer fold by stable hash of the group ID,
  with every request in each selected group. Run every primary
  comparator again on this identical cohort. Never compare the
  subset's improvement directly with an unmatched full result.
- Use the five existing quarantined folds. Fit all vocabularies,
  scales, projections, centroids and neighborhood stores on the
  current training rows. Learn cost cutoffs from inner out-of-fold
  predictions, without using labels or costs from the outer rows.
  The separate inherited calibration fold may only score calibration
  diagnostics or fit the same affine diagnostic calibrator.
- Primary quantity is quality difference at matched estimated cost
  to the same-cohort E0 policy grid at the 25%-cheap reference budget.
  Recompute the interpolation within each of 2,000 paired group
  draws, and report feasible draws. Publish cost at the E0 primary
  quality and comparison to the analytic mixture. Align all paired
  outcomes. Interpolations are retrospective and cannot change the
  fitted policies. Outer results have already been inspected in
  R.1 and are exploratory even with nested isolation here.
- Use one deterministically selected request per group for descriptive
  mutual information. Discretize OOF scores into three bins by
  inner OOF training quantiles. Estimate information about signed
  benefit conditional on fold and E0 score bin. Compare to 199
  permutations within those same strata, keeping the bin edges
  fixed. The null depends on within-stratum exchangeability.
  Compare joint sparse/dense to sparse/structural also conditional
  on the latter score to probe incremental semantic signal.
  Measure effective dimensions from coordinate second moments
  and train-only PCA energy. Report score-rank stability by fold.
- Profile actual tokenization, sparse matrices, transforms and
  single-request extraction plus score on pinned samples. Report
  feature costs separately from estimated model-provider expense.
  Test boundary padding without changing content. Check mathematical
  spacing on synthetic expressions, unseen vocabulary and malformed
  input. Report length strata, subgroup and rare-category behavior.
  Use law and physics as preregistered subject-disjoint stress slices,
  keeping subject out of the feature matrix.
- Prefer a simpler non-dominated representation. A candidate can
  displace E0 for further research if matched-cost point improvement
  is at least 0.50 percentage points and the descriptive lower
  bound exceeds zero, cost at matched quality does not rise, and
  CPU p95 stays below the 2 ms policy budget in the measured path.
  Use subject-disjoint stress and slice regressions as cautions
  rather than a post-hoc selection search. No result permits promotion
  without fresh independent paired evidence.

[reference]: ../../research/routing/artifacts/phase4br2/reference.json
