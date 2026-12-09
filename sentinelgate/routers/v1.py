from __future__ import annotations

import logging
import time
import uuid
from re import fullmatch
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, BackgroundTasks, Header, HTTPException, Request
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import BaseModel, StrictBool, StrictInt

from sentinelgate.core.runtime import RuntimeOverloaded, run_until_disconnect
from sentinelgate.core.security import make_openai_error
from sentinelgate.core.telemetry_otlp import OTLPExporter
from sentinelgate.services.gateway_pipeline import GatewayPipeline
from sentinelgate.services.pipeline_guardrails import (
    effective_secret_action,
    make_error_response,
    run_inbound_guardrails,
)
from sentinelgate.services.request_policy import translate_anthropic

logger = logging.getLogger("sentinelgate.v1")

otlp_exporter = OTLPExporter()

router = APIRouter(prefix="/v1", tags=["OpenAI & Anthropic V1"])


class ChatMessage(BaseModel):
    role: str
    content: Any


class ChatCompletionRequest(BaseModel):
    model: str = "gpt-4o-mini"
    messages: List[Dict[str, Any]]
    temperature: Optional[float] = 0.7
    max_tokens: Optional[StrictInt] = None
    stream: Optional[StrictBool] = False
    tools: Optional[List[Dict[str, Any]]] = None
    tool_choice: Optional[Any] = None
    hedge: Optional[StrictBool] = False

    model_config = {"extra": "allow"}


class EmbeddingsRequest(BaseModel):
    model: str
    input: Any


class CreateKeyRequest(BaseModel):
    name: str
    daily_budget_usd: Optional[float] = 10.0
    monthly_budget_usd: Optional[float] = 300.0
    rate_limit_rpm: Optional[int] = 60
    rate_limit_tpm: Optional[int] = 60000
    tier: Optional[str] = None
    budget_tenant: Optional[str] = None


class CacheWarmItem(BaseModel):
    prompt: str
    response: str
    model: Optional[str] = "gpt-4o-mini"
    temperature: Optional[float] = 0.7


def _get_pipeline(request: Request) -> GatewayPipeline:
    pipeline = getattr(request.app.state, "pipeline", None)
    if pipeline is not None:
        return pipeline
    return GatewayPipeline(
        router=request.app.state.router,
        cache=request.app.state.cache,
        budget=request.app.state.budget,
        evals=getattr(request.app.state, "evals", None),
        virtual_keys=getattr(request.app.state, "virtual_keys", None),
        config=getattr(request.app.state, "config", None),
    )


@router.get("/models")
async def list_models(request: Request):
    gateway_router = request.app.state.router
    return JSONResponse(content={"object": "list", "data": gateway_router.get_all_models()})


@router.post("/chat/completions")
async def chat_completions(
    req: ChatCompletionRequest,
    background_tasks: BackgroundTasks,
    request: Request,
    authorization: Optional[str] = Header(None),
    x_no_cache: Optional[str] = Header(None, alias="X-No-Cache"),
    cache_control: Optional[str] = Header(None, alias="Cache-Control"),
    x_hedge: Optional[str] = Header(None, alias="X-Hedge"),
    traceparent: Optional[str] = Header(None, alias="traceparent"),
):
    pipeline = _get_pipeline(request)
    tools_dict = (
        [t.model_dump() if hasattr(t, "model_dump") else t for t in req.tools]
        if req.tools
        else None
    )
    messages_dict = [m.model_dump() if hasattr(m, "model_dump") else m for m in req.messages]

    return await pipeline.execute_chat(
        request=request,
        messages=messages_dict,
        model=req.model,
        protocol="openai",
        tools=tools_dict,
        temperature=req.temperature if req.temperature is not None else 0.7,
        max_tokens=req.max_tokens if req.max_tokens is not None else 2048,
        stream=bool(req.stream),
        bypass_cache=(x_no_cache is not None and x_no_cache.lower() in ("true", "1")),
        hedging_requested=(
            (x_hedge is not None and x_hedge.lower() in ("true", "1")) or bool(req.hedge)
        ),
        extra_payload=req.model_dump(exclude_unset=True),
    )


@router.post("/embeddings")
async def create_embeddings(req: EmbeddingsRequest, request: Request):
    start_time = time.time()
    req_id = f"emb-{uuid.uuid4().hex[:12]}"
    app_router = request.app.state.router

    inputs = [req.input] if isinstance(req.input, str) else req.input
    if (
        not isinstance(inputs, list)
        or not inputs
        or not all(isinstance(item, str) for item in inputs)
    ):
        return make_openai_error(
            "Embedding input must be text or a non-empty list of text.", status_code=400
        )

    config = request.app.state.config.guardrails.model_copy(
        update={"context_compaction": False, "prompt_optimization": False}
    )
    try:
        action = effective_secret_action(config, request.headers.get("X-Secret-Action"))
    except ValueError:
        return make_openai_error("Invalid secret policy.", status_code=400)
    error, masked, _, _, _ = run_inbound_guardrails(
        messages=[{"role": "user", "content": item} for item in inputs],
        secret_action=action,
        req_id=req_id,
        evals=request.app.state.evals,
        protocol="openai",
        principal_id=request.state.auth_context.principal_id,
        config=config,
        structured={},
    )
    if error is not None:
        return error
    try:
        emb_response = await run_until_disconnect(
            request,
            app_router.execute_embeddings(
                model=req.model, inputs=[item["content"] for item in masked]
            ),
        )
        if emb_response is None:
            return JSONResponse({}, status_code=499)
        latency_ms = (time.time() - start_time) * 1000.0
        headers = {
            "X-Request-ID": req_id,
            "X-Provider-Used": "sentinel-fastembed",
            "X-Latency-Ms": f"{latency_ms:.2f}",
        }
        return JSONResponse(content=emb_response, headers=headers)
    except RuntimeOverloaded:
        raise
    except Exception as e:
        logger.error("Embedding generation failed (%s)", type(e).__name__)
        return make_openai_error("Embedding generation failed.", status_code=500)


@router.post("/keys")
async def create_key(req: CreateKeyRequest, request: Request):
    app_keys = request.app.state.virtual_keys
    if (
        req.budget_tenant is not None
        and req.budget_tenant not in request.app.state.config.budget.tenant_limits
    ):
        raise HTTPException(status_code=400, detail="Unknown tenant budget group.")
    fields_set = req.model_fields_set
    try:
        new_k = app_keys.create_key(
            name=req.name,
            daily_budget_usd=req.daily_budget_usd if "daily_budget_usd" in fields_set else None,
            monthly_budget_usd=(
                req.monthly_budget_usd if "monthly_budget_usd" in fields_set else None
            ),
            rate_limit_rpm=req.rate_limit_rpm if "rate_limit_rpm" in fields_set else None,
            rate_limit_tpm=req.rate_limit_tpm if "rate_limit_tpm" in fields_set else None,
            tier=req.tier,
            budget_tenant=req.budget_tenant,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return JSONResponse(content=new_k, headers={"Cache-Control": "no-store"})


@router.get("/keys")
async def list_keys(request: Request):
    app_keys = request.app.state.virtual_keys
    return JSONResponse(content={"keys": app_keys.list_keys()})


@router.delete("/keys/{key_val}")
async def revoke_key(key_val: str, request: Request):
    app_keys = request.app.state.virtual_keys
    success = app_keys.revoke_key(key_val)
    if not success:
        return JSONResponse(status_code=404, content={"error": "Key not found"})
    return JSONResponse(content={"status": "revoked", "principal_id": key_val})


@router.post("/cache/warm")
async def warm_cache(items: List[CacheWarmItem], request: Request):
    app_cache = request.app.state.cache
    auth_ctx = getattr(request.state, "auth_context", None)
    tenant_id = auth_ctx.principal_id if auth_ctx else "default"
    for item in items:
        app_cache.store(
            messages=[{"role": "user", "content": item.prompt}],
            model=item.model or "gpt-4o-mini",
            response={
                "id": f"chatcmpl-warm-{uuid.uuid4().hex[:8]}",
                "object": "chat.completion",
                "created": int(time.time()),
                "model": item.model or "gpt-4o-mini",
                "choices": [
                    {
                        "index": 0,
                        "message": {"role": "assistant", "content": item.response},
                        "finish_reason": "stop",
                    }
                ],
                "usage": {
                    "prompt_tokens": len(item.prompt) // 4,
                    "completion_tokens": len(item.response) // 4,
                    "total_tokens": (len(item.prompt) + len(item.response)) // 4,
                },
            },
            tenant_id=tenant_id,
            temperature=item.temperature if item.temperature is not None else 0.7,
        )
    return JSONResponse(content={"status": "success", "prewarmed_count": len(items)})


@router.get("/evals/export")
async def export_evals(request: Request, limit: Optional[int] = 100):
    app_evals = request.app.state.evals
    return JSONResponse(content={"dataset": app_evals.export_golden_dataset(limit=limit or 100)})


@router.post("/messages")
async def anthropic_messages(
    request: Request,
    background_tasks: BackgroundTasks,
    x_api_key: Optional[str] = Header(None, alias="x-api-key"),
    authorization: Optional[str] = Header(None),
    anthropic_version: Optional[str] = Header("2023-06-01"),
):
    """Anthropic Messages API Adapter (/v1/messages).

    Translates Anthropic Messages requests to SentinelGate's internal router,
    enabling drop-in compatibility with Claude Code CLI and the Anthropic SDK.
    """
    version = anthropic_version or "2023-06-01"
    version = version if fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", version) else ""
    try:
        body = await request.json()
        messages, tools, options = translate_anthropic(body)
        stream = body.get("stream", False)
        if not version or type(stream) is not bool:
            raise ValueError("Invalid stream option or protocol version.")
    except (ValueError, TypeError, RecursionError):
        return make_error_response("anthropic", "Invalid Anthropic request or transport metadata.")

    pipeline = _get_pipeline(request)
    resp = await pipeline.execute_chat(
        request=request,
        messages=messages,
        model=body.get("model", "auto"),
        protocol="anthropic",
        tools=tools,
        temperature=body.get("temperature", 0.7),
        max_tokens=body.get("max_tokens", 2048),
        stream=stream,
        extra_payload=options,
    )
    if isinstance(resp, (JSONResponse, StreamingResponse)):
        resp.headers["anthropic-version"] = version
    return resp
