"""Bounded, fail-closed validation for normalized OpenAI-compatible SSE responses."""

from __future__ import annotations

import json
from collections.abc import AsyncGenerator
from typing import Any, Dict, List, Tuple

from sentinelgate.services.accounting import BudgetAdmissionError
from sentinelgate.services.agent_guard import AgentToolGuard
from sentinelgate.services.guardrails import SecretRedactor


class StreamValidationError(ValueError):
    """An upstream stream is invalid or unsafe."""


def _index(value: Any) -> int:
    if not isinstance(value, int) or isinstance(value, bool) or not 0 <= value < 128:
        raise StreamValidationError("Invalid stream index")
    return value


def _fragment(value: Any) -> str:
    if not isinstance(value, str):
        raise StreamValidationError("Invalid stream fragment")
    return value


def _has_secret(value: Any) -> bool:
    if isinstance(value, str):
        return bool(SecretRedactor.redact_text(value, {}, {})[1])
    if isinstance(value, list):
        return any(_has_secret(v) for v in value)
    if isinstance(value, dict):
        return any(_has_secret(k) or _has_secret(v) for k, v in value.items())
    return False


async def collect_stream(
    raw_gen: AsyncGenerator[str, None],
    secret_mapping: Dict[str, str],
    max_bytes: int = 2 * 1024 * 1024,
    max_frames: int = 20000,
) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
    """Collect every choice, inspect complete tool arguments, then return safe messages."""
    choices: Dict[int, Dict[str, Any]] = {}
    usage: Dict[str, Any] = {}
    size = 0
    done = False
    try:
        async for frame_number, raw in _enumerate_stream(raw_gen):
            size += len(raw.encode("utf-8"))
            if size > max_bytes or frame_number >= max_frames:
                raise StreamValidationError("Stream limit exceeded")
            line = raw.strip()
            if not line or line.startswith((":", "event:")):
                continue
            if not line.startswith("data:"):
                raise StreamValidationError("Invalid SSE frame")
            payload = line[5:].strip()
            if payload == "[DONE]":
                done = True
                break
            chunk = json.loads(payload)
            if not isinstance(chunk, dict) or "error" in chunk:
                raise StreamValidationError("Invalid upstream response")
            if isinstance(chunk.get("usage"), dict):
                usage.update(
                    {
                        k: v
                        for k, v in chunk["usage"].items()
                        if k in {"prompt_tokens", "completion_tokens", "total_tokens"}
                        and type(v) is int
                        and v >= 0
                    }
                )
            incoming = chunk.get("choices", [])
            if not isinstance(incoming, list):
                raise StreamValidationError("Invalid choices")
            for choice in incoming:
                idx = _index(choice.get("index", 0))
                state = choices.setdefault(idx, {"text": [], "tools": {}, "finish": None})
                delta = choice.get("delta") or {}
                if not isinstance(delta, dict):
                    raise StreamValidationError("Invalid choice delta")
                if state["finish"] is not None and delta:
                    raise StreamValidationError("Delta after finish")
                if delta.get("content") is not None:
                    state["text"].append(_fragment(delta["content"]))
                if delta.get("function_call") is not None:
                    raise StreamValidationError("Legacy function calls are unsupported")
                for tool in delta.get("tool_calls") or []:
                    ti = _index(tool.get("index", 0))
                    call = state["tools"].setdefault(ti, {"id": "", "name": "", "args": []})
                    if tool.get("type", "function") != "function":
                        raise StreamValidationError("Unsupported tool type")
                    if tool.get("id") is not None:
                        call["id"] += _fragment(tool["id"])
                    fn = tool.get("function") or {}
                    if fn.get("name") is not None:
                        call["name"] += _fragment(fn["name"])
                    if fn.get("arguments") is not None:
                        call["args"].append(_fragment(fn["arguments"]))
                finish = choice.get("finish_reason")
                if finish is not None:
                    if finish not in {"stop", "length", "tool_calls", "content_filter"}:
                        raise StreamValidationError("Unsupported finish reason")
                    state["finish"] = finish
    except (StreamValidationError, BudgetAdmissionError):
        raise
    except Exception as exc:
        raise StreamValidationError("Malformed or failed upstream stream") from exc
    finally:
        await raw_gen.aclose()

    if not done or not choices:
        raise StreamValidationError("Incomplete upstream stream")

    result: List[Dict[str, Any]] = []
    for idx, state in sorted(choices.items()):
        text = "".join(state["text"])
        # Never restore raw credentials inside tool calls or release unrecognized fragments.
        text, _ = SecretRedactor.redact_text(text, {}, {})
        # Retain placeholders for inbound secrets instead of restoring credentials.
        for placeholder in secret_mapping:
            if placeholder in text:
                text = text.replace(placeholder, "[REDACTED_SECRET]")
        message: Dict[str, Any] = {"role": "assistant", "content": text or None}
        calls = []
        for _, tool in sorted(state["tools"].items()):
            args = "".join(tool["args"])
            try:
                parsed = json.loads(args) if args else None
            except (ValueError, RecursionError) as exc:
                raise StreamValidationError("Invalid tool arguments") from exc
            if not tool["id"] or not tool["name"] or not isinstance(parsed, dict):
                raise StreamValidationError("Incomplete tool call")
            if _has_secret(parsed) or _has_secret(tool["name"]) or _has_secret(tool["id"]):
                raise StreamValidationError("Sensitive tool call")
            if any(placeholder in json.dumps(parsed) for placeholder in secret_mapping):
                raise StreamValidationError("Sensitive tool placeholder")
            safe, _, _ = AgentToolGuard.inspect_tool_call(tool["name"], args)
            if not safe:
                raise StreamValidationError("Unsafe tool call")
            calls.append(
                {
                    "id": tool["id"],
                    "type": "function",
                    "function": {"name": tool["name"], "arguments": args},
                }
            )
        if calls:
            if state["finish"] not in (None, "tool_calls"):
                raise StreamValidationError("Inconsistent tool completion")
            message["tool_calls"] = calls
        result.append(
            {
                "index": idx,
                "message": message,
                "finish_reason": state["finish"] or ("tool_calls" if calls else "stop"),
            }
        )
    return result, usage


async def _enumerate_stream(
    source: AsyncGenerator[str, None],
) -> AsyncGenerator[Tuple[int, str], None]:
    count = 0
    async for frame in source:
        yield count, frame
        count += 1
