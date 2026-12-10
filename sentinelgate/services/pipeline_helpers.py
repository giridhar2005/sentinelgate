from __future__ import annotations

from typing import Any, Dict, List, Optional

from sentinelgate.core.telemetry_otlp import TraceContext


def extract_user_prompt(messages: List[Dict[str, Any]]) -> str:
    for m in reversed(messages):
        if m.get("role") == "user":
            content = m.get("content", "")
            if isinstance(content, str):
                return content
            elif isinstance(content, list):
                return "".join(
                    b.get("text", "")
                    for b in content
                    if isinstance(b, dict) and b.get("type") == "text"
                )
    return ""


def extract_system_prompt(messages: List[Dict[str, Any]], system_param: Any = "") -> str:
    sys_parts = []
    if system_param:
        if isinstance(system_param, str):
            sys_parts.append(system_param)
        elif isinstance(system_param, list):
            for b in system_param:
                if isinstance(b, dict) and b.get("type") == "text":
                    sys_parts.append(b.get("text", ""))
    for m in messages:
        if m.get("role") == "system":
            c = m.get("content", "")
            if isinstance(c, str):
                sys_parts.append(c)
    return " ".join(sys_parts).strip()


def build_upstream_headers(
    req_id: str,
    chosen_p: str,
    lat_ms: float,
    tool_blocked: bool,
    tool_detail: Optional[str],
    trace_ctx: TraceContext,
    scrubbed_count: int,
    hedge_meta: Optional[Dict[str, Any]],
    model: str,
    chosen_m: str,
    route_metadata: dict[str, Any] | None,
    rate_limit_headers: Dict[str, str],
    cost_usd: float,
    auto_saved_usd: float,
) -> Dict[str, str]:
    headers = {
        "X-Request-ID": req_id,
        "X-Cache": "MISS",
        "X-Provider-Used": chosen_p,
        "X-Latency-Ms": f"{lat_ms:.2f}",
        "X-Agent-Firewall-Blocked": "true" if tool_blocked else "false",
        "traceparent": trace_ctx.to_header(),
    }
    if tool_blocked and tool_detail:
        headers["X-Agent-Firewall-Reason"] = str(tool_detail)
    if scrubbed_count > 0:
        headers["X-Secrets-Scrubbed"] = str(scrubbed_count)
    if hedge_meta:
        headers["X-Hedged-Request"] = "true"
        headers["X-Hedge-Winner"] = str(hedge_meta.get("winner", "primary"))
        headers["X-Hedge-Triggered"] = "true" if hedge_meta.get("hedged_triggered") else "false"

    if model == "auto":
        headers["X-Auto-Route"] = f"{chosen_p}/{chosen_m}"
        headers["X-Auto-Saved-USD"] = f"{auto_saved_usd:.6f}"
        auto_meta = route_metadata
        if auto_meta:
            headers["X-Auto-Complexity"] = (
                f"{auto_meta.get('classification', 'simple')} ({auto_meta.get('score', 0)}/100)"
            )

    headers.update(rate_limit_headers)
    return headers


def build_cache_hit_response(
    cached_resp: Dict[str, Any],
    cache_kind: str,
    similarity: float,
    t_perf_start: float,
    req_id: str,
    model: str,
    provider: str,
    metric_model: str,
    principal_id: str,
    trace_ctx: TraceContext,
    scrubbed_count: int,
    rate_limit_headers: Dict[str, str],
    evals: Any,
    protocol: str,
    user_prompt: str,
    to_anthropic_fn: Any,
) -> Any:
    import time

    from fastapi.responses import JSONResponse

    lat_ms = (time.perf_counter() - t_perf_start) * 1000.0
    resp_payload = dict(cached_resp)

    resp_payload.update(
        id=req_id,
        model=model,
        created=int(time.time()),
        sentinel_cache_hit=True,
        sentinel_similarity=round(similarity, 4),
    )

    hdrs = {
        "X-Request-ID": req_id,
        "X-Cache": "HIT",
        "X-Cache-Match": cache_kind,
        "X-Provider-Used": f"{provider}(cached)",
        "X-Model-Used": model,
        "X-Latency-Ms": f"{lat_ms:.2f}",
        "X-Agent-Firewall-Blocked": "false",
        "traceparent": trace_ctx.to_header(),
    }
    if scrubbed_count > 0:
        hdrs["X-Secrets-Scrubbed"] = str(scrubbed_count)
    hdrs.update(rate_limit_headers)

    if evals:
        evals.log_request(
            request_id=req_id,
            model=metric_model,
            provider="cache",
            latency_ms=lat_ms,
            cache_hit=True,
            prompt_tokens=0,
            completion_tokens=0,
            cost_usd=0.0,
            cost_saved_usd=0.0,
            status="CACHE",
            principal_id=principal_id,
        )

    if protocol == "anthropic":
        anthropic_json = to_anthropic_fn(resp_payload, req_id, model, user_prompt)
        return JSONResponse(status_code=200, content=anthropic_json, headers=hdrs)

    for choice in resp_payload["choices"]:
        choice["message"].pop("_block_order", None)
    return JSONResponse(status_code=200, content=resp_payload, headers=hdrs)
