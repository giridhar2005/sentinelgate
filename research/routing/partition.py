"""Deterministic, label-blind grouping and splitting for routing experiments."""

from __future__ import annotations

import hashlib
import re
import unicodedata
from collections import Counter, defaultdict
from dataclasses import dataclass
from fractions import Fraction
from typing import Literal

Split = Literal["train", "validation", "calibration", "test", "shift"]
_WORD = re.compile(r"[^\W_]+")
RANGES: tuple[tuple[int, Split], ...] = (
    (60, "train"),
    (75, "validation"),
    (85, "calibration"),
    (100, "test"),
)


@dataclass(frozen=True)
class Item:
    request_id: str
    source_id: tuple[str, int]
    subject: str
    question: str


def words(text: str) -> tuple[str, ...]:
    return tuple(_WORD.findall(unicodedata.normalize("NFKC", text).casefold()))


def assign(
    items: list[Item], *, seed: int, holdout_subject: str, near_threshold: Fraction
) -> dict[str, tuple[str, Split]]:
    """Connect source matches, normalized exact questions and near duplicates."""
    if not 0 < near_threshold <= 1:
        raise ValueError("Near-duplicate threshold is outside (0, 1].")
    ordered = sorted(items, key=lambda item: item.request_id)
    if len({item.request_id for item in ordered}) != len(ordered):
        raise ValueError("Duplicate request ID.")
    parents = list(range(len(ordered)))
    rank = [0] * len(ordered)

    def root(i: int) -> int:
        while parents[i] != i:
            parents[i] = parents[parents[i]]
            i = parents[i]
        return i

    def join(i: int, j: int) -> None:
        a, b = root(i), root(j)
        if a == b:
            return
        if rank[a] < rank[b]:
            a, b = b, a
        parents[b] = a
        if rank[a] == rank[b]:
            rank[a] += 1

    by_source: dict[tuple[str, int], int] = {}
    by_question: dict[tuple[str, ...], int] = {}
    fingerprints = []
    for i, item in enumerate(ordered):
        normalized = words(item.question)
        if not normalized:
            raise ValueError("Question has no indexable words.")
        join(i, by_source.setdefault(item.source_id, i))
        join(i, by_question.setdefault(normalized, i))
        fingerprints.append(set(zip(normalized, normalized[1:], normalized[2:], strict=False)))

    frequency = Counter(shingle for signature in fingerprints for shingle in signature)
    prefix_index: dict[tuple[str, ...], list[int]] = defaultdict(list)
    numerator, denominator = near_threshold.numerator, near_threshold.denominator
    for i, signature in enumerate(fingerprints):
        if len(signature) < 4:
            continue
        required = (len(signature) * numerator + denominator - 1) // denominator
        prefix = sorted(signature, key=lambda shingle: (frequency[shingle], shingle))[
            : len(signature) - required + 1
        ]
        # Two sets above the Jaccard threshold must share a common prefix token
        # under a global token order. The exact overlap verifies the candidate.
        candidates = {j for shingle in prefix for j in prefix_index[shingle]}
        for j in candidates:
            if root(i) == root(j):
                continue
            other = fingerprints[j]
            overlap = len(signature & other)
            if overlap * denominator >= (len(signature) + len(other) - overlap) * numerator:
                join(i, j)
        for shingle in prefix:
            prefix_index[shingle].append(i)

    groups: dict[int, list[Item]] = defaultdict(list)
    for i, item in enumerate(ordered):
        groups[root(i)].append(item)

    result: dict[str, tuple[str, Split]] = {}
    for members in groups.values():
        group_id = members[0].request_id
        split: Split = "shift"
        if all(item.subject != holdout_subject for item in members):
            digest = hashlib.sha256(f"routing-split-v1:{seed}:{group_id}".encode()).digest()
            bucket = int.from_bytes(digest[:8], "big") % 100
            split = next(name for high, name in RANGES if bucket < high)
        for item in members:
            result[item.request_id] = (group_id, split)
    return result
