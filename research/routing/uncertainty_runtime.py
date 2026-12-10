"""Validated offline runtime artifact and singleton routing stages."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from time import perf_counter_ns
from typing import Annotated, Literal

import numpy as np
from pydantic import Field

from research.routing.allocation import NS_PER_UNIT, Dual
from research.routing.allocation_cost import Tokens
from research.routing.dataset import StrictRecord
from research.routing.features import ENGINEERED_FIELDS, RoutingPrompt, engineered
from research.routing.nonlinear_model import Artifact, Linear, Network, Scorer
from research.routing.uncertainty_calibration import fast_temperature
from research.routing.uncertainty_math import OOD
from research.routing.uncertainty_plan import Unit
from research.routing.uncertainty_policy import GUARDS, Guard, Rule, decide_scalar

WIDTH = len(ENGINEERED_FIELDS)
MAX_BYTES = 100_000
Bounded = Annotated[float, Field(ge=-1e8, le=1e8, allow_inf_nan=False)]
Vector = Annotated[tuple[Bounded, ...], Field(min_length=1, max_length=WIDTH + 1)]
Matrix = Annotated[tuple[Vector, ...], Field(min_length=1, max_length=WIDTH + 1)]


class Setting(StrictRecord):
    guard: Guard
    penalty: Annotated[float, Field(ge=0, le=2)]
    maximum_harm: Unit
    feasible: bool


class Cost(StrictRecord):
    mean: Vector
    scale: Vector
    coefficients: Matrix


class Detector(StrictRecord):
    mean: Vector
    scale: Vector
    inverse: Matrix
    low: Vector
    high: Vector
    distance: Annotated[float, Field(ge=0, le=1e8)]


class Spec(StrictRecord):
    schema_version: Literal[1]
    ridge: Artifact
    joint: Artifact
    temperature: Annotated[float, Field(ge=0.5, le=3)]
    param_cov: Matrix
    cost: Cost
    ood: Detector
    conformal_q: Unit
    prices: tuple[int, int, int, int]
    policies: dict[Guard, tuple[Setting, ...]]


def matrix(value: Matrix, width: int, height: int, *, symmetric: bool = False) -> np.ndarray:
    if len(value) != height or any(len(row) != width for row in value):
        raise ValueError("Unexpected artifact matrix dimensions.")
    a = np.asarray(value)
    if symmetric and (
        not np.allclose(a, a.T, rtol=0, atol=1e-10) or np.linalg.eigvalsh(a)[0] < -1e-10
    ):
        raise ValueError("Invalid covariance or distance matrix.")
    a.setflags(write=False)
    return a


def vector(value: Vector, *, scale: bool = False) -> np.ndarray:
    if len(value) != WIDTH or (scale and min(value) < 1e-12):
        raise ValueError("Invalid fixed-width artifact vector.")
    a = np.asarray(value)
    a.setflags(write=False)
    return a


@dataclass(frozen=True)
class Runtime:
    ridge: Scorer
    joint: Scorer
    temperature: float
    covariance: np.ndarray
    cost: Tokens
    ood: OOD
    q: float
    price: np.ndarray
    rules: dict[Guard, tuple[Rule, ...]]

    @classmethod
    def load(cls, raw: bytes, digest: str) -> Runtime:
        if len(raw) > MAX_BYTES or hashlib.sha256(raw).hexdigest() != digest:
            raise ValueError("Uncertainty artifact size or checksum failure.")
        spec = Spec.model_validate_json(raw)
        if (
            not isinstance(spec.ridge.model, Linear)
            or spec.ridge.model.kind != "ridge"
            or (not isinstance(spec.joint.model, Network) or spec.joint.model.objective != "joint")
            or set(spec.policies) != set(GUARDS)
        ):
            raise ValueError("Unexpected uncertainty scoring schema.")
        for family, rules in spec.policies.items():
            if len(rules) != 7 or any(rule.guard != family for rule in rules):
                raise ValueError("Invalid uncertainty policy grid.")
        if any(not 0 <= p <= 1_000_000 for p in spec.prices):
            raise ValueError("Invalid quote price vector.")
        cost = Tokens(
            vector(spec.cost.mean),
            vector(spec.cost.scale, scale=True),
            matrix(spec.cost.coefficients, 4, WIDTH + 1),
        )
        ood = OOD(
            vector(spec.ood.mean),
            vector(spec.ood.scale, scale=True),
            matrix(spec.ood.inverse, WIDTH, WIDTH, symmetric=True),
            vector(spec.ood.low),
            vector(spec.ood.high),
            spec.ood.distance,
        )
        if (ood.low > ood.high).any():
            raise ValueError("Invalid observed feature bounds.")
        price = np.asarray(spec.prices) / NS_PER_UNIT
        price.setflags(write=False)
        return cls(
            Scorer.compile(spec.ridge),
            Scorer.compile(spec.joint),
            spec.temperature,
            matrix(spec.param_cov, WIDTH + 1, WIDTH + 1, symmetric=True),
            cost,
            ood,
            spec.conformal_q,
            price,
            {f: tuple(Rule(**r.model_dump()) for r in rs) for f, rs in spec.policies.items()},
        )

    def route(
        self,
        prompt: RoutingPrompt,
        family: Guard | Literal["ridge", "request_cost"],
        anchor: int,
        z_value: float,
        stress: float,
        dual: Dual,
        eligible: tuple[bool, bool] = (True, True),
    ) -> tuple[tuple[float | None, bool], tuple[int, ...]]:
        start = perf_counter_ns()
        if not all(eligible) or len(prompt.question) + sum(map(len, prompt.options)) > 16_384:
            return (
                (0.0 if eligible[0] else 1.0 if eligible[1] else None, False),
                (0, 0, 0, 0, 0, perf_counter_ns() - start),
            )
        # Every measured action, including fallback, uses the bounded request path.
        x = engineered(prompt)
        features = perf_counter_ns()
        ridge = 0.0
        p = None
        if family in ("ridge", "request_cost", "parameter"):
            ridge = float(self.ridge.predict(x[None, :])[0][0])
        if family not in ("ridge", "request_cost"):
            p = self.joint.predict(x[None, :])[1]
        base = perf_counter_ns()
        calibrated = None
        if p is not None:
            calibrated = (
                p[0] if family == "uncalibrated_joint" else fast_temperature(p[0], self.temperature)
            )
        post = perf_counter_ns()
        delta = sd = 0.0
        unfamiliar = False
        conformal = (False, False, False)
        if family != "ridge":
            price = self.cost.price_one(x, self.price)
            delta = price[1] - price[0]
        if calibrated is not None and family == "conformal":
            p00, p01, p10, p11 = calibrated
            conformal = (
                bool(1 - p10 <= self.q),
                bool(1 - (p00 + p11) <= self.q),
                bool(1 - p01 <= self.q),
            )
        if family == "parameter":
            mean, scale, _ = self.ridge.arrays
            v = np.r_[1.0, (x - mean) / scale]
            sd = float(np.sqrt(max(0.0, v @ self.covariance @ v)))
        if family == "ood":
            vector = (x - self.ood.mean) / self.ood.scale
            unfamiliar = bool(vector @ self.ood.inverse @ vector > self.ood.distance)
        guard = perf_counter_ns()
        if family == "ridge":
            action, selected = self.ridge.artifact.cutoffs[2].decide(ridge), True
        elif family == "request_cost":
            action, selected = dual.probability(ridge, price[0], price[1]), True
        else:
            assert calibrated is not None
            candidate, selected = decide_scalar(
                self.rules[family][anchor],
                calibrated,
                ridge,
                sd,
                conformal,
                unfamiliar,
                delta,
                0,
                z_value,
                stress,
            )
            action = (
                float(candidate)
                if selected and candidate is not None
                else float(prompt.heuristic()[1] != "simple")
            )
        finished = perf_counter_ns()
        return (action, selected), (
            features - start,
            base - features,
            post - base,
            guard - post,
            finished - guard,
            finished - start,
        )
