"""Data-only artifact authorization for the single frozen observation candidate."""

from __future__ import annotations

import hashlib
import json
import os
import stat
from pathlib import Path
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

CANDIDATE_SHA256 = "525f35c459993d72c3607007cf79be1675b07abcb054c2f0750e79a9dde4c621"
FEATURE_SCHEMA = "routing-mcq-en-v1"
PRECISION = "float64"
MAX_ARTIFACT_BYTES = 8192
WIDTH = 12

Number = Annotated[float, Field(ge=-1e8, le=1e8, allow_inf_nan=False)]
Scale = Annotated[float, Field(ge=1e-12, le=1e8, allow_inf_nan=False)]
Probability = Annotated[float, Field(ge=0, le=1, allow_inf_nan=False)]


class Record(BaseModel):
    model_config = ConfigDict(strict=True, frozen=True, extra="forbid")


class Cutoff(Record):
    score: Annotated[float, Field(ge=-1, le=1)]
    strong_at_tie: Probability

    def decide(self, score: float) -> float:
        return self.strong_at_tie if score == self.score else float(score > self.score)


class Linear(Record):
    kind: Literal["ridge"]
    mean: Annotated[tuple[Number, ...], Field(min_length=WIDTH, max_length=WIDTH)]
    scale: Annotated[tuple[Scale, ...], Field(min_length=WIDTH, max_length=WIDTH)]
    coefficients: Annotated[tuple[Number, ...], Field(min_length=WIDTH + 1, max_length=WIDTH + 1)]


class Artifact(Record):
    schema_version: Literal[1]
    feature_schema: Literal["routing-mcq-en-v1"]
    clip: Annotated[float, Field(gt=0, le=10)]
    model: Linear
    cutoffs: tuple[Cutoff]


def load_artifact(path: Path, expected: str) -> Artifact:
    if expected != CANDIDATE_SHA256:
        raise ValueError("Candidate is outside the observation allowlist.")
    # A FIFO or symlink cannot hold startup open or redirect this read on POSIX.
    flags = os.O_RDONLY | getattr(os, "O_NONBLOCK", 0) | getattr(os, "O_NOFOLLOW", 0)
    descriptor = os.open(path, flags)
    try:
        if not stat.S_ISREG(os.fstat(descriptor).st_mode):
            raise ValueError("Observation candidate must be a regular file.")
        with os.fdopen(descriptor, "rb", closefd=False) as stream:
            data = stream.read(MAX_ARTIFACT_BYTES + 1)
    finally:
        os.close(descriptor)
    if len(data) > MAX_ARTIFACT_BYTES or hashlib.sha256(data).hexdigest() != expected:
        raise ValueError("Observation candidate checksum mismatch or size limit exceeded.")
    # The outer allowlist authenticates the exact envelope, including the inner JSON.
    document = json.loads(data)
    artifact = Artifact.model_validate_json(json.dumps(document["artifact"], allow_nan=False))
    if len(artifact.cutoffs) != 1:
        raise ValueError("Observation candidate must define one frozen cutoff.")
    return artifact
