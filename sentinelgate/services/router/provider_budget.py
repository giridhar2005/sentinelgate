"""Provider-attempt reservations, with conservative treatment of unknown billing."""

from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncGenerator
from dataclasses import dataclass
from typing import Any, Dict, Optional, Tuple

import httpx

from sentinelgate.services.budget import BudgetManager
from sentinelgate.services.router.providers.base import get_model_pricing


class BudgetAdmissionError(RuntimeError):
    """There is insufficient unreserved budget for an upstream attempt."""


class BudgetInputError(ValueError):
    """The request cannot be assigned a valid token allowance."""


def _positive_int(value: Any) -> int:
    if type(value) is not int or not 1 <= value <= 1_000_000:
        raise BudgetInputError("Invalid token or completion count")
    return value


def estimated_tokens(payload: Dict[str, Any]) -> Tuple[int, int]:
    # UTF-8 size is a conservative text estimate, not a model-specific tokenizer.
    prompt = len(json.dumps(payload, ensure_ascii=False).encode("utf-8"))
    prompt += 16 * (len(payload.get("messages", [])) + 1)
    output = _positive_int(payload.get("max_tokens", 2048))
    if payload.get("max_completion_tokens") is not None:
        output = max(output, _positive_int(payload["max_completion_tokens"]))
    return prompt, output * _positive_int(payload.get("n") or 1)


def reported_usage(data: Dict[str, Any], provider_type: str) -> Dict[str, Any]:
    """Read only actual upstream counters, never adapter-generated estimates."""
    if provider_type == "anthropic":
        raw = data.get("usage") or {}
        return {
            "prompt_tokens": raw.get("input_tokens"),
            "completion_tokens": raw.get("output_tokens"),
        }
    if provider_type == "gemini":
        raw = data.get("usageMetadata") or {}
        return {
            "prompt_tokens": raw.get("promptTokenCount"),
            "completion_tokens": raw.get("candidatesTokenCount"),
        }
    return data.get("usage") or {}


@dataclass
class AttemptBudget:
    manager: BudgetManager
    reservation_id: Optional[str]
    input_price: float
    output_price: float

    async def settle(self, usage: Dict[str, Any]) -> bool:
        if not isinstance(usage, dict):
            return False
        prompt = usage.get("prompt_tokens")
        completion = usage.get("completion_tokens")
        if type(prompt) is not int or type(completion) is not int or min(prompt, completion) < 0:
            return False
        cost = (prompt * self.input_price + completion * self.output_price) / 1_000_000
        if self.reservation_id is None:
            await asyncio.to_thread(self.manager.record_spend, cost)
            return True
        return await asyncio.to_thread(self.manager.settle, self.reservation_id, cost)

    async def release(self) -> None:
        if self.reservation_id is not None:
            await asyncio.to_thread(self.manager.release, self.reservation_id)


async def admit_attempt(
    manager: Optional[BudgetManager],
    enforce: bool,
    provider: str,
    model: str,
    payload: Dict[str, Any],
    providers: Dict[str, Any],
) -> Optional[AttemptBudget]:
    if manager is None:
        return None
    input_price, output_price = get_model_pricing(provider, model, providers)
    reservation_id = None
    if enforce:
        prompt, completion = estimated_tokens(payload)
        estimate = (prompt * input_price + completion * output_price) / 1_000_000
        reservation_id = await asyncio.to_thread(manager.reserve, estimate)
        if reservation_id is None:
            raise BudgetAdmissionError("Insufficient unreserved budget")
    return AttemptBudget(manager, reservation_id, input_price, output_price)


async def billable_stream(
    source: AsyncGenerator[str, None], attempt: AttemptBudget
) -> AsyncGenerator[str, None]:
    """Settle only on a terminal event with both actual usage counters."""
    usage: Dict[str, Any] = {}
    try:
        async for frame in source:
            line = frame.strip()
            if line.startswith("data:"):
                payload = line[5:].strip()
                if payload == "[DONE]":
                    await attempt.settle(usage)
                else:
                    try:
                        chunk = json.loads(payload)
                        if isinstance(chunk, dict) and isinstance(chunk.get("usage"), dict):
                            usage.update(
                                {k: v for k, v in chunk["usage"].items() if v is not None}
                            )
                    except (ValueError, TypeError):
                        pass
            yield frame
            if line == "data: [DONE]":
                return
    except httpx.HTTPStatusError as exc:
        if exc.response.status_code in (400, 401, 403, 404, 422, 429):
            await attempt.release()
        raise
    finally:
        await source.aclose()
