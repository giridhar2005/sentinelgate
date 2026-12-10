"""Leakage-resistant partitioning and explicit cache-risk summaries.

Observed request-level confidence intervals assume independent requests. When
requests share a source, prompt, response, or template, callers must report
group-level units or use a group bootstrap instead of treating this bound as a
cluster-robust guarantee.
"""

from __future__ import annotations

import hashlib
import math
from dataclasses import dataclass
from statistics import NormalDist
from typing import Iterable, Literal, Sequence

Split = Literal["train", "calibration", "test"]


@dataclass(frozen=True)
class SplitRecord:
    """One request-pair's IDs used to prevent connected evidence crossing splits.

    Keys should be namespaced (for example ``request:abc`` or ``template:x``)
    and include every known source, paraphrase, response, document, and relevant
    near-duplicate component. Text content is intentionally not stored here.
    """

    record_id: str
    dependency_keys: tuple[str, ...]


@dataclass(frozen=True)
class CacheObservation:
    """One predeclared eligible request evaluated under a frozen cache policy."""

    accepted: bool
    reused_response_valid: bool | None
    fresh_response_valid: bool | None
    similarity: float | None = None


@dataclass(frozen=True)
class CacheRiskSummary:
    eligible_requests: int
    accepted_hits: int
    wrong_hits: int
    correct_hits: int
    conditional_wrong_hit_risk: float | None
    unconditional_wrong_reuse_rate: float
    coverage: float
    complete_policy_quality: float
    one_sided_wrong_hit_upper_bound: float | None
    confidence_method: str


def _validate_split_fractions(
    train: float, calibration: float, test: float
) -> tuple[float, float, float]:
    fractions = (train, calibration, test)
    if any(not math.isfinite(value) or value < 0 for value in fractions):
        raise ValueError("Split fractions must be finite and non-negative.")
    if not math.isclose(sum(fractions), 1.0, rel_tol=0.0, abs_tol=1e-12):
        raise ValueError("Split fractions must sum to one.")
    if test == 0:
        raise ValueError("A test split must have positive mass.")
    return fractions


def grouped_hash_split(
    records: Sequence[SplitRecord],
    *,
    seed: str,
    train: float = 0.8,
    calibration: float = 0.1,
    test: float = 0.1,
) -> dict[str, Split]:
    """Deterministically split connected request/response dependencies.

    Records sharing any dependency key are joined transitively before the
    component is assigned. Runtime is O((N + K) α(N)) and memory is O(N + K),
    where K is the number of dependency keys.
    """

    train, calibration, test = _validate_split_fractions(train, calibration, test)
    if not records:
        raise ValueError("At least one record is required to create splits.")
    if not seed:
        raise ValueError("A non-empty split seed is required.")

    ids: set[str] = set()
    parent: dict[str, str] = {}
    rank: dict[str, int] = {}
    record_roots: dict[str, str] = {}

    def find(key: str) -> str:
        root = key
        while parent[root] != root:
            root = parent[root]
        while parent[key] != key:
            next_key = parent[key]
            parent[key] = root
            key = next_key
        return root

    def union(left: str, right: str) -> None:
        left_root, right_root = find(left), find(right)
        if left_root == right_root:
            return
        if rank[left_root] < rank[right_root]:
            left_root, right_root = right_root, left_root
        parent[right_root] = left_root
        if rank[left_root] == rank[right_root]:
            rank[left_root] += 1

    for record in records:
        if not record.record_id or record.record_id in ids:
            raise ValueError("Record identifiers must be non-empty and unique.")
        if not record.dependency_keys or any(not key for key in record.dependency_keys):
            raise ValueError("Every record needs non-empty dependency keys.")
        ids.add(record.record_id)
        unique_keys = tuple(sorted(set(record.dependency_keys)))
        for key in unique_keys:
            parent.setdefault(key, key)
            rank.setdefault(key, 0)
        for key in unique_keys[1:]:
            union(unique_keys[0], key)
        record_roots[record.record_id] = unique_keys[0]

    keys_by_root: dict[str, list[str]] = {}
    for key in parent:
        keys_by_root.setdefault(find(key), []).append(key)
    component_digest: dict[str, str] = {}
    for root, keys in keys_by_root.items():
        component_digest[root] = hashlib.sha256(
            (seed + "\0" + "\0".join(sorted(keys))).encode("utf-8")
        ).hexdigest()

    component_names: dict[str, str] = {}
    for record in records:
        root = find(record_roots[record.record_id])
        component_names[record.record_id] = component_digest[root]

    output: dict[str, Split] = {}
    train_edge = train
    calibration_edge = train + calibration
    for record_id, digest in component_names.items():
        bucket = int(digest[:16], 16) / float(16**16)
        if bucket < train_edge:
            output[record_id] = "train"
        elif bucket < calibration_edge:
            output[record_id] = "calibration"
        else:
            output[record_id] = "test"

    validate_split_isolation(records, output)
    return output


def validate_split_isolation(records: Sequence[SplitRecord], assignments: dict[str, Split]) -> None:
    """Reject shared dependency keys assigned to different partitions."""

    by_id = {record.record_id: record for record in records}
    if set(assignments) != set(by_id):
        raise ValueError("Split assignments must cover exactly the supplied records.")
    owners: dict[str, Split] = {}
    for record_id, record in by_id.items():
        split = assignments[record_id]
        if split not in ("train", "calibration", "test"):
            raise ValueError(f"Unknown split {split!r} for record {record_id!r}.")
        for key in record.dependency_keys:
            previous = owners.setdefault(key, split)
            if previous != split:
                raise ValueError(f"Dependency {key!r} crosses evaluation splits.")


def _wilson_upper_one_sided(errors: int, trials: int, alpha: float) -> float:
    """One-sided Wilson score upper bound; approximate for nonzero errors."""

    z = NormalDist().inv_cdf(1.0 - alpha)
    rate = errors / trials
    z2 = z * z
    denominator = 1.0 + z2 / trials
    center = rate + z2 / (2.0 * trials)
    radius = z * math.sqrt(rate * (1.0 - rate) / trials + z2 / (4.0 * trials * trials))
    return min(1.0, (center + radius) / denominator)


def summarize_cache_policy(
    observations: Iterable[CacheObservation], *, alpha: float = 0.05
) -> CacheRiskSummary:
    """Report risk, coverage, and complete-policy correctness without dropping rows.

    Every miss needs a fresh-response validity label, and every accepted hit
    needs a reuse-validity label. The upper bound is per-request: it is not
    cluster robust unless the observations themselves are independent units.
    """

    if not math.isfinite(alpha) or not 0 < alpha < 0.5:
        raise ValueError("alpha must be finite and in (0, 0.5).")
    rows = tuple(observations)
    if not rows:
        raise ValueError("At least one eligible observation is required.")
    if any(
        type(row.accepted) is not bool
        or row.reused_response_valid is not None
        and type(row.reused_response_valid) is not bool
        or row.fresh_response_valid is not None
        and type(row.fresh_response_valid) is not bool
        for row in rows
    ):
        raise ValueError("Acceptance and correctness labels must be boolean or missing.")
    if any(
        row.similarity is not None
        and (not math.isfinite(row.similarity) or not -1.0 <= row.similarity <= 1.0)
        for row in rows
    ):
        raise ValueError("Similarity values must be finite and in [-1, 1].")
    hits = [row for row in rows if row.accepted]
    misses = [row for row in rows if not row.accepted]
    if any(row.reused_response_valid is None for row in hits):
        raise ValueError("Accepted cache hits require response-validity labels.")
    if any(row.fresh_response_valid is None for row in misses):
        raise ValueError("Misses require fresh-response labels to compute total quality.")

    wrong = sum(row.reused_response_valid is False for row in hits)
    correct = len(hits) - wrong
    policy_correct = correct + sum(row.fresh_response_valid is True for row in misses)
    conditional = wrong / len(hits) if hits else None
    if not hits:
        bound, method = None, "undefined: no accepted hits"
    elif wrong == 0:
        # Exact one-sided Clopper-Pearson upper bound for zero events.
        bound = -math.expm1(math.log(alpha) / len(hits))
        method = "exact one-sided Clopper-Pearson (zero observed errors; iid units)"
    else:
        bound = _wilson_upper_one_sided(wrong, len(hits), alpha)
        method = "one-sided Wilson score approximation (iid units)"
    return CacheRiskSummary(
        eligible_requests=len(rows),
        accepted_hits=len(hits),
        wrong_hits=wrong,
        correct_hits=correct,
        conditional_wrong_hit_risk=conditional,
        unconditional_wrong_reuse_rate=wrong / len(rows),
        coverage=len(hits) / len(rows),
        complete_policy_quality=policy_correct / len(rows),
        one_sided_wrong_hit_upper_bound=bound,
        confidence_method=method,
    )
