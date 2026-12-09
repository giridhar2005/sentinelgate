from __future__ import annotations

import json

import httpx
import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from sentinelgate.services.router.contracts import UnsupportedCapability, UpstreamProtocolError
from sentinelgate.services.router.providers.anthropic import build_anthropic_payload
from sentinelgate.services.router.providers.gemini import (
    build_gemini_payload,
    convert_gemini_to_openai,
)
from sentinelgate.services.router.sse import SSEEvent, iter_sse

_WIRE = "\ufeff: accepted\r\nevent: message\r\ndata: café\r\ndata: 東京\r\n\r\ndata: [DONE]\n\n".encode()


@pytest.mark.asyncio
@given(st.lists(st.integers(min_value=0, max_value=len(_WIRE)), max_size=100))
@settings(max_examples=60, deadline=None)
async def test_sse_fragmentation_with_crlf_utf8_and_multiline_data(cuts):
    async def chunks():
        indexes = [0, *sorted(cuts), len(_WIRE)]
        for left, right in zip(indexes, indexes[1:]):
            yield _WIRE[left:right]

    assert [event async for event in iter_sse(chunks())] == [
        SSEEvent("café\n東京", "message"),
        SSEEvent("[DONE]", None),
    ]


@pytest.mark.asyncio
@pytest.mark.parametrize("payload", [b"data: \xff\n\n", b"data: incomplete", b"data: " + b"a" * 90])
async def test_sse_rejects_partial_invalid_or_oversize_events(payload):
    async def chunks():
        yield payload

    with pytest.raises(UpstreamProtocolError):
        _ = [value async for value in iter_sse(chunks(), event_limit=60)]


def test_anthropic_history_tools_and_sampling_contract():
    payload = build_anthropic_payload(
        {
            "messages": [
                {"role": "system", "content": "System one"},
                {"role": "developer", "content": "System two"},
                {"role": "user", "content": "Find a record."},
                {
                    "role": "assistant",
                    "content": "Checking.",
                    "tool_calls": [
                        {
                            "id": "call_1",
                            "function": {"name": "search", "arguments": '{"q":"record"}'},
                        }
                    ],
                },
                {"role": "tool", "tool_call_id": "call_1", "content": "Found"},
            ],
            "tools": [{"function": {"name": "search", "parameters": {"type": "object"}}}],
            "tool_choice": "required",
            "parallel_tool_calls": False,
            "temperature": 0,
            "top_k": 2,
            "top_p": 0.5,
            "stop": "END",
            "max_tokens": 100,
        },
        "configured-model",
        stream=True,
    )
    assert payload["system"] == "System one\n\nSystem two"
    assert [block["type"] for block in payload["messages"][1]["content"]] == ["text", "tool_use"]
    assert payload["messages"][2]["content"] == [
        {"type": "tool_result", "tool_use_id": "call_1", "content": "Found"}
    ]
    assert payload["tool_choice"] == {"type": "any", "disable_parallel_tool_use": True}
    assert payload["top_k"] == 2 and payload["top_p"] == 0.5
    assert payload["temperature"] == 0 and payload["stop_sequences"] == ["END"]


def test_gemini_preserves_all_choices_parts_and_supported_parameters():
    payload = build_gemini_payload(
        {
            "messages": [{"role": "user", "content": "Answer"}],
            "max_tokens": 8,
            "temperature": 0,
            "top_p": 0.8,
            "n": 2,
            "stop": ["done"],
            "seed": 2,
        },
    )
    assert payload["generationConfig"] == {
        "candidateCount": 2,
        "maxOutputTokens": 8,
        "temperature": 0,
        "topP": 0.8,
        "stopSequences": ["done"],
        "seed": 2,
    }
    response = convert_gemini_to_openai(
        {
            "candidates": [
                {
                    "index": 0,
                    "content": {"parts": [{"text": "A"}, {"text": " and B"}]},
                    "finishReason": "STOP",
                },
                {"index": 1, "content": {"parts": [{"text": "C"}]}, "finishReason": "MAX_TOKENS"},
            ]
        },
        "configured-model",
    )
    assert [choice["message"]["content"] for choice in response["choices"]] == ["A and B", "C"]
    assert [choice["finish_reason"] for choice in response["choices"]] == ["stop", "length"]
    assert response["usage"] == {}
    with pytest.raises(UnsupportedCapability, match="Gemini"):
        build_gemini_payload({"tools": [{"function": {"name": "search"}}]})


def _sse(kind, **fields):
    return f"event: {kind}\ndata: {json.dumps({'type': kind, **fields})}\r\n\r\n"


def test_mixed_anthropic_stream_preserves_block_order_and_usage(test_app):
    client, app = test_app
    events = [
        _sse("message_start", message={"usage": {"input_tokens": 10}}),
        _sse("content_block_start", index=0, content_block={"type": "text", "text": "Checking."}),
        _sse("content_block_stop", index=0),
        _sse(
            "content_block_start",
            index=1,
            content_block={"type": "tool_use", "id": "tool_1", "name": "lookup", "input": {}},
        ),
        _sse(
            "content_block_delta",
            index=1,
            delta={"type": "input_json_delta", "partial_json": '{"key":'},
        ),
        _sse(
            "content_block_delta",
            index=1,
            delta={"type": "input_json_delta", "partial_json": "42}"},
        ),
        _sse("content_block_stop", index=1),
        _sse("content_block_start", index=2, content_block={"type": "text", "text": "Finished."}),
        _sse("content_block_stop", index=2),
        _sse("message_delta", delta={"stop_reason": "tool_use"}, usage={"output_tokens": 5}),
        _sse("message_stop"),
    ]

    async def provider(request):
        assert request.url.path.endswith("/messages")
        return httpx.Response(
            200, text="".join(events), headers={"Content-Type": "text/event-stream"}
        )

    app.state.router.client = httpx.AsyncClient(transport=httpx.MockTransport(provider))
    response = client.post(
        "/v1/messages",
        json={
            "model": "claude-3-5-haiku-20241022",
            "max_tokens": 50,
            "stream": True,
            "messages": [{"role": "user", "content": "Lookup a test value."}],
        },
    )
    assert response.status_code == 200
    assert (
        response.text.index("Checking.")
        < response.text.index('"type": "tool_use"')
        < response.text.index("Finished.")
    )
    assert '"input_tokens": 10' in response.text
    assert '"output_tokens": 5' in response.text
    assert (
        0
        <= float(response.headers["X-Upstream-TTFT-Ms"])
        <= float(response.headers["X-Upstream-Complete-Ms"])
    )


@pytest.mark.parametrize(
    "body",
    [
        'data: {"choices":[{"delta":{"content":"uncommitted"}}]}\n\n',
        'data: {"choices":[{"delta":false}]}\n\ndata: [DONE]\n\n',
    ],
)
def test_invalid_openai_stream_returns_json_before_committing_sse(test_app, body):
    client, app = test_app
    transport = httpx.MockTransport(
        lambda _: httpx.Response(200, text=body, headers={"Content-Type": "text/event-stream"})
    )
    app.state.router.client = httpx.AsyncClient(transport=transport)
    response = client.post(
        "/v1/chat/completions",
        json={
            "model": "gpt-4o-mini",
            "stream": True,
            "messages": [{"role": "user", "content": "Produce text."}],
        },
    )
    assert response.status_code == 502
    assert response.headers["content-type"] == "application/json"
    assert "uncommitted" not in response.text
