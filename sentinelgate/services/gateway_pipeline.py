from __future__ import annotations

import logging
import math
import time
import uuid
from typing import Any, AsyncGenerator, Dict, List, Optional, cast

from fastapi import Request
from fastapi.responses import JSONResponse, StreamingResponse

from sentinelgate.core.config import AppConfig, GuardrailsConfig
from sentinelgate.core.runtime import AttemptsExhausted, BoundedWorkers, run_until_disconnect
from sentinelgate.core.telemetry_otlp import OTLPExporter, TraceContext
from sentinelgate.services.accounting import BillingScope, BudgetAdmissionError, billing_scope
from sentinelgate.services.agent_guard import AgentToolGuard
from sentinelgate.services.audit import record_audit_event
from sentinelgate.services.budget import BudgetManager, VirtualKeyManager
from sentinelgate.services.cache import SemanticCache
from sentinelgate.services.evals import EvalsManager
from sentinelgate.services.guardrails import (
    PIIGuardrail,
    SecretRedactor,
)
from sentinelgate.services.pipeline_guardrails import (
    effective_secret_action,
    make_error_response,
    run_inbound_guardrails,
)
from sentinelgate.services.request_policy import (
    normalize_messages,
    normalize_options,
    normalize_tools,
    positive_int,
)
from sentinelgate.services.router import ProviderRouter
from sentinelgate.services.router.contracts import (
    ProviderRequest,
    ProviderUnavailable,
    UnknownModel,
    UnsupportedCapability,
    UpstreamProtocolError,
)

logger = logging.getLogger("sentinelgate.pipeline")


class GatewayPipeline:
    """Unified request lifecycle pipeline for /v1/chat/completions and /v1/messages.

    Executes in strictly ordered stages:
    auth -> rate-limit -> guardrails (PII/secrets/injection) -> semantic cache ->
    budget check -> routing/hedging/failover -> provider execution ->
    tool firewall -> streaming redaction -> metrics.
    """

    def __init__(
        self,
        router: ProviderRouter,
        cache: SemanticCache,
        budget: BudgetManager,
        evals: Optional[EvalsManager] = None,
        virtual_keys: Optional[VirtualKeyManager] = None,
        config: Optional[AppConfig] = None,
        workers: BoundedWorkers | None = None,
    ):
        self.router = router
        self.cache = cache
        self.budget = budget
        self.evals = evals
        self.virtual_keys = virtual_keys
        self.config = config
        self.cache_enabled = config.cache.enabled if config else True
        self.otlp = OTLPExporter()
        self.workers = workers

    async def _blocking(self, fn, /, *args, **kwargs):
        if self.workers is not None:
            return await self.workers.run(fn, *args, **kwargs)
        return fn(*args, **kwargs)

    @staticmethod
    def extract_user_prompt(messages: List[Dict[str, Any]]) -> str:
        from sentinelgate.services.pipeline_helpers import extract_user_prompt

        return extract_user_prompt(messages)

    @staticmethod
    def extract_system_prompt(messages: List[Dict[str, Any]], system_param: Any = "") -> str:
        from sentinelgate.services.pipeline_helpers import extract_system_prompt

        return extract_system_prompt(messages, system_param)

    async def execute_chat(
        self,
        request: Request,
        messages: List[Dict[str, Any]],
        model: str,
        protocol: str = "openai",  # "openai" or "anthropic"
        system_prompt: str = "",
        tools: Optional[List[Dict[str, Any]]] = None,
        temperature: float = 0.7,
        max_tokens: int = 2048,
        stream: bool = False,
        bypass_cache: bool = False,
        hedging_requested: bool = False,
        extra_payload: Optional[Dict[str, Any]] = None,
    ) -> Any:
        t_perf_start = time.perf_counter()
        req_id = (
            f"chatcmpl-{uuid.uuid4().hex[:12]}"
            if protocol == "openai"
            else f"msg_{uuid.uuid4().hex[:16]}"
        )

        trace_header = request.headers.get("traceparent")
        trace_ctx = (
            TraceContext.from_header(trace_header)
            if trace_header
            else TraceContext(trace_id=uuid.uuid4().hex, span_id=uuid.uuid4().hex[:16])
        )

        auth_ctx = getattr(request.state, "auth_context", None)
        tenant_id = auth_ctx.principal_id if auth_ctx else "default"
        rate_limit_headers: Dict[str, str] = getattr(request.state, "rate_limit_headers", {})

        async def _audit(event_type: str, outcome: str, detail: str = "") -> None:
            try:
                await self._blocking(
                    record_audit_event,
                    db_path=self.budget.db_path,
                    principal_id=tenant_id,
                    event_type=event_type,
                    request_id=req_id,
                    subject=tenant_id,
                    outcome=outcome,
                    detail=detail,
                )
            except Exception:
                logger.warning("Failed to persist audit event: %s", event_type, exc_info=True)

        guard_cfg = self.config.guardrails if self.config else GuardrailsConfig()
        try:
            if not isinstance(model, str) or not model or len(model) > 256:
                raise ValueError("Invalid model identifier.")
            if (
                type(temperature) not in (int, float)
                or not math.isfinite(temperature)
                or not 0 <= temperature <= 2
            ):
                raise ValueError("Invalid temperature.")
            positive_int(max_tokens)
            messages = normalize_messages(messages)
            tools = normalize_tools(tools)
            options = normalize_options(extra_payload, tools)
            secret_action = effective_secret_action(
                guard_cfg, request.headers.get("X-Secret-Action")
            )
        except (ValueError, TypeError, RecursionError):
            return make_error_response(protocol, "Invalid inference request or transport metadata.")
        user_prompt = self.extract_user_prompt(messages)
        full_system_prompt = self.extract_system_prompt(messages, system_prompt)
        structured: Dict[str, Any] = {"tools": tools, "options": options}

        err_resp, masked_messages, secret_mapping, pii_mapping, scrubbed_count = (
            run_inbound_guardrails(
                messages=messages,
                secret_action=secret_action,
                req_id=req_id,
                evals=self.evals,
                protocol=protocol,
                principal_id=tenant_id,
                config=guard_cfg,
                structured=structured,
            )
        )
        if err_resp:
            return err_resp
        tools, options = structured["tools"], structured["options"]
        try:
            _, internal_model, _, route_metadata = self.router.plan_model(model, masked_messages)
        except UnknownModel:
            return make_error_response(
                protocol,
                "The requested model is not configured.",
                code="model_not_found",
                status_code=404,
            )
        except ProviderUnavailable:
            return make_error_response(
                protocol, "No eligible provider is available.", status_code=503
            )

        # ---------------------------------------------------------------------
        # STAGE 3: SEMANTIC CACHE LOOKUP (Multi-Tenant Isolated)
        # ---------------------------------------------------------------------
        no_cache_hdr = request.headers.get("X-No-Cache") or ("true" if bypass_cache else None)
        cache_ctrl = request.headers.get("Cache-Control")

        cache_eligible = (
            not (stream or tools or pii_mapping or secret_mapping or options or bypass_cache)
            and secret_action != "off"
            and all(set(m) == {"role", "content"} for m in messages)
            and (no_cache_hdr or "").lower() not in {"true", "1"}
            and not any(
                directive.strip().split("=", 1)[0].lower() in {"no-cache", "no-store"}
                for directive in (cache_ctrl or "").split(",")
            )
        )
        if cache_eligible and self.cache_enabled:
            cached_result = await self._blocking(
                self.cache.lookup,
                messages=masked_messages,
                model=model,
                tenant_id=tenant_id,
                system_prompt=full_system_prompt,
                tools=tools,
                temperature=temperature,
                bypass_header=no_cache_hdr,
                cache_control=cache_ctrl,
            )
            if cached_result:
                from sentinelgate.services.pipeline_helpers import build_cache_hit_response

                cached_resp, sim_score = cached_result
                await _audit("cache.hit", "success", f"similarity={sim_score}")
                return build_cache_hit_response(
                    cached_resp=cached_resp,
                    t_perf_start=t_perf_start,
                    pii_mapping=pii_mapping,
                    secret_mapping=secret_mapping,
                    req_id=req_id,
                    model=model,
                    metric_model="auto" if model == "auto" else internal_model,
                    principal_id=tenant_id,
                    trace_ctx=trace_ctx,
                    scrubbed_count=scrubbed_count,
                    rate_limit_headers=rate_limit_headers,
                    evals=self.evals,
                    protocol=protocol,
                    user_prompt=user_prompt,
                    to_anthropic_fn=self._to_anthropic_response,
                )

        # ---------------------------------------------------------------------
        # STAGE 4: BUDGET & CIRCUIT BREAKER CHECK
        # ---------------------------------------------------------------------
        estimated_prompt_tokens = max(1, len(user_prompt) // 4)
        # ---------------------------------------------------------------------
        # STAGE 5 & 6: ROUTING / HEDGING & PROVIDER EXECUTION
        # ---------------------------------------------------------------------
        provider_request: ProviderRequest = {
            "model": model,
            "messages": masked_messages,
            "max_tokens": max_tokens,
            "temperature": temperature,
            "stream": stream,
        }
        if tools:
            provider_request["tools"] = tools
        request_payload: Dict[str, Any] = {**provider_request, **options}

        hedge_header = request.headers.get("X-Speculative-Hedge", "").lower() in ("true", "1")
        hedge_body = bool(extra_payload.get("hedge", False)) if extra_payload else False
        enable_hedging = (
            (hedge_header or hedging_requested or hedge_body) and not stream and not tools
        )

        tool_blocked = False
        tool_detail: Optional[str] = None
        hedge_meta = None

        async def stream_response():
            raw_stream, chosen_provider, chosen_model = await self.router.execute_request(
                request_payload, stream=True
            )
            return await self._handle_streaming_pipeline(
                raw_gen=cast(AsyncGenerator[str, None], raw_stream),
                protocol=protocol,
                req_id=req_id,
                chosen_p=chosen_provider,
                chosen_m=chosen_model,
                user_prompt=user_prompt,
                rate_limit_headers=rate_limit_headers,
                trace_ctx=trace_ctx,
                secret_mapping=secret_mapping,
                model=model,
                scrubbed_count=scrubbed_count,
                route_metadata=route_metadata,
            )

        scope_token = billing_scope.set(BillingScope(tenant_id, req_id))
        try:
            if stream:
                streaming = await run_until_disconnect(request, stream_response())
                return streaming if streaming is not None else JSONResponse({}, status_code=499)
            if enable_hedging:
                hedged = await run_until_disconnect(
                    request, self.router.execute_hedged_request(request_payload)
                )
                if hedged is None:
                    return JSONResponse({}, status_code=499)
                raw_res, chosen_p, chosen_m, hedge_meta = hedged
            else:
                result = await run_until_disconnect(
                    request, self.router.execute_request(request_payload, stream=False)
                )
                if result is None:
                    return JSONResponse({}, status_code=499)
                raw_res, chosen_p, chosen_m = result
        except BudgetAdmissionError as exc:
            await _audit("budget.exceeded", "denied", "daily_budget_limit")
            return make_error_response(
                protocol,
                str(exc),
                error_type="insufficient_quota",
                code="budget_limit_exceeded",
                status_code=429,
            )
        except (ProviderUnavailable, AttemptsExhausted):
            return make_error_response(
                protocol, "No eligible provider completed the request.", status_code=503
            )
        except TimeoutError:
            return make_error_response(protocol, "Inference deadline exceeded.", status_code=504)
        except UnsupportedCapability as exc:
            return make_error_response(protocol, str(exc), code="unsupported_capability")
        except UpstreamProtocolError:
            return make_error_response(
                protocol, "Invalid upstream provider response.", status_code=502
            )
        finally:
            billing_scope.reset(scope_token)

        lat_ms = (time.perf_counter() - t_perf_start) * 1000.0
        response_json = dict(cast(Dict[str, Any], raw_res))

        # ---------------------------------------------------------------------
        # STAGE 7: AGENT TOOL FIREWALL (Pre-Execution Inspection)
        # ---------------------------------------------------------------------
        is_safe, threat, _, sanitized = await self._blocking(
            AgentToolGuard.inspect_response, response_json
        )
        if not is_safe:
            tool_blocked = True
            tool_detail = threat or "tool_blocked"
            response_json = sanitized
            await _audit("security.block", "denied", "tool_blocked")
            if self.evals:
                self.evals.log_guardrail_event(
                    req_id, "AGENT_TOOL_BLOCKED", "", blocked=True, principal_id=tenant_id
                )

        # ---------------------------------------------------------------------
        # STAGE 8: SECRET REDACTION & PII RESTORATION ON RESPONSE
        # ---------------------------------------------------------------------
        if pii_mapping:
            response_json = PIIGuardrail.restore_in_response(response_json, pii_mapping)
        if secret_mapping:
            response_json = SecretRedactor.restore_in_response(response_json, secret_mapping)

        # ---------------------------------------------------------------------
        # STAGE 9: STORE IN CACHE (NEVER cache tool-call responses)
        # ---------------------------------------------------------------------
        usage = response_json.get("usage", {})
        in_tok = usage.get("prompt_tokens", estimated_prompt_tokens)
        out_tok = usage.get("completion_tokens", 10)

        if not tool_blocked and cache_eligible and self.cache_enabled:
            await self._blocking(
                self.cache.store,
                messages=masked_messages,
                model=model,
                response=response_json,
                tenant_id=tenant_id,
                system_prompt=full_system_prompt,
                tools=tools,
                temperature=temperature,
                prompt_tokens=in_tok,
                completion_tokens=out_tok,
            )

        # ---------------------------------------------------------------------
        # STAGE 10: METRICS & HEADERS
        # ---------------------------------------------------------------------
        cost_usd = self.router.get_model_cost(chosen_p, chosen_m, in_tok, out_tok)
        if self.virtual_keys and auth_ctx and auth_ctx.key_hash:
            precharged = getattr(request.state, "estimated_tokens", estimated_prompt_tokens)
            token_delta = (in_tok + out_tok) - precharged
            if token_delta != 0:
                try:
                    await self._blocking(
                        self.virtual_keys.record_token_adjustment_for_hash,
                        auth_ctx.key_hash,
                        token_delta,
                        window_minute=getattr(request.state, "admission_minute", None),
                    )
                except Exception:
                    logger.warning("Failed to adjust virtual key token bucket", exc_info=True)

        auto_saved_usd = 0.0
        if model == "auto":
            frontier_cost = self.router.get_model_cost("openai", "gpt-4o", in_tok, out_tok)
            auto_saved_usd = max(0.0, frontier_cost - cost_usd)

        from sentinelgate.services.pipeline_helpers import build_upstream_headers

        headers = build_upstream_headers(
            req_id=req_id,
            chosen_p=chosen_p,
            lat_ms=lat_ms,
            tool_blocked=tool_blocked,
            tool_detail=tool_detail,
            trace_ctx=trace_ctx,
            scrubbed_count=scrubbed_count,
            hedge_meta=hedge_meta,
            model=model,
            chosen_m=chosen_m,
            route_metadata=route_metadata,
            rate_limit_headers=rate_limit_headers,
            cost_usd=cost_usd,
            auto_saved_usd=auto_saved_usd,
        )
        headers["X-Model-Used"] = chosen_m

        if self.evals:
            self.evals.log_request(
                request_id=req_id,
                model="auto" if model == "auto" else chosen_m,
                provider=chosen_p,
                latency_ms=lat_ms,
                cache_hit=False,
                prompt_tokens=in_tok,
                completion_tokens=out_tok,
                cost_usd=cost_usd,
                cost_saved_usd=auto_saved_usd,
                status="BLOCKED" if tool_blocked else "UPSTREAM",
                principal_id=tenant_id,
            )

        if protocol == "anthropic":
            anthropic_json = self._to_anthropic_response(
                response_json, req_id, chosen_m, user_prompt
            )
            return JSONResponse(status_code=200, content=anthropic_json, headers=headers)

        for choice in response_json.get("choices", []):
            message = choice.get("message", {})
            message.pop("_block_order", None)
            message.pop("_stop_sequence", None)
        return JSONResponse(status_code=200, content=response_json, headers=headers)

    async def _handle_streaming_pipeline(
        self,
        raw_gen: AsyncGenerator[str, None],
        protocol: str,
        req_id: str,
        chosen_p: str,
        chosen_m: str,
        user_prompt: str,
        rate_limit_headers: Dict[str, str],
        trace_ctx: TraceContext,
        secret_mapping: Dict[str, str],
        model: str = "gpt-4o-mini",
        scrubbed_count: int = 0,
        route_metadata: dict[str, Any] | None = None,
    ) -> StreamingResponse | JSONResponse:
        from sentinelgate.services.pipeline_streaming import handle_streaming_pipeline

        return await handle_streaming_pipeline(
            raw_gen=raw_gen,
            protocol=protocol,
            req_id=req_id,
            chosen_p=chosen_p,
            chosen_m=chosen_m,
            user_prompt=user_prompt,
            rate_limit_headers=rate_limit_headers,
            trace_ctx=trace_ctx,
            secret_mapping=secret_mapping,
            route_metadata=route_metadata,
            model=model,
            workers=self.workers,
            scrubbed_count=scrubbed_count,
        )

    def _to_anthropic_response(
        self,
        openai_json: Dict[str, Any],
        req_id: str,
        model: str,
        user_prompt: str,
    ) -> Dict[str, Any]:
        from sentinelgate.services.pipeline_streaming import convert_openai_to_anthropic

        return convert_openai_to_anthropic(
            openai_json=openai_json,
            req_id=req_id,
            model=model,
            user_prompt=user_prompt,
        )
