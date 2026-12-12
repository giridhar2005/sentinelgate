# SentinelGate V2 owner approval packet

Updated 2026-12-12 after read-only preflight, authorized branch push, and
hosted workflow evidence. Scientific and performance approvals remain
unrecorded; no approval is inferred from the GitHub authorization.

## 1. GitHub validation branch

- `v2/foundation-audit` was pushed normally after the authorized security,
  privacy and licensing preflight. At workflow evidence commit `68e3cef3fc7035dccbed5f6f2aefa8e722d3fc1c` it was
  191 commits ahead of remote `main` at
  `aafd095ff5838bb174e492c8f3ec54a33c78eb59`. A final documentation-only
  checkpoint follows that tested commit; the exact local and remote head is
  reported at session close.
- The non-publishing hosted workflow ran on native AMD64 and ARM64. The latest
  exact workflow-evidence commit `68e3cef3fc7035dccbed5f6f2aefa8e722d3fc1c`
  passed both builds and restricted smokes on run `48992595881`. Both full-
  severity image scans block on 11 HIGH CVE identities. The same run passed the
  browser viewport/focus check, frontend build and actionlint. No image was
  published, main changed, or release created.
- No further push or runner-entitlement decision is outstanding for this
  validation branch. No main push, merge, image publication or release is
  authorized or included.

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

- [x] Authorized branch push and branch-only workflow trigger completed; current remote branch verified at `4592a82`.
- [x] Native ARM64 hosted runner availability verified by successful native qualification in run `48992595881`.
- [ ] Supply CI-managed authenticated hardened-registry access or approve a named alternative.
- [ ] Approve Phase 4C-R scope, data rights, independent custodian/reviewers, gates and compute ceiling.
- [ ] Approve Phase 5B development rights, two reviewers/adjudicator, holdout custodian and frozen risk/coverage gates.
- [ ] Ratify or replace proposed production throughput, latency, overload and recovery targets.

Still required from the owner: CI-managed DHI registry access or a named
alternative image source; Phase 4C-R study scope, rights-cleared cohort,
independent custodian/reviewers, frozen-gate ratification and compute ceiling;
Phase 5B rights, two reviewers/adjudicator, sealed holdout and frozen risk /
coverage / subgroup / latency gates; and ratification or replacement of the
proposed production workload targets. Container release, security qualification,
independent ML validation, learned-cache activation, performance qualification
and V2 release remain **BLOCKED/NO-GO**.
