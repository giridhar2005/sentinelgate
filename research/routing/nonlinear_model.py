"""Bounded, data-only scoring for the offline nonlinear candidates."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from typing import Annotated, Literal

import numpy as np
from pydantic import Field

from research.routing.benefit_model import softmax
from research.routing.dataset import StrictRecord
from research.routing.features import ENGINEERED_FIELDS, RoutingPrompt, engineered
from research.routing.nonlinear_plan import Objective

WIDTH = len(ENGINEERED_FIELDS)
PRODUCTS = np.triu_indices(WIDTH)
POLYNOMIAL_WIDTH = WIDTH + len(PRODUCTS[0])
MAX_ARTIFACT_BYTES = 100_000
OUTPUTS: dict[Objective, int] = {"regression": 1, "signed": 3, "joint": 4, "auxiliary": 6}
Number = Annotated[float, Field(ge=-1e8, le=1e8, allow_inf_nan=False)]
Vector = Annotated[tuple[Number, ...], Field(min_length=1, max_length=POLYNOMIAL_WIDTH + 1)]
Leaf = tuple[Number]
Branch = tuple[Annotated[int, Field(ge=0, lt=WIDTH)], Number]
Tree = Annotated[tuple[Leaf | Branch, ...], Field(min_length=1, max_length=7)]
Interval = Annotated[float, Field(ge=0, le=1, allow_inf_nan=False)]


class Cut(StrictRecord):
    score: Number | None
    strong_at_tie: Interval

    def decide(self, score: float) -> float:
        if self.score is None or self.score == score:
            return self.strong_at_tie
        return float(score > self.score)


class Linear(StrictRecord):
    kind: Literal["ridge", "polynomial"]
    mean: Vector
    scale: Vector
    coefficients: Vector


class Network(StrictRecord):
    kind: Literal["network"]
    objective: Objective
    mean: Vector
    scale: Vector
    hidden_weights: tuple[Vector, ...] = Field(min_length=WIDTH, max_length=WIDTH)
    hidden_bias: Vector
    head_weights: tuple[Vector, ...] = Field(min_length=8, max_length=16)
    head_bias: Vector


class Ensemble(StrictRecord):
    kind: Literal["exact", "histogram"]
    intercept: Number
    trees: tuple[Tree, ...] = Field(min_length=1, max_length=64)


class Artifact(StrictRecord):
    schema_version: Literal[1] = 1
    feature_schema: Literal["routing-mcq-en-v1"] = "routing-mcq-en-v1"
    clip: Annotated[float, Field(gt=0, le=10)]
    model: Annotated[Linear | Network | Ensemble, Field(discriminator="kind")]
    cutoffs: tuple[Cut, ...] = Field(min_length=1, max_length=7)


def quadratic(x: np.ndarray) -> np.ndarray:
    return np.column_stack((x, x[:, PRODUCTS[0]] * x[:, PRODUCTS[1]]))


def normalize(x: np.ndarray, mean: np.ndarray, scale: np.ndarray, clip: float | None) -> np.ndarray:
    result = (x - mean) / scale
    return result if clip is None else result.clip(-clip, clip)


def activation(x: np.ndarray, weights: tuple[np.ndarray, ...]) -> tuple[np.ndarray, np.ndarray]:
    w1, b1, w2, b2 = weights
    hidden = np.tanh(x @ w1 + b1)
    return hidden, hidden @ w2 + b2


def decode(objective: Objective, logits: np.ndarray) -> tuple[np.ndarray, np.ndarray | None]:
    if objective == "regression":
        return logits[:, 0].clip(-1, 1), None
    if objective == "signed":
        probabilities, _ = softmax(logits)
        return probabilities[:, 2] - probabilities[:, 0], probabilities
    probabilities, _ = softmax(logits[:, :4])
    return probabilities[:, 1] - probabilities[:, 2], probabilities


def compile_trees(trees: tuple[Tree, ...]) -> tuple[np.ndarray, ...]:
    """Validate preorder topology and compile to level slots for vectorized traversal."""
    feature = np.zeros((len(trees), 7), dtype=int)
    threshold = np.zeros((len(trees), 7))
    leaf = np.ones((len(trees), 7), dtype=bool)
    values = np.zeros((len(trees), 7))
    for k, tree in enumerate(trees):

        def visit(index: int, slot: int) -> int:
            if index >= len(tree) or slot >= 7:
                raise ValueError("Incomplete tree or depth exceeds two.")
            node = tree[index]
            if len(node) == 1:
                values[k, slot] = node[0]
                return index + 1
            leaf[k, slot] = False
            feature[k, slot], threshold[k, slot] = node
            next_index = visit(index + 1, slot * 2 + 1)
            return visit(next_index, slot * 2 + 2)

        if visit(0, 0) != len(tree):
            raise ValueError("Unreachable tree nodes.")
    return feature, threshold, leaf, values


@dataclass(frozen=True)
class Scorer:
    artifact: Artifact
    arrays: tuple[np.ndarray, ...]
    parameter_count: int

    @classmethod
    def compile(cls, artifact: Artifact) -> Scorer:
        model = artifact.model
        if isinstance(model, Ensemble):
            arrays = compile_trees(model.trees)
            complexity = sum(sum(len(node) for node in tree) for tree in model.trees) + 1
        else:
            mean, scale = np.asarray(model.mean), np.asarray(model.scale)
            if mean.shape != (WIDTH,) or scale.shape != (WIDTH,) or (scale < 1e-12).any():
                raise ValueError("Invalid fixed-width feature scaler.")
            if isinstance(model, Linear):
                coefficients = np.asarray(model.coefficients)
                width = WIDTH if model.kind == "ridge" else POLYNOMIAL_WIDTH
                if coefficients.shape != (width + 1,):
                    raise ValueError("Invalid linear parameter count.")
                arrays = (mean, scale, coefficients)
                complexity = coefficients.size
            else:
                w1, b1 = np.asarray(model.hidden_weights), np.asarray(model.hidden_bias)
                w2, b2 = np.asarray(model.head_weights), np.asarray(model.head_bias)
                hidden, output = len(b1), OUTPUTS[model.objective]
                if hidden not in (8, 16) or (w1.shape, w2.shape, b2.shape) != (
                    (WIDTH, hidden),
                    (hidden, output),
                    (output,),
                ):
                    raise ValueError("Invalid network layer dimensions.")
                arrays = (mean, scale, w1, b1, w2, b2)
                complexity = sum(arr.size for arr in arrays[2:])
        for array in arrays:
            array.setflags(write=False)
        return cls(artifact, arrays, complexity)

    @classmethod
    def load(cls, data: bytes, expected_sha256: str) -> Scorer:
        if len(data) > MAX_ARTIFACT_BYTES:
            raise ValueError("Model exceeds the artifact byte limit.")
        if hashlib.sha256(data).hexdigest() != expected_sha256:
            raise ValueError("Model SHA-256 mismatch.")
        return cls.compile(Artifact.model_validate_json(data))

    def predict(self, x: np.ndarray) -> tuple[np.ndarray, np.ndarray | None]:
        if (
            x.ndim != 2
            or x.shape[1] != WIDTH
            or not np.isfinite(x).all()
            or (np.abs(x) > 1e8).any()
        ):
            raise ValueError("Expected bounded finite engineered features.")
        model = self.artifact.model
        if isinstance(model, Ensemble):
            feature, threshold, leaf, values = self.arrays
            if model.kind == "exact":
                # sklearn's exact splitter predicts on float32 features against float64 thresholds.
                x = x.astype(np.float32).astype(np.float64)
            tree = np.arange(len(model.trees))
            node = np.zeros((len(x), len(tree)), dtype=int)
            for _ in range(2):
                right = x[np.arange(len(x))[:, None], feature[tree, node]] > threshold[tree, node]
                node = np.where(leaf[tree, node], node, 2 * node + 1 + right)
            return (model.intercept + values[tree, node].sum(axis=1)).clip(-1, 1), None
        mean, scale, *parameters = self.arrays
        clip = None if isinstance(model, Linear) and model.kind == "ridge" else self.artifact.clip
        scaled = normalize(x, mean, scale, clip)
        if isinstance(model, Linear):
            if model.kind == "polynomial":
                scaled = quadratic(scaled)
            coef = parameters[0]
            return (coef[0] + scaled @ coef[1:]).clip(-1, 1), None
        _, logits = activation(scaled, tuple(parameters))
        return decode(model.objective, logits)

    def route(self, prompt: RoutingPrompt, operating_point: int) -> float:
        if not 0 <= operating_point < len(self.artifact.cutoffs):
            raise ValueError("Unknown routing operating point.")
        if len(prompt.question) + sum(map(len, prompt.options)) > 16_384:
            raise ValueError("The research scorer's input exceeds the prompt character bound.")
        values, _ = self.predict(engineered(prompt)[None, :])
        return self.artifact.cutoffs[operating_point].decide(float(values[0]))
