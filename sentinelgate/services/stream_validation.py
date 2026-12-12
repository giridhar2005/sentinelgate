"""Bounded validation of normalized provider events before HTTP commitment."""

from __future__ import annotations

import json
import time
from collections.abc import AsyncGenerator
from dataclasses import dataclass, field
from typing import Any, cast

from sentinelgate.core.runtime import AttemptsExhausted, BoundedWorkers, RuntimeOverloaded
from sentinelgate.services.accounting import BudgetAdmissionError
from sentinelgate.services.agent_guard import AgentToolGuard
from sentinelgate.services.guardrails import SecretRedactor
from sentinelgate.services.request_policy import identifier, iter_strings, validate_json
from sentinelgate.services.router.contracts import (
    Choice,
    FinishReason,
    ProviderUnavailable,
    Usage,
    checked_usage,
)
from sentinelgate.services.router.stream_protocols import index_value


class StreamValidationError(ValueError):
    """An upstream stream could not be committed."""


class ToolRejected(StreamValidationError):
    """A complete tool invocation violates the gateway policy."""


@dataclass
class StreamTimings:
    started: float = field(default_factory=time.perf_counter)
    first_token: float | None = None
    terminal: float | None = None

    def ms(self, stamp: float | None) -> float | None:
        return (stamp - self.started) * 1000 if stamp is not None else None


@dataclass
class ToolState:
    call_id: str = ""
    name: str = ""
    arguments: list[str] = field(default_factory=list)


@dataclass
class ChoiceState:
    text: dict[int, list[str]] = field(default_factory=dict)
    tools: dict[int, ToolState] = field(default_factory=dict)
    order: list[tuple[str, int]] = field(default_factory=list)
    finish: FinishReason | None = None
    stop_sequence: str | None = None

    def apply(self, update: dict[str, Any]) -> bool:
        delta = update.get("delta")
        if delta is None:
            delta = {}
        if not isinstance(delta, dict) or (
            self.finish is not None and (delta or update.get("finish_reason"))
        ):
            raise StreamValidationError("Invalid choice transition.")
        if delta.get("function_call") is not None:
            raise StreamValidationError("Legacy function calls are unsupported.")
        has_token = False
        content = delta.get("content")
        if content is not None:
            value = _fragment(content)
            number = index_value(delta["_block_index"]) if "_block_index" in delta else -1
            if number not in self.text:
                self.text[number] = []
                self.order.append(("text", number))
            self.text[number].append(value)
            has_token = bool(value)
        incoming = delta.get("tool_calls")
        if incoming is not None and not isinstance(incoming, list):
            raise StreamValidationError("Invalid tool delta.")
        for tool in incoming or []:
            number = index_value(tool.get("index", 0))
            if number not in self.tools:
                self.tools[number] = ToolState()
                self.order.append(("tool", number))
            state = self.tools[number]
            if tool.get("type", "function") != "function":
                raise StreamValidationError("Unsupported stream tool type.")
            if tool.get("id") is not None:
                state.call_id += _fragment(tool["id"])
            function = tool.get("function") or {}
            if function.get("name") is not None:
                state.name += _fragment(function["name"])
            if function.get("arguments") is not None:
                state.arguments.append(_fragment(function["arguments"]))
            has_token = True
        if "_stop_sequence" in delta:
            self.stop_sequence = _fragment(delta["_stop_sequence"])
        finish = update.get("finish_reason")
        if finish is not None:
            if finish not in ("stop", "length", "tool_calls", "content_filter"):
                raise StreamValidationError("Unsupported finish reason.")
            self.finish = finish
        return has_token

    def complete(self, index: int, secrets: dict[str, str]) -> Choice:
        original = "".join("".join(self.text[key]) for kind, key in self.order if kind == "text")
        text, _ = SecretRedactor.redact_text(original, {}, {})
        for placeholder in secrets:
            text = text.replace(placeholder, "[REDACTED_SECRET]")

        order = []
        calls: list[dict[str, Any]] = []
        for kind, key in self.order:
            if kind == "text":
                order.append(("text", sum(len(piece) for piece in self.text[key])))
                continue
            tool = self.tools[key]
            args = "".join(tool.arguments)
            try:
                parsed = json.loads(args)
                validate_json(parsed)
            except (ValueError, RecursionError):
                raise StreamValidationError("Invalid tool arguments.") from None
            if not tool.call_id or not tool.name or not isinstance(parsed, dict):
                raise StreamValidationError("Incomplete tool call.")
            identifier(tool.call_id)
            identifier(tool.name)
            if any(
                SecretRedactor.redact_text(value, {}, {})[1]
                or any(token in value for token in secrets)
                for value in iter_strings([parsed, tool.name, tool.call_id])
            ):
                raise ToolRejected("Sensitive data in tool call.")
            safe, _, _ = AgentToolGuard.inspect_tool_call(tool.name, args)
            if not safe:
                raise ToolRejected("Unsafe tool call.")
            order.append(("tool", len(calls)))
            calls.append(
                {
                    "id": tool.call_id,
                    "type": "function",
                    "function": {"name": tool.name, "arguments": args},
                }
            )

        if (
            calls
            and self.finish not in (None, "tool_calls")
            or not calls
            and self.finish == "tool_calls"
        ):
            raise StreamValidationError("Inconsistent tool completion.")
        message: dict[str, Any] = {"role": "assistant", "content": text or None}
        if text != original:
            # When a protected span crosses block boundaries, retain only a sanitized text block.
            order = [("text", len(text)), *(item for item in order if item[0] == "tool")]
        message["_block_order"] = order
        if self.stop_sequence is not None:
            message["_stop_sequence"] = SecretRedactor.redact_text(self.stop_sequence, {}, {})[0]
        if calls:
            message["tool_calls"] = calls
        return {
            "index": index,
            "message": message,
            "finish_reason": self.finish or ("tool_calls" if calls else "stop"),
        }


def _fragment(value: Any) -> str:
    if not isinstance(value, str):
        raise StreamValidationError("Invalid stream fragment.")
    return value


async def collect_stream(
    raw_gen: AsyncGenerator[str, None],
    secret_mapping: dict[str, str],
    max_bytes: int = 2 * 1024 * 1024,
    max_frames: int = 20000,
    timings: StreamTimings | None = None,
    workers: BoundedWorkers | None = None,
) -> tuple[list[Choice], Usage]:
    choices: dict[int, ChoiceState] = {}
    counters: dict[str, Any] = {}
    size = count = 0
    done = False
    try:
        async for raw in raw_gen:
            size += len(raw.encode("utf-8"))
            count += 1
            if size > max_bytes or count > max_frames:
                raise StreamValidationError("Stream limit exceeded.")
            line = raw.strip()
            if not line or line.startswith((":", "event:")):
                continue
            if not line.startswith("data:"):
                raise StreamValidationError("Invalid normalized stream frame.")
            payload = line[5:].strip()
            if payload == "[DONE]":
                done = True
                if timings is not None:
                    timings.terminal = time.perf_counter()
                break
            chunk = json.loads(payload)
            if not isinstance(chunk, dict) or "error" in chunk:
                raise StreamValidationError("Invalid upstream response.")
            usage = chunk.get("usage")
            if usage is not None:
                counters.update(checked_usage(usage))
            incoming = chunk.get("choices", [])
            if not isinstance(incoming, list):
                raise StreamValidationError("Invalid choices.")
            for choice in incoming:
                index = index_value(choice.get("index", 0))
                has_token = choices.setdefault(index, ChoiceState()).apply(choice)
                if has_token and timings is not None and timings.first_token is None:
                    timings.first_token = time.perf_counter()
        if not done or not choices:
            raise StreamValidationError("Incomplete upstream stream.")
        if "prompt_tokens" in counters and "completion_tokens" in counters:
            counters["total_tokens"] = counters["prompt_tokens"] + counters["completion_tokens"]

        def complete_choices():
            return [state.complete(idx, secret_mapping) for idx, state in sorted(choices.items())]

        completed = (
            await workers.run_completion(complete_choices)
            if workers is not None
            else complete_choices()
        )
        return completed, cast(Usage, counters)
    except (
        StreamValidationError,
        BudgetAdmissionError,
        TimeoutError,
        AttemptsExhausted,
        ProviderUnavailable,
        RuntimeOverloaded,
    ):
        raise
    except Exception as exc:
        raise StreamValidationError("Malformed or failed upstream stream.") from exc
    finally:
        await raw_gen.aclose()
