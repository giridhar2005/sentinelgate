"""Bounded, process-local observation with no provider or billing dependencies."""

from __future__ import annotations

import asyncio
import logging
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Lock
from typing import Any, Literal

from pydantic import Field

from sentinelgate.core.runtime_metrics import Event, RuntimeMetrics, Stage
from sentinelgate.services.observation_artifact import Record, load_artifact
from sentinelgate.services.observation_features import engineered, parse_prompt
from sentinelgate.services.observation_score import SignedRidge

logger = logging.getLogger("sentinelgate.routing_observation")
DEADLINE_SECONDS = 0.002
MAX_OBSERVATION_CHARS = 4096


class Settings(Record):
    mode: Literal["disabled", "observation_only"] = "disabled"
    artifact_path: str = Field(default="", max_length=4096, repr=False)
    artifact_sha256: str = Field(default="", max_length=64)


class RoutingObserver:
    """Own one worker and at most one submitted feature extraction."""

    def __init__(self, scorer: SignedRidge, metrics: RuntimeMetrics) -> None:
        self.scorer = scorer
        self.metrics = metrics
        self._pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="sentinel-observe")
        self._lock = Lock()
        self._running = False
        self._closed = False

    @classmethod
    def start(cls, raw: object, metrics: RuntimeMetrics) -> RoutingObserver | None:
        if raw is None:
            return None
        try:
            settings = Settings.model_validate(raw)
        except ValueError:
            metrics.event(Event.OBSERVATION_CONFIG_ERROR)
            logger.warning("Routing observation unavailable (invalid configuration)")
            return None
        if settings.mode == "disabled":
            return None
        started = time.monotonic()
        try:
            if not settings.artifact_path:
                raise ValueError("A local authorized artifact is required.")
            scorer = SignedRidge.compile(
                load_artifact(Path(settings.artifact_path), settings.artifact_sha256)
            )
            service = cls(scorer, metrics)
        except Exception:
            metrics.event(Event.OBSERVATION_LOAD_ERROR)
            logger.warning("Routing observation unavailable (artifact initialization failed)")
            return None
        finally:
            metrics.observe(Stage.OBSERVATION_LOAD, time.monotonic() - started)
        metrics.event(Event.OBSERVATION_AVAILABLE_V1)
        return service

    def offer(self, messages: list[dict[str, Any]], metadata: dict[str, Any] | None) -> None:
        submitted = time.monotonic()
        if len(messages) != 1 or metadata is None:
            self.metrics.event(Event.OBSERVATION_UNSUPPORTED)
            return
        message = messages[0]
        text = message.get("content")
        classification = metadata.get("classification")
        if (
            set(message) != {"role", "content"}
            or message["role"] != "user"
            or not isinstance(text, str)
            or len(text) > MAX_OBSERVATION_CHARS
            or classification not in ("simple", "complex")
        ):
            self.metrics.event(Event.OBSERVATION_UNSUPPORTED)
            return
        with self._lock:
            if self._closed or self._running:
                self.metrics.event(Event.OBSERVATION_BUSY)
                return
            self._running = True
            try:
                self._pool.submit(self._work, text, classification == "complex", submitted)
            except Exception:
                self._running = False
                # The executor can enqueue before worker initialization fails.
                # Stop accepting work until this instance is shut down.
                self._closed = True
                self.metrics.event(Event.OBSERVATION_ERROR)

    def _work(self, text: str, heuristic_strong: bool, submitted: float) -> None:
        try:
            start = time.monotonic()
            self.metrics.observe(Stage.OBSERVATION_QUEUE, start - submitted)
            if start - submitted >= DEADLINE_SECONDS:
                self.metrics.observe(Stage.OBSERVATION_COMPLETE, start - submitted)
                self.metrics.event(Event.OBSERVATION_DEADLINE)
                return
            try:
                prompt = parse_prompt(text)
            except ValueError:
                self.metrics.event(Event.OBSERVATION_UNSUPPORTED)
                return
            vector = engineered(prompt)
            after_features = time.monotonic()
            self.metrics.observe(Stage.OBSERVATION_FEATURES, after_features - start)
            score = self.scorer.score(vector)
            after_score = time.monotonic()
            self.metrics.observe(Stage.OBSERVATION_SCORE, after_score - after_features)
            probability = self.scorer.cutoff.decide(score)
            finished = time.monotonic()
            self.metrics.observe(Stage.OBSERVATION_DECISION, finished - after_score)
            self.metrics.observe(Stage.OBSERVATION_COMPLETE, finished - submitted)
            if finished - submitted >= DEADLINE_SECONDS:
                self.metrics.event(Event.OBSERVATION_DEADLINE)
            else:
                self.metrics.event(Event.OBSERVATION_RECOMMENDATION)
                if 0 < probability < 1:
                    self.metrics.event(Event.OBSERVATION_TIE)
                else:
                    self.metrics.event(
                        Event.OBSERVATION_AGREED
                        if probability == heuristic_strong
                        else Event.OBSERVATION_DISAGREED
                    )
        except Exception:
            self.metrics.event(Event.OBSERVATION_ERROR)
        finally:
            with self._lock:
                self._running = False

    async def close(self) -> None:
        with self._lock:
            self._closed = True
        await asyncio.to_thread(self._pool.shutdown, wait=True, cancel_futures=True)
