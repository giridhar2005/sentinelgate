"""Minimal integration adapters showing SentinelGate alongside E2B and DeepInfra."""

from __future__ import annotations

from typing import Any, Callable, Dict, Tuple

from sentinelgate.services.agent_guard import AgentToolGuard

DEEPINFRA_OPENAI_BASE_URL = "https://api.deepinfra.com/v1/openai"


def build_deepinfra_provider_config(
    api_key_env: str = "DEEPINFRA_API_KEY",
    model_id: str = "meta-llama/Llama-3.3-70B-Instruct",
) -> Dict[str, Any]:
    """Return a SentinelGate provider config block targeting DeepInfra's OpenAI API."""
    return {
        "deepinfra": {
            "type": "openai_compatible",
            "base_url": DEEPINFRA_OPENAI_BASE_URL,
            "api_keys": [f"${{{api_key_env}}}"],
            "models": {
                model_id: {
                    "input_cost_per_m": 0.23,
                    "output_cost_per_m": 0.40,
                    "fallbacks": [],
                }
            },
        }
    }


def guarded_sandbox_run(
    command: str,
    executor: Callable[[str], Any],
) -> Tuple[bool, Any]:
    """Inspect a command with SentinelGate before dispatching it to a sandbox runner like E2B.

    Returns ``(True, result)`` when safe, or ``(False, threat_reason)`` when blocked pre-execution.
    """
    is_safe, threat, detail = AgentToolGuard.inspect_text_payload(command)
    if not is_safe:
        return False, {"threat": threat, "detail": detail}
    return True, executor(command)
