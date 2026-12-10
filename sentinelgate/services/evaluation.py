from __future__ import annotations

import asyncio
import json
from collections.abc import Awaitable, Callable
from enum import StrEnum
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

Label = Annotated[str, Field(min_length=1, max_length=160, pattern=r"^[A-Za-z0-9_./:@-]+$")]
ScoringMethod = Literal["exact_match_v1", "judge_preference_v1"]


class Outcome(StrEnum):
    VALID = "valid"
    INVALID = "invalid"
    FAILED = "failed"
    ABSTAINED = "abstained"
    TIMED_OUT = "timed_out"


class ModelIdentity(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")
    name: Label
    revision: Label


class EvaluationProvenance(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")
    dataset: Label
    dataset_version: Label
    sample_id: Label
    run_id: Label
    evaluation_config: Label
    rubric_version: Label
    method: ScoringMethod
    primary: ModelIdentity
    candidate: ModelIdentity
    judge: ModelIdentity | None = None

    @model_validator(mode="after")
    def check_judge(self) -> EvaluationProvenance:
        if (self.method == "judge_preference_v1") != (self.judge is not None):
            raise ValueError("Judge provenance must match the scoring method.")
        return self


class EvaluationResult(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")
    outcome: Outcome
    score: Annotated[int, Field(strict=True, ge=0, le=10)] | None = None
    reason: Literal[
        "scored",
        "malformed_output",
        "unusable_input",
        "judge_abstained",
        "execution_failed",
        "deadline",
        "cancelled",
    ]

    @model_validator(mode="after")
    def check_score(self) -> EvaluationResult:
        if (self.outcome == Outcome.VALID) != (self.score is not None):
            raise ValueError("Only valid evaluations have scores.")
        expected = {
            "scored": Outcome.VALID,
            "malformed_output": Outcome.INVALID,
            "unusable_input": Outcome.INVALID,
            "judge_abstained": Outcome.ABSTAINED,
            "execution_failed": Outcome.FAILED,
            "deadline": Outcome.TIMED_OUT,
            "cancelled": Outcome.FAILED,
        }
        if self.outcome != expected[self.reason]:
            raise ValueError("Outcome and reason disagree.")
        return self


def exact_match(reference: str | None, candidate: str | None) -> EvaluationResult:
    """Use exact Unicode string equality for tasks with a single canonical answer."""
    if not reference or not candidate:
        return EvaluationResult(outcome=Outcome.INVALID, reason="unusable_input")
    return EvaluationResult(
        outcome=Outcome.VALID, score=int(candidate == reference), reason="scored"
    )


def _unique_fields(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for name, value in pairs:
        if name in result:
            raise ValueError("Duplicate judge field.")
        result[name] = value
    return result


def judge_preference(completion: Any) -> EvaluationResult:
    """Parse one successfully terminated response. Score measures judge preference."""
    invalid = EvaluationResult(outcome=Outcome.INVALID, reason="malformed_output")
    try:
        choices = completion["choices"]
        if not isinstance(choices, list) or len(choices) != 1:
            return invalid
        choice = choices[0]
        message = choice["message"]
        text = message["content"]
        if (
            choice["finish_reason"] != "stop"
            or message.get("tool_calls")
            or message.get("function_call")
            or message.get("refusal")
            or not isinstance(text, str)
            or len(text) > 256
        ):
            return invalid
        data = json.loads(text, object_pairs_hook=_unique_fields)
        if isinstance(data, dict) and set(data) == {"score"}:
            if type(data["score"]) is int and 1 <= data["score"] <= 10:
                return EvaluationResult(outcome=Outcome.VALID, score=data["score"], reason="scored")
        if isinstance(data, dict) and set(data) == {"abstain"} and data["abstain"] is True:
            return EvaluationResult(outcome=Outcome.ABSTAINED, reason="judge_abstained")
    except (KeyError, ValueError, TypeError, AttributeError, RecursionError):
        pass
    return invalid


async def evaluate(
    provenance: EvaluationProvenance,
    execute: Callable[[], Awaitable[EvaluationResult]],
    persist: Callable[[EvaluationProvenance, EvaluationResult], int],
    *,
    timeout: float,
) -> EvaluationResult:
    """Run an offline scorer under a deadline and record its outcome. No inference transport."""
    try:
        async with asyncio.timeout(timeout) as deadline:
            result = await execute()
        if deadline.expired():
            raise TimeoutError
        if not isinstance(result, EvaluationResult):
            result = EvaluationResult(outcome=Outcome.INVALID, reason="malformed_output")
    except TimeoutError:
        result = EvaluationResult(outcome=Outcome.TIMED_OUT, reason="deadline")
    except asyncio.CancelledError:
        result = EvaluationResult(outcome=Outcome.FAILED, reason="cancelled")
        await asyncio.to_thread(persist, provenance, result)
        raise
    except Exception:
        result = EvaluationResult(outcome=Outcome.FAILED, reason="execution_failed")
    await asyncio.to_thread(persist, provenance, result)
    return result
