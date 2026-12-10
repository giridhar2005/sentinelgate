"""Numerical inference contract for the offline routing candidate."""

from __future__ import annotations

import hashlib
import hmac
import json
import math
from dataclasses import dataclass
from pathlib import Path
from time import monotonic
from typing import Annotated, Literal

from pydantic import Field, model_validator

from research.routing.dataset import Digest, StrictRecord
from research.routing.features import ENGINEERED_FIELDS, SCHEMA, RoutingPrompt, engineered

MAX_ARTIFACT_BYTES = 16_384
MAX_PROMPT_CHARS = 16_384
_WIDTH = len(ENGINEERED_FIELDS)
Coefficient = Annotated[float, Field(ge=-1e12, le=1e12)]
Scale = Annotated[float, Field(ge=1e-12, le=1e12)]
ModelId = Annotated[str, Field(min_length=1, max_length=128)]
Probability = Annotated[float, Field(ge=0, le=1)]


class Predictor(StrictRecord):
    model_id: ModelId
    mean: tuple[Coefficient, ...] = Field(min_length=_WIDTH, max_length=_WIDTH)
    scale: tuple[Scale, ...] = Field(min_length=_WIDTH, max_length=_WIDTH)
    weights: tuple[Coefficient, ...] = Field(min_length=_WIDTH, max_length=_WIDTH)
    intercept: Coefficient
    l2: Annotated[float, Field(gt=0, le=1)]
    calibration_slope: Coefficient
    calibration_intercept: Coefficient

    def probability(self, features: tuple[float, ...]) -> float:
        logit = self.intercept + math.fsum(
            (value - mean) / scale * weight
            for value, mean, scale, weight in zip(
                features, self.mean, self.scale, self.weights, strict=True
            )
        )
        logit = self.calibration_slope * logit + self.calibration_intercept
        if logit >= 0:
            return 1.0 / (1.0 + math.exp(-logit))
        odds = math.exp(logit)
        return odds / (1.0 + odds)


@dataclass(frozen=True)
class Decision:
    action: Literal["recommend", "escalate", "abstain", "fallback"]
    model_id: str | None = None


class PolicyArtifact(StrictRecord):
    schema_version: Literal[1]
    policy_version: Literal["mmlu-prox-en-v1-engineered-platt"]
    intended_use: Literal["offline_english_multiple_choice"]
    feature_schema: str
    feature_fields: tuple[str, ...]
    dataset_manifest_sha256: Digest
    weights_sha256: Digest
    frozen_plan_sha256: Digest
    heldout_report_sha256: Digest
    training_method: Literal["damped_newton_l2_v1"]
    training_python: Annotated[str, Field(pattern=r"^\d+\.\d+\.\d+$")]
    training_numpy: Annotated[str, Field(pattern=r"^\d+\.\d+\.\d+$")]
    calibration_method: Literal["platt_l2_1e-6"]
    threshold: Probability
    strong_model: ModelId
    predictors: tuple[Predictor, Predictor]

    @model_validator(mode="after")
    def contract(self) -> PolicyArtifact:
        if self.feature_schema != SCHEMA or self.feature_fields != ENGINEERED_FIELDS:
            raise ValueError("Unsupported feature contract.")
        first, second = (predictor.model_id for predictor in self.predictors)
        if first == second or self.strong_model not in (first, second):
            raise ValueError("Inconsistent candidate contract.")
        return self

    def probabilities(self, prompt: RoutingPrompt) -> dict[str, float]:
        values = tuple(map(float, engineered(prompt)))
        return {predictor.model_id: predictor.probability(values) for predictor in self.predictors}

    def propose(
        self, prompt: RoutingPrompt | None, eligible: frozenset[str], *, deadline: float
    ) -> Decision:
        """Recommend within a caller-supplied eligibility set and monotonic deadline."""
        if (
            prompt is None
            or len(prompt.question) + sum(map(len, prompt.options)) > MAX_PROMPT_CHARS
            or monotonic() >= deadline
            or not math.isfinite(deadline)
        ):
            return Decision("fallback")
        considered = eligible.intersection(p.model_id for p in self.predictors)
        if not considered:
            return Decision("fallback")
        probabilities = self.probabilities(prompt)
        if monotonic() >= deadline:
            return Decision("fallback")
        for predictor in self.predictors:
            model = predictor.model_id
            if model in considered and probabilities[model] >= self.threshold:
                return Decision("recommend", model)
        if self.strong_model in considered:
            return Decision("escalate", self.strong_model)
        return Decision("abstain")


def unique_keys(pairs: list[tuple[str, object]]) -> dict[str, object]:
    record: dict[str, object] = {}
    for key, value in pairs:
        if key in record:
            raise ValueError("Duplicate artifact field.")
        record[key] = value
    return record


def load_policy(path: Path, expected_sha256: str) -> PolicyArtifact:
    with path.open("rb") as stream:
        data = stream.read(MAX_ARTIFACT_BYTES + 1)
    if len(data) > MAX_ARTIFACT_BYTES:
        raise ValueError("Policy artifact exceeds its size limit.")
    if not hmac.compare_digest(hashlib.sha256(data).hexdigest(), expected_sha256):
        raise ValueError("Policy artifact checksum mismatch.")
    try:
        record = json.loads(data, object_pairs_hook=unique_keys)
    except RecursionError as exc:
        raise ValueError("Artifact structure is too deeply nested.") from exc
    if not isinstance(record, dict) or type(record.get("schema_version")) is not int:
        raise ValueError("Artifact must declare an integer schema version.")
    return PolicyArtifact.model_validate_json(data)
