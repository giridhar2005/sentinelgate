from __future__ import annotations

import time
from dataclasses import dataclass
from threading import Lock
from typing import Any


@dataclass(frozen=True)
class Permit:
    provider: str
    generation: int
    probe: bool


@dataclass
class Circuit:
    failures: int = 0
    reopen_at: float = 0.0
    generation: int = 0
    probing: bool = False


class ProviderCircuitBreaker:
    """Local circuit state with one recovery probe and generation-scoped outcomes."""

    def __init__(self, failure_threshold: int = 2, cooldown_seconds: float = 30.0):
        self.failure_threshold = failure_threshold
        self.cooldown_seconds = cooldown_seconds
        self._circuits: dict[str, Circuit] = {}
        self._lock = Lock()

    def is_available(self, provider: str) -> bool:
        with self._lock:
            circuit = self._circuits.get(provider)
            return circuit is None or not circuit.probing and time.monotonic() >= circuit.reopen_at

    def begin(self, provider: str) -> Permit | None:
        with self._lock:
            circuit = self._circuits.setdefault(provider, Circuit())
            if circuit.probing or time.monotonic() < circuit.reopen_at:
                return None
            probe = circuit.reopen_at != 0.0
            circuit.probing = probe
            return Permit(provider, circuit.generation, probe)

    def finish(self, permit: Permit, outcome: int | None) -> None:
        """Complete a permit with success, provider failure, or an abandoned attempt."""
        with self._lock:
            circuit = self._circuits[permit.provider]
            if circuit.generation != permit.generation:
                return
            if permit.probe:
                circuit.probing = False
            if outcome is None:
                return
            if outcome == 200:
                if permit.probe:
                    circuit.generation += 1
                circuit.failures = 0
                circuit.reopen_at = 0.0
                return
            circuit.failures += 1
            if permit.probe or circuit.failures >= self.failure_threshold or outcome in (429, 503):
                circuit.reopen_at = time.monotonic() + self.cooldown_seconds
                circuit.generation += 1

    def record_success(self, provider: str) -> None:
        with self._lock:
            circuit = self._circuits.setdefault(provider, Circuit())
            self._circuits[provider] = Circuit(generation=circuit.generation + 1)

    def record_failure(self, provider: str, status_code: int = 500) -> None:
        if permit := self.begin(provider):
            self.finish(permit, status_code)

    def filter_available_candidates(
        self, candidates: list[tuple[str, str]]
    ) -> list[tuple[str, str]]:
        return [candidate for candidate in candidates if self.is_available(candidate[0])]

    def get_statuses(self, configured_providers: dict[str, Any]) -> dict[str, Any]:
        with self._lock:
            now = time.monotonic()
            result = {}
            for name, config in configured_providers.items():
                circuit = self._circuits.get(name, Circuit())
                remaining = max(0.0, circuit.reopen_at - now)
                keys = config.get("api_keys", []) if isinstance(config, dict) else config.api_keys
                result[name] = {
                    "status": "cooldown"
                    if remaining
                    else "half_open"
                    if circuit.reopen_at
                    else "healthy",
                    "failures": circuit.failures,
                    "cooldown_remaining_sec": round(remaining, 1),
                    "keys_count": sum(bool(key) and not str(key).startswith("${") for key in keys),
                }
            return result
