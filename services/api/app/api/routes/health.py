"""Health, readiness, and observability metrics endpoints."""

from datetime import UTC, datetime

from fastapi import APIRouter, status
from fastapi.responses import JSONResponse

from app.core.config import get_settings
from app.infrastructure.cache.rate_limiter import rate_limit_metrics
from app.infrastructure.cache.redis_cache import cache_backend, cache_metrics
from app.infrastructure.database.session import check_db_ready
from app.infrastructure.llm.circuit_breaker import llm_circuit_breaker
from app.schemas.common import HealthResponse

router = APIRouter(tags=["health"])


@router.get("/health", response_model=HealthResponse)
@router.get("/api/v1/health", response_model=HealthResponse)
def health() -> HealthResponse:
    """Liveness probe."""
    settings = get_settings()
    return HealthResponse(
        status="ok",
        app_name=settings.app_name,
        environment=settings.app_env,
        timestamp=datetime.now(UTC),
    )


@router.get("/ready")
def ready() -> JSONResponse:
    """Readiness probe: requires PostgreSQL; reports Redis/LLM without failing on optional LLM."""
    settings = get_settings()
    redis_ok = cache_backend.ping()
    try:
        check_db_ready()
        return JSONResponse(
            status_code=status.HTTP_200_OK,
            content={
                "status": "ready",
                "app_name": settings.app_name,
                "environment": settings.app_env,
                "timestamp": datetime.now(UTC).isoformat(),
                "database": "connected",
                "redis": "connected" if redis_ok else "degraded_bypass",
                "llm_circuit_breaker": llm_circuit_breaker.state,
            },
        )
    except Exception:
        return JSONResponse(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            content={
                "status": "not_ready",
                "app_name": settings.app_name,
                "environment": settings.app_env,
                "timestamp": datetime.now(UTC).isoformat(),
                "database": "disconnected",
                "redis": "connected" if redis_ok else "degraded_bypass",
                "llm_circuit_breaker": llm_circuit_breaker.state,
            },
        )


@router.get("/metrics")
def metrics() -> dict[str, object]:
    """Operational metrics for cache, rate limiting, and LLM circuit breaker."""
    return {
        "cache": {
            "hits": cache_metrics.hits,
            "misses": cache_metrics.misses,
            "errors": cache_metrics.errors,
            "invalidations": cache_metrics.invalidations,
        },
        "rate_limiter": {
            "allowed": rate_limit_metrics.allowed,
            "blocked": rate_limit_metrics.blocked,
            "fallback_used": rate_limit_metrics.fallback_used,
        },
        "llm": {
            "circuit_breaker_state": llm_circuit_breaker.state,
        },
    }
