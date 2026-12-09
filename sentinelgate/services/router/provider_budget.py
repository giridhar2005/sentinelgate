"""Reserve funds at the provider boundary before handing work to the network."""

from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncGenerator, AsyncIterator
from contextlib import aclosing, asynccontextmanager
from dataclasses import dataclass
from decimal import ROUND_CEILING, Decimal
from typing import Any

import httpx

from sentinelgate.services.accounting import (
    NANODOLLARS,
    AttemptLedger,
    BillingScope,
    BudgetAdmissionError,
    FinalState,
)
from sentinelgate.services.request_policy import positive_int
from sentinelgate.services.router.providers.base import get_model_pricing

_REJECTED = {400, 401, 403, 404, 405, 413, 415, 422, 429}


def _cost_ns(prompt: int, output: int, prices: tuple[float, float]) -> int:
    amount = (Decimal(str(prices[0])) * prompt + Decimal(str(prices[1])) * output) * (
        NANODOLLARS // 1_000_000
    )
    return int(amount.to_integral_value(rounding=ROUND_CEILING))


def reported_usage(data: dict[str, Any], provider_type: str) -> dict[str, Any]:
    """Read actual upstream counters before adapters synthesize missing telemetry."""
    if provider_type == "anthropic":
        usage = data.get("usage")
        if not isinstance(usage, dict):
            return {}
        base = usage.get("input_tokens")
        additions = [
            usage.get(key, 0) for key in ("cache_creation_input_tokens", "cache_read_input_tokens")
        ]
        input_tokens = (
            base + sum(additions)
            if all(type(v) is int and v >= 0 for v in [base, *additions])
            else None
        )
        return {"prompt_tokens": input_tokens, "completion_tokens": usage.get("output_tokens")}
    if provider_type == "gemini":
        usage = data.get("usageMetadata")
        if not isinstance(usage, dict):
            return {}
        output = usage.get("candidatesTokenCount")
        thought = usage.get("thoughtsTokenCount", 0)
        output_tokens = (
            output + thought if all(type(v) is int and v >= 0 for v in (output, thought)) else None
        )
        return {"prompt_tokens": usage.get("promptTokenCount"), "completion_tokens": output_tokens}
    usage = data.get("usage")
    return usage if isinstance(usage, dict) else {}


@dataclass
class ProviderAttempt:
    ledger: AttemptLedger
    attempt_id: str
    prices: tuple[float, float]
    finished: bool = False

    async def finish(self, state: FinalState, amount_ns: int = 0) -> None:
        if not self.finished:
            await asyncio.to_thread(self.ledger.finalize, self.attempt_id, state, amount_ns)
            self.finished = True

    async def settle_usage(self, usage: dict[str, Any]) -> None:
        prompt, output = usage.get("prompt_tokens"), usage.get("completion_tokens")
        if (
            type(prompt) is int
            and type(output) is int
            and 0 <= min(prompt, output) <= max(prompt, output) <= 1_000_000_000
        ):
            await self.finish("settled", _cost_ns(prompt, output, self.prices))


@asynccontextmanager
async def provider_attempt(
    ledger: AttemptLedger | None,
    scope: BillingScope,
    provider: str,
    model: str,
    provider_type: str,
    url: str,
    payload: dict[str, Any],
    request_data: dict[str, Any],
    providers: dict[str, Any],
) -> AsyncIterator[ProviderAttempt | None]:
    if (
        ledger is None
        or (provider_type == "ollama" or provider == "lmstudio")
        and httpx.URL(url).host in {"127.0.0.1", "localhost", "::1"}
    ):
        yield None
        return
    prices = get_model_pricing(provider, model, providers, use_fallback=False)
    if prices == (0.0, 0.0):
        raise BudgetAdmissionError("No billing rates configured for this provider model.")
    try:
        prompt = len(json.dumps(payload, ensure_ascii=False, allow_nan=False).encode("utf-8"))
        prompt += 64 + 16 * len(request_data.get("messages", []))
        output = positive_int(
            request_data.get("max_completion_tokens") or request_data.get("max_tokens", 2048)
        )
        estimate = _cost_ns(prompt, output * positive_int(request_data.get("n", 1), 16), prices)
    except (ValueError, TypeError, RecursionError) as exc:
        raise BudgetAdmissionError("Unable to estimate provider usage.") from exc

    # A cancelled caller must observe the outcome of SQLite admission before it exits.
    admission = asyncio.create_task(
        asyncio.to_thread(ledger.reserve, scope, provider, model, estimate)
    )
    try:
        attempt_id = await asyncio.shield(admission)
    except asyncio.CancelledError:
        try:
            attempt_id = await admission
        except BudgetAdmissionError:
            pass
        else:
            await asyncio.to_thread(ledger.finalize, attempt_id, "released")
        raise

    attempt = ProviderAttempt(ledger, attempt_id, prices)
    try:
        yield attempt
    except (httpx.ConnectError, httpx.ConnectTimeout):
        await attempt.finish("released")
        raise
    except httpx.HTTPStatusError as exc:
        if exc.response.status_code in _REJECTED:
            await attempt.finish("released")
        raise
    finally:
        # An interrupted or unreported upstream attempt may still have incurred cost.
        await attempt.finish("uncertain")


async def account_stream(
    source: AsyncGenerator[str, None],
    attempt: ProviderAttempt | None,
) -> AsyncGenerator[str, None]:
    usage: dict[str, Any] = {}
    async with aclosing(source):
        async for frame in source:
            if attempt is not None and frame.startswith("data:"):
                payload = frame[5:].strip()
                if payload == "[DONE]":
                    await attempt.settle_usage(usage)
                else:
                    try:
                        parsed = json.loads(payload)
                    except ValueError:
                        parsed = None
                    counters = parsed.get("usage") if isinstance(parsed, dict) else None
                    if isinstance(counters, dict):
                        usage.update(
                            {key: value for key, value in counters.items() if value is not None}
                        )
            yield frame
