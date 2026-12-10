"""Bound archived replay to verified cohorts and audit paired frontier estimands."""

from __future__ import annotations

import gzip
import hashlib
import json
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Annotated, Any, Literal

import numpy as np
from pydantic import Field

from research.routing.allocation_experiment import archive_columns
from research.routing.benefit_experiment import canonical
from research.routing.benefit_folds import ARTIFACTS
from research.routing.dataset import Digest, StrictRecord, file_sha256
from research.routing.nonlinear_evaluation import operating_grid
from research.routing.nonlinear_review import (
    compare,
    independent_bootstrap,
    linear_program,
    scalar_optimum,
)
from research.routing.paired_math import grouped_mean_draws
from research.routing.representation_tradeoffs import envelope_deltas

ROOT = Path(__file__).parents[2]
EVIDENCE = ARTIFACTS / "phase4br6"
KNOWN_ARCHIVES = ("phase4ar", "phase4br1", "phase4br2", "phase4br3", "phase4br4", "phase4br5")


class ConsolidationPlan(StrictRecord):
    schema_version: Literal[1]
    checkpoint: Literal["8d44aa4"]
    dataset_manifest_sha256: Digest
    fresh_protocol_sha256: Digest
    fresh_candidate_sha256: Digest
    seed: int
    bootstrap_draws: Annotated[int, Field(ge=1, le=2000)]
    signed_ridge_penalty: Annotated[float, Field(gt=0, le=1)]
    primary_cheap_share: Annotated[float, Field(gt=0, lt=1)]
    scale_feature_fields: tuple[str, str, str, str, str]
    domain_exclusions: tuple[Literal["law"], Literal["physics"]]
    length_cutoffs: tuple[Literal[128], Literal[512]]
    unseen_signature_quantile: Annotated[float, Field(gt=0, lt=1)]
    min_failure_group_rows: Literal[2]
    latency_budget_ms: Literal[2]


def plan() -> ConsolidationPlan:
    return ConsolidationPlan.model_validate_json((EVIDENCE / "plan.json").read_bytes())


def read_json(path: Path) -> Any:
    with path.open("rb") as raw:
        if path.suffix != ".gz":
            data = raw.read(32_000_001)
        else:
            with gzip.GzipFile(fileobj=raw) as stream:
                data = stream.read(32_000_001)
    if len(data) > 32_000_000:
        raise ValueError("Evidence exceeds the registered read bound.")
    return json.loads(data)


def verify_manifest(folder: Path) -> None:
    for line in (folder / "SHA256SUMS").read_text().splitlines():
        digest, name = line.split()
        path = (folder / name).resolve()
        if not path.is_relative_to(folder.resolve()) or file_sha256(path) != digest:
            raise ValueError(f"Invalid archived evidence {folder.name}/{name}.")


def protect_frozen(config: ConsolidationPlan, root: Path = ROOT) -> dict[str, str]:
    digests = {
        "docs/research/FRESH_PAIRED_EVALUATION.md": config.fresh_protocol_sha256,
        "research/routing/artifacts/phase4br4/candidate.json": config.fresh_candidate_sha256,
        "research/routing/manifests/mmlu-prox-en-v1/dataset_manifest.json": config.dataset_manifest_sha256,
    }
    if any(file_sha256(root / path) != digest for path, digest in digests.items()):
        raise ValueError("Frozen independent candidate, protocol or cohort manifest changed.")
    return digests


@dataclass(frozen=True)
class CohortIdentity:
    request_order_sha256: str
    group_order_sha256: str
    fold_assignment_sha256: str
    price_scenario: str
    requests: int
    groups: int

    @classmethod
    def verified(
        cls,
        requested: Sequence[str],
        groups: Sequence[str],
        folds: np.ndarray,
        price_scenario: str,
    ) -> CohortIdentity:
        if (
            not len(requested)
            or len(requested) != len(set(requested))
            or len(groups) != len(requested)
            or folds.shape != (len(groups),)
            or folds.dtype.kind not in "iu"
            or (folds < 0).any()
            or not price_scenario
        ):
            raise ValueError("Incomplete or repeated cohort identities.")
        seen: dict[str, int] = {}
        for group, fold in zip(groups, folds, strict=True):
            if seen.setdefault(group, int(fold)) != fold:
                raise ValueError("A duplicate group crossed an outer fold.")
        return cls(
            hashlib.sha256(canonical(list(requested))).hexdigest(),
            hashlib.sha256(canonical(list(groups))).hexdigest(),
            hashlib.sha256(canonical(folds.tolist())).hexdigest(),
            price_scenario,
            len(requested),
            len(seen),
        )


def align(record: dict[str, Any], requests: list[str], groups: list[str]) -> None:
    if record["requests"] != requests or ("groups" in record and record["groups"] != groups):
        raise ValueError("Archived forecasts do not align to the same requests and groups.")


def archived_grid(
    row: dict[str, Any],
    size: int,
    source_shares: tuple[float, ...],
    cheap_shares: tuple[float, ...],
    *,
    source_is_strong: bool,
) -> np.ndarray:
    grid = np.asarray(
        row["actions"] if "actions" in row else row["strong_probability"], dtype=float
    )
    if (
        grid.shape != (size, len(cheap_shares))
        or not np.isfinite(grid).all()
        or (grid < 0).any()
        or (grid > 1).any()
    ):
        raise ValueError("Invalid archived action probabilities.")
    if source_is_strong:
        return grid[:, archive_columns(cheap_shares, source_shares)]
    if source_shares != cheap_shares:
        raise ValueError("Unregistered or incompatible policy grid.")
    return grid


def envelope_summary(quality: np.ndarray, cost: np.ndarray) -> dict[str, Any]:
    if (
        quality.shape != cost.shape
        or quality.ndim != 1
        or not len(quality)
        or (np.isinf(quality).any() or np.isinf(cost).any())
    ):
        raise ValueError("Expected aligned finite or explicitly unreachable draws.")
    finite_q, finite_c = np.isfinite(quality), np.isfinite(cost)

    def ci(values: np.ndarray, available: np.ndarray) -> list[float] | None:
        return np.quantile(values[available], [0.025, 0.975]).tolist() if available.any() else None

    return {
        "draws": len(cost),
        "quality_feasible": int(finite_q.sum()),
        "quality_infeasible": int((~finite_q).sum()),
        "cost_feasible": int(finite_c.sum()),
        "cost_infeasible": int((~finite_c).sum()),
        "quality_delta_paired_95_if_feasible": ci(quality, finite_q),
        "cost_delta_paired_95_if_feasible": ci(cost, finite_c),
        "fraction_all_draws_reaches_quality": float(finite_c.mean()),
        "fraction_all_draws_reaches_quality_and_cost_at_most_e0": float(
            np.mean(finite_c & (cost <= 0))
        ),
    }


def compare_procedures(
    candidate: np.ndarray,
    reference: np.ndarray,
    paired: np.ndarray,
    prices: np.ndarray,
    groupings: dict[str, tuple[str, ...]],
    subjects: np.ndarray,
    config: ConsolidationPlan,
    anchor: int,
) -> dict[str, Any]:
    width = candidate.shape[1]
    cols = np.column_stack(
        (operating_grid(paired, prices, candidate), operating_grid(paired, prices, reference))
    )
    point = cols.mean(axis=0, keepdims=True)
    q, c = envelope_deltas(point, width, anchor)
    cq, cc, rq, rc = np.split(point[0], 4)

    def value(value: float) -> float | None:
        return float(value) if np.isfinite(value) else None

    # Independent LP verifies the four optimization problems, including
    # each infeasible equality-of-quality query.
    max_a = linear_program(np.column_stack((cc, cq)), float(rc[anchor]))
    max_b = linear_program(np.column_stack((rc, rq)), float(rc[anchor]))
    min_a = linear_program(np.column_stack((-cq, -cc)), float(-rq[anchor]))
    min_b = linear_program(np.column_stack((-rq, -rc)), float(-rq[anchor]))
    assert max_b is not None and min_b is not None
    compare(value(q[0]), None if max_a is None else max_a - max_b)
    compare(value(c[0]), None if min_a is None else min_b - min_a)
    removed = {}
    for subject in np.unique(subjects):
        sample = cols[subjects != subject].mean(axis=0, keepdims=True)
        x, y = envelope_deltas(sample, width, anchor)
        removed[str(subject)] = {
            "matched_cost_quality_delta": value(x[0]),
            "matched_quality_cost_delta": value(y[0]),
        }
    results = {}
    for key, groups in groupings.items():
        seeds = (config.seed, config.seed + 1) if key == "quarantine_groups" else (config.seed,)
        reports = []
        for seed in seeds:
            sample = grouped_mean_draws(groups, cols, seed=seed, draws=config.bootstrap_draws)
            bq, bc = envelope_deltas(sample, width, anchor)
            if key == "quarantine_groups" and seed == config.seed:
                separate = independent_bootstrap(groups, cols, seed, config.bootstrap_draws)
                np.testing.assert_allclose(separate, sample, rtol=0, atol=2e-12)
                independent = []
                for row in separate:
                    iq, ic, eq, ec = np.split(row, 4)
                    independent.append(
                        (
                            scalar_optimum(ic, iq, ec[anchor]) - scalar_optimum(ec, eq, ec[anchor]),
                            scalar_optimum(-eq, -ec, -eq[anchor])
                            - scalar_optimum(-iq, -ic, -eq[anchor]),
                        )
                    )
                np.testing.assert_allclose(
                    independent, np.column_stack((bq, bc)), rtol=0, atol=2e-10, equal_nan=True
                )
            reports.append({"seed": seed, **envelope_summary(bq, bc)})
        results[key] = reports
    return {
        "quality_delta_at_e0_cost": value(q[0]),
        "cost_delta_at_e0_quality": value(c[0]),
        "lp_quality_at_e0_cost": max_a,
        "lp_cost_at_e0_quality": None if min_a is None else -min_a,
        "grouping_sensitivity": results,
        "leave_one_subject_out": removed,
    }


def effective_size(groups: tuple[str, ...], influence: np.ndarray) -> dict[str, float | int | None]:
    if influence.shape != (len(groups),) or len(groups) < 2 or not np.isfinite(influence).all():
        raise ValueError("Need aligned finite row influences.")
    _, keys, counts = np.unique(groups, return_inverse=True, return_counts=True)
    n, g = len(groups), len(counts)
    if g < 2:
        raise ValueError("Need two group units.")
    centered = influence - influence.mean()
    sums = np.bincount(keys, weights=centered)
    iid = float(np.var(influence, ddof=1) / n)
    clustered = float((g / (g - 1)) * (sums @ sums) / n**2)
    return {
        "rows": n,
        "groups": g,
        "largest_group": int(np.max(counts)),
        "singleton_groups": int((counts == 1).sum()),
        "perfect_within_group_correlation_effective_size": float(n**2 / (counts @ counts)),
        "variance_equivalent_rows": n * iid / clustered if clustered > 0 else None,
        "group_variance_of_mean": clustered,
        "iid_variance_of_mean": iid,
    }
