"""Frozen exploratory design and bounds."""

from __future__ import annotations

from pathlib import Path
from typing import Annotated, Literal

from pydantic import Field

from research.routing.benefit_folds import ARTIFACTS
from research.routing.dataset import StrictRecord

EVIDENCE = ARTIFACTS / "phase4br5"
PLAN = EVIDENCE / "plan.json"
ROOT = Path(__file__).parents[2]
Positive = Annotated[float, Field(gt=0, le=10, allow_inf_nan=False)]
Penalty = Annotated[float, Field(ge=0, le=2, allow_inf_nan=False)]
Unit = Annotated[float, Field(ge=0, le=1, allow_inf_nan=False)]


class Plan(StrictRecord):
    schema_version: Literal[1]
    checkpoint: Literal["3c6b7d8"]
    seed: int
    strong_shares: tuple[Unit, ...] = Field(min_length=7, max_length=7)
    primary_share: Unit
    bootstrap_draws: Annotated[int, Field(ge=1, le=2000)]
    reliability_draws: Annotated[int, Field(ge=1, le=500)]
    calibration_bins: tuple[Literal[5], Literal[10], Literal[20]]
    temperatures: tuple[Positive, ...] = Field(min_length=1, max_length=8)
    platt_l2: Positive
    conditional_l2: Positive
    joint_bias_l2: Positive
    parameter_bootstrap_draws: Annotated[int, Field(ge=2, le=64)]
    conformal_alpha_percent: tuple[Literal[5], Literal[10], Literal[20]]
    primary_alpha_percent: Literal[10]
    small_calibration_groups: Annotated[int, Field(ge=2, le=32)]
    ood_regularization: Positive
    ood_tail_quantile: Unit
    ood_range_tail: Unit
    shift_subjects: tuple[Literal["law"], Literal["physics"]]
    ood_newlines: Annotated[int, Field(ge=1, le=256)]
    spend_penalties: tuple[Penalty, ...] = Field(min_length=1, max_length=8)
    risk_cutoffs: tuple[Unit, ...] = Field(min_length=1, max_length=5)
    risk_coverage_penalty: Penalty
    matched_selection_coverage: Annotated[float, Field(gt=0, le=1, allow_inf_nan=False)]
    risk_cap: Unit
    min_selected: Annotated[int, Field(ge=2, le=32)]
    parameter_guard_z: Positive
    cost_increment_multiplier: Positive
    minimum_quality_gain: Unit
    latency_budget_ms: Literal[2]
    profile_workers: tuple[Literal[1], Literal[4], Literal[16]]
    profile_rows_per_fold: Annotated[int, Field(ge=1, le=16)]
    profile_repeats: Annotated[int, Field(ge=1, le=8)]


def load_plan() -> Plan:
    return Plan.model_validate_json(PLAN.read_bytes())
