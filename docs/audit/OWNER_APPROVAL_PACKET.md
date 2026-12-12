# SentinelGate V2 owner approval packet

Prepared 2026-12-12 at `5975aa15b7ea7038deaefb0eb97e78d3e8f9a82a` plus this
targeted closure. This packet requests decisions; no approval is assumed or
recorded. No external action has been taken.

## 1. GitHub validation branch

- Local branch: `v2/foundation-audit`; base `origin/main`:
  `aafd095ff5838bb174e492c8f3ec54a33c78eb59`.
- The branch contains 184 commits ahead of remote main, including the preserved
  development history and new local closure checkpoint(s). It has not been
  pushed. Native AMD64/ARM64 and browser jobs are non-publishing checks only.
- **Decision required:** authorize pushing this named branch, with its full
  184-commit ancestry, to `origin/v2/foundation-audit` and triggering the
  workflow on that branch. Confirm the GitHub organization permits
  `ubuntu-24.04-arm` hosted runners. No main push, merge, image publication or
  release is included.

## 2. Hardened image registry and CVE gate

- Both existing candidate architecture scans retain 11 HIGH advisories; the
  configured blocking policy remains active. No finding was suppressed.
- Docker Hardened Images registry metadata/pull requires authenticated access
  (`dhi.io` previously returned 401).
- **Decision/input required:** provide an owner-managed read credential through
  the approved CI secret mechanism or authorize a named supported alternative
  image source and its license/provenance review. Then permit exact-source
  native build, SBOM, restricted smoke and unchanged all-severity Trivy scans.
  This packet does not request the credential itself in chat.

## 3. Phase 4C-R scientific evaluation

- Frozen historical candidate remains signed ridge vs analytic mixture. The
  historical exact weight revision/digest, tokenizer hashes, run-to-weight
  link, independent authorized cohort and outcome custodian remain unavailable.
- **Decisions required:** (a) provide original immutable model/run artifacts or
  approve a separately versioned new-pair study; (b) approve a source-disjoint,
  rights-cleared cohort covering the six registered subjects; (c) name an
  independent custodian and reviewers; (d) ratify the already frozen gates and
  leakage/overlap screening plan; (e) authorize a compute ceiling and eligible
  local/remote hardware. No cohort, weights, paid calls or outcomes are
  authorized by this request. No model training or inference cost estimate is
  represented as a vendor quote; exact workload sizing must precede spend.

## 4. Phase 5B response-validity evidence

- No actual-response independently adjudicated holdout is available. SQuAD 2.0
  is only a scoped extractive-domain research proposal and does not replace the
  general response-validity goal.
- **Decisions required:** approve rights/attribution and retention for the
  proposed development pilot; nominate two independent reviewers plus an
  adjudicator; approve group-based partitioning by article, passage and question
  family; approve sealed holdout custody; and ratify coverage, conditional
  wrong-hit risk, subgroup, latency and memory gates before outcomes are
  unsealed. Review labels must be collected from actual cached answers against
  new requests. Synthetic diagnostics cannot be confirmatory evidence.

## 5. Production workload targets

Historical observations remain adverse evidence: burst p99 reached 1.22 s and
post-outage recovery included the configured 30.48 s circuit delay. No
production threshold is owner-ratified.

**Proposed targets for owner decision only** (not acceptance criteria until
ratified): at the release deployment's declared hardware and provider-mock
behavior, sustain 60 requests/second for 30 minutes at concurrency 32 with at
least 99.9% admitted goodput; normal-load p99 <= 500 ms; overload rejection
before memory exceeds the documented process budget; return to normal p99
within 10 seconds after provider restoration; zero duplicate settlement and
zero unauthorized request on all fault cases. The 60 rps/500 ms/10 s values are
proposals and must be replaced with deployment-specific capacity requirements
if the owner rejects them. No paid provider traffic is in scope.

## Owner decision checklist

- [ ] Authorize push of `v2/foundation-audit` (all 184+ commits) and branch-only workflow trigger.
- [ ] Confirm hosted ARM64 runner entitlement.
- [ ] Supply CI-managed authenticated hardened-registry access or approve a named alternative.
- [ ] Approve Phase 4C-R scope, data rights, independent custodian/reviewers, gates and compute ceiling.
- [ ] Approve Phase 5B development rights, two reviewers/adjudicator, holdout custodian and frozen risk/coverage gates.
- [ ] Ratify or replace proposed production throughput, latency, overload and recovery targets.

Until the relevant owner decisions and evidence exist, container release, native
qualification, independent ML validation, learned cache activation, production
performance qualification and final V2 release remain **BLOCKED/NO-GO**.
