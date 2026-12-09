from __future__ import annotations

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
    "STOP": "stop",
    "MAX_TOKENS": "length",
    "SAFETY": "content_filter",
    "RECITATION": "content_filter",
    "BLOCKLIST": "content_filter",
    "PROHIBITED_CONTENT": "content_filter",
    "SPII": "content_filter",
}


def gemini_finish(reason: Any, has_tools: bool) -> FinishReason:
    if not isinstance(reason, str) or reason not in _FINISH:
        raise UpstreamProtocolError("Unsupported Gemini finish reason.")
    return "tool_calls" if reason == "STOP" and has_tools else _FINISH[reason]


def build_gemini_payload(req: dict[str, Any]) -> dict[str, Any]:
    require_options(req, {"top_p", "top_k", "stop", "seed", "n", "response_format"}, "Gemini")
    contents: list[dict[str, Any]] = []
    system = []
    for message in req.get("messages", []):
        role, text = message["role"], message.get("content")
        if message.get("tool_calls") or role == "tool":
            raise UnsupportedCapability("Gemini function tools are unsupported by this gateway.")
        if role in ("system", "developer"):
            if contents:
                raise UnsupportedCapability(
                    "Gemini requires instructions before conversation turns."
                )
            system.append({"text": text})
        else:
            contents.append(
                {"role": "model" if role == "assistant" else "user", "parts": [{"text": text}]}
            )
    if not contents:
        raise UnsupportedCapability("Gemini requires a conversation turn.")
    body: dict[str, Any] = {"contents": contents}
    if system:
        # The REST API accepts protobuf field spelling as well as JSON camelCase.
        body["system_instruction"] = {"parts": system}
    gen_config = {}
    for key, wire_key in {
        "temperature": "temperature",
        "max_tokens": "maxOutputTokens",
        "top_p": "topP",
        "top_k": "topK",
        "stop": "stopSequences",
        "seed": "seed",
        "n": "candidateCount",
    }.items():
        if req.get(key) is not None:
            value = req[key]
            gen_config[wire_key] = [value] if key == "stop" and isinstance(value, str) else value
    response_format = req.get("response_format", {})
    if response_format.get("type") in {"json_object", "json_schema"}:
        gen_config["responseMimeType"] = "application/json"
        if response_format["type"] == "json_schema":
            schema = response_format.get("json_schema")
            if not isinstance(schema, dict) or not isinstance(schema.get("schema"), dict):
                raise UnsupportedCapability("Gemini requires a JSON schema object.")
            gen_config["responseJsonSchema"] = schema["schema"]
    if gen_config:
        body["generationConfig"] = gen_config
    return body


def gemini_text(candidate: dict[str, Any]) -> str:
    content = candidate.get("content", {})
    text = []
    for item in list_value(object_value(content).get("parts", [])):
        part = object_value(item)
        if part.get("thought") is True or "text" not in part:
            raise UpstreamProtocolError("Unsupported Gemini response part.")
        text.append(text_value(part["text"]))
    return "".join(text)


def convert_gemini_to_openai(gemini_data: dict[str, Any], model: str) -> ProviderResponse:
    choices: list[Choice] = []
    candidates = list_value(gemini_data.get("candidates", []))
    for index, item in enumerate(candidates):
        candidate = object_value(item)
        choice_index = candidate.get("index", index)
        if type(choice_index) is not int or not 0 <= choice_index < 128:
            raise UpstreamProtocolError("Invalid Gemini choice index.")
        choices.append(
            {
                "index": choice_index,
                "message": {"role": "assistant", "content": gemini_text(candidate)},
                "finish_reason": gemini_finish(candidate.get("finishReason", "STOP"), False),
            }
        )
    if not choices:
        if gemini_data.get("promptFeedback", {}).get("blockReason"):
            choices.append(
                {
                    "index": 0,
                    "message": {"role": "assistant", "content": None},
                    "finish_reason": "content_filter",
                }
            )
        else:
            raise UpstreamProtocolError("Gemini returned no candidates.")
    return {
        "id": f"chatcmpl-gemini-{uuid.uuid4().hex[:12]}",
        "object": "chat.completion",
        "created": int(time.time()),
        "model": model,
        "choices": choices,
        "usage": checked_usage(reported_usage(gemini_data, "gemini")),
    }
