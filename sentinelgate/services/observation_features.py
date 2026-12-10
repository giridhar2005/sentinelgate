"""Frozen request feature snapshot for routing-mcq-en-v1.

Keep the archived training implementation byte-identical. Parity tests compare
these extracted definitions and their results against that archival source.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

import numpy as np

from sentinelgate.services.router.routing import score_complexity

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


MAX_PROMPT_CHARS = 16_384
_CHOICE = re.compile(r"^[A-J]\. ")


def parse_prompt(text: str) -> RoutingPrompt:
    """Accept only the frozen rendered English MCQ input shape."""
    if not text or len(text) > MAX_PROMPT_CHARS or "\r" in text:
        raise ValueError("Unsupported observation input.")
    lines = text.split("\n")
    first = next((i for i, line in enumerate(lines) if _CHOICE.match(line)), len(lines))
    choices = lines[first:]
    if not 2 <= len(choices) <= 10 or any(
        not line.startswith(f"{chr(65 + i)}. ") or not line[3:].strip()
        for i, line in enumerate(choices)
    ):
        raise ValueError("Unsupported observation choices.")
    return RoutingPrompt("\n".join(lines[:first]), tuple(line[3:] for line in choices))
