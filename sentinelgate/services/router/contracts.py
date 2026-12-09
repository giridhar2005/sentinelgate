from __future__ import annotations

from typing import Any, Literal, NotRequired, TypedDict

FinishReason = Literal["stop", "length", "tool_calls", "content_filter"]


class ProviderRequest(TypedDict):
    model: str
    messages: list[dict[str, Any]]
    max_tokens: int
    temperature: float
    stream: bool
    tools: NotRequired[list[dict[str, Any]]]


class Usage(TypedDict, total=False):
    prompt_tokens: int
    completion_tokens: int
    total_tokens: int


class Choice(TypedDict):
    index: int
    message: dict[str, Any]
    finish_reason: FinishReason


class ProviderResponse(TypedDict, total=False):
    id: str
    object: str
    created: int
    model: str
    choices: list[Choice]
    usage: Usage


class UnsupportedCapability(ValueError):
    """The provider cannot represent the requested generation options."""


class UpstreamProtocolError(RuntimeError):
    """A provider returned an invalid or unsupported response."""


class UnknownModel(ValueError):
    """The model is not present in the configured inference inventory."""


class ProviderUnavailable(RuntimeError):
    """No eligible provider attempt could finish."""


def require_options(request: dict[str, Any], supported: set[str], provider: str) -> None:
    base = {"model", "messages", "max_tokens", "max_completion_tokens", "stream", "temperature"}
    unsupported = request.keys() - base - supported
    if unsupported:
        # Forward only fixed option names from the validated inference boundary.
        raise UnsupportedCapability(
            f"{provider} does not support all requested generation options."
        )


def object_value(value: Any) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise UpstreamProtocolError("Expected an upstream object.")
    return value


def list_value(value: Any) -> list[Any]:
    if not isinstance(value, list):
        raise UpstreamProtocolError("Expected an upstream array.")
    return value


def text_value(value: Any) -> str:
    if not isinstance(value, str):
        raise UpstreamProtocolError("Expected upstream text.")
    return value


def checked_usage(values: dict[str, Any]) -> Usage:
    usage: Usage = {}
    for name in ("prompt_tokens", "completion_tokens", "total_tokens"):
        value = values.get(name)
        if value is None:
            continue
        if type(value) is not int or not 0 <= value <= 1_000_000_000:
            raise UpstreamProtocolError("Invalid upstream usage counter.")
        if name == "prompt_tokens":
            usage["prompt_tokens"] = value
        elif name == "completion_tokens":
            usage["completion_tokens"] = value
        else:
            usage["total_tokens"] = value
    if "total_tokens" not in usage and "prompt_tokens" in usage and "completion_tokens" in usage:
        usage["total_tokens"] = usage["prompt_tokens"] + usage["completion_tokens"]
    return usage


def reported_usage(data: dict[str, Any], provider_type: str) -> dict[str, Any]:
    """Read actual upstream counters before adapters synthesize missing telemetry."""
    if provider_type == "anthropic":
        usage = data.get("usage")
        if not isinstance(usage, dict):
            return {}
        base = usage.get("input_tokens")
        additions = [
            usage.get(key, 0) for key in ("cache_creation_input_tokens", "cache_read_input_tokens")
        ]
        input_tokens = (
            base + sum(additions)
            if all(type(v) is int and v >= 0 for v in [base, *additions])
            else None
        )
        return {"prompt_tokens": input_tokens, "completion_tokens": usage.get("output_tokens")}
    if provider_type == "gemini":
        usage = data.get("usageMetadata")
        if not isinstance(usage, dict):
            return {}
        output = usage.get("candidatesTokenCount")
        thought = usage.get("thoughtsTokenCount", 0)
        output_tokens = (
            output + thought if all(type(v) is int and v >= 0 for v in (output, thought)) else None
        )
        return {"prompt_tokens": usage.get("promptTokenCount"), "completion_tokens": output_tokens}
    usage = data.get("usage")
    return usage if isinstance(usage, dict) else {}
