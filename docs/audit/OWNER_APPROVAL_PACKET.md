# SentinelGate V2 owner approval packet

Updated 2026-12-13 after branch push, hosted workflow evidence and owner
decisions received on 2026-12-12.

## Current owner decisions and remaining actions

- **GitHub:** normal fast-forward pushes to `v2/foundation-audit` and zero-cost
  standard hosted qualification are authorized. Remote `main` remains
  `aafd095ff5838bb174e492c8f3ec54a33c78eb59`; latest pushed source is
  `237d6046ab9ab050e52b5a88b4781b81ebe10416` (210 commits ahead before the
  current documentation update). Exact-source run `49012705217` passed native
  builds, restricted smokes and SBOM creation; scans retain 11 HIGH findings
  per architecture. Its 30-minute load cell is active. Prior runs
  `49006257514` and `49009351153` completed, so there is no stale-run
  cancellation action. The browser job in `49012705217` failed workflow
  validation before Chrome start due to an unused
  variable in the DHI diagnostics; this is fixed in `d592a0f` and passes local
  Actionlint. The path-filter fix in `237d604` has queued exact-source run
  `49016604140` has started. Its browser job passed Actionlint and launched
  Chrome, but sign-in failed because the CDP DOM setter did not update React's
  controlled field; subsequent dashboard snapshot requests received 401. The
  loopback setup's authorized API probe had succeeded. The browser harness now
  enters the temporary token through keyboard events and checks submit
  enablement; rerun pending. Candidate runs
  `49013895597` and `49014783592`, the latter after
  the workflow lint correction, dispatched after the owner reported configuring
  DHI credentials, found username present/password unavailable to both jobs.
  DHI authentication and all image/smoke/SBOM/scan steps were skipped. Public
  Wolfi Python 3.12 builder tag returned `not found`; no candidate digest or
  scan exists. No main update, merge, publication or release occurred.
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
  eligible traffic. First holdout `49004790040` completed on a 4-vCPU runner:
  1,341 generator drops, successful p99 940.1 ms, 93.3% CPU, 424,218,624-byte
  RSS high-water; admitted goodput passed and gateway 429/503 rejections were
  zero. Recovery was 3.18 s after probe admission and 33.26 s from restoration;
  its steady p99 was 540.5 ms. The gate also incorrectly counted the valid
  terminal `uncertain` ledger disposition as unfinalized; a benchmark-only fix
  now counts only still-`reserved` attempts. The exact-source 8d5f5ef run
  `49006257514` used the old benchmark helper. The corrected accounting
  holdout `49009351153` scheduled 108,000 offers, with 5,233 generator drops,
  102,767 admitted requests and 102,766 valid 200 responses. Admitted goodput
  passed, but zero-drop and 500 ms p99 gates failed (p99 1,295.5 ms). RSS peak
  was 421,842,944 bytes; sampled worker queue peaked at 29/32; gateway
  rejections were zero; accounting invariants passed. Recovery recorded two
  probes, one each for OpenAI and Groq, reached recovery 3.44 seconds after
  probe admission and 33.55 seconds after provider restoration, and passed
  accounting; however recovered count was 172/180 and steady p99 1,218.2 ms,
  so the recovery cell failed. The proper one-probe-per-provider gate is in
  completed exact-source run `49012705217` then passed the per-provider probe
  invariant but failed performance gates: 11,499 generator drops, 96,501
  admitted, 96,497 valid 200s, p99 1,556.4 ms; RSS 418,308,096 B; worker queue
  peak 28/32; no gateway rejections and accounting passed. Recovery reached the
  probe in 3.53 s and restoration-to-steady in 33.65 s; 142/180 successes and
  1,945.3 ms steady p99 failed, while accounting passed. New exact-source run
  `49016604140` is active after the Actionlint fix. Prior completed holdout
  `49012705217` failed p99/drop/recovery-volume thresholds as recorded above.
  Thresholds are unchanged.
  GitHub-hosted hardware qualifies only the declared mock workload,
  not any production deployment until its hardware is separately declared.
- **Phase 4C-R:** a distinct, zero-cost, max-12-example-per-arm Qwen2.5
  development feasibility study is approved and has run on standard hosted
  CPU for eight source-grouped training examples per arm. Exact model revisions,
  tokenizer/config/weight file hashes, Apache-2.0 metadata and SQuAD source
  attribution were checked. Run `49002892548` had a missing attention mask;
  corrected run `49005399769` passed without that inference warning. Outputs
  remain weak, non-human development artifacts, not candidate acceptance. No
  approval is inferred for the frozen historical candidate. Independent
  confirmation still requires the
  historical run-to-weight chain or a separately approved successor protocol,
  rights-cleared source-disjoint cohort covering all six subjects, independent
  custody, ratified unchanged acceptance gates, and a hard compute envelope.
- **Phase 5B:** a rights-reviewed SQuAD 2.0 extractive-QA development pilot is
  approved under CC BY-SA 4.0 attribution and ShareAlike obligations. The
  model outputs and automatic reference comparisons are not independent human
  labels. Two reviewers, an adjudicator, blinded custody, confirmatory
  partitions, and ratified wrong-hit/coverage/subgroup/latency gates remain
  necessary before confirmatory access or activation.
- **Container:** DHI secret presence is now tested safely by the workflow. It
  reads the configured username but not the password; the job cannot
  authenticate. Make `DHI_PASSWORD` available as a repository Actions secret,
  or provide the exact GitHub environment name if the secret is environment
  scoped so the job can bind that environment. Do not put credentials in chat.
  Any candidate must pass both native builds, restricted ONNX/SQLite/TLS/auth/
  accounting/restart smoke, SBOM generation and the unchanged blocking Trivy
  policy. The public Wolfi Python 3.12 builder tag currently returns `not
  found`.

## Earlier targeted closure evidence — 2026-12-12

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

The owner ratified the safe 10/40-second recovery interpretation: retain the
30-second cooldown and one ordinary half-open probe; measure the 10 seconds
from admission of that authenticated, budget-reserved probe until recovery.
With continuous eligible traffic, restoration-to-recovery is capped at 40
seconds; with no traffic, no probe is scheduled. A failed probe reopens
normally. No retry/probe behavior or billing semantics change. The exact-source
qualification uses a mock provider and will report whether these criteria pass.

The development pair is separately versioned Qwen2.5-0.5B/1.5B in
`docs/audit/artifacts/phase-xr/new-routing-pair-v2.json`, selected over the
earlier Qwen3 MLX-converted proposal because both arms share the original
family/instruction format, immutable original safetensors have upstream
checksums, and the pinned CPU Python 3.12 environment ran on standard hosted
hardware. Qwen3 remains a preserved alternative proposal and is not silently
substituted. This work does not recover the historical Qwen3.5 model pair.
The 13,125 marginal and 75,108 conservative joint effective-sample planning
scenarios remain unchanged; the pilot is far too small to satisfy either.
SQuAD-derived model outputs and exact reference matches remain development
diagnostics; no human review, independent holdout or general response-validity
claim follows. The existing exact-zero-risk sample calculations (2,995
independent groups for the marginal 0.1% upper bound; 4,786 per Bonferroni
subgroup design) are planning figures, not observed results.

See [targeted blocker closure](TARGETED_BLOCKER_CLOSURE_2026-12-12.md) for
run artifact hashes, CVE/package families, candidate comparisons, current
dashboard contract work, and the consolidated exact decision list.

## 1. GitHub validation branch

Historical snapshot; the current branch and run status are recorded at the top
of this packet.

- `v2/foundation-audit` was pushed normally after the authorized security,
  privacy and licensing preflight. The latest local/remote checkpoint is
  `8d5f5efef78ae0bd94552a25c2056c0cb7d6e651`; remote `main` remains
  `aafd095ff5838bb174e492c8f3ec54a33c78eb59`.
- Earlier exact-source runs `48992595881` and `49004790040` passed both native
  builds and restricted smokes, but full-severity image scans block on 11 HIGH
  CVE identities. Run `49004790040` also found a browser test-harness sign-in
  issue and has not finished its 30-minute performance cell yet. The latest
  exact-head run is pending. No image was published, main changed, or release
  created.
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
- New-pair development is approved only for bounded zero-cost feasibility.
  It does not supply the historical run-to-weight link or independent
  confirmatory outcomes.
- **Decisions still required for confirmatory study:** (a) original immutable
  historical run artifacts, or a separately frozen successor-study scope;
  (b) written rights for a source-disjoint cohort covering six subjects;
  (c) named independent custodian and blinded outcome process; (d) ratified
  applicable frozen gates plus overlap/partition manifests; (e) exact remote
  compute authorization and cost ceiling. No paid inference is authorized.

## 4. Phase 5B response-validity evidence

- No actual-response independently adjudicated holdout is available. SQuAD 2.0
  is only a scoped extractive-domain research proposal and does not replace the
  general response-validity goal.
- The SQuAD 2.0 training-source pilot is approved under CC BY-SA 4.0. The
  bounded hosted run generated actual Qwen2.5 answers and grouped hard-negative
  pairs; its reference-agreement flags are explicitly automatic and every pair
  still requires review. This pilot does not replace general response-validity
  requirements.
- **Decisions still required for confirmation:** two independent reviewers
  plus an adjudicator, blinded holdout custody, rights for any additional
  sources/retention, group-based partitions by article/passage/question family,
  and frozen coverage, conditional wrong-hit, subgroup, latency and memory
  gates before outcomes are unsealed.

## 5. Production workload targets

Historical observations remain adverse evidence: burst p99 reached 1.22 s and
post-outage recovery included the configured 30.48 s circuit delay. The owner
has ratified the controlled mock-workload qualification targets listed above;
they are not production-capacity claims. The active holdout reports open-loop
scheduled arrivals, response-completion p99, goodput, generator drops and
gateway rejections, process RSS, queue depth, circuit timing and exactly-once
settlement. No paid provider traffic is in scope. The release deployment's
actual hardware and traffic envelope still need to be declared before those
mock measurements can establish production readiness.

## Owner decision checklist

- [x] Authorized normal push, public zero-cost hosted qualification, bounded Qwen2.5/SQuAD development pilot, and mock-workload performance targets.
- [x] Native AMD64/ARM64 runner availability verified by exact-source build/smoke jobs; full vulnerability gate still fails.
- [ ] Make the configured DHI password available to the workflow at repository scope, or provide the exact GitHub environment to bind. Then inspect digest-pinned DHI bases, build both architectures and run restricted smoke, SBOM and unchanged blocking Trivy scans. Public Wolfi Python 3.12 tag currently returns not found.
- [ ] For Phase 4C-R confirmation, provide historical manifests or separately freeze successor protocol; approve rights-cleared source-disjoint six-subject cohort, independent custodian/reviewers and compute/cost ceiling.
- [ ] For Phase 5B confirmation, nominate two independent reviewers and adjudicator, authorize any additional data/retention, establish sealed grouped holdout and ratify risk/coverage/subgroup/latency gates.
- [ ] Declare target production deployment hardware/traffic envelope; the approved mock qualification does not establish it.

Still required from the owner: accessible hardened-image registry entitlement;
Phase 4C-R confirmatory provenance or separately frozen successor protocol,
rights-cleared cohort, independent custody and cost ceiling; Phase 5B reviewers,
adjudication, sealed grouped holdout and frozen gates; and a declared production
hardware/traffic envelope. The ratified performance targets do not change the
existing 1.22 s historical result or guarantee that the active holdout will
pass. Container security, independent ML validation, learned-cache activation,
production qualification and V2 release remain **BLOCKED/NO-GO**.
