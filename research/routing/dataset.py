"""Source and prepared-row contracts for the first offline routing workload."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from research.routing.partition import Split

Digest = Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]
Nonnegative = Annotated[int, Field(ge=0)]


class StrictRecord(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid", frozen=True)


class SourceFile(StrictRecord):
    path: str
    url: str
    sha256: Digest
    size: Annotated[int, Field(gt=0, le=50 * 1024**2)]


class TokenPrice(StrictRecord):
    input: Nonnegative
    output: Nonnegative

    def cost(self, input_tokens: int, output_tokens: int) -> int:
        if input_tokens < 0 or output_tokens < 0:
            raise ValueError("Token counts cannot be negative.")
        return input_tokens * self.input + output_tokens * self.output


class SourceModel(StrictRecord):
    tokenizer: str
    tokenizer_revision: str
    run: str
    samples: list[str] = Field(min_length=1)
    weights_revision: str | None
    price_ns_per_token: TokenPrice


class PriceScenario(StrictRecord):
    id: str
    as_of: str
    price_source: str


class Roles(StrictRecord):
    cheap: str
    strong: str


class PartitionConfig(StrictRecord):
    seed: int
    holdout_subject: str
    near_duplicate_threshold: Annotated[float, Field(gt=0, le=1)]


class SourceManifest(StrictRecord):
    schema_version: Literal[1]
    dataset: str
    revision: str
    license: str
    prompt_source: str
    prompt_license: str
    language: Literal["en"]
    models: dict[str, SourceModel]
    roles: Roles
    files: list[SourceFile]
    partition: PartitionConfig
    price_scenario: PriceScenario

    @model_validator(mode="after")
    def validate_assets(self) -> SourceManifest:
        if self.roles.cheap == self.roles.strong or set(self.models) != {
            self.roles.cheap,
            self.roles.strong,
        }:
            raise ValueError("The study must name two distinct candidates.")
        paths = [file.path for file in self.files]
        described = {
            path
            for model in self.models.values()
            for path in [model.tokenizer, model.run, *model.samples]
        }
        if len(set(paths)) != len(paths) or set(paths) != described:
            raise ValueError("The source manifest must pin exactly the referenced files.")
        if any(
            not name or "\\" in name or any(part in {"", ".", ".."} for part in name.split("/"))
            for name in paths
        ):
            raise ValueError("Invalid relative asset path.")
        return self


class Outcome(StrictRecord):
    source_path: str
    source_line: Annotated[int, Field(gt=0)]
    status: Literal["recorded", "empty_response"]
    score: Annotated[int, Field(ge=0, le=1)]
    evaluation_method: Literal["mmlu_prox_custom_extract_exact_match"] = (
        "mmlu_prox_custom_extract_exact_match"
    )
    estimated_input_tokens: Nonnegative
    estimated_output_tokens: Nonnegative
    estimated_cost_ns: Nonnegative


class Example(StrictRecord):
    request_id: Digest
    group_id: Digest
    split: Split
    subject: str
    question: Annotated[str, Field(min_length=1)]
    options: Annotated[list[str], Field(min_length=2, max_length=10)]
    outcomes: dict[str, Outcome | None]


def stable_id(dataset: str, language: str, question_id: int) -> str:
    data = json.dumps([dataset, language, question_id], separators=(",", ":"))
    return hashlib.sha256(data.encode()).hexdigest()


def file_sha256(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()
