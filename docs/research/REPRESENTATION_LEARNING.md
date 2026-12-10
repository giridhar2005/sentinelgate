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

## Results and selection

**Retain the engineered signed-ridge reference.** Lexical plus structural
features produced the clearest development gain, but exceeded the
registered local CPU budget. Pure lexical and extended structural
representations were cheaper to compute and did not establish an
improvement. The dense subset provided no convincing evidence of an
incremental semantic advantage, and online BGE encoding alone was
roughly two orders of magnitude above budget.

The full experiment opened only 8,433 quarantined development pairs in
8,241 groups. A clean rerun of R.1 reproduced its parameters, OOF
forecasts, and result bytes. R.2 independently refit E0 and reproduced
all its scores and decisions exactly. The inherited full baseline
therefore remains 70.31% at estimated $0.6769 per 1,000. Its R.1
matched-cost improvement over the analytic mixture remains +1.39
points (paired 95% CI +0.97 to +1.80) and its difference versus the
privileged subject prior remains −0.73 points.

| Full cohort, registered primary budget | Quality | Estimated USD / 1,000 | Quality Δ vs E0 at matched cost, pp (95% CI) | Local feature + score p95 |
| --- | ---: | ---: | ---: | ---: |
| Engineered E0 | 70.31% | 0.6769 | 0.00 (0.00, 0.00) | 0.288 ms |
| Word TF-IDF | 70.41% | 0.6848 | +0.10 (−0.35, +0.54) | 0.469 ms |
| Character TF-IDF | 70.46% | 0.6971 | +0.15 (−0.33, +0.57) | 1.972 ms |
| Extended structural | 70.40% | 0.6891 | +0.09 (−0.14, +0.32) | 0.647 ms |
| Lexical + structural | 70.89% | 0.6854 | **+0.58 (+0.26, +0.91)** | **3.002 ms** |

The registered comparison uses adjacent E0 points at each candidate's
realized cost. Some grids were nonmonotone in realized quality. The
critical review therefore also computed feasible convex envelopes of
all frozen points, maximizing expected quality at the same E0 cost
and minimizing expected cost at the same E0 quality. This avoids
arbitrary interpolation through dominated points or equal-quality
ties. At those common targets, lexical plus structural gained
**0.56 points** (95% CI +0.23 to +0.88) and cost **$0.1907 less per
1,000** (CI −$0.2420 to −$0.0775). It still missed the 2 ms local
budget. These interpolations describe feasible mixtures in the
recorded experiment. They do not provide an externally validated
cutoff or billed savings. Relative to the 0.1 word penalty, the 0.01
and 1.0 sensitivities had matched-cost differences of −0.09 and
+0.03 points versus E0, with both intervals spanning zero. Signed MSE
also worsened relative to the predeclared word penalty.

On **489 requests in 480 groups**, every model was trained and evaluated
on the same label-blind subset. E0 was refit inside the subset, with no
reuse of full-cohort coefficients or cutoffs.

| Dense-matched cohort | Quality | Estimated USD / 1,000 | Symmetric quality Δ vs E0 at E0 cost, pp (95% CI) |
| --- | ---: | ---: | ---: |
| Engineered E0 | 67.48% | 0.6784 | 0.00 (0.00, 0.00) |
| Word TF-IDF | 69.53% | 0.6429 | +1.55 (−1.01, +3.47) |
| Character TF-IDF | 67.89% | 0.6738 | +0.18 (−1.68, +1.84) |
| Extended structural | 66.46% | 0.6823 | −0.95 (−2.33, +0.00) |
| Lexical + structural | 68.10% | 0.6726 | +0.13 (−1.65, +1.24) |
| Frozen BGE | 69.12% | 0.7080 | +1.55 (−0.51, +3.69) |
| BGE + neighborhood | 68.92% | 0.6908 | +0.91 (−0.87, +2.76) |
| Hybrid sparse + BGE | 69.33% | 0.6624 | +1.35 (−0.61, +2.64) |
| BGE PCA-32 | 68.30% | 0.7011 | +0.07 (−2.09, +1.64) |

The hybrid's registered, asymmetric comparison at its own cost was
+1.84 points (CI +0.04 to +3.69). Its symmetric envelope difference
spanned zero and its cost at equal E0 quality rose on point estimate.
The change across comparison definitions matters in a subset this small.
The PCA projection retained roughly 54% of training variance in 32 of
384 coordinates. It saved post-encoder state and gave up most of the
point quality gain. It still requires the original 384-vector.
Neighborhood augmentation did not improve on plain BGE at the
common estimated cost. Provider-only nondominated grid points and
both matched comparisons are published with resource measurements.
[Cost–quality curves][frontiers] · [Full trade-offs][full_tradeoffs] ·
[Dense trade-offs][dense_tradeoffs]

## Information and generalization

Full-cohort lexical plus structural scores provided **0.0124 bits**
of signed-label information conditional on the binned E0 score and
fold, compared with a permutation null p95 of **0.0073 bits**.
The word and character diagnostics were of similar magnitude.
Their pooled correlations with E0 were 0.56 and 0.52, compared
with 0.80 for lexical plus structural, indicating overlapping
as well as different score behavior. This analysis uses one
representative per group and three bins with inner-fold edges.
Results are conditional on these coarse score strata and the fixed
historical cohort. Permuting within folds and baseline-score bins
controls one source of finite-sample bias. It neither conditions on
the full input nor proves that representation signal survives
domain shift. It also does not account for every reported
representation comparison.

The subset hybrid contained **0.0996 conditional bits** beyond
the lexical-plus-structural score bin and fold, versus a null
p95 of **0.1117 bits**. Much larger null values on the small
subset show why those raw information estimates are unreliable
as evidence of added semantics. Fold directions were unstable
on the subset. Full lexical plus structural direction AUROC
across disagreement cases ranged from about 0.63 to 0.69.
The law- and physics-disjoint runs excluded entire groups that
touched the held-out subject. Lexical plus structural direction
AUROC was **0.489** on 721 law requests and **0.520** on 970
physics requests, versus **0.481** and **0.533** for E0. This
does not support a reliable benefit across subject boundaries.
Length strata and all subject slices, including rare subjects,
remain visible in the aggregate files.

Median full-corpus unseen lexical-signature shares were about
**58% word** and **20% character**. These counts include
vocabulary pruning as well as truly unseen signatures. The
models accept no optional subject metadata. Padding only the
outside of question or option text left sampled word and
character decisions unchanged. It changed E0 decisions on
8 of 80 sampled full-cohort requests and lexical-plus-structural
decisions on 5. The auxiliary dense padding check left all 16
single-request sample vectors unchanged. Independent
single-request BGE differed from the chunked training cache by
up to **0.000224** in a vector coordinate, so single-request
and batched numerical parity do not follow from warm-cache
equality. Tests also cover spacing around the same mathematical
expression. None of these transformations claimed that a provider
would return the same answer or reassigned any correctness labels.
Public benchmark overlap, prompt style and vocabulary are
possible shortcuts. Lexical group quarantine reduces identifiable
overlap and does not remove all related templates. [Full metrics][full_results] ·
[Dense metrics][dense_results]

## Compute and engineering

The full run spent **7.01 s** extracting raw text features once
and **15.74 s** on the shared fold-local transforms across the
registered nested fit stages. Peak process memory was approximately
**1,066 MiB**, which includes raw signature dictionaries, multiple
CSR blocks, fold transforms, statistics, and serialization.
The cached dense subset experiment peaked at **208 MiB**, without
online encoder initialization. Maximum fit matrices occupied
approximately 0.47 MiB for E0, 2.97 MiB for word TF-IDF, 17.52 MiB
for character TF-IDF, and 21.91 MiB for lexical plus structural.
The last had 8,218 columns and approximately 4.56% nonzero entries.
Its coordinate-energy participation was around 103, compared with
890 for word and 2,147 for character. This is a concentration
measure on marginal squared coordinates, not the number of
independent covariance eigenvectors.

The policy uses the same squared error and L2 objective as E0.
Dense fits solve the small Gram system; sparse fits use SciPy
conjugate gradients on centered products with complexity
proportional to stored nonzeros per iteration. No full lexical
matrix is densified. SVD is applied only to the bounded dense
subset; no claim is made about sparse SVD. Batches of eight and
four embedding workers reuse the previously profiled setting.
The new 62 cold batches completed in **27.28 s**, with exact
warm load in **13.67 ms**. A separate process loaded the
existing batches without encoding any again. Single-request
BGE p95 was **251–259 ms** over two 16-request profiles, measuring only the
loaded encoder path. BLAS and numerical threads were capped at
one and the pinned ONNX session uses a single inference thread.
This distinguishes warm cache access, single-request encoding,
and offline batch extraction rather than adding unmatched p95s.
[Full resource measurements][full_resources] · [Dense resource measurements][dense_resources] ·
[Cold BGE profile][cold] · [Resume and drift profile][warm]

The mean added local lexical-plus-structural path was about
0.98 ms per request. In a hypothetical $1 per CPU-hour scenario
that adds about $0.00027 per 1,000 requests, small relative to
the provider-only equal-quality point saving. The latency gate
still fails. Raw BGE's online encoder averaged 105.46 ms in the
second 16-request sample. Under the same hypothetical accounting
and its uncertain equal-quality point saving, additional compute
would erase the modeled provider saving around $2.73 per CPU-hour.
This calculation uses mean local elapsed time as a single billed
CPU-time proxy. It is sensitive to utilization, hardware, prices
and cache hits. The measured encoder tail already disqualifies a
new uncached online path under the 2 ms budget.

The scalar review reconstructed **413,217 full** and **30,807 dense**
decision probabilities and independently reconciled primary replay
cost and quality. Two fresh runs of each cohort reproduced
registration, forecasts and aggregates byte-for-byte. The dense
run also resumed from two sealed fold archives unchanged. The
figures reproduced byte-for-byte. The forecasts contain opaque
request IDs, numeric scores and actions. They omit raw n-grams,
request strings, responses, outcomes and dense vectors. BGE
features stay in the versioned scratch cache. [Full scalar review][full_review] ·
[Dense scalar review][dense_review]

## Independent evaluation remains blocked

No suitable fresh paired holdout was acquired. The official Qwen
cards and GPQA leaderboard provide useful model and benchmark
metadata. I did not verify an authorized row-aligned archive for
both historical model roles with compatible revisions, scorer,
generation settings and usage. The CC BY 4.0 GPQA prompt set is
gated, the multilingual MMLU-ProX outcomes reuse underlying source
families, and the available SPROUT material has a different judge
and candidates. RouterBench's reuse terms remain unresolved for
this use. We did not download a new held-out outcome set, use
private telemetry or make provider calls. [GPQA dataset](https://huggingface.co/datasets/Idavidrein/gpqa) ·
[Qwen3.5-9B](https://huggingface.co/Qwen/Qwen3.5-9B) · [Qwen3.5-27B](https://huggingface.co/Qwen/Qwen3.5-27B) ·
[MMLU-ProX predictions](https://huggingface.co/datasets/gililior/mmlu-prox-eval-predictions) ·
[SPROUT](https://huggingface.co/datasets/CARROT-LLM-Routing/SPROUT) · [RouterBench](https://huggingface.co/datasets/withmartian/routerbench)

Before a fresh comparison, pin an authorized cohort manifest containing
fixed prompts and revisions, paired scorer decisions and per-model
usage. Check privacy and source cross-duplication by normalized text
and group rules before revealing outcomes. Freeze one E0 model,
scaler and cost cutoff from the existing development pool and lock
the analytic mixture. Include a lexical challenger only if it can
meet the measured local latency budget without changing the
evaluation protocol. Report full paired denominators, per-slice
quality and estimated cost, and use appropriately powered paired
group intervals with the existing non-inferiority and worst-slice
gates. Do not reuse the historical protected partitions. This phase
stops before R.3 or production promotion.

## Teaching summary

- **Representation learning** chooses what the model gets to see.
  The routing label measures a difference between two outcomes.
  A representation can predict how hard a question is while losing
  the clue that separates the two models.
- **TF-IDF** dampens repetitions within a prompt and gives more
  weight to terms that appear in fewer training prompts. A fitted
  vocabulary must exclude evaluation texts. Otherwise the transform
  has already learned about future requests.
- **Mutual information** measures statistical dependence. The
  experiment asks whether binned candidate scores carry information
  after conditioning on coarse E0 scores. Permutation controls
  show how much dependence can appear from finite samples alone.
- **Dimensionality reduction** compresses vectors, usually by
  preserving an unsupervised quantity such as variance. A component
  with little variance can still matter for routing. The PCA result
  here reduced representation size without saving encoder work.
- **Sparse matrices** store entries only where a feature is present.
  This reduces training memory and lets ridge apply matrix-vector
  products without materializing a dense lexical design.
- **Shortcut learning** happens when a model uses easier,
  dataset-specific clues such as option formatting or subject
  vocabulary. Zero overlap by the registered lexical rule and a
  positive OOF result do not establish transfer. The law and physics
  stress checks show why a fresh paired test still matters.

[frontiers]: ../../research/routing/artifacts/phase4br2/frontiers.svg
[full_results]: ../../research/routing/artifacts/phase4br2/full/results.json
[dense_results]: ../../research/routing/artifacts/phase4br2/dense/results.json
[full_tradeoffs]: ../../research/routing/artifacts/phase4br2/full/tradeoffs.json
[dense_tradeoffs]: ../../research/routing/artifacts/phase4br2/dense/tradeoffs.json
[full_resources]: ../../research/routing/artifacts/phase4br2/full/resources.json
[dense_resources]: ../../research/routing/artifacts/phase4br2/dense/resources.json
[full_review]: ../../research/routing/artifacts/phase4br2/full/review.json
[dense_review]: ../../research/routing/artifacts/phase4br2/dense/review.json
[cold]: ../../research/routing/artifacts/phase4br2/embedding-profile.json
[warm]: ../../research/routing/artifacts/phase4br2/embedding-resume-profile.json
