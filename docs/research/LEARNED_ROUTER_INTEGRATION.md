# Learned router integration design

The current candidate remains offline following its [held-out gate
failures](LEARNED_ROUTING_RESULTS.md). The deterministic policy remains
the gateway route. The validated interface under
[research/routing/policy_artifact.py](../../research/routing/policy_artifact.py)
provides a bounded numerical scorer and candidate recommendation.
Production integration would require the promotion conditions below.

## Request and candidate boundary

1. Use the existing authorization, normalization, content policy,
   admission, tier and quota checks. Apply the policy only to auto-routed,
   opted-in requests whose structured English multiple-choice input
   matches the declared feature contract and verified generation
   configuration. Check the local request deadline first.
2. Resolve deployment model names to versioned provider/model
   configurations and construct an eligible set from the principal's
   permissions, supported modalities and parameters, operator policy,
   provider availability and remaining budget. Configuration changes
   that invalidate the model pair or cost assumptions disable the policy.
   Unknown deployment revisions are ineligible.
3. Pass only a typed pre-decision prompt, the two-policy candidate
   intersection and a deadline in the local monotonic clock domain. The
   proposal can recommend an eligible candidate, escalate to an eligible
   strong candidate, abstain when no eligible candidate satisfies the
   floor, or return control to the deterministic path. Cache identity
   must use the effective model and policy version before any reuse.
4. Pass a proposed candidate through existing route and dispatch checks.
   The eligibility snapshot is advisory. Each actual provider attempt,
   including fallback, retry and hedge, still requires the existing
   transactional budget reservation and settlement. Recheck availability,
   deadline and access when dispatching. Policy abstention maps to the
   configured quality contract. A caller that requires the learned floor
   gets the explicit abstention outcome if no eligible model qualifies.

## Artifact and lifecycle

Load the bounded JSON file at startup from an operator-controlled local
path. Pin the expected SHA-256 separately in deployment configuration.
Validate schema and feature ordering before installation. The reference
loader verifies the bytes before parsing, rejects duplicate fields, and
checks parameter ranges, vector width and candidate identities. A
trusted checksum establishes byte identity. Deployment review still
establishes the artifact's origin and authorization.

An approved deployment would expose disabled, shadow and active modes.
Disabled is the default. Invalid, missing or disallowed artifacts fall
back to the deterministic route with bounded operational feedback.
Reloads validate before swapping the policy, with already admitted
requests bound to their policy version. Rollback disables learned
decision use immediately and preserves the deterministic configuration.
A new artifact, threshold, feature schema, prompt template, candidate
revision, or price scenario needs its own review.

## Shadowing and promotion

Begin any future shadow study on an authorized, bounded cohort. Shadow
mode scores the eligible pair without changing the chosen route,
incurring extra provider calls, or preserving raw content. Only approved
aggregate dispositions, model/policy version, timing and coverage enter
best-effort telemetry. Authorization events and spend remain on their
existing durable paths. Counterfactual quality needs separately approved
paired observations. The unchosen model's live outcome is missing by
construction.

Parity validation used only pre-decision features from 1,787 validation
prompts. Three single-request CPU trials are recorded in the model
artifact's verification report. Those timings include feature
extraction and scoring in process. Before promotion, measure end-to-end
routing overhead under representative concurrency, including event-loop
impact, deadline exhaustion and deterministic fallback. The proposed
budget is 2 ms p95 under that workload.

Require predeclared quality and slice gates, competitive cost per
accepted answer relative to fixed mixtures, acceptable calibration and
resource limits, and tests of authorization, cache identity, fallback,
settlement and deadlines. A later canary would require operational
authorization, a defined cohort and immediate rollback for changes in
quality, timeout rate, budget or policy enforcement. This phase performed
an offline replay and prototype validation.
