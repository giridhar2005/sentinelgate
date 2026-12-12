from __future__ import annotations

import contextlib
import logging
import os
from functools import cache as memoize
from typing import Optional

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, RedirectResponse

from sentinelgate._version import __version__
from sentinelgate.core.config import AppConfig, load_config
from sentinelgate.core.database import init_db
from sentinelgate.core.runtime import BoundedWorkers, InferenceAdmission, RuntimeOverloaded
from sentinelgate.core.runtime_metrics import RuntimeMetrics
from sentinelgate.core.security import (
    JSONLogFormatter,
    LogSanitizationFilter,
    RequestBodyLimitMiddleware,
    SecurityHeadersMiddleware,
    valid_admin_token,
    verify_auth,
)
from sentinelgate.core.telemetry_otlp import OTLPExporter, OTLPRequestMiddleware
from sentinelgate.routers import analytics, dashboard, health, mcp, metrics, v1
from sentinelgate.services.accounting import AttemptLedger
from sentinelgate.services.budget import BudgetManager, VirtualKeyManager
from sentinelgate.services.cache import SemanticCache
from sentinelgate.services.discovery import ProviderDiscovery, print_startup_banner
from sentinelgate.services.evals import EvalsManager
from sentinelgate.services.gateway_pipeline import GatewayPipeline
from sentinelgate.services.router import ProviderRouter
from sentinelgate.services.tiers import TierManager

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")
logger = logging.getLogger("sentinelgate")
logger.addFilter(LogSanitizationFilter())
for log_name in ("httpx", "uvicorn.access"):
    logging.getLogger(log_name).addFilter(LogSanitizationFilter())


def configure_logging(log_format: str = "text") -> None:
    """Configure structured JSON logging for enterprise log ingestion platforms."""
    if os.getenv("SENTINELGATE_LOG_FORMAT", "").lower() == "json" or log_format == "json":
        handler = logging.StreamHandler()
        handler.setFormatter(JSONLogFormatter())
        handler.addFilter(LogSanitizationFilter())
        root_logger = logging.getLogger()
        root_logger.handlers = [handler]
        root_logger.setLevel(logging.INFO)


def check_demo_mode_constraints(config: AppConfig) -> None:
    if os.getenv("DEMO_MODE", "").lower() != "true":
        return
    host = getattr(config.server, "host", "127.0.0.1")
    if host not in ("127.0.0.1", "localhost"):
        raise ValueError(
            f"Keyless demo mode (--demo) can only be bound to 127.0.0.1 or localhost. Current host: {host}"
        )

    real_keys = []
    for env_var in ["OPENAI_API_KEY", "ANTHROPIC_API_KEY", "GROQ_API_KEY", "GEMINI_API_KEY"]:
        val = os.getenv(env_var, "").strip()
        if (
            val
            and not val.startswith("${")
            and val not in ("mock", "test", "key-alpha", "key-beta", "demo")
        ):
            real_keys.append(env_var)

    for name, provider in config.providers.items():
        for key in provider.api_keys:
            key_str = key.strip()
            if (
                key_str
                and not key_str.startswith("${")
                and key_str
                not in ("mock", "test", "key-alpha", "key-beta", "groq-key-1", "ant-key-1", "demo")
            ):
                if key_str.startswith("sk-") or len(key_str) >= 20:
                    real_keys.append(f"{name} api_key")

    if real_keys:
        raise ValueError(
            f"Keyless demo mode refused to start: real provider keys detected in environment/config ({', '.join(real_keys)}). "
            "Cannot run unauthenticated demo mode with active credentials."
        )

    logger.warning("=" * 78)
    logger.warning("! [SECURITY WARNING] RUNNING IN KEYLESS ZERO-KEY DEMO MODE !".center(76))
    logger.warning(
        "! Bound to 127.0.0.1. Unauthenticated local access enabled. Never expose to network !".center(
            76
        )
    )
    logger.warning("=" * 78)


async def get_openapi_endpoint(request: Request):
    from fastapi.openapi.utils import get_openapi

    from sentinelgate.core.security import ROUTE_ROLES
    from sentinelgate.routers.api_responses import (
        TraceJsonlMessage,
        TraceJsonlMetadata,
        TraceJsonlRow,
    )

    app = request.app
    schema = get_openapi(title=app.title, version=app.version, routes=app.routes)
    components = schema.setdefault("components", {})
    schemas = components.setdefault("schemas", {})
    for response_model in (TraceJsonlMessage, TraceJsonlMetadata, TraceJsonlRow):
        schemas.setdefault(
            response_model.__name__,
            response_model.model_json_schema(ref_template="#/components/schemas/{model}"),
        )
    components["securitySchemes"] = {
        "BearerAuth": {"type": "http", "scheme": "bearer"},
        "ApiKeyAuth": {
            "type": "apiKey",
            "in": "header",
            "name": "x-api-key",
        },
    }
    for (method, path), role in ROUTE_ROLES.items():
        operation = schema.get("paths", {}).get(path, {}).get(method.lower())
        if operation is None:
            continue
        operation["x-sentinelgate-authentication"] = role
        if role == "public":
            operation["security"] = []
        else:
            operation["security"] = [{"BearerAuth": []}, {"ApiKeyAuth": []}]
            operation.setdefault("responses", {}).setdefault(
                "401", {"description": "Missing or invalid authentication credentials."}
            )
            if role == "admin":
                operation["responses"].setdefault(
                    "403", {"description": "Authenticated principal lacks administrator access."}
                )
    messages = schema.get("paths", {}).get("/v1/messages", {}).get("post")
    if messages is not None:
        messages["requestBody"] = {
            "required": True,
            "content": {
                "application/json": {
                    "schema": {
                        "type": "object",
                        "required": ["messages"],
                        "properties": {
                            "model": {"type": "string", "default": "auto"},
                            "messages": {
                                "type": "array",
                                "minItems": 1,
                                "items": {
                                    "type": "object",
                                    "required": ["role", "content"],
                                    "properties": {
                                        "role": {"type": "string", "enum": ["user", "assistant"]},
                                        "content": {"type": ["string", "array"]},
                                    },
                                    "additionalProperties": False,
                                },
                            },
                            "max_tokens": {"type": "integer"},
                            "stream": {"type": "boolean", "default": False},
                            "temperature": {"type": "number"},
                            "system": {"type": ["string", "array"]},
                            "top_p": {"type": "number"},
                            "top_k": {"type": "integer"},
                            "metadata": {"type": "object"},
                            "stop_sequences": {"type": "array", "items": {"type": "string"}},
                            "tools": {
                                "type": "array",
                                "items": {
                                    "type": "object",
                                    "required": ["name", "input_schema"],
                                    "properties": {
                                        "name": {"type": "string"},
                                        "description": {"type": "string"},
                                        "input_schema": {"type": "object"},
                                    },
                                },
                            },
                            "tool_choice": {
                                "type": "object",
                                "properties": {
                                    "type": {
                                        "type": "string",
                                        "enum": ["auto", "none", "any", "tool"],
                                    },
                                    "name": {"type": "string"},
                                    "disable_parallel_tool_use": {"type": "boolean"},
                                },
                            },
                        },
                        "additionalProperties": False,
                    }
                }
            },
            "description": "Anthropic Messages request; protocol translation and value validation are applied by the adapter.",
        }
    for path in ("/v1/chat/completions", "/v1/messages"):
        operation = schema.get("paths", {}).get(path, {}).get("post")
        if operation is not None:
            response = operation.setdefault("responses", {}).setdefault(
                "200",
                {
                    "description": "Successful response; JSON when stream is false, Server-Sent Events when true."
                },
            )
            response.setdefault("content", {}).setdefault(
                "application/json", {"schema": {"type": "object"}}
            )
            response["content"].setdefault(
                "text/event-stream",
                {
                    "schema": {"type": "string"},
                    "x-event-data-schema": (
                        "#/components/schemas/OpenAIStreamChunkResponse"
                        if path.endswith("chat/completions")
                        else "Anthropic named event payloads; see x-streaming-contract"
                    ),
                },
            )
            operation["x-streaming-contract"] = (
                "OpenAI data chunks followed by data: [DONE]"
                if path.endswith("chat/completions")
                else "Anthropic named message events ending in message_stop"
            )
    return JSONResponse(schema)


async def get_docs_endpoint(request: Request):
    from fastapi.openapi.docs import get_swagger_ui_html

    return get_swagger_ui_html(
        openapi_url="/openapi.json", title=request.app.title + " - Documentation"
    )


async def get_redoc_endpoint(request: Request):
    from fastapi.openapi.docs import get_redoc_html

    return get_redoc_html(openapi_url="/openapi.json", title=request.app.title + " - ReDoc")


def create_app(config_path: Optional[str] = None, db_path: Optional[str] = None) -> FastAPI:
    cfg_file: str = (
        config_path if config_path is not None else os.getenv("SENTINELGATE_CONFIG", "config.yaml")
    )
    config: AppConfig = load_config(cfg_file)
    bind_host = os.getenv("SENTINELGATE_BIND_HOST")
    bind_port = os.getenv("SENTINELGATE_BIND_PORT")
    if bind_host:
        config.server.host = bind_host
    if bind_port:
        config.server.port = int(bind_port)
    demo_mode = os.getenv("DEMO_MODE", "").lower() == "true"
    check_demo_mode_constraints(config)
    if not demo_mode and not valid_admin_token(config.server.admin_token):
        raise ValueError(
            "Configure a securely generated SENTINELGATE_ADMIN_TOKEN before starting SentinelGate."
        )
    configure_logging(config.server.log_format)
    active_db: str = (
        db_path
        if db_path is not None
        else (os.getenv("SENTINELGATE_DB") or config.cache.db_path or "sentinelgate.db")
    )

    # Initialize SQLite schema with WAL mode
    init_db(active_db)

    # Services
    gateway_router = ProviderRouter(config_path=cfg_file, config=config)
    evals = EvalsManager(db_path=active_db, sample_rate=config.evals.sample_rate)
    budget = BudgetManager(db_path=active_db, daily_limit_usd=config.budget.daily_limit_usd)
    gateway_router.ledger = AttemptLedger(budget, config.budget.tenant_limits)
    virtual_keys = VirtualKeyManager(db_path=active_db)
    tiers = TierManager(db_path=active_db)
    workers = BoundedWorkers(config.runtime.worker_threads, config.runtime.worker_capacity)
    gateway_router.workers = workers
    cache = SemanticCache(
        db_path=active_db,
        similarity_threshold=config.cache.similarity_threshold,
        default_ttl=config.cache.ttl_seconds,
        exact_match_fallback=config.cache.exact_match_fallback,
        memory_only=True,
    )

    runtime_metrics = RuntimeMetrics()
    otlp_exporter = OTLPExporter()

    @contextlib.asynccontextmanager
    async def lifespan(app: FastAPI):
        logger.info("Initializing SentinelGate Gateway engine...")
        try:
            await otlp_exporter.start()
            if config.routing_observation is not None and not demo_mode:
                from sentinelgate.services.routing_observation import RoutingObserver

                pipeline.routing_observer = RoutingObserver.start(
                    config.routing_observation, runtime_metrics
                )
            evals.pipeline.start()
            try:
                discovery_info = await ProviderDiscovery.discover()
                gateway_router.apply_discovery(discovery_info)
                app.state.discovery_info = discovery_info
                print_startup_banner(
                    discovery_info, host=config.server.host, port=config.server.port
                )
            except Exception as exc:
                logger.warning("Provider auto-discovery failed (%s)", type(exc).__name__)
            await gateway_router.get_client()
            yield
        finally:
            logger.info("Gracefully terminating SentinelGate runtime...")
            try:
                if pipeline.routing_observer is not None:
                    await pipeline.routing_observer.close()
            finally:
                pipeline.routing_observer = None
                try:
                    await close_gateway()
                finally:
                    await otlp_exporter.close()

    async def close_gateway() -> None:
        try:
            await gateway_router.close()
        finally:
            try:
                await evals.pipeline.stop()
            finally:
                try:
                    await workers.close()
                finally:
                    cache.close()

    app = FastAPI(
        title="SentinelGate",
        description="Zero-bloat, production-grade OpenAI-compatible LLM Gateway with semantic caching and failover.",
        version=__version__,
        lifespan=lifespan,
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
        dependencies=[Depends(verify_auth)],
    )

    # FastAPI caches endpoint callables. Use per-request access to the app.
    app.add_api_route(
        "/openapi.json", get_openapi_endpoint, methods=["GET"], include_in_schema=False
    )
    app.add_api_route("/docs", get_docs_endpoint, methods=["GET"], include_in_schema=False)
    app.add_api_route("/redoc", get_redoc_endpoint, methods=["GET"], include_in_schema=False)

    @app.exception_handler(RuntimeOverloaded)
    async def runtime_overload_handler(request: Request, exc: RuntimeOverloaded):
        return JSONResponse(
            {"error": {"type": "overloaded", "message": "Inference worker capacity is occupied."}},
            status_code=503,
            headers={"Retry-After": "1", "Cache-Control": "no-store"},
        )

    @app.exception_handler(HTTPException)
    async def custom_http_exception_handler(request: Request, exc: HTTPException):
        if request.url.path.startswith("/v1/"):
            code = (
                "rate_limit_exceeded"
                if exc.status_code == 429
                else ("invalid_api_key" if exc.status_code == 401 else None)
            )
            error_type = "auth_error" if exc.status_code == 401 else "invalid_request_error"
            return JSONResponse(
                status_code=exc.status_code,
                content={
                    "error": {
                        "message": exc.detail,
                        "type": error_type,
                        "param": None,
                        "code": code,
                    }
                },
                headers=getattr(exc, "headers", None) or {},
            )
        return JSONResponse(
            status_code=exc.status_code,
            content={"detail": exc.detail},
            headers=getattr(exc, "headers", None) or {},
        )

    app.add_middleware(SecurityHeadersMiddleware)
    app.add_middleware(
        RequestBodyLimitMiddleware,
        max_body_size=config.server.max_body_size_bytes,
    )
    app.add_middleware(InferenceAdmission, settings=config.runtime, metrics=runtime_metrics)
    app.add_middleware(OTLPRequestMiddleware, exporter=otlp_exporter)

    if config.server.cors_origins:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=config.server.cors_origins,
            allow_credentials=True,
            allow_methods=["*"],
            allow_headers=["*"],
        )

    # Attach instances to app state
    app.state.demo_mode = demo_mode
    app.state.db_path = active_db
    app.state.config = config
    app.state.router = gateway_router
    app.state.cache = cache
    app.state.evals = evals
    app.state.budget = budget
    app.state.virtual_keys = virtual_keys
    app.state.tiers = tiers
    app.state.workers = workers
    app.state.runtime_metrics = runtime_metrics
    app.state.otlp_exporter = otlp_exporter
    pipeline = GatewayPipeline(
        router=gateway_router,
        cache=cache,
        budget=budget,
        evals=evals,
        virtual_keys=virtual_keys,
        config=config,
        workers=workers,
    )
    app.state.pipeline = pipeline

    # Include modular sub-routers
    app.include_router(health.router)
    app.include_router(v1.router)
    app.include_router(mcp.router)
    app.include_router(dashboard.router)
    app.include_router(metrics.router)
    app.include_router(analytics.router)

    # Mount compiled React assets if present
    package_dashboard = os.path.join(
        os.path.dirname(os.path.abspath(__file__)), "static", "dashboard"
    )
    for dist_dir in ["frontend/dist", "/app/frontend/dist", package_dashboard]:
        assets_dir = os.path.join(dist_dir, "assets")
        if os.path.isdir(assets_dir):
            from fastapi.staticfiles import StaticFiles

            app.mount("/assets", StaticFiles(directory=assets_dir), name="frontend_assets")
            break

    @app.get("/", include_in_schema=False)
    async def root_redirect():

        return RedirectResponse(url="/dashboard")

    return app


@memoize
def _default_app() -> FastAPI:
    return create_app()


def __getattr__(name: str) -> FastAPI:
    if name == "app":
        return _default_app()
    raise AttributeError(name)
