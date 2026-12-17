"""Authentication, session management, RBAC, and tenant context service."""

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.core.config import get_settings
from app.core.exceptions import ForbiddenError, UnauthorizedError
from app.core.security import generate_token, hash_token, verify_password
from app.infrastructure.database.models import Tenant, TenantMembership, User, UserSession


@dataclass(frozen=True)
class AuthContext:
    """Server-derived authenticated identity and tenant scope."""

    user_id: UUID
    email: str
    full_name: str
    tenant_id: UUID
    tenant_slug: str
    role: str
    can_approve_resolutions: bool
    csrf_token: str
    session_id: UUID


def authenticate_user(
    db: Session, *, email: str, password: str
) -> tuple[User, TenantMembership, UserSession, str]:
    """Verify credentials and create a server-side UserSession."""
    user = db.scalar(select(User).where(User.email == email.strip().lower()))
    if user is None or not user.is_active or not verify_password(password, user.password_hash):
        raise UnauthorizedError("Invalid email or password.")

    membership = db.scalar(
        select(TenantMembership)
        .options(selectinload(TenantMembership.tenant))
        .where(TenantMembership.user_id == user.id)
        .order_by(TenantMembership.created_at.asc())
    )
    if membership is None or not membership.tenant.is_active:
        raise ForbiddenError("User does not belong to an active tenant.")

    settings = get_settings()
    raw_session_token = generate_token()
    csrf_token = generate_token()
    session = UserSession(
        token_hash=hash_token(raw_session_token),
        csrf_token=csrf_token,
        user_id=user.id,
        tenant_id=membership.tenant_id,
        expires_at=datetime.now(UTC) + timedelta(hours=settings.session_ttl_hours),
    )
    db.add(session)
    db.commit()
    db.refresh(session)
    return user, membership, session, raw_session_token


def resolve_session(db: Session, raw_session_token: str | None) -> AuthContext:
    """Resolve and validate a session cookie into an AuthContext."""
    if not raw_session_token:
        raise UnauthorizedError("Missing session cookie.")

    token_hash = hash_token(raw_session_token)
    session = db.scalar(
        select(UserSession)
        .options(selectinload(UserSession.user), selectinload(UserSession.tenant))
        .where(UserSession.token_hash == token_hash)
    )
    if session is None:
        raise UnauthorizedError("Invalid session.")
    if session.revoked_at is not None:
        raise UnauthorizedError("Session has been revoked.")
    if session.expires_at <= datetime.now(UTC):
        raise UnauthorizedError("Session has expired.")
    if not session.user.is_active or not session.tenant.is_active:
        raise ForbiddenError("Account or tenant is inactive.")

    membership = db.scalar(
        select(TenantMembership).where(
            TenantMembership.tenant_id == session.tenant_id,
            TenantMembership.user_id == session.user_id,
        )
    )
    if membership is None:
        raise ForbiddenError("Tenant membership no longer active.")

    return AuthContext(
        user_id=session.user_id,
        email=session.user.email,
        full_name=session.user.full_name,
        tenant_id=session.tenant_id,
        tenant_slug=session.tenant.slug,
        role=membership.role,
        can_approve_resolutions=membership.can_approve_resolutions,
        csrf_token=session.csrf_token,
        session_id=session.id,
    )


def revoke_session(db: Session, raw_session_token: str | None) -> None:
    """Revoke an existing session on logout."""
    if not raw_session_token:
        return
    token_hash = hash_token(raw_session_token)
    session = db.scalar(select(UserSession).where(UserSession.token_hash == token_hash))
    if session is not None and session.revoked_at is None:
        session.revoked_at = datetime.now(UTC)
        db.commit()


def require_role(ctx: AuthContext, allowed_roles: set[str]) -> None:
    """Enforce centralized role permission."""
    if ctx.role not in allowed_roles:
        raise ForbiddenError(f"Role '{ctx.role}' is not permitted for this operation.")


def require_resolution_approval_permission(ctx: AuthContext) -> None:
    """Enforce explicit permission to approve customer-impacting resolutions."""
    if ctx.role != "admin" and not ctx.can_approve_resolutions:
        raise ForbiddenError("Operator does not have resolution approval permission.")


def get_default_tenant(db: Session) -> Tenant | None:
    """Return the default demo tenant if present."""
    return db.scalar(select(Tenant).where(Tenant.slug == "default-apparel-brand"))
