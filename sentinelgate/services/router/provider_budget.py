"""Reserve funds at the provider boundary before handing work to the network."""

from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncGenerator, AsyncIterator
from contextlib import aclosing, asynccontextmanager
from dataclasses import dataclass
from decimal import ROUND_CEILING, Decimal
from typing import Any, TypeVar

import httpx

from sentinelgate.core.runtime_metrics import Event, Stage, event, timed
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
_Result = TypeVar("_Result")


async def _drain_durable_task(task: asyncio.Task[_Result]) -> _Result:
    """Defer repeated caller cancellation until the SQLite operation resolves."""
    while not task.done():
        try:
            await asyncio.shield(task)
        except asyncio.CancelledError:
            # Cancelling the await does not stop a transaction running in a thread.
            continue
    return task.result()


def _cost_ns(prompt: int, output: int, prices: tuple[float, float]) -> int:
    amount = (Decimal(str(prices[0])) * prompt + Decimal(str(prices[1])) * output) * (
        NANODOLLARS // 1_000_000
    )
    return int(amount.to_integral_value(rounding=ROUND_CEILING))


@dataclass
class ProviderAttempt:
    ledger: AttemptLedger
    attempt_id: str
    prices: tuple[float, float]
    finished: bool = False

    async def finish(self, state: FinalState, amount_ns: int = 0) -> None:
        if self.finished:
            return

        async def finalize() -> None:
            with timed(Stage.BUDGET_SETTLEMENT):
                applied = await asyncio.to_thread(
                    self.ledger.finalize, self.attempt_id, state, amount_ns
                )
            self.finished = True
            if applied:
                event(
                    {
                        "settled": Event.BUDGET_SETTLED,
                        "released": Event.BUDGET_RELEASED,
                        "uncertain": Event.BUDGET_UNCERTAIN,
                    }[state]
                )

        settlement = asyncio.create_task(finalize())
        try:
            await asyncio.shield(settlement)
        except asyncio.CancelledError:
            await _drain_durable_task(settlement)
            raise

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
        event(Event.BUDGET_DENIED)
        raise BudgetAdmissionError("No billing rates configured for this provider model.")
    try:
        prompt = len(json.dumps(payload, ensure_ascii=False, allow_nan=False).encode("utf-8"))
        prompt += 64 + 16 * len(request_data.get("messages", []))
        output = positive_int(
            request_data.get("max_completion_tokens") or request_data.get("max_tokens", 2048)
        )
        estimate = _cost_ns(prompt, output * positive_int(request_data.get("n", 1), 16), prices)
    except (ValueError, TypeError, RecursionError) as exc:
        event(Event.BUDGET_DENIED)
        raise BudgetAdmissionError("Unable to estimate provider usage.") from exc

    # Keep cancellation behind the durable reservation and its release if no bytes can be sent.
    async def reserve() -> str:
        with timed(Stage.BUDGET_RESERVATION):
            try:
                attempt_id = await asyncio.to_thread(
                    ledger.reserve, scope, provider, model, estimate
                )
            except BudgetAdmissionError:
                event(Event.BUDGET_DENIED)
                raise
        event(Event.BUDGET_RESERVED)
        return attempt_id

    admission = asyncio.create_task(reserve())
    try:
        attempt_id = await asyncio.shield(admission)
    except asyncio.CancelledError:
        try:
            attempt_id = await _drain_durable_task(admission)
        except BudgetAdmissionError:
            pass
        else:
            await ProviderAttempt(ledger, attempt_id, prices).finish("released")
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
