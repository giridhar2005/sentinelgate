from __future__ import annotations

from typing import Any, Dict, Tuple

from sentinelgate.services.request_policy import normalize_tool_call
from sentinelgate.services.router.contracts import (
    UpstreamProtocolError,
    checked_usage,
    list_value,
    object_value,
)


def prepare_openai_request(
    provider_type: str,
    base_url: str,
    api_key: str,
    request_data: Dict[str, Any],
    model: str,
) -> Tuple[str, Dict[str, str], Dict[str, Any]]:
    """Build URL, headers, and payload for OpenAI, Groq, and Ollama providers."""
    url = f"{base_url.rstrip('/')}/chat/completions"
    headers: Dict[str, str] = {"Content-Type": "application/json"}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"

    payload = dict(request_data)
    payload.pop("_headers", None)
    payload["model"] = model
    return url, headers, payload


def validate_openai_response(data: dict[str, Any]) -> dict[str, Any]:
    choices = list_value(data.get("choices"))
    if not choices:
        raise UpstreamProtocolError("OpenAI returned no choices.")
    indexes: set[int] = set()
    for ordinal, entry in enumerate(choices):
        choice = object_value(entry)
        index = choice.get("index", ordinal)
        if type(index) is not int or not 0 <= index < 128 or index in indexes:
            raise UpstreamProtocolError("Invalid or duplicate OpenAI choice index.")
        indexes.add(index)
        choice["index"] = index
        message = object_value(choice.get("message"))
        if message.get("content") is not None and not isinstance(message["content"], str):
            raise UpstreamProtocolError("OpenAI returned unsupported content.")
        if message.get("function_call") is not None:
            raise UpstreamProtocolError("Legacy function calls are unsupported.")
        if message.get("tool_calls") is not None:
            try:
                message["tool_calls"] = [
                    normalize_tool_call(call) for call in list_value(message["tool_calls"])
                ]
            except (ValueError, RecursionError):
                raise UpstreamProtocolError("Invalid OpenAI tool call.") from None
        reason = choice.get("finish_reason")
        has_tools = bool(message.get("tool_calls"))
        if reason is None:
            reason = "tool_calls" if has_tools else "stop"
        if reason not in ("stop", "length", "tool_calls", "content_filter") or has_tools != (
            reason == "tool_calls"
        ):
            raise UpstreamProtocolError("Inconsistent OpenAI finish reason.")
        choice["finish_reason"] = reason
        message.pop("_block_order", None)
        message.pop("_stop_sequence", None)
    data["usage"] = checked_usage(object_value(data.get("usage") or {}))
    return data
