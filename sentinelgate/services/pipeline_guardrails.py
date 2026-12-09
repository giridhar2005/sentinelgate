from __future__ import annotations

import json
from typing import Any, Dict, List, Optional, Tuple

from fastapi.responses import JSONResponse

from sentinelgate.core.config import GuardrailsConfig
from sentinelgate.services.guardrails import (
    ContextCompactor,
    PIIGuardrail,
    PromptOptimizer,
    SecretRedactor,
    SecurityInspector,
)
from sentinelgate.services.request_policy import iter_strings


def make_error_response(
    protocol: str,
    message: str,
    error_type: str = "invalid_request_error",
    code: Optional[str] = None,
    status_code: int = 400,
) -> JSONResponse:
    if protocol == "anthropic":
        return JSONResponse(
            status_code=status_code,
            content={
                "type": "error",
                "error": {
                    "type": error_type,
                    "message": message,
                },
            },
        )
    return JSONResponse(
        status_code=status_code,
        content={
            "error": {
                "message": message,
                "type": error_type,
                "code": code,
            }
        },
    )


def run_inbound_guardrails(
    messages: List[Dict[str, Any]],
    secret_action: str,
    req_id: str,
    evals: Any,
    protocol: str,
    principal_id: str,
    config: GuardrailsConfig,
    structured: Dict[str, Any],
) -> Tuple[
    Optional[JSONResponse],
    List[Dict[str, Any]],
    Dict[str, str],
    Dict[str, str],
    int,
]:
    """Execute pre-routing inbound security: secret leak check/redact, prompt injection, and PII masking."""
    secret_mapping: Dict[str, str] = {}
    reverse_mapping: Dict[str, str] = {}
    pii_mapping: Dict[str, str] = {}
    scrubbed_count = 0

    material = [{"content": text} for text in iter_strings([messages, structured])]
    if secret_action == "block":
        is_secret_safe, _ = SecurityInspector.inspect_secrets(material)
        if not is_secret_safe:
            if evals:
                evals.log_guardrail_event(
                    req_id, "SECRET_LEAK", "", blocked=True, principal_id=principal_id
                )
            return (
                make_error_response(
                    protocol=protocol,
                    message="Security Violation: Sensitive credentials detected.",
                    error_type="security_guardrail_violation",
                    code="secret_leak_detected",
                    status_code=400,
                ),
                messages,
                {},
                {},
                0,
            )
    is_inj_safe, _ = (
        SecurityInspector.inspect_injection(material)
        if config.prompt_injection_block
        else (True, None)
    )
    if not is_inj_safe:
        if evals:
            evals.log_guardrail_event(
                req_id, "PROMPT_INJECTION", "", blocked=True, principal_id=principal_id
            )
        return (
            make_error_response(
                protocol=protocol,
                message="Prompt Security Violation: System override detected.",
                error_type="invalid_request_error",
                code="prompt_injection_detected",
                status_code=400,
            ),
            messages,
            {},
            {},
            0,
        )

    def protect(value: Any) -> Any:
        nonlocal scrubbed_count
        if isinstance(value, str):
            if secret_action == "redact":
                value, count = SecretRedactor.redact_text(value, secret_mapping, reverse_mapping)
                scrubbed_count += count
            return PIIGuardrail.mask_text(value, pii_mapping) if config.pii_masking else value
        if isinstance(value, list):
            return [protect(item) for item in value]
        if isinstance(value, dict):
            clean = {}
            for key, item in value.items():
                safe_key = protect(key)
                if (
                    safe_key != key
                    or key in {"name", "id", "tool_call_id"}
                    and isinstance(item, str)
                    and protect(item) != item
                ):
                    raise ValueError("Sensitive data in a structured identifier.")
                if key == "arguments" and isinstance(item, str):
                    clean[key] = json.dumps(protect(json.loads(item)), ensure_ascii=False)
                else:
                    clean[key] = protect(item)
            return clean
        return value

    try:
        masked_messages = protect(messages)
        masked_structured = protect(structured)
    except ValueError:
        return (
            make_error_response(protocol, "Sensitive or invalid structured request content."),
            messages,
            {},
            {},
            0,
        )
    structured.update(masked_structured)
    if scrubbed_count and evals:
        evals.log_guardrail_event(
            req_id, "SECRET_REDACTED", "", blocked=False, principal_id=principal_id
        )

    if config.context_compaction and all(set(m) == {"role", "content"} for m in masked_messages):
        masked_messages = ContextCompactor.compact(masked_messages)
    if config.prompt_optimization:
        masked_messages = PromptOptimizer.optimize_messages(masked_messages)
    return None, masked_messages, secret_mapping, pii_mapping, scrubbed_count


def effective_secret_action(config: GuardrailsConfig, requested: Optional[str]) -> str:
    configured = (
        "block"
        if config.block_secrets and "secret_action" not in config.model_fields_set
        else config.secret_action
    )
    if requested is None:
        return configured
    action = requested.strip().lower()
    ranks = {"off": 0, "redact": 1, "block": 2}
    if action not in ranks:
        raise ValueError("Invalid secret policy.")
    return action if ranks[action] >= ranks[configured] else configured
