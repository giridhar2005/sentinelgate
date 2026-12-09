from __future__ import annotations

import json
import logging
import time
import uuid
from collections.abc import AsyncGenerator
from contextlib import aclosing
from typing import Any, Callable, Dict, List, Optional, Tuple, Union

import httpx

from sentinelgate.services.accounting import AttemptLedger, BillingScope, BudgetAdmissionError
from sentinelgate.services.router.provider_budget import (
    account_stream,
    provider_attempt,
    reported_usage,
)
from sentinelgate.services.router.providers.anthropic import (
    build_anthropic_payload,
    convert_anthropic_to_openai,
)
from sentinelgate.services.router.providers.gemini import (
    build_gemini_payload,
    convert_gemini_to_openai,
)
from sentinelgate.services.router.providers.sandbox import (
    generate_sandbox_response,
    stream_sandbox_response,
)

logger = logging.getLogger("sentinelgate.router.failover")


async def stream_response_lines(
    client: httpx.AsyncClient,
    p_type: str,
    url: str,
    headers: Dict[str, str],
    payload: Dict[str, Any],
    model: str,
) -> AsyncGenerator[str, None]:
    req_id = f"chatcmpl-{uuid.uuid4().hex[:12]}"
    if p_type in ("openai", "openai_compatible", "ollama"):
        payload["stream"] = True

    async with client.stream("POST", url, headers=headers, json=payload, timeout=60.0) as resp:
        resp.raise_for_status()
        gemini_finished = False
        async for line in resp.aiter_lines():
            if not line:
                continue
            if p_type == "gemini":
                if line.startswith("data: "):
                    data_str = line[6:].strip()
                    if data_str == "[DONE]":
                        yield "data: [DONE]\n\n"
                        return
                    try:
                        g_data = json.loads(data_str)
                        candidate = (g_data.get("candidates") or [{}])[0]
                        parts = candidate.get("content", {}).get("parts", [])
                        finish = {
                            "STOP": "stop",
                            "MAX_TOKENS": "length",
                            "SAFETY": "content_filter",
                        }.get(candidate.get("finishReason"))
                        gemini_finished = gemini_finished or finish is not None
                        usage = g_data.get("usageMetadata") or {}
                        text = parts[0].get("text", "") if parts else ""
                        chunk = {
                            "id": req_id,
                            "object": "chat.completion.chunk",
                            "created": int(time.time()),
                            "model": model,
                            "choices": [
                                {"index": 0, "delta": {"content": text}, "finish_reason": finish}
                            ]
                            if candidate
                            else [],
                            "usage": {
                                "prompt_tokens": usage.get("promptTokenCount"),
                                "completion_tokens": usage.get("candidatesTokenCount"),
                            },
                        }
                        yield f"data: {json.dumps(chunk)}\n\n"
                    except Exception:
                        continue
            elif p_type == "anthropic":
                if line.startswith("data: "):
                    data_str = line[6:].strip()
                    if data_str == "[DONE]":
                        yield "data: [DONE]\n\n"
                        return
                    try:
                        a_data = json.loads(data_str)
                        evt_type = a_data.get("type")
                        if evt_type == "message_start":
                            usage = a_data.get("message", {}).get("usage", {})
                            yield f"data: {json.dumps({'choices': [], 'usage': {'prompt_tokens': usage.get('input_tokens')}})}\n\n"
                        elif evt_type == "content_block_start":
                            block = a_data.get("content_block", {})
                            if block.get("type") == "tool_use":
                                chunk = {
                                    "id": req_id,
                                    "object": "chat.completion.chunk",
                                    "created": int(time.time()),
                                    "model": model,
                                    "choices": [
                                        {
                                            "index": 0,
                                            "delta": {
                                                "role": "assistant",
                                                "tool_calls": [
                                                    {
                                                        "index": a_data.get("index", 0),
                                                        "id": block.get("id"),
                                                        "type": "function",
                                                        "function": {
                                                            "name": block.get("name"),
                                                            "arguments": "",
                                                        },
                                                    }
                                                ],
                                            },
                                            "finish_reason": None,
                                        }
                                    ],
                                }
                                yield f"data: {json.dumps(chunk)}\n\n"
                        elif evt_type == "content_block_delta":
                            delta_data = a_data.get("delta", {})
                            d_type = delta_data.get("type")
                            if d_type == "text_delta":
                                delta_text = delta_data.get("text", "")
                                chunk = {
                                    "id": req_id,
                                    "object": "chat.completion.chunk",
                                    "created": int(time.time()),
                                    "model": model,
                                    "choices": [
                                        {
                                            "index": 0,
                                            "delta": {"content": delta_text},
                                            "finish_reason": None,
                                        }
                                    ],
                                }
                                yield f"data: {json.dumps(chunk)}\n\n"
                            elif d_type == "input_json_delta":
                                partial_json = delta_data.get("partial_json", "")
                                chunk = {
                                    "id": req_id,
                                    "object": "chat.completion.chunk",
                                    "created": int(time.time()),
                                    "model": model,
                                    "choices": [
                                        {
                                            "index": 0,
                                            "delta": {
                                                "tool_calls": [
                                                    {
                                                        "index": a_data.get("index", 0),
                                                        "function": {"arguments": partial_json},
                                                    }
                                                ]
                                            },
                                            "finish_reason": None,
                                        }
                                    ],
                                }
                                yield f"data: {json.dumps(chunk)}\n\n"
                        elif evt_type == "message_delta":
                            reason = a_data.get("delta", {}).get("stop_reason")
                            finish = {
                                "end_turn": "stop",
                                "max_tokens": "length",
                                "tool_use": "tool_calls",
                                "stop_sequence": "stop",
                            }.get(reason)
                            usage = a_data.get("usage", {})
                            chunk = {
                                "choices": [{"index": 0, "delta": {}, "finish_reason": finish}],
                                "usage": {"completion_tokens": usage.get("output_tokens")},
                            }
                            yield f"data: {json.dumps(chunk)}\n\n"
                        elif evt_type == "message_stop":
                            yield "data: [DONE]\n\n"
                            return
                    except Exception:
                        continue
            else:
                yield f"{line}\n\n"
        if gemini_finished:
            yield "data: [DONE]\n\n"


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
    chaos_enabled = chaos_config.get("enabled", False)
    chaos_target = chaos_config.get("target_provider", "openai")
    chaos_code = chaos_config.get("status_code", 429)
    scope = scope or BillingScope("system", uuid.uuid4().hex)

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
                url = f"{base_url}/chat/completions"
                if payload.get("max_completion_tokens") is not None:
                    payload.pop("max_tokens", None)
                if stream and p_type == "openai":
                    payload["stream_options"] = {"include_usage": True}
                if api_key:
                    headers["Authorization"] = f"Bearer {api_key}"
            elif p_type == "anthropic":
                url = f"{base_url}/messages"
                headers["anthropic-version"] = "2023-06-01"
                if api_key:
                    headers["x-api-key"] = api_key
                payload = build_anthropic_payload(request_data, m, stream=stream)
            elif p_type == "gemini":
                action = "streamGenerateContent?alt=sse&" if stream else "generateContent?"
                url = f"{base_url}/models/{m}:{action}key={api_key}"
                payload = build_gemini_payload(request_data)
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
                    resp = await client.post(url, headers=headers, json=payload, timeout=60.0)
                    resp.raise_for_status()
                    res_json = resp.json()
                    if attempt is not None:
                        await attempt.settle_usage(reported_usage(res_json, p_type))
                    record_success_fn(p)
                    if p_type == "gemini":
                        res_json = convert_gemini_to_openai(res_json, m)
                    elif p_type == "anthropic":
                        res_json = convert_anthropic_to_openai(res_json, m)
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
    raise RuntimeError(f"All providers and fallbacks exhausted. Last error: {last_error}")
