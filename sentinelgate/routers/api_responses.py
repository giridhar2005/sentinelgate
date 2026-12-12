"""Field-level response contracts for public JSON APIs.

The gateway preserves provider extensions, so compatible message models allow
additional fields while making the stable protocol shape explicit in OpenAPI.
"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict

from sentinelgate.services.evaluation import EvaluationProvenance


class _ExtensibleResponse(BaseModel):
    model_config = ConfigDict(extra="allow")


class OpenAIUsageResponse(_ExtensibleResponse):
    prompt_tokens: int | None = None
    completion_tokens: int | None = None
    total_tokens: int | None = None


class OpenAIToolFunctionResponse(_ExtensibleResponse):
    name: str
    arguments: str


class OpenAIToolCallResponse(_ExtensibleResponse):
    id: str
    type: Literal["function"]
    function: OpenAIToolFunctionResponse


class OpenAIImageUrlResponse(_ExtensibleResponse):
    url: str
    detail: Literal["auto", "low", "high"] | None = None


class OpenAIContentPartResponse(_ExtensibleResponse):
    type: str
    text: str | None = None
    image_url: OpenAIImageUrlResponse | None = None
    refusal: str | None = None


class OpenAIMessageResponse(_ExtensibleResponse):
    role: Literal["assistant"]
    content: str | list[OpenAIContentPartResponse] | None = None
    tool_calls: list[OpenAIToolCallResponse] | None = None
    refusal: str | None = None


class OpenAICompletionChoiceResponse(_ExtensibleResponse):
    index: int
    message: OpenAIMessageResponse
    finish_reason: Literal["stop", "length", "tool_calls", "function_call", "content_filter"] | None


class OpenAICompletionResponse(_ExtensibleResponse):
    id: str
    object: Literal["chat.completion"]
    created: int
    model: str
    choices: list[OpenAICompletionChoiceResponse]
    usage: OpenAIUsageResponse | None = None


class OpenAIStreamDeltaResponse(_ExtensibleResponse):
    role: Literal["assistant"] | None = None
    content: str | None = None
    tool_calls: list[dict[str, Any]] | None = None
    refusal: str | None = None


class OpenAIStreamChoiceResponse(_ExtensibleResponse):
    index: int
    delta: OpenAIStreamDeltaResponse
    finish_reason: Literal["stop", "length", "tool_calls", "function_call", "content_filter"] | None


class OpenAIStreamChunkResponse(_ExtensibleResponse):
    id: str
    object: Literal["chat.completion.chunk"]
    created: int
    model: str
    choices: list[OpenAIStreamChoiceResponse]


OpenAICompletionJSONResponse = OpenAICompletionResponse | OpenAIStreamChunkResponse


class OpenAIErrorDetail(_ExtensibleResponse):
    message: str
    type: str
    param: str | None = None
    code: str | int | None = None


class OpenAIErrorResponse(_ExtensibleResponse):
    error: OpenAIErrorDetail


class AnthropicTextBlock(BaseModel):
    type: Literal["text"]
    text: str
    model_config = ConfigDict(extra="allow")


class AnthropicToolUseBlock(BaseModel):
    type: Literal["tool_use"]
    id: str
    name: str
    input: dict[str, Any]
    model_config = ConfigDict(extra="allow")


class AnthropicUsageResponse(_ExtensibleResponse):
    input_tokens: int
    output_tokens: int
    cache_creation_input_tokens: int | None = None
    cache_read_input_tokens: int | None = None


class AnthropicMessageResponse(_ExtensibleResponse):
    id: str
    type: Literal["message"]
    role: Literal["assistant"]
    model: str
    # Keep unknown upstream blocks compatible while documenting common blocks.
    content: list[AnthropicTextBlock | AnthropicToolUseBlock | dict[str, Any]]
    stop_reason: (
        Literal["end_turn", "max_tokens", "stop_sequence", "refusal", "tool_use", "pause_turn"]
        | None
    )
    stop_sequence: str | None
    usage: AnthropicUsageResponse


class AnthropicErrorDetail(BaseModel):
    type: str
    message: str


class AnthropicErrorResponse(BaseModel):
    type: Literal["error"]
    error: AnthropicErrorDetail


class EmbeddingItemResponse(BaseModel):
    object: Literal["embedding"]
    index: int
    embedding: list[float]


class EmbeddingUsageResponse(BaseModel):
    prompt_tokens: int
    total_tokens: int


class EmbeddingsResponse(BaseModel):
    object: Literal["list"]
    data: list[EmbeddingItemResponse]
    model: str
    embedding_space: str
    usage: EmbeddingUsageResponse


class EvaluationExportRowResponse(BaseModel):
    id: int
    outcome: Literal["valid", "invalid", "failed", "abstained", "timed_out"]
    reason_code: Literal[
        "scored",
        "malformed_output",
        "unusable_input",
        "judge_abstained",
        "execution_failed",
        "deadline",
        "cancelled",
    ]
    score: int | None
    parity_win: bool | None
    provenance: EvaluationProvenance
    timestamp: float


class EvaluationExportResponse(BaseModel):
    schema_version: Literal[1]
    dataset: list[EvaluationExportRowResponse]
    through_id: int
    next_after_id: int | None
    unverified_legacy_count: int


class MCPErrorResponse(BaseModel):
    code: int
    message: str
    data: dict[str, Any] | list[Any] | str | int | float | bool | None = None


class MCPContentResponse(_ExtensibleResponse):
    type: str
    text: str | None = None


class MCPResultResponse(_ExtensibleResponse):
    content: list[MCPContentResponse] | None = None
    isError: bool | None = None


class MCPJsonRpcResponse(_ExtensibleResponse):
    jsonrpc: Literal["2.0"]
    id: int | str | None
    result: MCPResultResponse | None = None
    error: MCPErrorResponse | None = None


class TraceJsonlMessage(BaseModel):
    role: Literal["user", "assistant"]
    content: str


class TraceJsonlMetadata(BaseModel):
    request_id: str
    model: str
    provider: str
    latency_ms: float
    cost_usd: float
    status: str
    timestamp: float


class TraceJsonlRow(BaseModel):
    messages: list[TraceJsonlMessage]
    metadata: TraceJsonlMetadata
