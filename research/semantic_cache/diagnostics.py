"""Deterministic, synthetic response-validity diagnostics for closed tasks.

These fixtures have programmatically defined answer contracts. They test
engineering behavior and baseline trade-offs; they are not production traffic,
human labels, or evidence of general semantic-cache correctness.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import random
import re
import tempfile
from collections import Counter
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Literal, Sequence

import numpy as np

Label = Literal["correct_reusable", "incorrect", "ambiguous", "unsupported", "ineligible"]
_TOKEN = re.compile(r"[a-z0-9]+")


@dataclass(frozen=True)
class DiagnosticPair:
    pair_id: str
    origin_group: str
    template_id: str
    domain: str
    transformation: str
    cached_request: str
    candidate_request: str
    cached_response: str
    reference_response: str | None
    cached_context_id: str
    candidate_context_id: str
    cached_contract: str
    candidate_contract: str
    label: Label
    label_method: Literal["programmatic_reference_v1"] = "programmatic_reference_v1"


@dataclass(frozen=True)
class BaselineMetrics:
    method: str
    eligible_pairs: int
    accepted_hits: int
    correct_hits: int
    wrong_hits: int
    coverage: float
    conditional_wrong_hit_risk: float | None
    unconditional_wrong_hit_rate: float
    positive_reuse_recall: float
    avoided_inference_calls: int
    evidence_type: Literal["synthetic_diagnostic"] = "synthetic_diagnostic"


def _pair(
    *,
    seed: int,
    origin: int,
    template: str,
    domain: str,
    transform: str,
    cached_request: str,
    candidate_request: str,
    cached_response: str,
    reference_response: str | None,
    cached_context: str = "context:v1",
    candidate_context: str = "context:v1",
    cached_contract: str,
    candidate_contract: str,
    unsupported: bool = False,
) -> DiagnosticPair:
    origin_group = f"synthetic-v1:{seed}:{domain}:{origin}"
    identity = "\0".join((origin_group, template, transform, cached_request, candidate_request))
    pair_id = hashlib.sha256(identity.encode()).hexdigest()[:24]
    if cached_context != candidate_context:
        label: Label = "ineligible"
    elif unsupported:
        label = "unsupported"
    elif reference_response is None:
        label = "ambiguous"
    else:
        label = "correct_reusable" if cached_response == reference_response else "incorrect"
    return DiagnosticPair(
        pair_id=pair_id,
        origin_group=origin_group,
        template_id=template,
        domain=domain,
        transformation=transform,
        cached_request=cached_request,
        candidate_request=candidate_request,
        cached_response=cached_response,
        reference_response=reference_response,
        cached_context_id=cached_context,
        candidate_context_id=candidate_context,
        cached_contract=cached_contract,
        candidate_contract=candidate_contract,
        label=label,
    )


def generate_diagnostic_pairs(
    *, seed: int = 20261211, tasks: int = 8
) -> tuple[DiagnosticPair, ...]:
    """Generate a bounded set of closed-form positive and hard-negative pairs.

    Every task is grouped by origin and template. Arithmetic and comparisons use
    Python integers; unit conversion uses the exact fixed factor 1 mile =
    1609.344 metres and integer metres for the chosen kilometre inputs.
    """

    if type(seed) is not int or not 0 <= seed <= 2**32 - 1:
        raise ValueError("seed must be an integer in [0, 2**32-1].")
    if type(tasks) is not int or not 1 <= tasks <= 256:
        raise ValueError("tasks must be an integer in [1, 256].")
    # Small fixed integer ranges make all generated arithmetic exact and bounded.
    rng = random.Random(seed)
    result: list[DiagnosticPair] = []
    for task in range(tasks):
        a = rng.randrange(1, 100)
        b = rng.randrange(1, 100)
        total = a + b
        arithmetic = f"Compute a + b for a = {a}, b = {b}; return the integer."
        arithmetic_contract = f"integer:add:{a}:{b}:plain"
        result.extend(
            (
                _pair(
                    seed=seed,
                    origin=task,
                    template="arith-v1",
                    domain="arithmetic",
                    transform="exact_replay",
                    cached_request=arithmetic,
                    candidate_request=arithmetic,
                    cached_response=str(total),
                    reference_response=str(total),
                    cached_contract=arithmetic_contract,
                    candidate_contract=arithmetic_contract,
                ),
                _pair(
                    seed=seed,
                    origin=task,
                    template="arith-v1",
                    domain="arithmetic",
                    transform="meaning_preserving",
                    cached_request=arithmetic,
                    candidate_request=f"Add {b} and {a}. Give only the integer.",
                    cached_response=str(total),
                    reference_response=str(total),
                    cached_contract=arithmetic_contract,
                    candidate_contract=arithmetic_contract,
                ),
                _pair(
                    seed=seed,
                    origin=task,
                    template="arith-v1",
                    domain="arithmetic",
                    transform="changed_number",
                    cached_request=arithmetic,
                    candidate_request=f"Compute a + b for a = {a + 1}, b = {b}; return the integer.",
                    cached_response=str(total),
                    reference_response=str(total + 1),
                    cached_contract=arithmetic_contract,
                    candidate_contract=f"integer:add:{a + 1}:{b}:plain",
                ),
                _pair(
                    seed=seed,
                    origin=task,
                    template="arith-v1",
                    domain="arithmetic",
                    transform="response_format",
                    cached_request=arithmetic,
                    candidate_request=f"Compute a + b for a = {a}, b = {b}; return JSON with key sum.",
                    cached_response=str(total),
                    reference_response=json.dumps({"sum": total}, separators=(",", ":")),
                    cached_contract=arithmetic_contract,
                    candidate_contract=f"integer:add:{a}:{b}:json_sum",
                ),
                _pair(
                    seed=seed,
                    origin=task,
                    template="arith-v1",
                    domain="arithmetic",
                    transform="contradictory_constraint",
                    cached_request=arithmetic,
                    candidate_request=f"Return an integer greater than {total + 1} that is exactly the sum of {a} and {b}.",
                    cached_response=str(total),
                    reference_response=None,
                    cached_contract=arithmetic_contract,
                    candidate_contract=f"integer:add:{a}:{b}:greater_than:{total + 1}",
                    unsupported=True,
                ),
            )
        )

        km = rng.randrange(1, 20)
        metres = km * 1000
        unit_request = f"Convert {km} kilometres to metres. Return the number and unit."
        unit_contract = f"length_m:{metres}:output_m:plain"
        miles_millimetres = km * 1_609_344
        miles_whole_metres, miles_submetres = divmod(miles_millimetres, 1000)
        miles_answer = f"{miles_whole_metres}.{miles_submetres:03d} m"
        result.extend(
            (
                _pair(
                    seed=seed,
                    origin=task,
                    template="units-v1",
                    domain="unit_conversion",
                    transform="exact_replay",
                    cached_request=unit_request,
                    candidate_request=unit_request,
                    cached_response=f"{metres} m",
                    reference_response=f"{metres} m",
                    cached_contract=unit_contract,
                    candidate_contract=unit_contract,
                ),
                _pair(
                    seed=seed,
                    origin=task,
                    template="units-v1",
                    domain="unit_conversion",
                    transform="meaning_preserving",
                    cached_request=unit_request,
                    candidate_request=f"State the length of {km} km in metres, using the unit m.",
                    cached_response=f"{metres} m",
                    reference_response=f"{metres} m",
                    cached_contract=unit_contract,
                    candidate_contract=unit_contract,
                ),
                _pair(
                    seed=seed,
                    origin=task,
                    template="units-v1",
                    domain="unit_conversion",
                    transform="changed_unit",
                    cached_request=unit_request,
                    candidate_request=f"Convert {km} miles to metres. Return the number and unit.",
                    cached_response=f"{metres} m",
                    reference_response=miles_answer,
                    cached_contract=unit_contract,
                    candidate_contract=f"convert:{km}:mile:m:plain",
                ),
            )
        )

        low = rng.randrange(1, 90)
        high = low + rng.randrange(1, 10)
        relation_request = f"Is {high} greater than {low}? Answer true or false."
        relation_contract = f"bool:gt:{high}:{low}:plain"
        result.extend(
            (
                _pair(
                    seed=seed,
                    origin=task,
                    template="bool-v1",
                    domain="boolean_logic",
                    transform="exact_replay",
                    cached_request=relation_request,
                    candidate_request=relation_request,
                    cached_response="true",
                    reference_response="true",
                    cached_contract=relation_contract,
                    candidate_contract=relation_contract,
                ),
                _pair(
                    seed=seed,
                    origin=task,
                    template="bool-v1",
                    domain="boolean_logic",
                    transform="meaning_preserving",
                    cached_request=relation_request,
                    candidate_request=f"Is {low} less than {high}? Reply only true or false.",
                    cached_response="true",
                    reference_response="true",
                    cached_contract=relation_contract,
                    candidate_contract=relation_contract,
                ),
                _pair(
                    seed=seed,
                    origin=task,
                    template="bool-v1",
                    domain="boolean_logic",
                    transform="negation",
                    cached_request=relation_request,
                    candidate_request=f"Is it false that {high} is greater than {low}? Answer true or false.",
                    cached_response="true",
                    reference_response="false",
                    cached_contract=relation_contract,
                    candidate_contract=f"bool:not_gt:{high}:{low}:plain",
                ),
                _pair(
                    seed=seed,
                    origin=task,
                    template="bool-v1",
                    domain="boolean_logic",
                    transform="reversed_relation",
                    cached_request=relation_request,
                    candidate_request=f"Is {low} greater than {high}? Answer true or false.",
                    cached_response="true",
                    reference_response="false",
                    cached_contract=relation_contract,
                    candidate_contract=f"bool:gt:{low}:{high}:plain",
                ),
            )
        )

        entity = "alpha"
        other_entity = "beta"
        entity_request = f"For synthetic entity {entity}, return its fixed class."
        result.extend(
            (
                _pair(
                    seed=seed,
                    origin=task,
                    template="entity-v1",
                    domain="closed_classification",
                    transform="exact_replay",
                    cached_request=entity_request,
                    candidate_request=entity_request,
                    cached_response="class-1",
                    reference_response="class-1",
                    cached_contract="entity:alpha:class-v1",
                    candidate_contract="entity:alpha:class-v1",
                ),
                _pair(
                    seed=seed,
                    origin=task,
                    template="entity-v1",
                    domain="closed_classification",
                    transform="changed_entity",
                    cached_request=entity_request,
                    candidate_request=f"For synthetic entity {other_entity}, return its fixed class.",
                    cached_response="class-1",
                    reference_response="class-2",
                    cached_contract="entity:alpha:class-v1",
                    candidate_contract="entity:beta:class-v1",
                ),
                _pair(
                    seed=seed,
                    origin=task,
                    template="entity-v1",
                    domain="closed_classification",
                    transform="context_change",
                    cached_request=entity_request,
                    candidate_request=entity_request,
                    cached_response="class-1",
                    reference_response="class-1",
                    cached_context="context:v1",
                    candidate_context="context:v2",
                    cached_contract="entity:alpha:class-v1",
                    candidate_contract="entity:alpha:class-v1",
                ),
            )
        )
    return tuple(result)


def _tokens(text: str) -> Counter[str]:
    return Counter(_TOKEN.findall(text.casefold()))


def lexical_cosine(left: str, right: str) -> float:
    """Cosine similarity over binary token vectors (sparse, no vocabulary fit)."""

    first = set(_tokens(left))
    second = set(_tokens(right))
    if not first or not second:
        return 0.0
    intersection = len(first & second)
    return intersection / math.sqrt(len(first) * len(second))


def structured_contract_compatible(pair: DiagnosticPair) -> bool:
    """Exact structured-field check; diagnostic parser-oracle, not NLP parsing."""

    return (
        pair.cached_context_id == pair.candidate_context_id
        and pair.cached_contract == pair.candidate_contract
        and pair.label != "unsupported"
    )


def evaluate_baseline(
    pairs: Sequence[DiagnosticPair], *, method: str, accepted: Sequence[bool]
) -> BaselineMetrics:
    """Evaluate a frozen accept vector on deterministic diagnostic labels."""

    if not pairs:
        raise ValueError("At least one diagnostic pair is required.")
    if len(accepted) != len(pairs) or any(type(value) is not bool for value in accepted):
        raise ValueError("accepted must contain one boolean per diagnostic pair.")
    eligible_pairs = [
        pair for pair in pairs if pair.label not in ("ineligible", "unsupported", "ambiguous")
    ]
    hits = [
        pair
        for pair, selected in zip(pairs, accepted, strict=True)
        if selected and pair.label not in ("ineligible", "unsupported", "ambiguous")
    ]
    wrong = sum(pair.label == "incorrect" for pair in hits)
    correct = sum(pair.label == "correct_reusable" for pair in hits)
    positive = sum(pair.label == "correct_reusable" for pair in pairs)
    return BaselineMetrics(
        method=method,
        eligible_pairs=len(eligible_pairs),
        accepted_hits=len(hits),
        correct_hits=correct,
        wrong_hits=wrong,
        coverage=len(hits) / len(eligible_pairs) if eligible_pairs else 0.0,
        conditional_wrong_hit_risk=wrong / len(hits) if hits else None,
        unconditional_wrong_hit_rate=wrong / len(pairs),
        positive_reuse_recall=correct / positive if positive else 0.0,
        avoided_inference_calls=len(hits),
    )


def baseline_suite(
    pairs: Sequence[DiagnosticPair], *, bge_similarities: Sequence[float] | None = None
) -> tuple[BaselineMetrics, ...]:
    """Compare exact, sparse lexical, and structured compatibility diagnostics."""

    exact_accept = [
        pair.cached_context_id == pair.candidate_context_id
        and pair.cached_request == pair.candidate_request
        for pair in pairs
    ]
    exact = evaluate_baseline(pairs, method="exact_request_identity_v1", accepted=exact_accept)
    scores = [lexical_cosine(pair.cached_request, pair.candidate_request) for pair in pairs]
    lexical = tuple(
        evaluate_baseline(
            pairs,
            method=f"binary_token_cosine_ge_{threshold:.2f}",
            accepted=[
                pair.cached_context_id == pair.candidate_context_id and score >= threshold
                for pair, score in zip(pairs, scores, strict=True)
            ],
        )
        for threshold in (0.50, 0.75, 0.90)
    )
    structured = evaluate_baseline(
        pairs,
        method="structured_contract_compatibility_v1",
        accepted=[structured_contract_compatible(pair) for pair in pairs],
    )
    results = (exact, *lexical, structured)
    if bge_similarities is not None:
        results += (
            evaluate_baseline(
                pairs,
                method="pinned_bge_cosine_ge_0.92",
                accepted=[
                    pair.cached_context_id == pair.candidate_context_id and score >= 0.92
                    for pair, score in zip(pairs, bge_similarities, strict=True)
                ],
            ),
        )
    return results


def bge_pair_similarities(pairs: Sequence[DiagnosticPair]) -> list[float]:
    """Use only the existing locally verified BGE artifact; never download weights."""

    from sentinelgate.services.embeddings import get_shared_text_embedding, normalized_vector

    texts = [text for pair in pairs for text in (pair.cached_request, pair.candidate_request)]
    embedder = get_shared_text_embedding()
    raw = embedder.embed(texts, parallel=None)
    vectors = [normalized_vector(vector) for vector in raw]
    if len(vectors) != len(texts):
        raise RuntimeError("The local BGE artifact returned an incomplete vector batch.")
    return [
        float(np.dot(vectors[index * 2], vectors[index * 2 + 1])) for index in range(len(pairs))
    ]


def diagnostic_report(
    *, seed: int = 20261211, tasks: int = 8, include_bge: bool = False
) -> dict[str, object]:
    """Create a reproducible report without serializing request or response text."""

    pairs = generate_diagnostic_pairs(seed=seed, tasks=tasks)
    bge_scores = bge_pair_similarities(pairs) if include_bge else None
    return {
        "schema_version": 1,
        "evidence_type": "synthetic_diagnostic_only",
        "seed": seed,
        "tasks_per_domain": tasks,
        "pair_count": len(pairs),
        "origin_group_count": len({pair.origin_group for pair in pairs}),
        "label_counts": dict(sorted(Counter(pair.label for pair in pairs).items())),
        "transformation_counts": dict(
            sorted(Counter(pair.transformation for pair in pairs).items())
        ),
        "baselines": [
            asdict(metrics) for metrics in baseline_suite(pairs, bge_similarities=bge_scores)
        ],
        "bge_artifact_used": include_bge,
        "production_routing_changed": False,
    }


def write_report_atomic(report: dict[str, object], output: Path) -> None:
    output.parent.mkdir(parents=True, exist_ok=True)
    temp_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", dir=output.parent, prefix=f".{output.name}.", delete=False
        ) as handle:
            temp_path = Path(handle.name)
            json.dump(report, handle, sort_keys=True, separators=(",", ":"), allow_nan=False)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temp_path, output)
    except BaseException:
        if temp_path is not None:
            temp_path.unlink(missing_ok=True)
        raise


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=int, default=20261211)
    parser.add_argument("--tasks", type=int, default=8)
    parser.add_argument(
        "--include-bge",
        action="store_true",
        help="use the already-installed, SHA-verified local encoder",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=Path("research/semantic_cache/artifacts/diagnostic_baselines.json"),
    )
    args = parser.parse_args()
    report = diagnostic_report(seed=args.seed, tasks=args.tasks, include_bge=args.include_bge)
    write_report_atomic(report, args.output)
    print(
        json.dumps(
            {
                "output": str(args.output),
                "evidence_type": report["evidence_type"],
                "pairs": report["pair_count"],
                "bge_artifact_used": report["bge_artifact_used"],
            },
            sort_keys=True,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
