"""FastAPI entrypoint for MaintainerOS."""

from __future__ import annotations

import time
import uuid
from contextlib import asynccontextmanager
from datetime import UTC, datetime

from fastapi import FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.api.v1.router import api_router
from app.core.config import get_settings
from app.core.exceptions import register_exception_handlers
from app.core.logging import configure_logging, get_logger
from app.core.rate_limit import SlidingWindowRateLimiter
from app.db.repositories.ml_store import get_production_model
from app.db.session import check_db_connectivity, session_scope
from app.monitoring.metrics import export_prometheus_metrics, telemetry

settings = get_settings()
configure_logging(settings.log_level)
logger = get_logger(__name__)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    logger.info("Starting %s v%s (%s)", settings.app_name, settings.app_version, settings.app_env)
    yield
    logger.info("Shutting down %s", settings.app_name)


app = FastAPI(
    title="MaintainerOS API",
    version=settings.app_version,
    description="Explainable ML-powered GitHub Repository Intelligence Platform",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
app.add_middleware(
    SlidingWindowRateLimiter,
    requests_per_minute=settings.rate_limit_requests_per_minute,
)
register_exception_handlers(app)


@app.middleware("http")
async def request_telemetry_middleware(request: Request, call_next):
    req_id = request.headers.get("X-Request-ID") or str(uuid.uuid4())[:8]
    t0 = time.perf_counter()
    response = await call_next(request)
    elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
    telemetry.record_request(request.method, request.url.path, response.status_code, elapsed_ms)
    response.headers["X-Request-ID"] = req_id
    response.headers["X-Response-Time-Ms"] = str(elapsed_ms)
    logger.info(
        "HTTP %s %s -> %s (%.2fms)",
        request.method,
        request.url.path,
        response.status_code,
        elapsed_ms,
        extra={
            "request_id": req_id,
            "method": request.method,
            "path": request.url.path,
            "status_code": response.status_code,
            "duration_ms": elapsed_ms,
        },
    )
    return response


@app.get("/health", tags=["System"])
def health_check() -> dict[str, str]:
    return {
        "status": "healthy",
        "service": settings.app_name,
        "version": settings.app_version,
        "timestamp": datetime.now(UTC).isoformat(),
    }


@app.get("/ready", tags=["System"])
def readiness_check() -> JSONResponse:
    db_ok = check_db_connectivity()
    active_models: dict[str, str | None] = {}
    if db_ok:
        with session_scope() as db:
            for name in ("issue_classifier", "duplicate_embedder", "resolution_risk", "health_anomaly"):
                mv = get_production_model(db, name)
                active_models[name] = mv.version if mv else None

    status_code = 200 if db_ok else 503
    return JSONResponse(
        status_code=status_code,
        content={
            "status": "ready" if db_ok else "not_ready",
            "database": "connected" if db_ok else "unreachable",
            "active_models": active_models,
            "timestamp": datetime.now(UTC).isoformat(),
        },
    )


@app.get("/metrics", tags=["System"])
def prometheus_metrics() -> Response:
    payload, media_type = export_prometheus_metrics()
    return Response(content=payload, media_type=media_type)


app.include_router(api_router, prefix=settings.api_prefix)
