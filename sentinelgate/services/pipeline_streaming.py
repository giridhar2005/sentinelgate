from __future__ import annotations

import asyncio
import json
import logging
import time
import uuid
from collections.abc import AsyncGenerator
from typing import Any, Dict, List

from fastapi.responses import JSONResponse, StreamingResponse

from sentinelgate.core.runtime import BoundedWorkers, current_runtime
from sentinelgate.core.runtime_metrics import Stage, observe
from sentinelgate.core.telemetry_otlp import TraceContext
from sentinelgate.services.pipeline_guardrails import make_error_response
from sentinelgate.services.stream_validation import (
    StreamTimings,
    StreamValidationError,
    ToolRejected,
    collect_stream,
)

logger = logging.getLogger("sentinelgate.pipeline_streaming")


def convert_openai_to_anthropic(
    openai_json: Dict[str, Any],
    req_id: str,
    model: str,
    user_prompt: str,
) -> Dict[str, Any]:
    """Convert standard OpenAI response schema to Anthropic Messages API schema."""
    choices = openai_json.get("choices", [])
    content_blocks: List[Dict[str, Any]] = []
    stop_reason = "end_turn"
    msg: Dict[str, Any] = {}

    if choices:
        msg = choices[0].get("message", {})
        text = msg.get("content") or ""
        calls = msg.get("tool_calls") or []
        blocks = []
        if text:
            blocks.append({"type": "text", "text": text})
        tools = []
        for tc in calls:
            fn = tc.get("function", {})
            try:
                args = json.loads(fn.get("arguments", "{}"))
            except (ValueError, TypeError):
                args = {}
            tools.append(
                {
                    "type": "tool_use",
                    "id": tc.get("id", f"toolu_{uuid.uuid4().hex[:10]}"),
                    "name": fn.get("name", ""),
                    "input": args,
                }
            )
        if msg.get("_block_order") and len(text) == sum(
            value for kind, value in msg["_block_order"] if kind == "text"
        ):
            offset = 0
            for kind, value in msg["_block_order"]:
                if kind == "text":
                    if value:
                        content_blocks.append(
                            {"type": "text", "text": text[offset : offset + value]}
                        )
                    offset += value
                else:
                    content_blocks.append(tools[value])
        else:
            content_blocks = blocks + tools
        if tools:
            stop_reason = "tool_use"
        finish_reason = choices[0].get("finish_reason")
        if finish_reason == "length":
            stop_reason = "max_tokens"
        elif finish_reason == "content_filter":
            stop_reason = "refusal"
        elif msg.get("_stop_sequence") is not None:
            stop_reason = "stop_sequence"

    usage = openai_json.get("usage", {})
    in_tokens = usage.get("prompt_tokens", max(1, len(user_prompt) // 4))
    out_tokens = usage.get(
        "completion_tokens", max(1, sum(len(str(b)) for b in content_blocks) // 4)
    )

    return {
        "id": req_id,
        "type": "message",
        "role": "assistant",
        "model": model,
        "content": content_blocks,
        "stop_reason": stop_reason,
        "stop_sequence": msg.get("_stop_sequence"),
        "usage": {
            "input_tokens": in_tokens,
            "output_tokens": out_tokens,
            "cache_creation_input_tokens": 0,
            "cache_read_input_tokens": 0,
        },
    }


async def handle_streaming_pipeline(
    raw_gen: AsyncGenerator[str, None],
    protocol: str,
    req_id: str,
    chosen_p: str,
    chosen_m: str,
    user_prompt: str,
    rate_limit_headers: Dict[str, str],
    trace_ctx: TraceContext,
    secret_mapping: Dict[str, str],
    route_metadata: dict[str, Any] | None,
    model: str = "gpt-4o-mini",
    scrubbed_count: int = 0,
    workers: BoundedWorkers | None = None,
) -> StreamingResponse | JSONResponse:
    """Validate a bounded upstream response before emitting any client events."""
    headers = {
        "X-Request-ID": req_id,
        "X-Cache": "MISS",
        "X-Provider-Used": chosen_p,
        "traceparent": trace_ctx.to_header(),
    }
    if scrubbed_count > 0:
        headers["X-Secrets-Scrubbed"] = str(scrubbed_count)
    if model == "auto":
        auto_meta = route_metadata
        headers["X-Auto-Route"] = f"{chosen_p}/{chosen_m}"
        if auto_meta:
            headers["X-Auto-Complexity"] = (
                f"{auto_meta.get('classification', 'simple')} ({auto_meta.get('score', 0)}/100)"
            )
    headers.update(rate_limit_headers)

    timings = StreamTimings()
    try:
        choices, usage = await asyncio.wait_for(
            collect_stream(raw_gen, secret_mapping, timings=timings, workers=workers), timeout=90.0
        )
        blocked = False
    except ToolRejected as exc:
        logger.warning("Upstream stream rejected: %s", type(exc).__name__)
        blocked = True
        choices = [
            {
                "index": 0,
                "message": {
                    "role": "assistant",
                    "content": "SentinelGate Agent Security Firewall blocked tool execution or invalid stream.",
                },
                "finish_reason": "stop",
            }
        ]
        usage = {}
    except asyncio.TimeoutError:
        return make_error_response(protocol, "Provider stream timed out.", status_code=504)
    except StreamValidationError:
        return make_error_response(
            protocol, "Invalid or interrupted provider stream.", status_code=502
        )
    upstream_ttft = timings.ms(timings.first_token)
    if upstream_ttft is not None:
        observe(Stage.UPSTREAM_TTFT, upstream_ttft / 1000.0)
        headers["X-Upstream-TTFT-Ms"] = f"{upstream_ttft:.3f}"
    if timings.terminal is not None:
        headers["X-Upstream-Complete-Ms"] = f"{timings.ms(timings.terminal):.3f}"
    headers["X-Agent-Firewall-Blocked"] = str(blocked).lower()
    if blocked:
        headers["X-Agent-Firewall-Reason"] = "stream_validation"

    def sse(data: Dict[str, Any], event: str = "") -> str:
        prefix = f"event: {event}\n" if event else ""
        return prefix + f"data: {json.dumps(data)}\n\n"

    async def generate():
        runtime = current_runtime.get()

        def first_deliverable() -> None:
            nonlocal runtime
            if runtime is not None and not blocked:
                observe(Stage.CLIENT_TTFT, time.monotonic() - runtime.started)
                runtime = None

        if protocol == "openai":
            for choice in choices:
                message = choice["message"]
                delta = {key: value for key, value in message.items() if not key.startswith("_")}
                if "tool_calls" in delta:
                    delta["tool_calls"] = [
                        {"index": i, **tc} for i, tc in enumerate(delta["tool_calls"])
                    ]
                chunk = {
                    "id": req_id,
                    "object": "chat.completion.chunk",
                    "created": int(time.time()),
                    "model": chosen_m,
                    "choices": [{"index": choice["index"], "delta": delta, "finish_reason": None}],
                }
                if delta.get("content") or delta.get("tool_calls"):
                    first_deliverable()
                yield sse(chunk)
                chunk["choices"] = [
                    {
                        "index": choice["index"],
                        "delta": {},
                        "finish_reason": choice["finish_reason"],
                    }
                ]
                yield sse(chunk)
            if usage:
                yield sse(
                    {
                        "id": req_id,
                        "object": "chat.completion.chunk",
                        "created": int(time.time()),
                        "model": chosen_m,
                        "choices": [],
                        "usage": usage,
                    }
                )
            yield "data: [DONE]\n\n"
            return

        message = convert_openai_to_anthropic(
            {"choices": choices, "usage": usage}, req_id, chosen_m, user_prompt
        )
        blocks = message.pop("content")
        stop_reason = message["stop_reason"]
        stop_sequence = message["stop_sequence"]
        output_tokens = message["usage"]["output_tokens"]
        message["content"] = []
        message["stop_reason"] = None
        message["stop_sequence"] = None
        message["usage"]["output_tokens"] = 0
        yield sse({"type": "message_start", "message": message}, "message_start")
        yield sse({"type": "ping"}, "ping")
        for idx, block in enumerate(blocks):
            if block["type"] == "text":
                initial = {"type": "text", "text": ""}
                delta = {"type": "text_delta", "text": block["text"]}
            else:
                initial = {**block, "input": {}}
                delta = {"type": "input_json_delta", "partial_json": json.dumps(block["input"])}
            yield sse(
                {"type": "content_block_start", "index": idx, "content_block": initial},
                "content_block_start",
            )
            first_deliverable()
            yield sse(
                {"type": "content_block_delta", "index": idx, "delta": delta},
                "content_block_delta",
            )
            yield sse({"type": "content_block_stop", "index": idx}, "content_block_stop")
        yield sse(
            {
                "type": "message_delta",
                "delta": {"stop_reason": stop_reason, "stop_sequence": stop_sequence},
                "usage": {"output_tokens": output_tokens},
            },
            "message_delta",
        )
        yield sse({"type": "message_stop"}, "message_stop")

    return StreamingResponse(generate(), media_type="text/event-stream", headers=headers)
