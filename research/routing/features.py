"""Versioned features built only from the request visible before dispatch."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Literal

import numpy as np

from sentinelgate.services.embeddings import (
    BGE_CONTRACT,
    get_shared_text_embedding,
    normalized_vector,
)
from sentinelgate.services.router.routing import score_complexity

Mode = Literal["engineered", "embedding", "combined"]
MODES: tuple[Mode, ...] = ("engineered", "embedding", "combined")
SCHEMA = "routing-mcq-en-v1"
ENGINEERED_FIELDS = (
    "question_chars",
    "choice_chars",
    "words",
    "turns",
    "choices",
    "choice_length_spread",
    "digit_chars",
    "math_symbols",
    "code_signals",
    "question_marks",
    "line_breaks",
    "heuristic_complexity",
)
_CODE = re.compile(r"```|\b(?:def|class|SELECT|function|return|import|var)\b|[{};]|=>|::")
_MATH = re.compile(r"[=×÷±√∫∑≤≥^]|\b(?:equation|probability|matrix|integral|derivative)\b", re.I)


@dataclass(frozen=True)
class RoutingPrompt:
    question: str
    options: tuple[str, ...]
    task: str = "english_multiple_choice"

    def __post_init__(self) -> None:
        if self.task != "english_multiple_choice":
            raise ValueError("Unsupported routing task.")
        if not self.question.strip() or not 2 <= len(self.options) <= 10:
            raise ValueError("Invalid routing prompt.")

    @property
    def text(self) -> str:
        choices = "\n".join(
            f"{chr(65 + index)}. {option}" for index, option in enumerate(self.options)
        )
        return f"{self.question}\n{choices}"

    def heuristic(self) -> tuple[int, str]:
        score, classification, _ = score_complexity([{"role": "user", "content": self.text}])
        return score, classification


def engineered(prompt: RoutingPrompt) -> np.ndarray:
    text = prompt.text
    lengths = [len(option) for option in prompt.options]
    complexity, _ = prompt.heuristic()
    return np.array(
        [
            len(prompt.question),
            sum(lengths),
            len(text.split()),
            1,
            len(lengths),
            max(lengths) - min(lengths),
            sum(char.isdigit() for char in text),
            len(_MATH.findall(text)),
            len(_CODE.findall(text)),
            text.count("?"),
            text.count("\n"),
            complexity,
        ],
        dtype=np.float64,
    )


def feature_width(mode: Mode) -> int:
    return (len(ENGINEERED_FIELDS) if mode != "embedding" else 0) + (
        BGE_CONTRACT.dimensions if mode != "engineered" else 0
    )


def embedding_matrix(prompts: list[RoutingPrompt], *, batch_size: int = 32) -> np.ndarray:
    embedder = get_shared_text_embedding()
    vectors = [
        normalized_vector(raw)
        for raw in embedder.embed(
            [prompt.text for prompt in prompts], parallel=None, batch_size=batch_size
        )
    ]
    if len(vectors) != len(prompts):
        raise ValueError("Embedding inference did not return one vector per request.")
    return np.asarray(vectors, dtype=np.float64)


def matrices(prompts: list[RoutingPrompt], modes: tuple[Mode, ...]) -> dict[Mode, np.ndarray]:
    if not prompts:
        raise ValueError("No prompts to featurize.")
    basic = (
        np.asarray([engineered(prompt) for prompt in prompts])
        if any(m != "embedding" for m in modes)
        else None
    )
    embeddings = embedding_matrix(prompts) if any(m != "engineered" for m in modes) else None
    result: dict[Mode, np.ndarray] = {}
    for mode in modes:
        if mode == "engineered":
            assert basic is not None
            result[mode] = basic
        elif mode == "embedding":
            assert embeddings is not None
            result[mode] = embeddings
        else:
            assert basic is not None and embeddings is not None
            result[mode] = np.concatenate((basic, embeddings), axis=1)
    return result
