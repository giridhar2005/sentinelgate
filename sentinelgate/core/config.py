from __future__ import annotations

import os
import re
from ipaddress import ip_address
from typing import Any, Dict, List, Literal

import yaml
from pydantic import AnyHttpUrl, BaseModel, Field, model_validator


class ServerConfig(BaseModel):
    host: str = "127.0.0.1"
    port: int = 8000
    admin_token: str = Field(
        default_factory=lambda: os.getenv("SENTINELGATE_ADMIN_TOKEN", ""), repr=False
    )
    cors_origins: List[str] = Field(default_factory=list)
    max_body_size_bytes: int = Field(default=10 * 1024 * 1024, gt=0, le=64 * 1024 * 1024)
    log_format: str = "text"


class CacheConfig(BaseModel):
    enabled: bool = True
    similarity_threshold: float = Field(default=0.92, ge=0, le=1)
    ttl_seconds: int = Field(default=3600, ge=1, le=86400)
    db_path: str = "sentinelgate.db"
    exact_match_fallback: bool = True
    semantic_models: list[str] = Field(default_factory=list)


class RuntimeConfig(BaseModel):
    request_timeout_seconds: float = Field(default=90, gt=0, le=600, allow_inf_nan=False)
    attempt_timeout_seconds: float = Field(default=30, gt=0, le=600, allow_inf_nan=False)
    max_provider_attempts: int = Field(default=4, ge=1, le=16)
    max_inflight_requests: int = Field(default=64, ge=1, le=1024)
    worker_threads: int = Field(default=4, ge=1, le=32)
    worker_capacity: int = Field(default=128, ge=1, le=2048)


class GuardrailsConfig(BaseModel):
    pii_masking: bool = True
    block_secrets: bool = False
    secret_action: Literal["redact", "block", "off"] = "redact"
    prompt_injection_block: bool = True
    max_repair_attempts: int = 1
    prompt_optimization: bool = True
    context_compaction: bool = True


class TenantBudgetConfig(BaseModel):
    daily_limit_usd: float = Field(ge=0, le=1_000_000_000, allow_inf_nan=False)
    monthly_limit_usd: float = Field(ge=0, le=1_000_000_000, allow_inf_nan=False)


class BudgetConfig(BaseModel):
    enabled: bool = True
    daily_limit_usd: float = Field(default=10.0, ge=0, le=1_000_000_000, allow_inf_nan=False)
    tenant_limits: Dict[str, TenantBudgetConfig] = Field(default_factory=dict)


class EvalsConfig(BaseModel):
    enabled: bool = True
    sample_rate: float = Field(default=0.10, ge=0, le=1, allow_inf_nan=False)
    cheaper_fallback_model: str = "groq/llama-3.1-8b-instant"
    judge_model: str = "gemini/gemini-1.5-flash"


class MCPDestination(BaseModel):
    url: AnyHttpUrl
    connect_ip: str

    @model_validator(mode="after")
    def validate_destination(self) -> MCPDestination:
        address = ip_address(self.connect_ip)
        if not address.is_global or address.is_multicast or "%" in self.connect_ip:
            raise ValueError("MCP destinations require a public unicast connection address")
        if (
            self.url.scheme != "https"
            or self.url.username is not None
            or self.url.password is not None
            or self.url.query is not None
            or self.url.fragment is not None
        ):
            raise ValueError(
                "MCP destinations require HTTPS without credentials, query or fragment"
            )
        self.connect_ip = str(address)
        return self


class ProviderModelConfig(BaseModel):
    revision: str | None = Field(default=None, min_length=1, max_length=256)
    input_cost_per_m: float = Field(default=0.0, ge=0, le=1_000_000, allow_inf_nan=False)
    output_cost_per_m: float = Field(default=0.0, ge=0, le=1_000_000, allow_inf_nan=False)
    fallbacks: List[str] = Field(default_factory=list)


class ProviderConfig(BaseModel):
    type: str = "openai"  # openai, anthropic, groq, gemini, ollama, openai_compatible
    base_url: str = ""
    api_keys: List[str] = Field(default_factory=list)
    models: Dict[str, ProviderModelConfig] = Field(default_factory=dict)


class AppConfig(BaseModel):
    server: ServerConfig = Field(default_factory=ServerConfig)
    cache: CacheConfig = Field(default_factory=CacheConfig)
    runtime: RuntimeConfig = Field(default_factory=RuntimeConfig)
    guardrails: GuardrailsConfig = Field(default_factory=GuardrailsConfig)
    budget: BudgetConfig = Field(default_factory=BudgetConfig)
    evals: EvalsConfig = Field(default_factory=EvalsConfig)
    routing_observation: object = None
    mcp_destinations: Dict[str, MCPDestination] = Field(default_factory=dict)
    providers: Dict[str, ProviderConfig] = Field(default_factory=dict)


def expand_env_vars(val: Any) -> Any:
    if isinstance(val, str):
        pattern = re.compile(r"\$\{([^}]+)\}")
        matches = pattern.findall(val)
        for m in matches:
            val = val.replace(f"${{{m}}}", os.getenv(m, ""))
        return val
    elif isinstance(val, list):
        return [expand_env_vars(x) for x in val]
    elif isinstance(val, dict):
        return {k: expand_env_vars(v) for k, v in val.items()}
    return val


def load_config(config_path: str = "config.yaml") -> AppConfig:
    resolved_path = os.getenv("SENTINELGATE_CONFIG", config_path)
    if not os.path.exists(resolved_path):
        if resolved_path == "config.yaml" and os.path.exists("config.example.yaml"):
            resolved_path = "config.example.yaml"
        else:
            return AppConfig()
    try:
        with open(resolved_path, "r", encoding="utf-8") as f:
            raw = yaml.safe_load(f) or {}
        expanded = expand_env_vars(raw)
        return AppConfig.model_validate(expanded)
    except (OSError, ValueError, yaml.YAMLError):
        raise ValueError("Invalid SentinelGate configuration.") from None
