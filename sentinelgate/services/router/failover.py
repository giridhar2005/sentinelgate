from __future__ import annotations

import json
import logging
import uuid
from collections.abc import AsyncGenerator
from contextlib import aclosing
from typing import Any, Callable, Dict, List, Optional, Tuple, Union

import httpx

from sentinelgate.services.accounting import AttemptLedger, BillingScope, BudgetAdmissionError
from sentinelgate.services.router.contracts import (
    UnsupportedCapability,
    UpstreamProtocolError,
    object_value,
    reported_usage,
)
from sentinelgate.services.router.provider_budget import (
    account_stream,
    provider_attempt,
)
from sentinelgate.services.router.providers.anthropic import (
    build_anthropic_payload,
    convert_anthropic_to_openai,
)
from sentinelgate.services.router.providers.gemini import (
    build_gemini_payload,
    convert_gemini_to_openai,
)
from sentinelgate.services.router.providers.openai import (
    prepare_openai_request,
    validate_openai_response,
)
from sentinelgate.services.router.providers.sandbox import (
    generate_sandbox_response,
    stream_sandbox_response,
)
from sentinelgate.services.router.sse import iter_sse
from sentinelgate.services.router.stream_protocols import (
    AnthropicStream,
    GeminiStream,
    decode_event,
)

logger = logging.getLogger("sentinelgate.router.failover")


async def read_completion(
    client: httpx.AsyncClient, url: str, headers: dict[str, str], payload: dict[str, Any]
) -> dict[str, Any]:
    async with client.stream(
        "POST", url, headers={**headers, "Accept-Encoding": "identity"}, json=payload, timeout=60.0
    ) as response:
        response.raise_for_status()
        if response.headers.get("content-encoding", "identity").lower() != "identity":
            raise UpstreamProtocolError("Unsupported provider response encoding.")
        body = bytearray()
        async for chunk in response.aiter_bytes():
            if len(body) + len(chunk) > 2 * 1024 * 1024:
                raise UpstreamProtocolError("Provider response exceeded its byte limit.")
            body.extend(chunk)
    try:
        return object_value(json.loads(body))
    except (ValueError, RecursionError):
        raise UpstreamProtocolError("Malformed provider response JSON.") from None


async def stream_response_lines(
    client: httpx.AsyncClient,
    p_type: str,
    url: str,
    headers: Dict[str, str],
    payload: Dict[str, Any],
    model: str,
) -> AsyncGenerator[str, None]:
    async with client.stream(
        "POST", url, headers={**headers, "Accept-Encoding": "identity"}, json=payload, timeout=60.0
    ) as resp:
        resp.raise_for_status()
        if resp.headers.get("content-encoding", "identity").lower() != "identity":
            raise UpstreamProtocolError("Unsupported encoding for provider event stream.")
        if (
            resp.headers.get("content-type", "").split(";", 1)[0].strip().lower()
            != "text/event-stream"
        ):
            raise UpstreamProtocolError("Provider did not return an event stream.")
        anthropic = AnthropicStream() if p_type == "anthropic" else None
        gemini = GeminiStream() if p_type == "gemini" else None
        async for event in iter_sse(resp.aiter_bytes()):
            if anthropic is not None:
                normalized, done = anthropic.frame(event)
                if done:
                    yield "data: [DONE]\n\n"
                    return
            elif event.data == "[DONE]":
                if gemini is not None and not gemini.complete:
                    raise UpstreamProtocolError("Gemini stream ended before all choices finished.")
                yield "data: [DONE]\n\n"
                return
            elif gemini is not None:
                normalized = gemini.frame(event)
            else:
                normalized = decode_event(event)
                # Attributes outside the neutral stream shape are not forwarded.
                normalized = {k: v for k, v in normalized.items() if k in ("choices", "usage")}
            if normalized is not None:
                yield f"data: {json.dumps(normalized)}\n\n"
        if gemini is not None and gemini.complete:
            yield "data: [DONE]\n\n"
            return
        raise UpstreamProtocolError("Provider stream ended without a terminal event.")


async def execute_failover_loop(
    request_data: Dict[str, Any],
    stream: bool,
    candidates: List[Tuple[str, str]],
    providers: Dict[str, Any],
    client: httpx.AsyncClient,
    is_sandbox: bool,
    chaos_config: Dict[str, Any],
    get_key_fn: Callable[[str], str],
    record_success_fn: Callable[[str], None],
    record_failure_fn: Callable[[str, int], None],
    ledger: AttemptLedger | None = None,
    scope: BillingScope | None = None,
) -> Tuple[Union[Dict[str, Any], AsyncGenerator[str, None]], str, str]:
    last_error: Optional[str] = None
    last_budget_error: BudgetAdmissionError | None = None
    last_capability_error: UnsupportedCapability | None = None
    chaos_enabled = chaos_config.get("enabled", False)
    chaos_target = chaos_config.get("target_provider", "openai")
    chaos_code = chaos_config.get("status_code", 429)
    scope = scope or BillingScope("system", uuid.uuid4().hex)
    request_data = dict(request_data)
    output_limit = request_data.get("max_completion_tokens")
    if output_limit is None:
        output_limit = request_data.get("max_tokens")
    request_data["max_tokens"] = output_limit if output_limit is not None else 2048

    for p, m in candidates:
        if chaos_enabled and p == chaos_target:
            logger.warning(
                f"[CHAOS FAULT INJECTION] Injected HTTP {chaos_code} failure on provider '{p}'"
            )
            record_failure_fn(p, chaos_code)
            last_error = f"Chaos fault injection: simulated HTTP {chaos_code} on {p}"
            continue

        if is_sandbox:
            # Zero-key sandbox simulation
            import asyncio

            await asyncio.sleep(0.015)
            if stream:
                gen = stream_sandbox_response(m, request_data.get("messages", []))
                record_success_fn(p)
                return gen, p, m
            else:
                res_json = generate_sandbox_response(m, p, request_data.get("messages", []))
                record_success_fn(p)
                return res_json, p, m

        p_cfg = providers.get(p)
        p_type = (
            getattr(p_cfg, "type", "openai")
            if hasattr(p_cfg, "type")
            else (p_cfg.get("type", "openai") if isinstance(p_cfg, dict) else "openai")
        )
        base_url = (
            getattr(p_cfg, "base_url", "")
            if hasattr(p_cfg, "base_url")
            else (p_cfg.get("base_url", "") if isinstance(p_cfg, dict) else "")
        ).rstrip("/")
        keys = (
            getattr(p_cfg, "api_keys", [])
            if hasattr(p_cfg, "api_keys")
            else (p_cfg.get("api_keys", []) if isinstance(p_cfg, dict) else [])
        )
        num_keys = max(1, len(keys))

        for _ in range(num_keys):
            api_key = get_key_fn(p)
            headers = {"Content-Type": "application/json"}
            url = ""
            payload = dict(request_data)
            payload.pop("_headers", None)
            payload["model"] = m

            if p_type in ("openai", "openai_compatible", "ollama"):
                url, headers, payload = prepare_openai_request(
                    p_type, base_url, api_key, request_data, m
                )
                payload["stream"] = stream
                if payload.get("max_completion_tokens") is not None:
                    payload.pop("max_tokens", None)
                if stream and p_type == "openai":
                    payload["stream_options"] = {"include_usage": True}
            elif p_type == "anthropic":
                url = f"{base_url}/messages"
                headers["anthropic-version"] = "2023-06-01"
                if api_key:
                    headers["x-api-key"] = api_key
                try:
                    payload = build_anthropic_payload(request_data, m, stream=stream)
                except UnsupportedCapability as exc:
                    last_capability_error = exc
                    break
            elif p_type == "gemini":
                action = "streamGenerateContent?alt=sse" if stream else "generateContent"
                url = f"{base_url}/models/{m}:{action}"
                if api_key:
                    headers["x-goog-api-key"] = api_key
                try:
                    payload = build_gemini_payload(request_data)
                except UnsupportedCapability as exc:
                    last_capability_error = exc
                    break
            else:
                continue

            def attempt_boundary():
                return provider_attempt(
                    ledger, scope, p, m, p_type, url, payload, request_data, providers
                )

            if stream:

                async def stream_attempt():
                    async with attempt_boundary() as attempt:
                        source = stream_response_lines(client, p_type, url, headers, payload, m)
                        async with aclosing(account_stream(source, attempt)) as accounted:
                            async for frame in accounted:
                                if frame.strip() == "data: [DONE]":
                                    record_success_fn(p)
                                yield frame

                return stream_attempt(), p, m
            try:
                async with attempt_boundary() as attempt:
                    res_json = await read_completion(client, url, headers, payload)
                    if attempt is not None:
                        await attempt.settle_usage(reported_usage(res_json, p_type))
                    record_success_fn(p)
                    if p_type == "gemini":
                        res_json = dict(convert_gemini_to_openai(res_json, m))
                    elif p_type == "anthropic":
                        res_json = dict(convert_anthropic_to_openai(res_json, m))
                    else:
                        res_json = validate_openai_response(res_json)
                    return res_json, p, m

            except BudgetAdmissionError as e:
                last_budget_error = e
                continue
            except httpx.HTTPStatusError as e:
                if e.response.status_code in (429, 500, 502, 503):
                    record_failure_fn(p, e.response.status_code)
                    last_error = f"HTTP {e.response.status_code}"
                    continue
                raise RuntimeError(f"Upstream returned HTTP {e.response.status_code}") from None
            except (httpx.ConnectError, httpx.TimeoutException) as e:
                record_failure_fn(p, 503)
                logger.warning("Connection error contacting provider %s (%s)", p, type(e).__name__)
                last_error = type(e).__name__
                break

    if last_budget_error is not None:
        raise last_budget_error
    if last_capability_error is not None and last_error is None:
        raise last_capability_error
    raise RuntimeError(f"All providers and fallbacks exhausted. Last error: {last_error}")
