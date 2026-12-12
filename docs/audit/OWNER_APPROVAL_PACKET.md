# SentinelGate V2 owner approval packet

Updated 2026-12-12 after read-only preflight, authorized branch push, and
hosted workflow evidence and owner decisions received on 2026-12-12.

## Current owner decisions and remaining actions

- **GitHub:** normal fast-forward pushes to `v2/foundation-audit` and zero-cost
  standard hosted qualification are authorized. The branch was pushed at
  `5301e8dcaf4bef3a5cee1289548053e8edc02204`; `main` was not changed. The
  later local checkpoints `a902bae` (typed API response work) and `5fe8a46`
  (hosted qualification tooling) passed staged diff, credential-pattern and
  license/scope review. They await a normal push to the already authorized
  branch; new hosted evidence is not yet available.
- **Performance:** targets are ratified: 60 scheduled requests/s for 30
  minutes, concurrency 32, >=99.9% admitted goodput, successful-response p99
  <=500 ms, zero rejected scheduled load requests in the normal-load cell,
  zero duplicate settlements, zero accepted unauthenticated requests, and
  bounded process memory. The qualification run uses the public standard
  `ubuntu-24.04` public-repository runner (four vCPU, 16 GB RAM, 14 GB SSD
  per [GitHub's runner reference](https://docs.github.com/en/actions/reference/runners/github-hosted-runners)) with loopback-only
  mock providers, two isolated principals and the pinned BGE encoder. Offers
  are paced open-loop at monotonic 1/60 s intervals; latency starts at the
  scheduled arrival and ends after the full response is read. Generator drops
  and 429/503 rejections are reported separately; neither is silently omitted
  from the offered-load denominator. The engineering guard is 1 GiB process
  RSS peak. The 30-second single-probe cooldown remains unchanged; the 10 s
  clock starts on authenticated, budget-reserved half-open probe admission,
  with recovery no later than 40 s after restoration during continuous
  eligible traffic. Execution evidence is pending the hosted run.
- **Phase 4C-R:** a distinct, zero-cost, max-12-example-per-arm Qwen2.5
  development feasibility run is approved. No approval is inferred for the
  frozen historical candidate. Independent confirmation still requires the
  historical run-to-weight chain or a separately approved successor protocol,
  rights-cleared source-disjoint cohort covering all six subjects, independent
  custody, ratified unchanged acceptance gates, and a hard compute envelope.
- **Phase 5B:** a rights-reviewed SQuAD 2.0 extractive-QA development pilot is
  approved under CC BY-SA 4.0 attribution and ShareAlike obligations. The
  model outputs and automatic reference comparisons are not independent human
  labels. Two reviewers, an adjudicator, blinded custody, confirmatory
  partitions, and ratified wrong-hit/coverage/subgroup/latency gates remain
  necessary before confirmatory access or activation.
- **Container:** the public official Python slim candidate can be built
  without secrets. The DHI job will run only if owner-managed read credentials
  already exist as CI secrets; no credential is assumed or requested in chat.
  Any candidate must pass both native builds, restricted ONNX/SQLite/TLS/auth/
  accounting/restart smoke, SBOM generation and the unchanged blocking Trivy
  policy.

## Targeted closure addendum — 2026-12-12

The latest exact-source evidence is run `48993228335` at
`68150b9426d2e4fc4d26450bbe41e801ba446f81`, superseding older run references
below where they differ. AMD64 and ARM64 native builds, restricted application
smoke, ONNX, authorization, SQLite, and SBOM generation passed. Each
architecture still has 11 HIGH Trivy identities and zero CRITICAL findings;
the unchanged blocking scan fails. Browser viewport/focus checks passed, but
the preview had no API backend. A local disposable browser verified sign-in,
actual empty-state snapshot and sign-out with a dummy token; this is not full
keyboard, contrast, screen-reader or WCAG qualification.

ELF review of 144 AMD64 objects found SQLite required by application
persistence/accounting. Optional CPython `_curses` and `_uuid` account for the
only inspected direct references to ncurses and libuuid. No inspected app or
ONNX object directly needs the reported ACL, util-linux, systemd/udev or Perl
libraries. This is candidate-removal evidence only; ARM64 candidate closure,
behavior, build, SBOM and unchanged dual-arch scans are still required before
any package/image disposition. DHI Debian 13 is the nearest ABI candidate;
Wolfi/Chainguard is a distinct ecosystem requiring same-family native builds.
No alternative was pulled, built or scanned. No extra workflow was triggered.

The proposed 10-second recovery SLO is incompatible with a 30-second
fixed-cooldown measurement from provider restoration. Proposed safe
interpretation: retain the 30-second cooldown and one ordinary half-open probe;
measure the 10 seconds from admission of that authenticated,
budget-reserved probe until normal p99 resumes. With continuous eligible
traffic, restoration-to-recovery is then up to 40 seconds; with no traffic, no
probe is scheduled. A failed probe reopens normally. No retry/probe behavior
or billing semantics change. **Owner ratification is required**; the 10/40
second interpretation is not yet an accepted target.

The separate current 4C-R proposal is the pinned Qwen2.5-0.5B/1.5B pair in
`docs/audit/artifacts/phase-xr/new-routing-pair-v1.json`; the older Qwen3
0.6B/4B language in historical Operation Breakthrough notes is a prior
proposal, not a verified run. Neither pair has been evaluated or is authorized.
The 13,125 marginal and 75,108 conservative joint effective-sample plans
remain unchanged and unapproved. Phase 5B's at-most-600 SQuAD pilot is
feasibility-only; 2,995 independent accepted groups are needed for a 0-error
95% upper bound of 0.1% marginal risk, or 4,786 for a six-subgroup Bonferroni
bound. Neither is an observed result or a substitute for rights, review and a
sealed independent holdout.

See [targeted blocker closure](TARGETED_BLOCKER_CLOSURE_2026-12-12.md) for
run artifact hashes, CVE/package families, candidate comparisons, current
dashboard contract work, and the consolidated exact decision list.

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
