# Phase X.6 — Phase 4C-R independent routing validation

**Status: BLOCKED; preparation complete, no independent outcomes scored.** The frozen candidate and protocol are intact. Public model/dataset availability is not sufficient evidence of historical checkpoint compatibility, cohort rights, owner ratification or outcome custody.

## Frozen study recovered

- Frozen signed-ridge candidate: SHA-256 `525f35c459993d72c3607007cf79be1675b07abcb054c2f0750e79a9dde4c621`.
- Frozen evaluation protocol: SHA-256 `ea36f3b6d48cfdd3a3bc073954af6445696ffe04b43f4d794f886cbf96d0422c`.
- Candidate pair roles: Qwen3.5-9B and Qwen3.5-27B, with historical tokenizer commits `c202236235762e1c871ad0ccb60c8ee5ba337b9a` and `81a287ca484a5e71148f5beb7f367bb5286d70f9`.
- The archived prediction-source manifest pins dataset/prediction files and these tokenizer revisions, but **does not pin either weight revision or a weight digest**. A current official model repository or a newer commit is not proof that it generated the historical development outcomes. This exact-identity gap cannot be cured by substituting `main`, quantized weights, or a similarly named provider model.
- Keep existing acceptance gates unchanged: one-sided non-inferiority against always-strong, 10% cost reduction, the frozen mixture improvement gate, six registered subject slices, group-aware bootstrap, full eligible denominator and a 2 ms complete-router p95 condition. The protocol requires owner ratification before new cohort collection.

## Label-blind source review

| Source | Public metadata reviewed | Eligibility finding |
|---|---|---|
| New source-owned English MCQs | No candidate source or rights package is in the repository. | Best path only if written rights cover collection, inference, storage, adjudication and aggregate reporting; source lineages can be kept outside historical partitions; and all six registered subjects can be sampled. Requires exact compatible model revisions or a separately versioned new-pair protocol. |
| GPQA | Official gated dataset card lists CC BY 4.0 and 448 questions, primarily biology, chemistry and physics. | Even before overlap filtering it is below the 4,640 effective physics-slice scenario and lacks four registered domains; no compatible paired outcomes. Not a full cohort. |
| SPROUT | Public listing has 44,241 rows and includes prompt/golden-answer plus outputs for 13 other model roles. | Not the frozen Qwen pair, smaller than the 75,108-effective joint planning scenario, and contains MMLU-Pro lineage. Public card does not establish all upstream question rights. Excluded for the frozen confirmation. |
| RouterBench | Public metadata describes multi-source routing outcomes for a different model roster. | Row/group provenance, exact pair compatibility, source rights and historical overlap are not established. No use cleared. |
| MMLU / MMLU-Pro / MMLU-ProX family | Existing overlap/lineage review is preserved. | Excluded by the frozen protocol because those source families and derivatives have been inspected or descend from the historical source lineage. |

Official source metadata was checked label-blind; no protected final labels or new outcome files were fetched or opened. The official Qwen model cards currently list Apache-2.0 for their published weights, but that says nothing about historic weight identity or third-party benchmark prompt rights. The [Qwen3.5-9B card](https://huggingface.co/Qwen/Qwen3.5-9B), [Qwen3.5-27B card](https://huggingface.co/Qwen/Qwen3.5-27B), [GPQA card](https://huggingface.co/datasets/Idavidrein/gpqa), [SPROUT card](https://huggingface.co/datasets/CARROT-LLM-Routing/SPROUT) and [RouterBench card](https://huggingface.co/datasets/withmartian/routerbench) are mutable public metadata. Freeze content digests and rights receipts in a custodian manifest before any future use.

The vCache/SPROUT numbers above are screening bounds only. A hosted total is not a count of independent, overlap-free eligible groups. Rights and source-lineage review can only reduce the usable cohort.

## Power and exact work quantity

The frozen protocol's historical planning remains in force:

| Scenario | Planning assumptions | Required effective groups/requests | Paired model outputs at one attempt per arm |
|---|---|---:|---:|
| Marginal mixture comparison | 20% discordance; +1.5 pp planned effect against +1.0 pp point gate; 90% marginal power | 13,125 | 26,250 |
| Conservative joint design | 32% discordance; union-bound planning across 13 registered gates; 90% family design target | 75,108 overall | 150,216 |
| Six confirmatory slices under conservative design | Frozen Bonferroni allocation; 90% marginal slice power | 4,640 effective groups per slice | Included in overall only if the sampling plan gives the required slice counts |

The frozen 5,000 independent-group and 200-per-slice values are minimum floors, not proof of power. Clustered sources/templates or unequal group sizes reduce effective sample size, so the raw acquisition count may need to exceed 75,108. Do not count overlapping requests twice toward independent groups. All counts remain conditional planning estimates, not a power certification for an unknown new source. The archived design and assumptions are in `docs/research/CONFIRMATION_EXECUTION.md` and `research/routing/artifacts/phase4cr/`.

At the conservative target, one deterministic first attempt per arm requires **150,216 paired-arm outputs**, before retries or operational failures. The USD compute cost is not exactly estimable yet: there is no cleared cohort/token distribution, no approved serving provider/instance, no approved precision/runtime, and no spending cap. **Actual spend this phase: $0.** Do not substitute a stale development cost-per-1,000 estimate for an acquisition-specific cost forecast. Once data are authorized, calculate estimated token charges from the frozen per-token integer price contract and measured input/output-token distributions; separately obtain an owner-approved hard spend cap.

## Compute feasibility on this host

This host is a MacBook Air `Mac14,2` with Apple M2, 8 GB unified memory, 8 reported logical CPUs and 112 GiB currently free disk. For a nominal dense BF16 model, weights alone require at least two bytes/parameter: approximately 18 GB (16.8 GiB) for 9B and 56 GB (52.2 GiB) for the official 27B card's 28B parameter count. The pair is roughly 74 GB (69 GiB) of raw weights before processor files, activations, KV/cache state and runtime overhead. These are mathematical lower bounds, not measured snapshots.

Storage can hold the raw lower-bound files once but lacks room for comfortable duplicate snapshots/cache and is not the limiting resource. The 8 GB unified-memory host cannot load either exact BF16 arm, much less the pair or the inference runtime. No accelerator with independent memory is present. Quantized or converted weights would change the inference artifact and must not be treated as the frozen models without a separately versioned compatibility study. No model was downloaded and no local/cloud inference job was launched.

For a future authorized new-pair collection, plan for at least one inference system whose usable accelerator/unified memory exceeds the 27B BF16 weight footprint plus runtime/KV headroom; 80 GB-class GPU memory is a conservative planning tier, not a measured minimum for the frozen short-MCQ workload. Run arms sequentially if the registered design permits, while preserving identical rendering and pinned exact weights. No exact wall-time estimate is defensible without a cleared prompt-token distribution, serving implementation, batch/deadline policy and measured throughput. Use

```text
wall time >= total prompt+generated tokens / measured sustained aggregate tokens/s
```

as the capacity estimate after a separately authorized pilot. For 75,108 requests, that pilot must measure both arms and all retry paths. No cloud price quote was selected; paid public compute or inference requires explicit owner authorization and a separate dollar cap.

## Required approvals, acquisition and execution path

Required before collection/scoring:

1. Owner ratifies the existing frozen gates and names the independent custodian and executor; no gates are changed here.
2. Source rights cover acquisition, model inference, retained prompts/responses, adjudication and publication of allowed aggregate results.
3. A label-blind source manifest records immutable revisions, row IDs, subject strata, licenses, lineage and group IDs. Custodian runs exact-normalized and inherited 0.70-shingle overlap checks, excludes historical lineages, and freezes the eligible denominator before outcomes are released.
4. Provenance either establishes the exact historical Qwen weight revisions and serving contract or the owner approves a **separately versioned new-pair protocol**. The latter does not validate the frozen pair.
5. Owner authorizes the hardware/provider, data custody, retention, spending cap and gateway workload. Record prices and all-attempt token accounting before running.
6. Custodian seals outcomes until the candidate, release, cohort, overlap report, scorer, prices, analysis and protocol hashes have been checked.

Label-blind intake (after the above records exist):

```bash
uv run --locked --no-sync python -m research.routing.independent_intake \
  --manifest "$authorized_store/intake.json" \
  --output "$authorized_store/intake-check.json"
```

After custodian verification and release authorization, run the existing frozen analysis exactly once:

```bash
uv run --locked --no-sync python -m research.routing.confirmation_eval \
  --release "$authorized_store/release.json" \
  --release-sha256 "$trusted_release_sha256" \
  --manifest "$authorized_store/intake.json" \
  --overlap "$authorized_store/intake-report.json" \
  --prompts "$authorized_store/prompts.jsonl" \
  --contract "$authorized_store/price-and-scorer.json" \
  --outcomes "$authorized_store/paired.jsonl" \
  --output "$authorized_store/report.json"
```

These commands only prepare or analyze an authorized cohort; this report is not authorization. **Blocked items:** exact historical weight revision/digest, compatible rights-cleared cohort, source-group counts, owner ratification, independent custody, approved compute/money, actual design-specific effective sample size and representative gateway release qualification. Thus Phase 4C-R remains BLOCKED.
