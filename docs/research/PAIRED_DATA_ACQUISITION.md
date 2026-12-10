# Phase 4C-R paired data acquisition checklist

The [frozen evaluation specification](FRESH_PAIRED_EVALUATION.md) and
the [frozen candidate record](../../research/routing/artifacts/phase4br4/candidate.json)
govern the next evaluation. This checklist records acquisition and
verification steps. It grants no authorization and introduces no change
to the candidate, thresholds or statistical gates.

## Source eligibility as of December 10, 2026

| Source | Available provenance | Disposition |
| --- | --- | --- |
| MMLU, MMLU-Pro and MMLU-ProX derivatives | The MMLU-ProX project identifies MMLU-Pro ancestry. Translation, cleanup or relabeling preserves that source lineage. [Project](https://mmluprox.github.io/) | Excluded from confirmation |
| GPQA | The public card describes 448 questions across biology, chemistry and physics, with gated access and CC BY 4.0 listed. [Dataset card](https://huggingface.co/datasets/Idavidrein/gpqa) | Possible authorized supplemental science source after overlap checks. Insufficient for the full cohort or physics minimum. Matching paired outcomes remain unverified. |
| SPROUT | The routing benchmark card names other model arms and its own scoring pipeline. [Dataset card](https://huggingface.co/datasets/CARROT-LLM-Routing/SPROUT) | Different model pair. A separately scoped study would need its own protocol. |
| RouterBench | The description identifies a benchmark with multiple source families and model responses. [Dataset card](https://huggingface.co/datasets/withmartian/routerbench) | Reuse rights, lineage and compatible paired provenance remain unverified. |
| New source-owned English MCQ collection | Provider-independent provenance, both Qwen arms, scoring details and slice counts would need to be supplied. [Qwen3.5-9B model card](https://huggingface.co/Qwen/Qwen3.5-9B) · [Qwen3.5-27B model card](https://huggingface.co/Qwen/Qwen3.5-27B) | Preferred acquisition route if the owner approves. Model weight licenses apply to the models. Establish separate rights for prompts, rubrics and outcome data. |

This review used public descriptions and archive metadata. No fresh
prompts or final outcomes were downloaded or inspected. No candidate
source has been enrolled.

## Ordered preflight

1. Obtain written owner ratification of the frozen gates, the study
   owner, and explicit permission for acquisition, execution, retention
   and reporting. Record rights and permitted redistribution per source
   and artifact. If inference incurs charges, obtain a separate
   approved spending ceiling and execution authorization. Freeze any
   release-workload access permission before a gateway run.
2. Before anyone with analysis access sees outcomes, register a
   checksummed manifest with source owner, dataset revision and date,
   prompt/rubric rights, language, subject taxonomy, quotas, row IDs,
   eligibility rules and exclusion reasons. Store prompts, response
   bodies and adjudication artifacts only in the authorized data store.
   Export aggregate audit counts and checksums as permitted. Use a
   data custodian to keep outcomes sealed from researchers until freeze.
3. Run the historical label-blind lineage screen before admission.
   Check exact normalized hashes and inherited 0.70 shingle links
   against every previously inspected source family and partition.
   Quarantine whole connected components, retain group IDs, disclose
   exclusions, and check for independent source clusters beyond lexical
   grouping. Never reveal labels to resolve overlap or choose quotas.
4. Pin both model weight and tokenizer revisions, rendering, serving
   precision, generation configuration, deadlines, retry semantics,
   scorer, status mappings, versioned unit prices, and the fixed
   research/gateway artifacts. The earlier archive omits exact weight
   revisions. Verify and document compatibility independently of
   outcomes or register a new-pair study under a separate protocol.
   A paired row needs both eligible role IDs, per-arm status, usage,
   scoring provenance, and the request's provenance and group. Freeze
   eligibility before scoring, preserve the full denominator and apply
   the frozen missing-record bounds and operational-failure treatment.
5. Recompute the preregistered planning power from permissible
   pre-outcome metadata and archived residuals only. Plan at least
   5,000 groups overall, at least 200 per confirmatory slice, and the
   larger planned slice minima at the registered alternatives.
   The R.4 physics requirement was provisionally 2,400 groups at the
   declared −1 point alternative versus always strong. At an 11.6%
   physics share this alone would require about 20,700 total groups
   without oversampling. Freeze sampling and any population weights
   before unsealing. A cohort that misses the power or slice conditions
   stays blocked. [R.4 power grid](../../research/routing/artifacts/phase4br4/power.json)
6. Unseal once for the fixed comparison and existing simultaneous
   worst-slice checks. Publish all gates and missingness bounds,
   feasible-draw fractions with conditional cost intervals, and an
   auditable decision. In parallel, verify the exact gateway artifact
   under the frozen workload conditions at 1/4/16/32 workers, with
   routing overhead separated from provider latency. Production
   routing stays deterministic unless the frozen evidence and release
   gates pass, and any later deployment is separately authorized.

There is no verified compatible authorized paired archive today.
Phase 4C-R can begin with owner ratification and a label-blind intake
manifest. Clean development results are insufficient to unseal
a future cohort or substitute either frozen candidate.

## Verified intake tooling

The [reproduction commands](../../research/routing/README.md#phase-4c-r-label-blind-intake)
rebuild the historical reference from its pinned release and screen an
authorized custodian projection. The screen checks all five historical
partitions and the separate few-shot pool, uses the original normalized
question and 0.70 trigram linkage, and quarantines entire connected
components. Counts are reported for lexical components. A component may
enter multiple slice counts but contributes once to the overall count.
Account separately for higher-level source or template dependence before
treating these components as independent sampling units.

The archived slice grid uses the normal approximation
$\Phi(0.04\sqrt{n/v}-z_{1-0.05/6})$, with $v$ the development estimate of
group influence variance for request-weighted quality. The health slice
had $v=0$ over 507 development groups. The resulting 100% entry is a
degenerate plug-in result. Independent health power remains undetermined
until a variance assumption can be justified from admissible evidence.
Retain the archival grid and its provisional minima. Apply the frozen
90% planning target to the actual sampling design before unsealing.

## Check the sealed cohort manifest

After the custodian completes the lineage and overlap screen, export a
label-blind manifest of eligible requests. Use opaque request and
duplicate-group IDs and the frozen subject names. The manifest records
distinct model weight pins, tokenizer and generation configuration pins,
source revisions, and SHA-256 references to these records:

- Source rights and owner ratification.
- Model compatibility and the historical overlap review.
- Cohort sampling and power review.
- Scoring, price and gateway workload contracts.

Use the machine-readable schema and run the intake check inside the
authorized workspace. Keep the manifest and its report there unless
publication is explicitly covered by the source rights.

```bash
uv run --locked --no-sync python -c \
  'import json; from research.routing.independent_intake import Intake; print(json.dumps(Intake.model_json_schema(), indent=2))'
uv run --locked --no-sync python -m research.routing.independent_intake \
  --manifest /path/to/authorized/intake.json \
  --output /path/to/authorized/intake-check.json
```

The check validates the schema, content-addresses the manifest,
verifies frozen evidence, counts each duplicate group once overall and
once per applicable slice, and applies the provisional R.4 floors. The
CLI exits with status 1 and writes an aggregate report when those
checks block intake. An invalid manifest exits with status 2.
A metadata pass establishes only that the submitted counts and pins
meet these checks. Before any outcome access, the custodian must
verify referenced records, reconcile row and group assignments with
the actual overlap screen, and review cohort-specific planning power.
