from __future__ import annotations

import json
import math
import re
from collections.abc import Iterator
from typing import Any

_IDENTIFIER = re.compile(r"[-_a-zA-Z0-9]{1,128}")
_CHAT_FIELDS = {"model", "messages", "max_tokens", "temperature", "stream", "tools", "hedge"}
_ANTHROPIC_FIELDS = (_CHAT_FIELDS - {"hedge"}) | {
    "system",
    "top_p",
    "top_k",
    "metadata",
    "stop_sequences",
    "tool_choice",
}
_ROLES = {"system", "developer", "user", "assistant", "tool"}
_OPTIONS = frozenset(
    {
        "top_p",
        "top_k",
        "frequency_penalty",
        "presence_penalty",
        "stop",
        "seed",
        "n",
        "max_completion_tokens",
        "tool_choice",
        "parallel_tool_calls",
        "response_format",
        "stream_options",
        "user",
        "metadata",
        "logprobs",
        "top_logprobs",
    }
)


def validate_json(value: Any, depth: int = 0) -> None:
    if depth > 32:
        raise ValueError("Structured request content is too deeply nested.")
    if isinstance(value, dict):
        for item in value.values():
            validate_json(item, depth + 1)
    elif isinstance(value, list):
        for item in value:
            validate_json(item, depth + 1)
    elif isinstance(value, float) and not math.isfinite(value):
        raise ValueError("Invalid numeric request value.")


def identifier(value: Any) -> str:
    if not isinstance(value, str) or not _IDENTIFIER.fullmatch(value):
        raise ValueError("Invalid tool name or identifier.")
    return value


def text_content(value: Any) -> str:
    if isinstance(value, str):
        return value
    if isinstance(value, list):
        parts = []
        for block in value:
            if (
                not isinstance(block, dict)
                or set(block) != {"type", "text"}
                or block.get("type") != "text"
                or not isinstance(block.get("text"), str)
            ):
                raise ValueError("Only text content blocks are supported.")
            parts.append(block["text"])
        return "\n".join(parts)
    raise ValueError("Message content must be text.")


def normalize_messages(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    if not messages or any(not isinstance(message, dict) for message in messages):
        raise ValueError("Request must contain at least one valid message.")
    normalized = []
    for message in messages:
        if set(message) - {"role", "content", "tool_calls", "tool_call_id", "name"}:
            raise ValueError("Unsupported message field.")
        role = message.get("role")
        if not isinstance(role, str) or role not in _ROLES:
            raise ValueError("Unsupported message role.")
        result: dict[str, Any] = {"role": role}
        calls = message.get("tool_calls")
        if calls is not None:
            if role != "assistant" or not isinstance(calls, list) or not calls:
                raise ValueError("Invalid assistant tool calls.")
            result["tool_calls"] = [normalize_tool_call(call) for call in calls]
        content = message.get("content")
        result["content"] = None if content is None and calls else text_content(content)
        if "name" in message:
            result["name"] = identifier(message["name"])
        if role == "tool":
            result["tool_call_id"] = identifier(message.get("tool_call_id"))
        normalized.append(result)
    return normalized


def normalize_tool_call(call: Any) -> dict[str, Any]:
    if not isinstance(call, dict) or call.get("type") != "function":
        raise ValueError("Invalid tool call.")
    function = call.get("function")
    if not isinstance(function, dict) or not isinstance(function.get("arguments"), str):
        raise ValueError("Tool arguments must be a JSON object encoded as text.")
    arguments = json.loads(function["arguments"])
    if not isinstance(arguments, dict):
        raise ValueError("Tool arguments must be a JSON object.")
    validate_json(arguments)
    return {
        "id": identifier(call.get("id")),
        "type": "function",
        "function": {
            "name": identifier(function.get("name")),
            "arguments": json.dumps(arguments, ensure_ascii=False, allow_nan=False),
        },
    }


def normalize_tools(tools: list[dict[str, Any]] | None) -> list[dict[str, Any]]:
    result: list[dict[str, Any]] = []
    names: set[str] = set()
    for tool in tools or ():
        if not isinstance(tool, dict) or tool.get("type") != "function":
            raise ValueError("Only function tool definitions are supported.")
        function = tool.get("function")
        if not isinstance(function, dict):
            raise ValueError("Invalid function tool definition.")
        name = identifier(function.get("name"))
        description, parameters = function.get("description", ""), function.get("parameters", {})
        if name in names or not isinstance(description, str) or not isinstance(parameters, dict):
            raise ValueError("Invalid or duplicate function tool definition.")
        validate_json(parameters)
        item: dict[str, Any] = {"name": name, "description": description, "parameters": parameters}
        if "strict" in function:
            if function["strict"] is not None and type(function["strict"]) is not bool:
                raise ValueError("Invalid strict tool option.")
            item["strict"] = function["strict"]
        names.add(name)
        result.append({"type": "function", "function": item})
    return result


def positive_int(value: Any, maximum: int = 1_000_000) -> int:
    if type(value) is not int or not 1 <= value <= maximum:
        raise ValueError("Invalid token or completion count.")
    return value


def normalize_options(
    options: dict[str, Any] | None, tools: list[dict[str, Any]]
) -> dict[str, Any]:
    payload = options or {}
    if set(payload) - _OPTIONS - _CHAT_FIELDS:
        raise ValueError("Unsupported request option.")
    clean = {name: payload[name] for name in _OPTIONS if payload.get(name) is not None}
    validate_json(clean)
    for name in ("parallel_tool_calls", "logprobs"):
        if name in clean and type(clean[name]) is not bool:
            raise ValueError("Invalid boolean option.")
    if "response_format" in clean and (
        not isinstance(clean["response_format"], dict)
        or clean["response_format"].get("type") not in ("text", "json_object", "json_schema")
    ):
        raise ValueError("Invalid response format.")
    if "stream_options" in clean and (
        not isinstance(clean["stream_options"], dict)
        or set(clean["stream_options"]) != {"include_usage"}
        or type(clean["stream_options"]["include_usage"]) is not bool
    ):
        raise ValueError("Invalid streaming metadata.")
    if "metadata" in clean and (
        not isinstance(clean["metadata"], dict)
        or not all(isinstance(value, str) for value in clean["metadata"].values())
    ):
        raise ValueError("Invalid user metadata.")
    if "user" in clean and not isinstance(clean["user"], str):
        raise ValueError("Invalid user metadata.")
    stop = clean.get("stop")
    if stop is not None and not (
        isinstance(stop, str)
        or isinstance(stop, list)
        and len(stop) <= 64
        and all(isinstance(part, str) for part in stop)
    ):
        raise ValueError("Invalid stopping sequences.")
    for name in ("max_completion_tokens", "n", "top_k"):
        if name in clean:
            positive_int(clean[name], 16 if name == "n" else 1_000_000)
    choice = clean.get("tool_choice")
    if choice is not None:
        if isinstance(choice, str) and choice in {"auto", "none", "required"}:
            return clean
        if (
            not isinstance(choice, dict)
            or choice.get("type") != "function"
            or not isinstance(choice.get("function"), dict)
        ):
            raise ValueError("Invalid tool choice.")
        name = identifier(choice["function"].get("name"))
        if not any(tool["function"]["name"] == name for tool in tools):
            raise ValueError("Requested tool is not declared.")
        clean["tool_choice"] = {"type": "function", "function": {"name": name}}
    return clean


def iter_strings(value: Any) -> Iterator[str]:
    if isinstance(value, str):
        yield value
    elif isinstance(value, list):
        for item in value:
            yield from iter_strings(item)
    elif isinstance(value, dict):
        for key, item in value.items():
            yield key
            yield from iter_strings(item)


def translate_anthropic(
    body: Any,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], dict[str, Any]]:
    if not isinstance(body, dict):
        raise ValueError("Expected a JSON request object.")
    validate_json(body)
    if set(body) - _ANTHROPIC_FIELDS:
        raise ValueError("Unsupported Anthropic request option.")
    raw_messages = body.get("messages")
    if not isinstance(raw_messages, list) or not raw_messages:
        raise ValueError("Request must contain at least one message.")
    messages: list[dict[str, Any]] = []
    if body.get("system"):
        messages.append({"role": "system", "content": text_content(body["system"])})
    for message in raw_messages:
        if (
            not isinstance(message, dict)
            or set(message) != {"role", "content"}
            or message.get("role") not in ("user", "assistant")
        ):
            raise ValueError("Invalid Anthropic message role.")
        role = message["role"]
        content = message.get("content")
        if not isinstance(content, list):
            messages.append({"role": role, "content": text_content(content)})
            continue
        if not content:
            raise ValueError("Empty message content.")
        text_parts: list[str] = []
        calls: list[dict[str, Any]] = []
        for block in content:
            if not isinstance(block, dict):
                raise ValueError("Invalid Anthropic content block.")
            kind = block.get("type")
            if kind == "text":
                text_parts.append(text_content([block]))
            elif (
                kind == "tool_use" and role == "assistant" and isinstance(block.get("input"), dict)
            ):
                calls.append(
                    {
                        "type": "function",
                        "id": identifier(block.get("id")),
                        "function": {
                            "name": identifier(block.get("name")),
                            "arguments": json.dumps(
                                block["input"], ensure_ascii=False, allow_nan=False
                            ),
                        },
                    }
                )
            elif kind == "tool_result" and role == "user":
                if text_parts:
                    messages.append({"role": role, "content": "\n".join(text_parts)})
                    text_parts.clear()
                messages.append(
                    {
                        "role": "tool",
                        "tool_call_id": identifier(block.get("tool_use_id")),
                        "content": text_content(block.get("content", "")),
                    }
                )
            else:
                raise ValueError("Unsupported Anthropic content block.")
        if text_parts or calls:
            normalized: dict[str, Any] = {
                "role": role,
                "content": "\n".join(text_parts) if text_parts else None,
            }
            if calls:
                normalized["tool_calls"] = calls
            messages.append(normalized)
    tools: list[dict[str, Any]] = []
    raw_tools = body.get("tools", [])
    if not isinstance(raw_tools, list):
        raise ValueError("Expected a list of tool definitions.")
    for tool in raw_tools:
        if not isinstance(tool, dict):
            raise ValueError("Invalid Anthropic tool definition.")
        tools.append(
            {
                "type": "function",
                "function": {
                    "name": tool.get("name"),
                    "description": tool.get("description", ""),
                    "parameters": tool.get("input_schema"),
                },
            }
        )
    options = {name: body[name] for name in ("top_p", "top_k", "metadata") if name in body}
    if "stop_sequences" in body:
        options["stop"] = body["stop_sequences"]
    if body.get("tool_choice") is not None:
        choice = body["tool_choice"]
        if not isinstance(choice, dict):
            raise ValueError("Invalid Anthropic tool choice.")
        kind = choice.get("type")
        if kind in ("auto", "none", "any"):
            options["tool_choice"] = "required" if kind == "any" else kind
        elif kind == "tool":
            options["tool_choice"] = {
                "type": "function",
                "function": {"name": identifier(choice.get("name"))},
            }
        else:
            raise ValueError("Invalid Anthropic tool choice.")
        if "disable_parallel_tool_use" in choice:
            if type(choice["disable_parallel_tool_use"]) is not bool:
                raise ValueError("Invalid parallel tool choice.")
            options["parallel_tool_calls"] = not choice["disable_parallel_tool_use"]
    return messages, tools, options
