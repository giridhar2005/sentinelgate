"""Regression tests for the research-only runtime histogram export."""

import json

from benchmarks.runtime_lab import stage_delta, stage_snapshot
from sentinelgate.core.runtime_metrics import RuntimeMetrics, Stage


def test_stage_delta_exports_overflow_as_standard_json_null() -> None:
    metrics = RuntimeMetrics()
    before = stage_snapshot(metrics)
    metrics.observe(Stage.COMPLETION, 91.0)

    row = stage_delta(before, stage_snapshot(metrics))[Stage.COMPLETION]

    assert row["count"] == 1
    assert row["p99_upper_bound_ms"] is None
    assert json.loads(json.dumps(row, allow_nan=False))["p99_upper_bound_ms"] is None
