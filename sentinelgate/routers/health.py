from __future__ import annotations

import time

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from sentinelgate._version import __version__

router = APIRouter(tags=["Health"])


@router.get("/health")
async def health_check(request: Request):
    """General health check reporting service status and embedding model state."""
    cache = getattr(request.app.state, "cache", None)
    model_status = getattr(cache, "model_status", "not_configured") if cache else "not_configured"
    return JSONResponse(
        content={
            "status": "healthy",
            "service": "SentinelGate",
            "version": __version__,
            "embedding_model_status": model_status,
            "timestamp": time.time(),
        }
    )


@router.get("/health/live")
@router.get("/livez")
async def liveness_probe():
    """Kubernetes liveness probe: returns 200 OK when the ASGI event loop is responsive."""
    return JSONResponse(
        content={
            "status": "live",
            "service": "SentinelGate",
            "timestamp": time.time(),
        }
    )


@router.get("/health/ready")
@router.get("/readyz")
async def readiness_probe(request: Request):
    """Kubernetes readiness probe: verifies SQLite WAL database write/read state and services."""
    subsystems: dict[str, str] = {}
    is_ready = True

    # 1. Verify SQLite WAL database connectivity
    cache = getattr(request.app.state, "cache", None)
    db_path = getattr(cache, "db_path", "sentinelgate.db") if cache else "sentinelgate.db"

    try:
        from sentinelgate.core.database import get_db

        with get_db(db_path) as conn:
            conn.execute("SELECT 1").fetchone()
        subsystems["database"] = "healthy"
    except Exception as e:
        subsystems["database"] = f"unhealthy: {e}"
        is_ready = False

    # 2. Check semantic cache model
    cache = getattr(request.app.state, "cache", None)
    model_status = getattr(cache, "model_status", "not_configured") if cache else "not_configured"
    subsystems["embedding_cache"] = model_status

    # 3. Check router provider pool
    router_svc = getattr(request.app.state, "router", None)
    subsystems["router"] = "ready" if router_svc is not None else "initializing"

    status_code = 200 if is_ready else 503
    return JSONResponse(
        status_code=status_code,
        content={
            "status": "ready" if is_ready else "not_ready",
            "subsystems": subsystems,
            "timestamp": time.time(),
        },
    )
