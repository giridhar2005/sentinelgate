# Operation Breakthrough — blocker elimination record

**Status: locally prepared; container and scientific acceptance remain blocked.**
Starting revision: `7a0b25a1a1b4cb15a9ece23e6d20c45fdc2d9de3` on
`v2/foundation-audit`. No image was published, no GitHub action was triggered,
no external message was sent, no paid inference was used, and no model or cache
outcome was evaluated.

This work tests alternative root causes and paths. It does not repeat Phase 6E/F
qualification or alter historical research.

## A. Container root cause and alternative runtimes

The latest exact-source local image digests remain AMD64
`sha256:11f1e4fc740d98cd7b614fbc25a909eb92f4de44eed1744da363d0d4e5457bc8`
and ARM64
`sha256:d791cf48f5b84125601e8d720a54ff1747ac75b8adcd9da3146ff87a20216b62`.
Both were built from source `a946684`; both restricted smoke tests passed; both
all-severity Trivy scans failed with eleven unique HIGH, zero CRITICAL. The
same IDs are on each architecture. The historical published digest is
`sha256:67a7640aa113f1bae5832976f1ed6fbbe996732df883b4e877b01affc4b2e313`.
The latest image and complete prior report details are in
[`PHASE6EF_FINAL_ACCEPTANCE.md`](PHASE6EF_FINAL_ACCEPTANCE.md) and
[`PHASE_XR_CONTAINER.md`](PHASE_XR_CONTAINER.md).

The remaining HIGH identities and installed package families are:

| CVE | Packages | Origin and runtime interpretation | Scanner fix state |
|---|---|---|---|
| CVE-2025-69720 | `libncursesw6`, `libtinfo6`, `ncurses-base`, `ncurses-bin` — `6.5+20250216-2` | Debian 13 slim base OS; not imported by SentinelGate Python source. No image-level ELF/runtime call graph was available in this host session. | None reported in the recorded Trivy DB. |
| CVE-2026-119373 | `libsqlite3-0` — `3.46.1-7+deb13u2` | Debian 13 base OS and SQLite runtime; SQLite is genuinely required for durable application state. | None reported. |
| CVE-2026-119374 | `libsqlite3-0` — `3.46.1-7+deb13u2` | Same dependency and disposition as above. | None reported. |
| CVE-2026-119379 | `libsqlite3-0` — `3.46.1-7+deb13u2` | Same dependency and disposition as above. | None reported. |
| CVE-2026-16742 | `libsystemd0`, `libudev1` — `257.13-1~deb13u1` | Debian base OS packages; no systemd/udev service is started by the container. Dynamic dependency proof is pending image inspection. | None reported. |
| CVE-2026-54369 | `libacl1` — `2.3.2-2+b1` | Debian base OS package. ACL utilities are not part of the application entrypoint. | None reported. |
| CVE-2026-76642 | `bsdutils`, `libblkid1`, `liblastlog2-2`, `libmount1`, `libsmartcols1`, `libuuid1`, `mount`, `util-linux` — `2.41.5-0+deb13u1`; `login` — `1:4.16.0-2+really2.41.5-0+deb13u1` | Debian base OS package family; no util-linux command is invoked by the application entrypoint. `libuuid1`/mount-adjacent libraries may be transitive requirements and must be decided from ELF metadata, not package names. | None reported. |
| CVE-2026-78408 | Same util-linux family and installed versions | Same origin and caveat. | None reported. |
| CVE-2026-78409 | Same util-linux family and installed versions | Same origin and caveat. | None reported. |
| CVE-2026-78410 | Same util-linux family and installed versions | Same origin and caveat. | None reported. |
| CVE-2026-9538 | `perl-base` — `5.40.1-6+deb13u1` | Debian base OS package; no Perl application code is used. | None reported. |

The final `verified-image-evidence.json` records OS package findings as Debian
base packages, while the application stage uses the locked Python environment.
The previously fixed OpenSSL, zlib, zstd, glibc, setuptools and wheel findings
are absent. No package has been removed on the strength of a presumed
unreachable advisory. The image archive and an ELF `DT_NEEDED`/`ldd` inventory
were not available to the current host tools, so this report does **not** claim
that any remaining library is removable.

### Ecosystem comparison and access result

| Ecosystem | Relevant properties | Result for this application |
|---|---|---|
| Docker Hardened Images catalog | Official catalog includes glibc Debian and Python runtime/dev variants, non-root defaults, SBOM and SLSA provenance claims; documented Python 3.12 Debian 13 tag is `dhi.io/python:3.12-debian13`. | Best compatibility lead. Registry returned HTTP 401 and requires authenticated pull access. No credential was present or requested, so digest, platform manifests, SBOM, provenance, build, scan and runtime compatibility could not be verified. Do not select it yet. |
| Google Distroless | Python Debian 13 runtime is Python 3.13, supports amd64/arm64 and recommends a matching Debian 13 builder. It is shell/package-manager free and signed. | Existing Phase X-R scan of distroless Python Debian 13 found 19 HIGH, zero CRITICAL. It was worse than the current image's 11 HIGH and its Python 3.13 ABI is not a direct 3.12 environment copy. Rejected for this release candidate. |
| Wolfi | Official `wolfi-dev/os` Python 3.12 package definition is glibc-based and exposes versioned packages. | A package definition is not a complete, ABI-qualified SentinelGate image. No exact image, digest, scanner report or runtime proof available; investigate only after matching Python/ONNX wheels and package sources are established. |
| Chainguard Python | Minimal Python images, glibc ecosystem and Python 3.12 stream are documented; image availability/access can be organization-dependent. | Candidate for follow-up only. No authenticated registry metadata, digest, package inventory or dual-architecture scan was available. No runtime trial. |
| Official Python slim Trixie | Current locked Python 3.12.16 glibc image; prior verified digest `sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016`. | Python/ONNX ABI and both architecture behavior were already verified. Eleven unfixed HIGH remain. |

Official documentation/reference links: [DHI catalog](https://github.com/docker-hardened-images/catalog),
[DHI access and hardening](https://docs.docker.com/dhi),
[Distroless Python](https://github.com/GoogleContainerTools/distroless/blob/main/python3/README.md),
[Distroless support and platforms](https://github.com/GoogleContainerTools/distroless),
[Wolfi Python 3.12 definition](https://github.com/wolfi-dev/os/blob/main/python-3.12.yaml),
[Chainguard Python image](https://images.chainguard.dev/directory/image/python/overview),
[Chainguard lifecycle](https://www.chainguard.dev/docs/chainguard/containers/concepts/lifecycle-and-eol/versions),
[Official Python image](https://hub.docker.com/_/python).

No additional scanner was available locally (`grype` absent and no container
engine installed). Trivy remains the existing trusted blocking policy, not a
scanner selected based on favorable output. The previous Distroless result is
not a substitute for rescanning a new candidate.

### Native verification workflow prepared

[`native-validation.yml`](../../.github/workflows/native-validation.yml)
builds the checked-out commit on native `ubuntu-24.04` AMD64 and
`ubuntu-24.04-arm` ARM64 runners, labels and verifies the exact source/config
digest, runs the existing restricted application smoke (including pinned
ONNX, authorization and SQLite recovery), applies the unchanged all-severity
Trivy gate, and saves per-architecture artifacts. Permissions are read-only;
there is no registry login, image push, release, or merge step. The smoke step
runs before the scan so its evidence remains available even when the current
known HIGHs correctly fail the job.

GitHub Actions cannot run from this local checkout. To execute this exact
workflow, the owner must authorize pushing the reviewed commit to the existing
`v2/foundation-audit` validation branch on `origin` (not `main`); that branch
push is the workflow trigger. The owner must also confirm the repository has
the native ARM64 hosted runner entitlement. No publication permission is
needed or requested. Current-source scan is expected to fail until a patched
compatible base passes the blocking policy.

## B. Phase 4C-R: independent model-pair recovery

Historical pair: Qwen3.5-9B (weaker role) and Qwen3.5-27B (stronger role).
Historical tokenizer revisions are pinned, but neither model weight commit,
weight-file digest, nor exact run-to-weight link is recorded. Historical
generation settings are partly recoverable from archived vLLM summaries; exact
weights, tokenizer file hashes, complete engine/container revision, numerical
precision/quantization, deterministic flags, and per-request sampling/seeding
contract remain unavailable. A repository name/current revision cannot fill
those fields.

### New, separate feasibility pair proposal

Proposed program identifier: `SG-4CR-NEWPAIR-MLX-QWEN3-01`; it has no
confirmatory status and cannot validate the historical Qwen3.5 candidate.
Candidate local configurations (metadata queried 2026-12-12):

| Role | Model artifact and immutable revision | Configuration |
|---|---|---|
| Lower-cost arm | `mlx-community/Qwen3-0.6B-4bit` @ `73e3e38d981303bc594367cd910ea6eb48349da8` | MLX-converted Qwen3, 4-bit. |
| Higher-quality arm | `mlx-community/Qwen3-4B-4bit` @ `4dcb3d101c2a062e5c1d4bb173588c54ea6c4d25` | MLX-converted Qwen3, 4-bit. |

Both Hub cards declared Apache-2.0 and MLX-LM source metadata maps the Qwen3
architecture. Converted quantized artifacts are different inference
configurations from original full-precision weights; freeze conversion recipe,
quantization metadata, tokenizer/config files and every file digest. These
revisions are a metadata snapshot, not a verified local inference run. The
EleutherAI evaluation harness is suitable for task registration and
reproducibility, but the study needs its own source-rights, paired-output and
integer-cost adapter. Pin harness source `f50cdef2834b9df0abc6cf3fdc1f52a5987aaad6`
and MLX-LM source `ba37bdb78c9990b248a22a3b9994eb30722ace08` only after a
locked compatibility test. Official references: [MLX-LM](https://github.com/ml-explore/mlx-lm),
[EleutherAI Harness](https://github.com/EleutherAI/lm-evaluation-harness),
[Qwen model cards](https://huggingface.co/Qwen), and the pinned Hub API
metadata listed above.

The M2 host has 8 GiB unified RAM and 96 GiB free disk at this checkpoint. The
prior 9B/27B BF16 weights alone require roughly 16.8/52.2 GiB, so the old
frozen pair cannot run here. Four-bit nominal storage lower bounds for 0.6B
and 4B are approximately 0.3 and 2.0 GB before scales, tokenizer, runtime,
KV cache and macOS/application memory; this makes only the proposed new pair a
plausible feasibility candidate. No model runtime is installed, no weights
were downloaded, and no throughput was measured. Before any generation, run a
single small authorized fixture through both arms; record peak memory, cold
load, prompt tokens/s, decode tokens/s and total elapsed time. Estimate the
conservative frozen joint design as `150216 paired-arm outputs`; observed
tokens and sustained output rate are needed for wall-time. No honest compute
cost can be stated without chosen hardware and a rights-cleared token mix.

Dataset plan: source-owned English multiple-choice/task instances with written
rights covering acquisition, inference, retention, adjudication, grouped
partitions and aggregate publication. Require six registered subjects, no
historical source lineage, article/template/near-duplicate connected
components, exact normalization and historical 0.70-shingle screening, and
source-group holdout. Use separate development, calibration, and sealed
confirmatory source groups. Preserve all frozen gates and the conservative
planning scenario: 75,108 effective independent requests (150,216 outputs for
two arms at one attempt each), with at least 4,640 effective groups in each
confirmatory subject slice under the existing assumptions. Cluster effects,
unequal groups and failed attempts can only increase raw acquisition and
inference needs. No power or cost claim is certified for an unselected source.

### Maintainer inquiry draft — not sent

> We are recovering the historical SentinelGate Phase 4C-R paired routing
> study. Could you provide the immutable run manifests for the Qwen3.5-9B and
> Qwen3.5-27B prediction arms, including exact weight repository revisions and
> weight-file hashes; tokenizer revisions and file hashes; model configs;
> vLLM/runtime, container and hardware revisions; precision or quantization;
> generation and deterministic sampling settings; and a per-run mapping from
> prediction artifacts to those exact inputs? Please also identify the
> dataset/source revision and its license/redistribution terms. We will not
> treat current repository revisions as historical provenance.

Before confirmatory execution the owner must ratify the exact new-pair scope,
rights, gates, independent custodian, held-out source manifest, hardware,
retention, and a hard compute-cost ceiling. Existing 13,125 marginal and
75,108 conservative joint plans remain unchanged. No historical result is
changed or reinterpreted.

## C. Phase 5B: SQuAD 2.0 narrow-domain proposal

The [official SQuAD explorer](https://rajpurkar.github.io/SQuAD-explorer/index.html)
states that SQuAD 2.0 combines about 100,000 SQuAD 1.1 items with over 50,000
adversarially written unanswerable questions and distributes v2 files under
CC BY-SA 4.0. Questions are grounded in passages from Wikipedia articles.
Attribution and ShareAlike obligations apply; preserve article and dataset
source attribution, version, license and transformation lineage, and review
whether transformed/generated outputs are adaptations before redistribution.
The GitHub code repository's MIT license is not the dataset license.
This confirms a usable development-data rights path, not rights to arbitrary
model-generated content or a general cache evaluation corpus.

### Proposed benchmark, not a production replacement

Scope is extractive question answering over the exact recorded SQuAD passage.
For each source group, generate and retain the actual answer produced by the
selected pinned model for an original request. Construct a new request and
candidate-reuse pair. A separate request contract declares passage ID,
expected answer span/aliases, answer format and answerability. Include:

- meaning-preserving paraphrases whose contract remains the same;
- changed person/entity, date, quantity or location with a different answer;
- changed requested field or output type (e.g. explain vs return exact span);
- SQuAD 2.0 unanswerable questions, where reuse must abstain or reject;
- actual model answers that are demonstrably wrong against the passage;
- ambiguous cases where multiple spans satisfy a broad request.

The model response must be the actual saved answer text with model/tokenizer
revision, prompt, context, generation settings and output hash. Reference span
agreement is a deterministic label only for the narrow exact-extractive
contract after an independently implemented normalizer and alias rule is
verified against official examples. It does not measure prompt equivalence and
does not establish that all natural-language responses satisfy user intent.
All paraphrase correctness and ambiguity labels require two independent
reviewers blinded to model scores and each other, then third-reviewer
adjudication. Mark adversarial transformations as generated diagnostics until
their labels are independently verified; synthetic perturbation alone is not
gold evidence.

Group at minimum by Wikipedia article, paragraph, original question, answer
family and every derived transformation; connected components across shared
article or paragraph must stay in one split. Split source articles, not rows,
into development, calibration and untouched evaluation. The public SQuAD dev
set is not an untouched independent confirmatory set once inspected. Keep an
additional rights-cleared source/article cohort sealed for confirmation.

Proposed pilot is at most 600 pairs, for rubric, response capture, deterministic
answer-contract implementation and reviewer feasibility only. Obtain owner
ratification for reviewer access, retention, publication, risk/coverage and
latency gates before collection. At two reviewers and 60 seconds each, 600
pairs cost 20 reviewer-hours before adjudication (actual time must be measured).
For zero false accepts, exact 95% one-sided binomial upper bound below 1% needs
299 independent accepted groups marginally; six-slice Bonferroni needs 477 per
slice, or seven claims including overall need 492 per claim. Correlated
paragraph/article groups reduce effective sample size; pilot data cannot be
reused as confirmatory outcomes. Keep conditional wrong-hit risk, unconditional
wrong-reuse rate, accepted coverage, subgroup risk, precision intervals,
abstention, complete verification latency and memory as separate endpoints.

Compare deterministic passage/span and entity/number checks first; then
regularized logistic and one compact nonlinear verifier using lexical,
semantic, entity, numeric, answer-contract and calibrated uncertainty
features. Train/calibrate only on development groups. Learned evaluation is
only justified if the deterministics leave useful safe coverage and reviewers
provide legitimate labels. Keep exact cache authoritative and semantic reuse
disabled by default.

Related work: [vCache ICLR paper](https://openreview.net/pdf/6dd63f56b08f7f563ab8e60a9a1d5bc1096e45e4.pdf),
[CacheVerifier transparency/method](https://www.cacheverifier.com/transparency),
and [FreshCache](https://arxiv.org/abs/2607.04281). Their error definitions,
data provenance and evaluators do not supply labels for SentinelGate's actual
cached-response/new-request pair; those methods are comparison baselines, not
label truth.

## D. Targeted performance decision

The latest evidence already supplies the key correlations; no broad benchmark
was repeated. The exact-candidate c32 closed-loop burst p99 was 0.932–1.219 s.
The accepted 60/s open-loop local holdout completed 3,600/3,600 with p95
121.9–126.3 ms and p99 155.4–172.7 ms. The prior overload probe rejected 24
requests before dispatch at an eight-slot bound and recovered in 15.74 ms.
The phase 6F paired before/after exact-hit c4 p95 and short-miss c16 p95 both
regressed; mixed c16 improved. These boundaries and unfavorable cells remain
in [`PHASE6F_COMPETITIVE.md`](../research/PHASE6F_COMPETITIVE.md).

The competitor outage experiment isolates a different cause: SentinelGate's
local provider breaker intentionally waits a fixed 30 s after repeated failure,
and the first successful post-outage probe was 30.48 s, versus 0.013 s in the
minimal LiteLLM fixture. `sentinelgate/core/circuit.py` has one generation-
scoped half-open probe and a 30 s cooldown; `services/router/failover.py`
requests a permit per provider/key. This is deliberate retry containment, not
a queueing regression. Do not shorten cooldown or admit parallel probes
without a provider-specific outage/false-recovery workload, rate-limit and
billing analysis, and owner-ratified recovery target. A safe follow-up is a
paired controlled simulation of bounded exponential backoff and one
half-open probe under correlated failure/recovery, measuring first-success
time, retry amplification and charges; no runtime change is justified from
current evidence.

The unique-request single-flight penalty was not reproducible in the 70-pair
synchronized-wave comparison (`0993eef`), while same-key encoder work fell
from 16 to 1. Current instrumentation does not correlate arrival/worker
queue time, per-key wait, encoder compute, SQLite writer admission, provider
transport and cost in an open-loop unique-versus-duplicate design. It remains
an unresolved trade-off; no speculative removal of coalescing is justified.

Proposed owner targets for ratification before a new holdout: retain the
existing 60/s sustained gate of zero generator drops and errors, ≥58/s goodput,
p95 ≤250 ms, p99 ≤500 ms and ≤600 MiB high-water RSS; add a separately bounded
c32 burst p99 target and a defined recovery target after recovery probes pass
protocol. Do not reuse old results as confirmatory against newly chosen targets.

## E. Reconciliation and owner actions

| Blocker | Root cause / alternatives tried | Current evidence and implementation | Remaining requirement | Status |
|---|---|---|---|---|
| Image HIGH gate | Debian slim's package set carries 11 HIGH without fixed versions in the recorded DB. Distroless had 19 HIGH. | Existing source removed unused Python packaging tools and patched all available glibc/OpenSSL/zstd issues. Native workflow prepared. | DHI authenticated access or another digest-pinned glibc base, exact architecture builds, ELF/package inventory, ONNX+runtime proof, two scanners or explained discrepancy, clean blocking scans, owner-authorized branch push. | EXTERNALLY BLOCKED |
| Native AMD64/ARM64 CI | Local ARM64 only and prior AMD64 was emulated; hosted Actions not triggered. | Least-privilege, no-publication native workflow prepared; existing smoke and scan gate reused. | Owner authorizes push of reviewed checkpoint to `origin/v2/foundation-audit`; verify ARM runner entitlement; then inspect artifacts and failures. | EXTERNALLY BLOCKED |
| Historical routing confirmation | No weight revisions/digests or exact run linkage; no cleared cohort/custody. | Exact missing provenance itemized; separate MLX Qwen3 pair pinned as a proposal; no weights/results. | Maintainer response (owner sends), source rights, custodian and sealed data, ratified gates, compute authorization/cap, and exact evaluation run once. | EXTERNALLY BLOCKED |
| New-pair local feasibility | Historical pair cannot fit 8 GiB. | Two pinned Apache-2.0 MLX Qwen3 4-bit artifacts; no runtime installed or throughput measured. | Owner ratifies this distinct research candidate/data scope and permits local model downloads; verify MLX implementation compatibility and artifact files before pilot. | BLOCKED |
| Phase 5B labels | No response-level actual cached-response outcomes; old studies do not establish them. | SQuAD 2.0 CC BY-SA 4.0 gives a rights-cleared narrow extractive development foundation and groupable articles; benchmark/pilot protocol prepared. | Owner ratifies derivative retention/republication, reviewer/custody, rubric and gates; generate actual responses; verify deterministic answer contracts; annotate ambiguities; acquire separate source-disjoint holdout. | BLOCKED |
| Burst / recovery performance | c32 tails and configured 30 s circuit cooldown. | Existing controlled results attribute the post-outage delay to breaker policy; no production change. Unique penalty not reproduced in synchronized waves. | Owner ratifies burst and recovery targets; run correlated open-loop workload across cooldown policy candidates with cost and retry telemetry. | UNRESOLVED |

### Owner actions (exact)

1. Confirm access to `dhi.io` or an approved alternative glibc registry. Share
   credentials through GitHub Actions secrets only if needed; do not place
   credentials in this repository or send them in chat.
2. Authorize a push of the reviewed local commit to
   `origin/v2/foundation-audit` to trigger native validation. This grants no
   image publication or main-branch action.
3. Send or delegate the unsent historical run-manifest inquiry; name the
   independent custodian and authorize the separately versioned Qwen3 MLX
   feasibility data/model scope if desired.
4. Ratify the SQuAD derivative handling, source-disjoint follow-on, reviewer
   access and adjudication protocol; name reviewers/custodian and set explicit
   wrong-hit, coverage, subgroup and latency gates.
5. Ratify representative production load, burst p99 and recovery targets.
   No Phase 7 or learned-feature activation is implied by any of these actions.

## Verification performed for this recovery

- Confirmed branch and clean starting tree at `7a0b25a`.
- Re-read handoff, roadmap, final 6E/6F acceptance, current blocker register,
  X-R image reports, routing recovery and response-validity protocol.
- Recovered the precise 11-CVE list, image digests, blocker states, 8 GiB RAM
  and 96 GiB free disk.
- Queried official DHI registry without credentials: HTTP 401; did not retry
  with credentials or use any private registry access.
- Verified publicly documented Distroless, Wolfi, Chainguard, SQuAD 2.0,
  EleutherAI and MLX-LM sources; pinned public model/harness metadata above.
- Checked local tools: no Docker/Podman/Lima, Trivy, Grype, MLX, PyTorch or
  Transformers runtime currently installed. Thus no build, image scan, ELF
  inspection, model download/inference, dependency suite, or workflow dispatch
  is represented as completed.
- No project runtime source, model result, label, frozen artifact or acceptance
  gate was changed. No external push, message, paid request, release, or Phase 7
  implementation occurred.
