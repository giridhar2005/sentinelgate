from __future__ import annotations

import json
from typing import Any

from sentinelgate.services.router.contracts import (
    UpstreamProtocolError,
    list_value,
    object_value,
    reported_usage,
    text_value,
)
from sentinelgate.services.router.providers.anthropic import anthropic_finish
from sentinelgate.services.router.providers.gemini import gemini_finish, gemini_text
from sentinelgate.services.router.sse import SSEEvent


def index_value(value: Any) -> int:
    if type(value) is not int or not 0 <= value < 128:
        raise UpstreamProtocolError("Invalid provider index.")
    return value


def decode_event(event: SSEEvent) -> dict[str, Any]:
    try:
        frame = object_value(json.loads(event.data))
    except (ValueError, RecursionError):
        raise UpstreamProtocolError("Invalid provider event JSON.") from None
    if "error" in frame or event.event == "error":
        raise UpstreamProtocolError("Provider reported a stream error.")
    return frame


class AnthropicStream:
    """Enforce the Messages event lifecycle and translate validated events."""

    def __init__(self) -> None:
        self.started = False
        self.finished = False
        self.next_index = 0
        self.block: tuple[int, str] | None = None
        self.tool_data = False

    def frame(self, event: SSEEvent) -> tuple[dict[str, Any] | None, bool]:
        if event.data == "[DONE]" and self.finished:
            return None, True
        data = decode_event(event)
        kind = data.get("type")
        if event.event not in (None, "message", kind):
            raise UpstreamProtocolError("Anthropic event name and type disagree.")
        if kind == "ping":
            return None, False
        if kind == "message_start" and not self.started:
            self.started = True
            return {"usage": reported_usage(object_value(data.get("message")), "anthropic")}, False
        if not self.started:
            raise UpstreamProtocolError("Anthropic stream has no message start.")
        if kind == "message_stop" and self.finished:
            return None, True
        if self.finished:
            raise UpstreamProtocolError("Anthropic event received after message delta.")

        if kind == "content_block_start" and self.block is None:
            index = index_value(data.get("index"))
            if index != self.next_index:
                raise UpstreamProtocolError("Anthropic block index is out of order.")
            block = object_value(data.get("content_block"))
            if block.get("type") == "text":
                self.block = index, "text"
                return _delta(
                    {"_block_index": index, "content": text_value(block.get("text"))}
                ), False
            if block.get("type") == "tool_use":
                self.block = index, "tool_use"
                initial = object_value(block.get("input"))
                self.tool_data = bool(initial)
                return _delta(
                    {
                        "tool_calls": [
                            {
                                "index": index,
                                "id": text_value(block.get("id")),
                                "type": "function",
                                "function": {
                                    "name": text_value(block.get("name")),
                                    "arguments": json.dumps(initial) if initial else "",
                                },
                            }
                        ]
                    }
                ), False
            raise UpstreamProtocolError("Unsupported Anthropic stream block.")
        if kind in ("content_block_delta", "content_block_stop"):
            index = index_value(data.get("index"))
            if self.block is None or self.block[0] != index:
                raise UpstreamProtocolError("Anthropic event refers to an inactive block.")
            _, block_kind = self.block
            if kind == "content_block_stop":
                self.next_index += 1
                self.block = None
                if block_kind == "tool_use" and not self.tool_data:
                    return _delta(
                        {"tool_calls": [{"index": index, "function": {"arguments": "{}"}}]}
                    ), False
                return None, False
            delta = object_value(data.get("delta"))
            if delta.get("type") == "text_delta" and block_kind == "text":
                return _delta(
                    {"_block_index": index, "content": text_value(delta.get("text"))}
                ), False
            if delta.get("type") == "input_json_delta" and block_kind == "tool_use":
                self.tool_data = True
                return _delta(
                    {
                        "tool_calls": [
                            {
                                "index": index,
                                "function": {"arguments": text_value(delta.get("partial_json"))},
                            }
                        ]
                    }
                ), False
        if kind == "message_delta" and self.block is None:
            message = object_value(data.get("delta"))
            finish = anthropic_finish(message.get("stop_reason"))
            delta = {}
            if message.get("stop_reason") == "stop_sequence":
                delta["_stop_sequence"] = text_value(message.get("stop_sequence"))
            self.finished = True
            return {**_delta(delta, finish), "usage": reported_usage(data, "anthropic")}, False

        raise UpstreamProtocolError("Invalid Anthropic stream transition.")


def _delta(delta: dict[str, Any], finish: str | None = None) -> dict[str, Any]:
    return {"choices": [{"index": 0, "delta": delta, "finish_reason": finish}]}


class GeminiStream:
    def __init__(self) -> None:
        self.started: set[int] = set()
        self.finished: set[int] = set()

    def frame(self, event: SSEEvent) -> dict[str, Any]:
        data = decode_event(event)
        choices = []
        for ordinal, candidate_item in enumerate(list_value(data.get("candidates", []))):
            candidate = object_value(candidate_item)
            index = index_value(candidate.get("index", ordinal))
            if index in self.finished:
                raise UpstreamProtocolError(
                    "Gemini emitted another frame after finishing a candidate."
                )
            self.started.add(index)
            text = gemini_text(candidate)
            reason = candidate.get("finishReason")
            finish = (
                gemini_finish(reason, False)
                if reason and reason != "FINISH_REASON_UNSPECIFIED"
                else None
            )
            if finish is not None:
                self.finished.add(index)
            choices.append(
                {
                    "index": index,
                    "delta": {"content": text} if text else {},
                    "finish_reason": finish,
                }
            )
        if not self.started and data.get("promptFeedback", {}).get("blockReason"):
            self.started.add(0)
            self.finished.add(0)
            choices.append({"index": 0, "delta": {}, "finish_reason": "content_filter"})
        return {"choices": choices, "usage": reported_usage(data, "gemini")}

    @property
    def complete(self) -> bool:
        return bool(self.started) and self.started == self.finished
