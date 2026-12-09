from __future__ import annotations

import json
import time
import uuid
from typing import Any

from sentinelgate.services.router.contracts import (
    Choice,
    FinishReason,
    ProviderResponse,
    UnsupportedCapability,
    UpstreamProtocolError,
    checked_usage,
    list_value,
    object_value,
    reported_usage,
    require_options,
    text_value,
)

_FINISH: dict[str, FinishReason] = {
    "end_turn": "stop",
    "stop_sequence": "stop",
    "max_tokens": "length",
    "model_context_window_exceeded": "length",
    "tool_use": "tool_calls",
    "refusal": "content_filter",
}


def anthropic_finish(reason: Any) -> FinishReason:
    if not isinstance(reason, str) or reason not in _FINISH:
        raise UpstreamProtocolError("Unsupported Anthropic finish reason.")
    return _FINISH[reason]


def build_anthropic_payload(
    req: dict[str, Any], model: str, stream: bool = False
) -> dict[str, Any]:
    require_options(
        req,
        {
            "tools",
            "tool_choice",
            "top_p",
            "top_k",
            "stop",
            "parallel_tool_calls",
            "metadata",
        },
        "Anthropic",
    )
    system: list[str] = []
    turns: list[dict[str, Any]] = []
    for message in req.get("messages", []):
        role, text = message["role"], message.get("content")
        if role in ("developer", "system"):
            if turns:
                raise UnsupportedCapability(
                    "Anthropic requires instructions before conversation turns."
                )
            system.append(text)
            continue
        blocks = []
        if role == "tool":
            blocks.append(
                {"type": "tool_result", "tool_use_id": message["tool_call_id"], "content": text}
            )
            role = "user"
        else:
            if text:
                blocks.append({"type": "text", "text": text})
            for call in message.get("tool_calls", []):
                function = call["function"]
                blocks.append(
                    {
                        "type": "tool_use",
                        "id": call["id"],
                        "name": function["name"],
                        "input": json.loads(function["arguments"]),
                    }
                )
        if not blocks:
            raise UnsupportedCapability("Anthropic requires non-empty conversation turns.")
        if turns and turns[-1]["role"] == role:
            turns[-1]["content"].extend(blocks)
        else:
            turns.append({"role": role, "content": blocks})
    if not turns:
        raise UnsupportedCapability("Anthropic requires a conversation turn.")

    body: dict[str, Any] = {
        "model": model,
        "messages": turns,
        "max_tokens": req.get("max_tokens", 2048),
    }
    if system:
        body["system"] = "\n\n".join(system)
    if stream:
        body["stream"] = True
    for name in ("temperature", "top_p", "top_k"):
        if req.get(name) is not None:
            body[name] = req[name]
    if "stop" in req:
        body["stop_sequences"] = [req["stop"]] if isinstance(req["stop"], str) else req["stop"]
    if "metadata" in req:
        if req["metadata"].keys() - {"user_id"}:
            raise UnsupportedCapability("Anthropic only supports user_id metadata.")
        body["metadata"] = req["metadata"]

    if req.get("tools"):
        body["tools"] = []
        for tool in req["tools"]:
            function = tool["function"]
            entry = {
                "name": function["name"],
                "description": function.get("description", ""),
                "input_schema": function["parameters"] or {"type": "object"},
            }
            if function.get("strict") is not None:
                entry["strict"] = function["strict"]
            body["tools"].append(entry)
    choice = req.get("tool_choice")
    parallel = req.get("parallel_tool_calls")
    if choice is not None or parallel is not None:
        if not body.get("tools") and choice != "none":
            raise UnsupportedCapability("Anthropic tool controls require function definitions.")
        if isinstance(choice, dict):
            selection = {"type": "tool", "name": choice["function"]["name"]}
        else:
            selection = {"type": "any" if choice == "required" else choice or "auto"}
        if parallel is not None and selection["type"] != "none":
            selection["disable_parallel_tool_use"] = not parallel
        body["tool_choice"] = selection
    return body


def convert_anthropic_to_openai(anth_data: dict[str, Any], model: str) -> ProviderResponse:
    text_parts: list[str] = []
    tool_calls: list[dict[str, Any]] = []
    order = []
    for item in list_value(anth_data.get("content")):
        block = object_value(item)
        kind = block.get("type")
        if kind == "text":
            text = text_value(block.get("text"))
            order.append(("text", len(text)))
            text_parts.append(text)
        elif kind == "tool_use":
            order.append(("tool", len(tool_calls)))
            tool_calls.append(
                {
                    "id": text_value(block.get("id")),
                    "type": "function",
                    "function": {
                        "name": text_value(block.get("name")),
                        "arguments": json.dumps(object_value(block.get("input"))),
                    },
                }
            )
        else:
            raise UpstreamProtocolError("Unsupported Anthropic response block.")
    text = "".join(text_parts)
    message: dict[str, Any] = {"role": "assistant", "content": text or None, "_block_order": order}
    if tool_calls:
        message["tool_calls"] = tool_calls
    stop_reason = anth_data.get("stop_reason", "end_turn")
    finish = anthropic_finish(stop_reason)
    if (finish == "tool_calls") != bool(tool_calls):
        raise UpstreamProtocolError("Anthropic tool blocks and finish reason disagree.")
    if stop_reason == "stop_sequence":
        message["_stop_sequence"] = text_value(anth_data.get("stop_sequence"))
    choice: Choice = {"index": 0, "message": message, "finish_reason": finish}
    return {
        "id": f"chatcmpl-ant-{uuid.uuid4().hex[:12]}",
        "object": "chat.completion",
        "created": int(time.time()),
        "model": model,
        "choices": [choice],
        "usage": checked_usage(reported_usage(anth_data, "anthropic")),
    }
