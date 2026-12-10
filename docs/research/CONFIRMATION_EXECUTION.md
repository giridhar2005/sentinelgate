# Independent paired evaluation preparation

**Independent scoring is blocked.** The [frozen protocol](FRESH_PAIRED_EVALUATION.md)
governs the decision. The runner and planning calculations were exercised
with analytic examples and synthetic inputs. No independent prompts or
correctness outcomes were collected or inspected for source selection.

## Acquisition matrix

Rank is the order for practical follow-up. Public cards were used for
metadata only. Raw rows are upper bounds on possible groups. The usable
groups, source-cluster counts and six frozen subject totals remain unknown
until authorized, label-blind intake.

| Rank | Source and coverage | Rights and overlap | Paired outcome and method | Disposition |
| --- | --- | --- | --- | --- |
| 1 | Newly sourced English MCQs, with quotas by subject and dates and per-row provenance captured at intake | Obtain written rights for acquisition, scoring, storage, and aggregate reporting. Separate prompt and result permissions. Exclude historical lineages and strip private data. | Collect paired deterministic exact-match statuses, retries, all-attempt token counts and independently audited rubric versions for the two pinned Qwen arms. | Preferred acquisition path. Requires owner approval, defensible model compatibility and a supported power design. |
| 2 | SuperGPQA, 26,529 reported questions across 13 disciplines and 72 fields in its 2025 release | Database attribution license and source-specific content rights. Includes MMLU-Pro and MMLU-CF ancestry. Eligibility requires attributable row-level lineage and separate content permissions. | Public summaries and rubrics. No verified compatible per-request paired archive. New identical scoring would be required for a traceably original subset. | Potential supplemental source if original rows can be isolated. [Official project](https://github.com/SuperGPQA/SuperGPQA) |
| 3 | GPQA, 448 expert-written biology, physics and chemistry questions in the original 2023 study | Gated card lists CC BY 4.0. Confirm access and reporting rights and check historical overlap. | Multiple-choice expert rubric. No verified matching paired archive at compatible revisions. | Possible science supplement. The entire archive is smaller than the provisional physics floor. [Dataset card](https://huggingface.co/datasets/Idavidrein/gpqa) |
| 4 | SPROUT, about 44,200 prompts in its 2025 release, spanning multiple benchmark families | Verify upstream rights and source overlap separately. Corpus includes MMLU-Pro lineage and heterogeneous prompt types. | Paired results under other model arms and a different scoring pipeline. Exact frozen Qwen revisions are unverified. | Excluded from confirmation with the frozen pair. [Official card](https://huggingface.co/datasets/CARROT-LLM-Routing/SPROUT) · [Paper](https://arxiv.org/abs/2502.03261) |
| 5 | RouterBench, tens of thousands of requests across reasoning, coding and other tasks from its 2024 benchmark | Verify underlying prompt rights, redistribution and benchmark-specific privacy. Independent group counts and historical overlap remain unverified. | Per-model performance data for an older roster under other evaluation conditions. | Excluded from confirmation with the frozen pair. [Dataset card](https://huggingface.co/datasets/withmartian/routerbench) |
| 6 | MMLU, MMLU-Pro, MMLU-ProX and derivatives | Historical lineage already inspected. | Compatible role names can occur in archives, but independent provenance fails and the historical archive omitted exact weight revisions. | Excluded. [MMLU-ProX project](https://mmluprox.github.io/) |

Freeze the exact immutable weight and tokenizer revisions and file hashes
for Qwen3.5-9B and Qwen3.5-27B before execution. Require rendering, inference
precision, generation, deadline, retry, scorer and price pins compatible
with the scientific claim. The historical archive pins tokenizer revisions
`c202236235762e1c871ad0ccb60c8ee5ba337b9a` and
`81a287ca484a5e71148f5beb7f367bb5286d70f9`, respectively, and omits exact
weight revisions. Model-card names and tokenizer hashes alone do not
establish weight compatibility. If provenance cannot be substantiated,
register a separate new-pair study. Keep protected prompts and labels
under the custodian's access controls. Retain every eligible request,
including operational failures and missing archive records.

## Power model and sensitivity

Let $D=Y_1-Y_0$, $d=E[D]$, and $q=P(|D|=1)$. The paired variance is
$q-d^2$, which prices in how often the two model outcomes diverge.
For ridge versus a randomized mixture the actual expected quality
contrast can be fractional. The ternary variance here is an explicit
planning proxy, alongside the previous archived covariance grid. It
does not replace fresh or admissible variance evidence.

For fixed group sizes $m_g$ and a shared within-group correlation
$\rho$ on the contrast, the design effect is
$1+\rho(\sum m_g^2/\sum m_g-1)$ and the effective request count is
$\sum m_g$ divided by this design effect. Higher-level correlations
across lexical groups require a revised planning model. For one-sided
level $\alpha$, variance $v$, and gap $h$ from the gate, approximate power
is $\Phi(h\sqrt{n_{eff}/v}-z_{1-\alpha})$. The required effective count
for power $1-\beta$ is $v(z_{1-\alpha}+z_{1-\beta})^2/h^2$.
Inverting this relationship gives the detectable gap. For a point gate
the critical value is zero. These normal formulas model known planning
variance. The confirmation runner uses the frozen paired bootstrap.
Paired inference and clustered design are described in the
[matched-proportions power study](https://pmc.ncbi.nlm.nih.gov/articles/PMC3176506/).

At the frozen +1.5 pp mixture alternative, the gap above the +1 pp
point gate is 0.5 pp. At discordance 0.20 the calculation requires
13,125 effective requests for 90% marginal power. At 5,000 effective
requests it gives 78.55%, and the corresponding detectable gap is
0.81 pp. At discordance 0.20, the slice gap of 4 pp needs 1,688
effective requests at the frozen Bonferroni level for 90% marginal
power. The original 5,000-group and provisional 200–2,400 slice
floors remain mandatory. They are not power certifications.

For conservative joint planning across all thirteen gates, allocate
miss probability $0.10/13$ to each gate and use the union bound. Under
the adverse modeled discordance of 0.32, the mixture point gate needs
75,108 effective requests and each slice needs 4,640 effective
requests using that allocation. This is a sufficient planning scenario
under stated assumptions and may overstate the need. Cohort-specific
covariance or a different allocation of planning miss probabilities can
refine it without changing acceptance gates. A zero empirical variance
does not demonstrate power. In particular, the archived health
plug-in result is degenerate and needs a defensible variance assumption.

The sensitivity CLI varies discordance, group correlation and effective
sample size, uses both frozen cost ratios and explicit cost-contrast SD
scenarios, and reports marginal curves and a worst-scenario union bound.
A 20,000-draw multinomial simulation uses independent within-group
ternary draws with probability $1-\rho$ and a common ternary draw with
probability $\rho$. It directly verifies the group design effect on its
declared model. For 4,000 singletons and 1,000 triples, the mixture
point gate power was 82.57%, 81.19% and 79.31% for correlations
0, 0.1 and 0.3, with Monte Carlo standard errors around 0.3 pp. A
separate Gaussian simulation reports Wilson intervals for Monte Carlo
error. Simulation uncertainty does not cover uncertain modeling or
transport assumptions.

The checked-in scenario report contains planning assumptions and
simulations only. [Planning artifact and checksum](../../research/routing/artifacts/phase4cr/)

```bash
uv run --locked --no-sync python -m research.routing.confirmation_power --output planning-example.json
uv run --locked --no-sync python -m research.routing.confirmation_power \
  --manifest "$authorized_store/intake.json" --output "$authorized_store/planning.json"
```

## Custody and scoring

1. The developer commits the research tools and frozen candidate. The
   custodian handles prompt and outcome access, exclusion decisions,
   rights and subject records. The custodian and owner review overlap,
   compatibility and actual cohort power before authorizing execution.
2. Register the intake manifest and checksums before outcome access.
   Supply prompts as JSONL of opaque `request_id`, `question`, and
   `options`. Every request ID appears once in the eligible manifest and
   once in the prompt projection. The custodian verifies group IDs
   against the overlap report before freezing the intake. Use the SHA-256
   of the actual overlap report as `overlap_review_sha256`. The runner
   reconciles the full eligible ID set and disallows splitting a screened
   component across evaluation groups. It permits merging groups for
   additional dependence identified by the custodian.
3. In the protected workspace, record one JSONL pair per eligible ID,
   with `cheap` and `strong` records. Each arm supplies `status`,
   `correct`, `input_tokens`, `output_tokens`, and `retries`. Status
   is `scored`, `operational_failure`, or `missing`. Operational
   failure means incorrect and retains all-attempt usage. A missing arm
   has null correctness and usage and stays in the denominator. Use
   the [runner schema](../../research/routing/confirmation_eval.py)
   for contract and release fields. Cost caps require evidence of an
   enforceable bound over all attempts. When unavailable, missing-cost
   bounds cannot support the spending decision.
4. Pass the trusted owner/custodian release receipt checksum separately
   from the receipt. The receipt binds files, the analysis source,
   inference implementation, frozen candidate, protocol and prior
   reviews. Verify the provenance of that checksum outside this process.
   A self-issued digest is not proof of authority. Local operating
   system permissions and access control are required. This design
   establishes an audit trail, not cryptographic blindness.
5. The executor computes every routing decision before opening the
   paired file. It uses the same eligible cohort for fixed ridge,
   analytic mixture, cheap, strong, and the archived deterministic
   heuristic. The two seeds each use 10,000 group draws. Bootstrap
   resampling uses group totals and request-count denominators to
   preserve row weighting. Missing outcomes use adverse and favorable
   endpoints, and missing spend uses conservative ratio enclosures.
   The report keeps undefined spend ratios and infeasible matched
   targets explicit. Match intervals condition on feasible draws.
   Results include aggregate-only gate estimates, slice comparisons,
   status and retries, calibration and registered assignment checks.
   The spending numbers are estimates, with no production promotion
   decision emitted by the runner.

```bash
uv run --locked --no-sync python -m research.routing.confirmation_eval \
  --release "$authorized_store/release.json" --release-sha256 "$trusted_release_sha256" \
  --manifest "$authorized_store/intake.json" --overlap "$authorized_store/intake-report.json" \
  --prompts "$authorized_store/prompts.jsonl" \
  --contract "$authorized_store/price-and-scorer.json" \
  --outcomes "$authorized_store/paired.jsonl" --output "$authorized_store/report.json"
```

To inspect the four schemas locally, replace the class name in
`python -c 'import json; from research.routing.confirmation_eval import Release; print(json.dumps(Release.model_json_schema(), indent=2))'`
with `Prompt`, `Pair`, or `PriceContract`.

## Gateway qualification

Freeze release image and platform, CPU quotas and workers, provider
configuration, authorized workload mix and concurrency 1/4/16/32.
Use paired deterministic-control and experimental arms, randomize load
order under a fixed seed, and cover warm, fresh-process, stable sustained
load, deadlines and fallbacks. Measure public request and upstream
latency, TTFT, errors, throughput, event-loop lag, queue depth, RSS and
CPU. In the release instrument absolute stage durations for auth,
policy, accounting, queue-to-worker, feature extraction, scoring,
decision and fallback. Require the complete added router p95 of at most
2 ms in every registered warm cell. Never subtract separately estimated
percentiles as a proxy for paired per-request routing measurements.

The local gateway control can be reproduced using the existing verified
offline BGE snapshot and loopback upstream harness.

```bash
HF_HUB_OFFLINE=1 FASTEMBED_CACHE_PATH="$verified_bge_cache" \
  uv run --locked --no-sync python -m benchmarks.runtime_lab \
  --commit "$(git rev-parse HEAD)" --output "$authorized_store/gateway-control.json" \
  --seed 20261230 --concurrency 1 4 16 32 --trials 3
```

The harness above exercises a local deterministic control. Complete
candidate gateway qualification requires an integrated experimental
path and representative authorized provider workload. Recommend Phase
4D-R disabled or observation-only integration if the existing security,
privacy, billing and architecture gates allow it. Keep live routing on
the deterministic path until independent statistical and gateway gates
are satisfied. No provider spending is authorized by this document.
