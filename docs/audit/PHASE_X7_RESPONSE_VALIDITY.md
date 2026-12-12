# Phase X.7 — response validity and semantic-cache evidence

**Status: learned verifier training and independent evaluation are BLOCKED.**
This phase consolidates the evidence and leaves a runnable acquisition and
annotation plan. No dataset artifact was downloaded, no private prompts were
used, no response-validity request was scored, no model was trained, and no
owner-defined risk gate was ratified. Synthetic Phase 5A-R diagnostics remain
engineering fixtures only.

## Target and estimands

For request `x`, cached request `z`, cached response `r`, context `c`, and
principal `u`, first apply hard eligibility `E(x,z,r,c,u)`. It must enforce
the current authorization, tenant/principal, model/deployment, system/context,
tool, generation, output-format, freshness, privacy and side-effect rules.
These constraints are deterministic gates and must never be estimated by an
ML model. Only an eligible pair enters the response-validity task:

`Y(x,z,r,c) = 1` iff the response `r`, under the recorded context and response
contract, would satisfy the incoming request `x`; otherwise `Y=0`.

Similarity between requests is a retrieval signal, not this label. A correct
paraphrase label does not imply that a particular stored response answers the
new request. The primary selective-risk estimand is
`P(Y=0 | eligible and reuse accepted)`; coverage is
`P(reuse accepted | eligible)`. Also report wrong reuses per all eligible
requests and end-to-end request quality, so rejecting difficult examples cannot
hide poor complete-policy behavior. Report ambiguous and unsupported cases
separately; remove hard-ineligible pairs before any learned scoring.

## Source review and decision

The earlier [Phase 5A acquisition review](../../research/semantic_cache/acquisition_review.json)
remains authoritative for inspected revisions and exclusions. The current
official [vCache classification card](https://huggingface.co/datasets/vCache/SemBenchmarkClassification/blob/main/README.md)
describes 45,000 short prompts with one-word expected labels and combines
CommonsenseQA, ecommerce categorization, and Amazon review classification.
That is not proof that an actual stored model response is valid for a related
new request; the per-example response provenance and upstream rights also need
to be established. Historical intake metadata records 37,836 rows and a 3.92
GB hosted artifact. This discrepancy is mutable-host metadata drift, not a
reason to download the artifact. No download was made.

The [vCache LmArena listing](https://huggingface.co/datasets/vCache/SemBenchmarkLmArena/tree/main)
shows a 6.6 GB parquet artifact and an Apache-2.0 hosted declaration. Its
equivalence clusters do not establish independently judged validity of each
specific cached response against each target request, and hosted licensing
does not settle rights in source prompts or responses. Do not download it for
this experiment. QQP is a duplicate-question task without responses; the
SearchQueries `response_llama_3_8b` placeholder remains excluded. These
findings are consistent with the archived acquisition review.

The July 2026 [FreshCache paper](https://arxiv.org/abs/2607.04281) studies
freshness in open-web RAG using web snapshots, hash-derived changes and a
small LLM-judge sample. It is relevant to time-sensitive cache risk, but its
reported evaluation does not establish a general response-validity corpus for
SentinelGate. The accessible paper metadata did not establish a rights-cleared
reusable dataset release or an independent human-labeled correctness set for
our target. We record it as related work only, not as evidence or a dataset
candidate cleared for use.

No inspected source meets the response provenance, pair-level label, rights,
model/configuration, group isolation and custodian requirements. Accordingly,
there is no training, calibration or independent evaluation cohort. The
existing vCache hosted Apache-2.0 declaration is not treated as upstream rights
clearance. No dataset was selected by viewing protected correctness labels.

## Acquisition and annotation specification

The machine-readable proposal is
[`phasex7_acquisition_spec.json`](../../research/semantic_cache/phasex7_acquisition_spec.json).
Before acquiring even a pilot, the owner must approve source, retention,
reviewer access, publication scope, task-specific wrong-hit/coverage gates,
budget and human-review rates. The proposed narrow pilot is for a source-owned,
deterministic closed domain with actual cached responses and verifiable
contracts; it is not a production generalization study. Exclude external-state,
personalized, time-sensitive, ambiguous and side-effecting tasks unless a
separate explicit correctness contract exists.

Each record must bind the target request, source request, exact cached response,
all relevant context and output-contract IDs, source/license/revision, model and
generation provenance, transformation lineage, dependency-group keys, and
label method. Raw text belongs only in an access-controlled local store under
documented rights; public reports use opaque IDs and aggregates. A pair without
the actual cache response or its context cannot receive a response-validity
label.

Two reviewers independently see the target request, cached response and
necessary context but not the other reviewer's label, model score, threshold,
or expected cache decision. They assign `correct_reusable`, `incorrect`,
`ambiguous`, `unsupported`, or `ineligible` with a rubric version and reason
code. A third qualified adjudicator reviews disagreements. Unresolved ambiguity
is retained as ambiguous and excluded from the binary training target; report
its rate and perform sensitivity bounds. Report reviewer agreement with raw
confusion counts and a prevalence-aware coefficient (for example Cohen's
kappa), without treating agreement as validity truth. Programmatic labels
require independently verified reference calculations and remain a separate
stratum. LLM-judge labels are not gold labels.

Split by connected dependency groups, not rows. Join examples sharing origin
task, source document, cached response, template, paraphrase family, entity or
near-duplicate component before assigning train/calibration/evaluation
partitions. Freeze the grouping algorithm, threshold and split manifest before
fitting. Fit retrieval transforms, calibration and thresholds on training or
calibration groups only. The final source-disjoint group holdout remains sealed
until protocol and candidate hashes are frozen. An owner-approved small pilot
may assess rubric feasibility and inter-reviewer agreement, but must not be
reused as the final independent holdout.

## Risk sample-size implications

For `n` independent accepted groups and zero wrong reuse events, the exact
one-sided Clopper–Pearson upper bound at confidence `1-alpha` is
`U = 1 - alpha**(1/n)`. Solving for a desired bound `p` gives
`n >= ceil(log(alpha) / log(1-p))`. At 95% marginal confidence, zero errors
need 299 independent accepted groups for an upper bound below 1%, 2,995 below
0.1%, and 29,956 below 0.01%. With Bonferroni familywise alpha=.05 across six
predeclared slices, these become 477, 4,786 and 47,873 error-free independent
accepted groups **per slice**. If an overall claim plus six slices form seven
claims, the corresponding values are 492, 4,940 and 49,414 per claim. These
are precision calculations under independent Bernoulli group outcomes, not
power calculations for a learned model and not a claim that groups are in fact
independent.

Correlated requests from the same task/source/template/model failure count as
one dependency group for conservative planning. Unequal group sizes and
remaining dependence can further reduce effective sample size; use a
predeclared group bootstrap or cluster-robust method for nonzero errors and
policy comparisons. Zero observed errors never proves zero risk. Risk gates
and family definitions are proposals for owner ratification, not adopted
criteria. Conditional wrong-hit risk, unconditional wrong-reuse rate and
complete-policy quality must all be reported.

The annotation burden is not responsibly priceable until the owner chooses a
source, reviewer rate and per-pair review-time protocol. Record planned labor
as `N_pairs * 2 * mean_review_seconds / 3600` reviewer-hours, plus separately
measured adjudication hours and approved reviewer rates. Current spend is $0;
no rate is invented. The 600-pair pilot mentioned in the acquisition JSON is
a proposed rubric feasibility cap only, not enough evidence for a low-risk
claim, not authorization to collect, and not the independent holdout.

## Reproduction, status and next action

```bash
python3 -m json.tool research/semantic_cache/phasex7_acquisition_spec.json >/dev/null
```

This validates the proposal's JSON syntax. The response-validity schema
predates this phase and stays unchanged.

**Decision:** Phase 5B remains **BLOCKED**. Do not download the large vCache
artifacts, train a verifier, fit calibration on synthetic examples, or enable
learned semantic reuse. Next is owner-authorized source and rubric ratification,
followed by a bounded annotation feasibility pilot; if that produces suitable
labels, freeze group partitions and risk gates before acquiring a new
independent holdout. Continue separately with exact-cache and retrieval
engineering without changing cache behavior.
