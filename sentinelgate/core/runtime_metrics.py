from __future__ import annotations

import logging
import math
import time
from bisect import bisect_left
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from enum import StrEnum
from threading import Lock

logger = logging.getLogger("sentinelgate.runtime_metrics")

_BUCKETS = (
    0.0001,
    0.0005,
    0.001,
    0.002,
    0.0025,
    0.005,
    0.01,
    0.025,
    0.05,
    0.1,
    0.25,
    0.5,
    1,
    2.5,
    5,
    10,
    30,
    90,
)


class Stage(StrEnum):
    ADMISSION = "admission"
    WORKER_QUEUE = "worker_queue"
    ROUTING = "routing"
    CACHE_LOOKUP = "cache_lookup"
    EMBEDDING = "embedding"
    PROVIDER_ATTEMPT = "provider_attempt"
    UPSTREAM_TTFT = "upstream_ttft"
    CLIENT_TTFT = "client_ttft"
    COMPLETION = "completion"
    BUDGET_RESERVATION = "budget_reservation"
    BUDGET_SETTLEMENT = "budget_settlement"
    OBSERVATION_LOAD = "observation_load"
    OBSERVATION_QUEUE = "observation_queue"
    OBSERVATION_FEATURES = "observation_features"
    OBSERVATION_SCORE = "observation_score"
    OBSERVATION_DECISION = "observation_decision"
    OBSERVATION_COMPLETE = "observation_complete"


class Event(StrEnum):
    ADMITTED = "admitted"
    SUCCEEDED = "succeeded"
    REJECTED = "rejected"
    FAILED = "failed"
    CANCELLED = "cancelled"
    TIMED_OUT = "timed_out"
    ADMISSION_SATURATED = "admission_saturated"
    WORKERS_SATURATED = "workers_saturated"
    CACHE_EXACT = "cache_exact"
    CACHE_SEMANTIC = "cache_semantic"
    CACHE_MISS = "cache_miss"
    CACHE_BYPASS = "cache_bypass"
    CACHE_ERROR = "cache_error"
    EMBEDDING_ERROR = "embedding_error"
    PROVIDER_ATTEMPT = "provider_attempt"
    PROVIDER_ADDITIONAL_ATTEMPT = "provider_additional_attempt"
    PROVIDER_TIMEOUT = "provider_timeout"
    HEDGE_TRIGGERED = "hedge_triggered"
    BUDGET_RESERVED = "budget_reserved"
    BUDGET_DENIED = "budget_denied"
    BUDGET_SETTLED = "budget_settled"
    BUDGET_RELEASED = "budget_released"
    BUDGET_UNCERTAIN = "budget_uncertain"
    OBSERVATION_AVAILABLE_V1 = "observation_available_ridge_v1"
    OBSERVATION_CONFIG_ERROR = "observation_config_error"
    OBSERVATION_LOAD_ERROR = "observation_load_error"
    OBSERVATION_UNSUPPORTED = "observation_unsupported"
    OBSERVATION_BUSY = "observation_busy"
    OBSERVATION_ERROR = "observation_error"
    OBSERVATION_DEADLINE = "observation_deadline"
    OBSERVATION_RECOMMENDATION = "observation_recommendation"
    OBSERVATION_TIE = "observation_tie"
    OBSERVATION_AGREED = "observation_agreed"
    OBSERVATION_DISAGREED = "observation_disagreed"


class RuntimeMetrics:
    """Per-app fixed storage for monotonic timings and finite event dimensions."""

    def __init__(self) -> None:
        self._lock = Lock()
        self._buckets = {stage: [0] * (len(_BUCKETS) + 1) for stage in Stage}
        self._seconds = dict.fromkeys(Stage, 0.0)
        self._events = dict.fromkeys(Event, 0)
        self._errors = 0

    def observe(self, stage: Stage, seconds: float) -> None:
        try:
            if not math.isfinite(seconds) or seconds < 0:
                raise ValueError("Invalid runtime timing.")
            with self._lock:
                self._buckets[stage][bisect_left(_BUCKETS, seconds)] += 1
                self._seconds[stage] += seconds
        except Exception:
            self._report_failure()

    def event(self, event: Event) -> None:
        try:
            with self._lock:
                self._events[event] += 1
        except Exception:
            self._report_failure()

    def _report_failure(self) -> None:
        with self._lock:
            self._errors += 1
            first = self._errors == 1
        if first:
            logger.warning("Runtime metric observation failed")

    def prometheus(self) -> list[str]:
        with self._lock:
            histograms = [
                (stage, tuple(counts), self._seconds[stage])
                for stage, counts in self._buckets.items()
            ]
            events = tuple(self._events.items())
            errors = self._errors
        name = "sentinelgate_runtime_stage_seconds"
        lines = [
            f"# HELP {name} Process-local monotonic stage observations.",
            f"# TYPE {name} histogram",
        ]
        for stage, counts, total in histograms:
            running = 0
            for boundary, count in zip((*_BUCKETS, "+Inf"), counts, strict=True):
                running += count
                lines.append(f'{name}_bucket{{stage="{stage}",le="{boundary}"}} {running}')
            lines.extend(
                (
                    f'{name}_count{{stage="{stage}"}} {running}',
                    f'{name}_sum{{stage="{stage}"}} {total}',
                )
            )
        lines.extend(
            (
                "# HELP sentinelgate_runtime_events_total Process-local runtime events.",
                "# TYPE sentinelgate_runtime_events_total counter",
            )
        )
        lines.extend(
            f'sentinelgate_runtime_events_total{{event="{event}"}} {count}'
            for event, count in events
        )
        lines.extend(
            (
                "# TYPE sentinelgate_runtime_observation_errors_total counter",
                f"sentinelgate_runtime_observation_errors_total {errors}",
            )
        )
        return lines


current_metrics: ContextVar[RuntimeMetrics | None] = ContextVar("runtime_metrics", default=None)


def observe(stage: Stage, seconds: float) -> None:
    metrics = current_metrics.get()
    if metrics is not None:
        metrics.observe(stage, seconds)


def event(kind: Event) -> None:
    metrics = current_metrics.get()
    if metrics is not None:
        metrics.event(kind)


@contextmanager
def timed(stage: Stage) -> Iterator[None]:
    started = time.monotonic()
    try:
        yield
    finally:
        observe(stage, time.monotonic() - started)
