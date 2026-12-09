from __future__ import annotations

import asyncio
import logging
from collections.abc import AsyncGenerator
from typing import Any, Callable, Coroutine, Dict, Tuple, Union

from sentinelgate.services.accounting import BudgetAdmissionError
from sentinelgate.services.router.contracts import ProviderUnavailable, UnsupportedCapability

logger = logging.getLogger("sentinelgate.router.hedging")


async def execute_hedged_request(
    request_data: Dict[str, Any],
    execute_request_fn: Callable[
        [Dict[str, Any], bool],
        Coroutine[Any, Any, Tuple[Union[Dict[str, Any], AsyncGenerator[str, None]], str, str]],
    ],
    resolve_model_fn: Callable[[str, Any], Tuple[str, str, list[str]]],
    available_providers: Dict[str, Any],
    record_winner_primary_fn: Callable[[], None],
    record_winner_secondary_fn: Callable[[], None],
    record_hedged_triggered_fn: Callable[[], None],
    hedge_delay_sec: float = 0.45,
) -> Tuple[Union[Dict[str, Any], AsyncGenerator[str, None]], str, str, Dict[str, Any]]:
    """Speculative Latency Hedging (Google Tail at Scale p99 Slasher).

    Races the primary upstream request against a concurrent secondary hedge if the primary
    exceeds hedge_delay_sec. Slashes p99 tail latencies caused by upstream queuing delays.
    """
    primary_task = asyncio.create_task(execute_request_fn(request_data, False))
    tasks = [primary_task]
    try:
        done, _ = await asyncio.wait([primary_task], timeout=hedge_delay_sec)
        if primary_task in done:
            res, p, m = await primary_task
            record_winner_primary_fn()
            return (
                res,
                p,
                m,
                {"hedged_triggered": False, "winner": "primary", "delay_sec": hedge_delay_sec},
            )

        record_hedged_triggered_fn()
        requested_model = request_data.get("model", "gpt-4o-mini")
        primary_provider, _, fallbacks = resolve_model_fn(
            requested_model, request_data.get("messages")
        )
        hedge_model = requested_model
        if fallbacks:
            hedge_model = fallbacks[0]
        elif primary_provider != "groq" and "groq" in available_providers:
            hedge_model = "groq/llama-3.1-8b-instant"
        elif primary_provider != "gemini" and "gemini" in available_providers:
            hedge_model = "gemini/gemini-1.5-flash"
        elif primary_provider != "openai" and "openai" in available_providers:
            hedge_model = "openai/gpt-4o-mini"

        hedge_payload = {**request_data, "model": hedge_model}
        hedge_task = asyncio.create_task(execute_request_fn(hedge_payload, False))
        tasks.append(hedge_task)
        pending = set(tasks)
        errors: list[Exception] = []
        while pending:
            completed, pending = await asyncio.wait(pending, return_when=asyncio.FIRST_COMPLETED)
            # If both finish in the same event-loop tick, prefer the primary.
            for task in sorted(completed, key=lambda t: t is not primary_task):
                try:
                    res, p, m = task.result()
                except Exception as exc:
                    errors.append(exc)
                    logger.warning("Hedge runner failed: %s", type(exc).__name__)
                    continue
                is_hedge = task is hedge_task
                meta: Dict[str, Any] = {
                    "hedged_triggered": True,
                    "winner": "hedge" if is_hedge else "primary",
                    "delay_sec": hedge_delay_sec,
                }
                if is_hedge:
                    record_winner_secondary_fn()
                    meta["hedge_provider"] = p
                    return res, f"{p}(hedged)", m, meta
                record_winner_primary_fn()
                return res, p, m, meta

        if errors and all(isinstance(e, BudgetAdmissionError) for e in errors):
            raise BudgetAdmissionError("Insufficient unreserved budget for either runner")
        if errors and all(isinstance(e, UnsupportedCapability) for e in errors):
            raise errors[0]
        if errors and all(isinstance(e, TimeoutError) for e in errors):
            raise TimeoutError("Both hedged routes exceeded their deadlines.")
        raise ProviderUnavailable("No hedged route completed.")
    finally:
        for task in tasks:
            if not task.done():
                task.cancel()
        # Observe completed failures too, and await cleanup on caller cancellation.
        await asyncio.gather(*tasks, return_exceptions=True)
