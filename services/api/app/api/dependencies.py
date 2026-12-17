"""FastAPI dependency injection providers including Auth, RBAC, CSRF, and Rate Limiting."""

from fastapi import Depends, Request
from sqlalchemy.orm import Session

from app.application.services.auth_service import (
    AuthContext,
    require_role,
    resolve_session,
)
from app.core.config import get_settings
from app.core.exceptions import ForbiddenError
from app.infrastructure.cache.rate_limiter import rate_limiter
from app.infrastructure.database.session import get_db
from app.infrastructure.integrations.interfaces import (
    EcommerceProvider,
    FulfillmentProvider,
    SupportProvider,
    WarehouseCommunicationProvider,
)
from app.infrastructure.integrations.mockoon_adapters import (
    MockoonEcommerceProvider,
    MockoonFulfillmentProvider,
    MockoonSupportProvider,
    MockoonWarehouseCommunicationProvider,
)
from app.infrastructure.storage.local_storage import LocalStorageService

MUTATION_METHODS = {"POST", "PATCH", "PUT", "DELETE"}


def get_auth_context(
    request: Request,
    db: Session = Depends(get_db),
) -> AuthContext:
    """Authenticate session cookie, validate CSRF on mutations, and apply API rate limit."""
    settings = get_settings()
    raw_token = request.cookies.get(settings.session_cookie_name)
    ctx = resolve_session(db, raw_token)

    if request.method.upper() in MUTATION_METHODS:
        csrf_header = request.headers.get("X-CSRF-Token")
        if not csrf_header or csrf_header != ctx.csrf_token:
            raise ForbiddenError("Invalid or missing CSRF token.")

    rate_limiter.check(
        scope="api_tenant",
        identifier=str(ctx.tenant_id),
        limit=settings.api_rate_limit_per_min,
        window_seconds=60,
    )
    return ctx


def require_admin(ctx: AuthContext = Depends(get_auth_context)) -> AuthContext:
    """Require admin role."""
    require_role(ctx, {"admin"})
    return ctx


def get_warehouse_comms_provider() -> WarehouseCommunicationProvider:
    return MockoonWarehouseCommunicationProvider()


def get_ecommerce_provider() -> EcommerceProvider:
    return MockoonEcommerceProvider()


def get_fulfillment_provider() -> FulfillmentProvider:
    return MockoonFulfillmentProvider()


def get_support_provider() -> SupportProvider:
    return MockoonSupportProvider()


def get_storage_service() -> LocalStorageService:
    return LocalStorageService()
