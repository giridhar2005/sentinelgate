"""Offline routing baselines and paired outcome replay."""

from __future__ import annotations

import hashlib
from collections import Counter
from collections.abc import Sequence
from typing import Any

from research.routing.dataset import Example, Roles
from research.routing.features import RoutingPrompt


def stable_draw(seed: int, request_id: str) -> float:
    digest = hashlib.sha256(f"router-baseline-v1:{seed}:{request_id}".encode()).digest()
    return (int.from_bytes(digest[:8], "big") >> 11) / (1 << 53)


def paired(examples: list[Example], roles: Roles) -> list[Example]:
    return [
        example
        for example in examples
        if all(example.outcomes.get(model) is not None for model in (roles.cheap, roles.strong))
    ]


def choose_oracle(example: Example, roles: Roles) -> str:
    candidates = [(model, example.outcomes.get(model)) for model in (roles.cheap, roles.strong)]
    available = [(model, outcome) for model, outcome in candidates if outcome is not None]
    if not available:
        raise ValueError("No observed outcomes for the oracle.")
    return min(available, key=lambda pair: (-pair[1].score, pair[1].estimated_cost_ns))[0]


def policies(
    rows: list[Example], roles: Roles, *, seed: int, mixture_cheap_share: float
) -> dict[str, list[str | None]]:
    if not 0 <= mixture_cheap_share <= 1:
        raise ValueError("Mixture probability is outside [0, 1].")
    picks: dict[str, list[str | None]] = {
        name: []
        for name in ("always_cheap", "always_strong", "random", "heuristic", "mixture", "oracle")
    }
    for row in rows:
        choice = RoutingPrompt(row.question, tuple(row.options)).heuristic()[1]
        draw = stable_draw(seed, row.request_id)
        picks["always_cheap"].append(roles.cheap)
        picks["always_strong"].append(roles.strong)
        picks["random"].append(roles.cheap if draw < 0.5 else roles.strong)
        picks["heuristic"].append(roles.cheap if choice == "simple" else roles.strong)
        picks["mixture"].append(roles.cheap if draw < mixture_cheap_share else roles.strong)
        picks["oracle"].append(choose_oracle(row, roles))
    return picks


def replay(rows: list[Example], picks: Sequence[str | None]) -> dict[str, Any]:
    scores = cost_ns = abstained = 0
    shares: Counter[str] = Counter()
    if not rows or len(rows) != len(picks):
        raise ValueError("Replay needs one model decision per request.")
    for row, model in zip(rows, picks, strict=True):
        if model is None:
            abstained += 1
            continue
        observation = row.outcomes.get(model)
        if observation is None:
            raise ValueError("Unobserved outcome in paired replay.")
        shares[model] += 1
        scores += observation.score
        cost_ns += observation.estimated_cost_ns
    return {
        "requests": len(rows),
        "accepted": scores,
        "quality": scores / len(rows),
        "estimated_cost_usd_per_request": cost_ns / 1e9 / len(rows),
        "estimated_cost_usd_per_accepted": cost_ns / 1e9 / scores if scores else None,
        "abstention_rate": abstained / len(rows),
        "model_shares": {model: calls / len(rows) for model, calls in shares.items()},
    }
