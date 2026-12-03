from __future__ import annotations

import json

import pytest

from sentinelgate.services.stream_validation import StreamValidationError, collect_stream


async def stream(*deltas, done=True):
    for delta in deltas:
        yield "data: " + json.dumps({"choices": delta})
    if done:
        yield "data: [DONE]"


def text(value, index=0):
    return {"index": index, "delta": {"content": value}}


def tool(arguments, index=0, first=True):
    call = {"index": 0, "function": {"arguments": arguments}}
    if first:
        call["id"] = "call_test"
        call["function"]["name"] = "execute_bash"
    return {"index": index, "delta": {"tool_calls": [call]}}


@pytest.mark.asyncio
async def test_late_unsafe_tool_rejected():
    with pytest.raises(StreamValidationError):
        await collect_stream(
            stream(
                [text("First some text")], [tool('{"command":"rm -')], [tool('rf /"}', first=False)]
            ),
            {},
        )


@pytest.mark.asyncio
async def test_safe_mixed_stream_preserves_choices():
    choices, _ = await collect_stream(
        stream([text("hello"), text("other", 1)], [tool('{"command":"git status"}')]), {}
    )
    assert choices[0]["message"]["content"] == "hello"
    assert (
        choices[0]["message"]["tool_calls"][0]["function"]["arguments"]
        == '{"command":"git status"}'
    )
    assert choices[1]["message"]["content"] == "other"


@pytest.mark.asyncio
async def test_later_choice_is_validated():
    with pytest.raises(StreamValidationError):
        await collect_stream(stream([text("safe"), tool('{"command":"rm -rf /"}', 1)]), {})


@pytest.mark.asyncio
async def test_incomplete_stream_rejected():
    with pytest.raises(StreamValidationError):
        await collect_stream(stream([text("partial")], done=False), {})


@pytest.mark.asyncio
async def test_malformed_arguments_rejected():
    with pytest.raises(StreamValidationError):
        await collect_stream(stream([tool('{"command":')]), {})


@pytest.mark.asyncio
async def test_stream_byte_limit():
    with pytest.raises(StreamValidationError):
        await collect_stream(stream([text("too long")]), {}, max_bytes=10)


@pytest.mark.asyncio
async def test_split_secret_redacted():
    choices, _ = await collect_stream(
        stream([text("Key: sk-")], [text("proj-abcdef12345678901234567890123456")]), {}
    )
    output = choices[0]["message"]["content"]
    assert "sk-proj-" not in output
    assert "__SG_SECRET_" in output
