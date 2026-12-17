"""FastAPI application entrypoint with correlation IDs, structured logs, and error handlers."""

import time
import uuid

import structlog
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy.exc import SQLAlchemyError

from app.api.routes import (
    agent,
    approvals,
    auth,
    cases,
    dashboard,
    events,
    health,
    imports,
    integrations,
    llm,
    simulator,
    webhooks,
)
from app.core.config import get_settings
from app.core.exceptions import DomainError, RateLimitError
from app.core.logging import configure_logging, get_logger
from app.schemas.common import ErrorResponse

settings = get_settings()
configure_logging(settings.log_level)
logger = get_logger(__name__)

app = FastAPI(
    title=settings.app_name,
    version="1.1.0",
    description="Hardened operations workspace for missing-item and short-shipment fulfillment exceptions.",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def correlation_and_logging_middleware(request: Request, call_next):  # type: ignore[no-untyped-def]
    correlation_id = request.headers.get("X-Correlation-ID") or uuid.uuid4().hex
    request.state.correlation_id = correlation_id
    structlog.contextvars.clear_contextvars()
    structlog.contextvars.bind_contextvars(correlation_id=correlation_id)

    started = time.monotonic()
    response = await call_next(request)
    duration_ms = int((time.monotonic() - started) * 1000)
    response.headers["X-Correlation-ID"] = correlation_id
    logger.info(
        "http_request",
        method=request.method,
        path=request.url.path,
        status_code=response.status_code,
        duration_ms=duration_ms,
    )
    return response


@app.exception_handler(RateLimitError)
def handle_rate_limit_error(_request: Request, exc: RateLimitError) -> JSONResponse:
    return JSONResponse(
        status_code=exc.status_code,
        headers={"Retry-After": str(exc.retry_after)},
        content=ErrorResponse(
            code=exc.code,
            message=exc.message,
            details=exc.details,
        ).model_dump(),
    )


@app.exception_handler(DomainError)
def handle_domain_error(_request: Request, exc: DomainError) -> JSONResponse:
    return JSONResponse(
        status_code=exc.status_code,
        content=ErrorResponse(
            code=exc.code,
            message=exc.message,
            details=exc.details,
        ).model_dump(),
    )


@app.exception_handler(SQLAlchemyError)
def handle_db_error(_request: Request, exc: SQLAlchemyError) -> JSONResponse:
    logger.error("database_unavailable_or_failed", error=str(exc.__class__.__name__))
    return JSONResponse(
        status_code=503,
        content=ErrorResponse(
            code="service_unavailable",
            message="Authoritative database is temporarily unavailable.",
            details={},
        ).model_dump(),
    )


@app.exception_handler(Exception)
def handle_unexpected_error(_request: Request, exc: Exception) -> JSONResponse:
    logger.exception("unhandled_exception", error=str(exc))
    return JSONResponse(
        status_code=500,
        content=ErrorResponse(
            code="internal_error",
            message="An unexpected internal error occurred.",
            details={},
        ).model_dump(),
    )


app.include_router(health.router)
app.include_router(auth.router)
app.include_router(dashboard.router)
app.include_router(cases.router)
app.include_router(agent.router)
app.include_router(agent.global_router)
app.include_router(approvals.router)
app.include_router(approvals.global_router)
app.include_router(events.router)
app.include_router(llm.router)
app.include_router(imports.router)
app.include_router(integrations.router)
app.include_router(webhooks.router)
if settings.app_env != "production":
    app.include_router(simulator.router)
