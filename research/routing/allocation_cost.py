"""Cross-fit observable-feature token estimates and reprice historical replay."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from research.routing.benefit_model import Design, ridge_coefficients
from research.routing.dataset import SourceManifest
from research.routing.features import ENGINEERED_FIELDS

WIDTH = len(ENGINEERED_FIELDS)


@dataclass(frozen=True)
class Tokens:
    mean: np.ndarray
    scale: np.ndarray
    coefficients: np.ndarray

    @classmethod
    def fit(cls, x: np.ndarray, y: np.ndarray, penalty: float | None) -> Tokens:
        if (
            x.shape != (len(y), WIDTH)
            or y.shape != (len(x), 4)
            or not len(x)
            or not np.isfinite(x).all()
            or not np.isfinite(y).all()
            or (y < 0).any()
        ):
            raise ValueError("Expected aligned features and four token targets.")
        design = Design.fit(x)
        if penalty is None:
            coefficients = np.vstack((y.mean(axis=0), np.zeros((WIDTH, 4))))
        else:
            z = (x - design.mean) / design.scale
            coefficients = np.column_stack([ridge_coefficients(z, col, penalty) for col in y.T])
        return cls(design.mean, design.scale, coefficients)

    def predict(self, x: np.ndarray) -> np.ndarray:
        return (self.coefficients[0] + ((x - self.mean) / self.scale) @ self.coefficients[1:]).clip(
            0
        )

    def price_one(self, x: np.ndarray, prices: np.ndarray) -> tuple[float, float]:
        inputs_cheap, outputs_cheap, inputs_strong, outputs_strong = (
            self.coefficients[0] + ((x - self.mean) / self.scale) @ self.coefficients[1:]
        ).clip(0) * prices
        return float(inputs_cheap + outputs_cheap), float(inputs_strong + outputs_strong)


def price_vector(source: SourceManifest) -> np.ndarray:
    cheap = source.models[source.roles.cheap].price_ns_per_token
    strong = source.models[source.roles.strong].price_ns_per_token
    return np.array([cheap.input, cheap.output, strong.input, strong.output], dtype=np.int64)


def quote(tokens: np.ndarray, price: np.ndarray) -> np.ndarray:
    value = tokens * price
    return value.reshape(-1, 2, 2).sum(axis=2)


def price_scenario(prices: np.ndarray, ratio: tuple[int, int]) -> np.ndarray:
    numerator, denominator = ratio
    result = prices.copy()
    strong = result[2:] * numerator
    if np.any(strong % denominator):
        raise ValueError("Registered price scenarios must preserve integral token prices.")
    result[2:] = strong // denominator
    return result


@dataclass(frozen=True)
class CostFit:
    mean: Tokens
    selected: Tokens
    constant_oof: np.ndarray
    selected_oof: np.ndarray
    penalty: float | None
    errors: tuple[float, ...]


def fit_nested(
    x: np.ndarray,
    y: np.ndarray,
    cells: tuple[np.ndarray, ...],
    price: np.ndarray,
    penalties: tuple[float, ...],
) -> CostFit:
    if len(cells) != 3 or not np.array_equal(np.sort(np.concatenate(cells)), np.arange(len(y))):
        raise ValueError("Inner cells must partition the cost training pool.")
    historical = np.diff(quote(y, price), axis=1)[:, 0]
    errors = []
    best = None
    constant = np.empty_like(y, dtype=float)
    for penalty in (None, *penalties):
        oof = np.empty_like(y, dtype=float)
        for validation in cells:
            mask = np.ones(len(x), dtype=bool)
            mask[validation] = False
            oof[validation] = Tokens.fit(x[mask], y[mask], penalty).predict(x[validation])
        mse = float(np.mean((np.diff(quote(oof, price), axis=1)[:, 0] - historical) ** 2))
        errors.append(mse)
        if penalty is None:
            constant[:] = oof
        if best is None or mse < best[0]:
            best = (mse, penalty, oof)
    assert best is not None
    _, penalty, selected = best
    return CostFit(
        Tokens.fit(x, y, None),
        Tokens.fit(x, y, penalty),
        constant,
        selected,
        penalty,
        tuple(errors),
    )
