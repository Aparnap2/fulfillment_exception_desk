"""Authentication routes: login, logout, and current session profile."""

from uuid import UUID

from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel, EmailStr
from sqlalchemy.orm import Session

from app.api.dependencies import get_auth_context
from app.application.services.auth_service import AuthContext, authenticate_user, revoke_session
from app.core.config import get_settings
from app.infrastructure.cache.rate_limiter import rate_limiter
from app.infrastructure.database.session import get_db

router = APIRouter(prefix="/api/v1/auth", tags=["auth"])


class LoginRequest(BaseModel):
    email: EmailStr
    password: str


class AuthProfileResponse(BaseModel):
    user_id: UUID
    email: str
    full_name: str
    tenant_id: UUID
    tenant_slug: str
    role: str
    can_approve_resolutions: bool
    csrf_token: str


@router.post("/login", response_model=AuthProfileResponse)
def login(
    payload: LoginRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
) -> AuthProfileResponse:
    settings = get_settings()
    client_ip = request.client.host if request.client else "unknown"
    rate_limiter.check(
        scope="auth_login_ip",
        identifier=client_ip,
        limit=settings.auth_login_rate_limit_per_min,
        window_seconds=60,
    )
    rate_limiter.check(
        scope="auth_login_email",
        identifier=payload.email.lower(),
        limit=settings.auth_login_rate_limit_per_min,
        window_seconds=60,
    )

    user, membership, session, raw_token = authenticate_user(
        db, email=payload.email, password=payload.password
    )

    response.set_cookie(
        key=settings.session_cookie_name,
        value=raw_token,
        httponly=True,
        secure=settings.cookie_secure,
        samesite=settings.cookie_samesite,
        max_age=settings.session_ttl_hours * 3600,
        path="/",
    )
    response.set_cookie(
        key=settings.csrf_cookie_name,
        value=session.csrf_token,
        httponly=False,
        secure=settings.cookie_secure,
        samesite=settings.cookie_samesite,
        max_age=settings.session_ttl_hours * 3600,
        path="/",
    )

    return AuthProfileResponse(
        user_id=user.id,
        email=user.email,
        full_name=user.full_name,
        tenant_id=membership.tenant_id,
        tenant_slug=membership.tenant.slug,
        role=membership.role,
        can_approve_resolutions=membership.can_approve_resolutions,
        csrf_token=session.csrf_token,
    )


@router.post("/logout")
def logout(
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
) -> dict[str, str]:
    settings = get_settings()
    raw_token = request.cookies.get(settings.session_cookie_name)
    revoke_session(db, raw_token)
    response.delete_cookie(settings.session_cookie_name, path="/")
    response.delete_cookie(settings.csrf_cookie_name, path="/")
    return {"status": "logged_out"}


@router.get("/me", response_model=AuthProfileResponse)
def me(ctx: AuthContext = Depends(get_auth_context)) -> AuthProfileResponse:
    return AuthProfileResponse(
        user_id=ctx.user_id,
        email=ctx.email,
        full_name=ctx.full_name,
        tenant_id=ctx.tenant_id,
        tenant_slug=ctx.tenant_slug,
        role=ctx.role,
        can_approve_resolutions=ctx.can_approve_resolutions,
        csrf_token=ctx.csrf_token,
    )
