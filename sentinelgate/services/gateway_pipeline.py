from __future__ import annotations

import logging
import math
import sqlite3
import time
import uuid
from dataclasses import replace
from typing import TYPE_CHECKING, Any, AsyncGenerator, Dict, List, Optional, cast

from fastapi import Request
from fastapi.responses import JSONResponse, StreamingResponse

from sentinelgate.core.config import AppConfig, GuardrailsConfig
from sentinelgate.core.runtime import (
    AttemptsExhausted,
    BoundedWorkers,
    RuntimeOverloaded,
    current_runtime,
    run_until_disconnect,
)
from sentinelgate.core.runtime_metrics import Event, Stage, event, timed
from sentinelgate.core.telemetry_otlp import TraceContext
from sentinelgate.services.accounting import BillingScope, BudgetAdmissionError, billing_scope
from sentinelgate.services.agent_guard import AgentToolGuard
from sentinelgate.services.audit import record_audit_event
from sentinelgate.services.budget import BudgetManager, VirtualKeyManager
from sentinelgate.services.cache import RequestCacheKey, SemanticCache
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

if TYPE_CHECKING:
    from sentinelgate.services.routing_observation import RoutingObserver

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
        self.workers = workers
        self.routing_observer: RoutingObserver | None = None

    async def _blocking(self, fn, /, *args, **kwargs):
        if self.workers is not None:
            return await self.workers.run(fn, *args, **kwargs)
        return fn(*args, **kwargs)

    async def _complete(self, fn, /, *args, **kwargs):
        if self.workers is not None:
            return await self.workers.run_completion(fn, *args, **kwargs)
        return fn(*args, **kwargs)

    @staticmethod
    def extract_user_prompt(messages: List[Dict[str, Any]]) -> str:
        from sentinelgate.services.pipeline_helpers import extract_user_prompt

        return extract_user_prompt(messages)

    @staticmethod
    def extract_system_prompt(messages: List[Dict[str, Any]], system_param: Any = "") -> str:
        from sentinelgate.services.pipeline_helpers import extract_system_prompt

        return extract_system_prompt(messages, system_param)

    def _cache_key(
        self,
        principal: str,
        provider: str,
        resolved_model: str,
        protocol: str,
        messages: list[dict[str, Any]],
        temperature: float,
        max_tokens: int,
        options: dict[str, Any],
        guardrails: GuardrailsConfig,
        secret_action: str,
    ) -> RequestCacheKey:
        deployment = self.router.providers.get(provider, {})
        if hasattr(deployment, "model_dump"):
            deployment = deployment.model_dump()
        name = f"{provider}/{resolved_model}"
        parameters = {"temperature": float(temperature), "max_tokens": max_tokens, **options}
        # The order of JSON Schema properties can constrain a provider's output order.
        if "response_format" in parameters:
            import json

            parameters["response_format"] = json.dumps(
                parameters["response_format"], ensure_ascii=True, separators=(",", ":")
            )
        return RequestCacheKey.build(
            principal,
            name,
            protocol,
            messages,
            parameters,
            {
                "version": 1,
                "secret_action": secret_action,
                **guardrails.model_dump(exclude={"secret_action"}),
            },
            deployment={
                "type": deployment.get("type", "openai"),
                "endpoint": deployment.get("base_url", "").rstrip("/"),
                "revision": deployment.get("models", {}).get(resolved_model, {}).get("revision"),
                "sandbox": self.router.is_sandbox_mode(),
            },
            semantic=bool(
                self.config
                and name in self.config.cache.semantic_models
                and not options
                and temperature == 0
                and protocol == "openai"
            ),
        )

    async def warm_cache(
        self, request: Request, prompt: str, model: str, temperature: float, response: str
    ) -> bool:
        if not self.cache_enabled or model == "auto":
            return False
        auth = request.state.auth_context
        guardrails = self.config.guardrails if self.config else GuardrailsConfig()
        try:
            if not math.isfinite(temperature) or not 0 <= temperature <= 2:
                return False
            action = effective_secret_action(guardrails, None)
            messages = [{"role": "user", "content": prompt}]
            error, masked, secrets, pii, _ = run_inbound_guardrails(
                messages=messages,
                secret_action=action,
                req_id=uuid.uuid4().hex,
                evals=None,
                protocol="openai",
                principal_id=auth.principal_id,
                config=guardrails,
                structured={},
            )
            if error is not None or secrets or pii or action == "off":
                return False
            provider, resolved_model, _, _ = self.router.plan_model(model, masked)
            key = self._cache_key(
                auth.principal_id,
                provider,
                resolved_model,
                "openai",
                masked,
                temperature,
                2048,
                {},
                guardrails,
                action,
            )
            # A supplied response is eligible only for the exact request.
            return bool(
                await self._blocking(
                    self.cache.store_request,
                    replace(key, semantic_prompt=None),
                    {"choices": [{"message": {"content": response}, "finish_reason": "stop"}]},
                )
            )
        except (UnknownModel, ProviderUnavailable, ValueError, sqlite3.Error):
            return False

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
        runtime = current_runtime.get()
        if runtime is not None:
            runtime.observe_admission()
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
            with timed(Stage.ROUTING):
                planned_provider, internal_model, _, route_metadata = self.router.plan_model(
                    model, masked_messages
                )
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
        hedge_header = request.headers.get("X-Speculative-Hedge", "").lower() in ("true", "1")
        hedge_body = bool(extra_payload.get("hedge", False)) if extra_payload else False
        enable_hedging = (
            (hedge_header or hedging_requested or hedge_body) and not stream and not tools
        )
        directives = {
            directive.strip().partition("=")[0].strip().lower()
            for header in request.headers.getlist("Cache-Control")
            for directive in header.split(",")
        }
        cache_bypass = (
            bypass_cache
            or any(
                v.strip().lower() in {"true", "1"} for v in request.headers.getlist("X-No-Cache")
            )
            or bool(directives & {"no-cache", "no-store", "max-age"})
        )
        cache_key = None
        if (
            auth_ctx is not None
            and self.cache_enabled
            and not (
                stream or tools or pii_mapping or secret_mapping or cache_bypass or enable_hedging
            )
            and not system_prompt
            and secret_action != "off"
            and not (
                {"tool_choice", "parallel_tool_calls", "stream_options", "user", "metadata"}
                & options.keys()
            )
            and all(set(m) == {"role", "content"} and m["role"] != "tool" for m in messages)
            and not self.router.chaos_enabled
        ):
            try:
                cache_key = self._cache_key(
                    tenant_id,
                    planned_provider,
                    internal_model,
                    protocol,
                    masked_messages,
                    temperature,
                    max_tokens,
                    options,
                    guard_cfg,
                    secret_action,
                )
                with timed(Stage.CACHE_LOOKUP):
                    cached_result = await self._blocking(self.cache.lookup_request, cache_key)
            except (sqlite3.Error, RuntimeOverloaded, UnicodeError):
                event(Event.CACHE_ERROR)
                logger.warning("Cache lookup unavailable")
                cached_result = None
            if cached_result:
                event(Event.CACHE_EXACT if cached_result.kind == "exact" else Event.CACHE_SEMANTIC)
                from sentinelgate.services.pipeline_helpers import build_cache_hit_response

                await _audit("cache.hit", "success", f"similarity={cached_result.similarity:.6f}")
                return build_cache_hit_response(
                    cached_resp=cached_result.response,
                    cache_kind=cached_result.kind,
                    similarity=cached_result.similarity,
                    t_perf_start=t_perf_start,
                    req_id=req_id,
                    model=internal_model,
                    provider=planned_provider,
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
            event(Event.CACHE_MISS)
        else:
            event(Event.CACHE_BYPASS)

        if "only-if-cached" in directives:
            return make_error_response(
                protocol, "No eligible cached completion is available.", status_code=504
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

        observer = self.routing_observer
        if observer is not None and not (
            auth_ctx is not None
            and auth_ctx.is_admin
            and request.headers.get("X-SentinelGate-Observation") == "mcq-en-v1"
            and model == "auto"
            and protocol == "openai"
            and temperature == 0
            and "no-store" not in directives
            and guard_cfg.pii_masking
            and guard_cfg.prompt_injection_block
            and secret_action != "off"
            and not (
                tools
                or options
                or system_prompt
                or pii_mapping
                or secret_mapping
                or scrubbed_count
                or enable_hedging
            )
        ):
            observer = None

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
                if observer is not None and isinstance(streaming, StreamingResponse):
                    observer.offer(masked_messages, route_metadata)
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
        is_safe, threat, _, sanitized = await self._complete(
            AgentToolGuard.inspect_response, response_json
        )
        if is_safe and observer is not None:
            observer.offer(masked_messages, route_metadata)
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

        if (
            not tool_blocked
            and cache_key is not None
            and (chosen_p, chosen_m) == (planned_provider, internal_model)
        ):
            try:
                await self._blocking(self.cache.store_request, cache_key, response_json)
            except (sqlite3.Error, RuntimeOverloaded):
                event(Event.CACHE_ERROR)
                logger.warning("Cache store unavailable")

        # ---------------------------------------------------------------------
        # STAGE 10: METRICS & HEADERS
        # ---------------------------------------------------------------------
        cost_usd = self.router.get_model_cost(chosen_p, chosen_m, in_tok, out_tok)
        if self.virtual_keys and auth_ctx and auth_ctx.key_hash:
            precharged = getattr(request.state, "estimated_tokens", estimated_prompt_tokens)
            token_delta = (in_tok + out_tok) - precharged
            if token_delta != 0:
                try:
                    await self._complete(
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

        response_json["id"] = req_id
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
