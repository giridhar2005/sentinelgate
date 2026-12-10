# ADR 0001 · Learned inference routing

**Status** · Phase 4 offline design verified. The first candidate failed
the [promotion gates](../research/LEARNED_ROUTING_RESULTS.md). The
[integration design](../research/LEARNED_ROUTER_INTEGRATION.md) preserves
deterministic routing.

Phase 4D-R implements the separate signed-ridge candidate as an
operator-opted-in observation only. [Serving contract and measurements](../research/OBSERVATION_SERVING.md)

## Decision

Begin with a single representative workload and a fixed cheap/strong model
pair. Keep the deterministic SentinelGate router as an experimental baseline.
A calibrated classifier estimates whether the cheaper answer will satisfy
the task acceptance criterion. Route only within the authenticated and
configured candidate set after existing security and billing admission.
Unsupported slices, unavailable features and uncertain predictions use the
deterministic policy. Shadow the learned decision before any traffic canary.

## Data contracts

| Record | Required fields |
| --- | --- |
| Input features, version 1 | Opaque sample and group IDs, task slice, pre-decision input token estimate, turn count, allowed modalities and tool capability flags, deterministic router score, and an optional consented frozen embedding with the full embedding space contract. |
| Model outcome, version 1 | Sample and run IDs, effective provider/model/revision, generation and policy configuration version, completion status and stop reason, timeout or cancellation outcome, observed latency and usage, actual ledger cost or explicitly uncertain cost. |
| Quality label, version 1 | Sample, versioned dataset and rubric, scoring method, reference or judge provenance, evaluation status, valid score or missing label, and annotation or evaluation run ID. |
| Dataset manifest | Content authorization scope, immutable dataset version and digest, schema versions, task inclusion rules, group-to-split mapping, model and rubric versions, and counts by outcome and slice. |

Use only pre-decision features in routing. Live provider outcomes and judge
labels are unavailable at inference and stay out of the feature schema. The
first dataset pairs both candidates on each authorized sample, with identical
generation constraints wherever supported. Keep failures and abstentions in
the denominator and learn quality only from valid labels. Report execution
reliability separately. Stable opaque IDs are generated for approved data and
carry no prompt or principal content. Frozen embeddings are content-derived
and need the same explicit dataset authorization as the input.

Prefer deterministic exact or task-specific checks where meaningful. Record
source version and rubric. For subjective tasks, blind the model identities,
randomize or swap judge order, measure disagreement, and calibrate against
a stratified human-reviewed subset. Judge preference, human acceptance and
objective correctness are separate target definitions. No raw input or
response content enters the runtime telemetry or evaluation metadata store.

## Design and validation

Split by user- or source-approved group, template and near-duplicate cluster
before feature fitting. Preserve chronological boundaries where drift matters.
Train the classifier on the training groups. Fit probability maps on a
separate calibration partition. Select thresholds on validation groups.
Use the held-out test groups once for
promotion reporting. A dataset revision records corrected labels and preserves
the previous manifest. Model artifacts identify training dataset digest,
feature schema, classifier version, calibrator, deterministic baseline version,
and the selected operating point.

Compare always-cheap, always-strong, current deterministic routing and
calibrated logistic regression. Report cost per accepted answer, absolute
quality and cost changes, coverage, abstention, timeout and worst-slice
regressions. Plot paired cost–quality curves with group-bootstrap confidence
intervals and report uncertain accounting separately. Check Brier score and
reliability by slice against the validation baseline and recalibrate after
material distribution shifts. An initial latency budget of 2 ms p95 for
feature extraction and model inference is a proposed gate and must be
validated under realistic concurrency. Optional embedding features must
fit the same policy deadline or use the deterministic path.

Promotion requires an agreed overall and worst-slice quality floor, paired
evidence of lower cost per accepted answer, confidence bounds that respect
the loss budget, reliable calibration, and no regression against runtime,
authorization or accounting invariants. Freeze the operating point before
held-out evaluation. Canary within an approved traffic fraction with
monitoring for calibration drift, missing features, timeout, spend, and
quality regressions. Each deployment records the previous policy revision
and can immediately switch back to the deterministic router.
