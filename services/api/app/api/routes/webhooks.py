"""Idempotent inbound webhook endpoints (e.g., Gorgias / Zendesk support events)."""

from datetime import UTC, datetime

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.application.services.auth_service import get_default_tenant
from app.core.config import get_settings
from app.infrastructure.cache.rate_limiter import rate_limiter
from app.infrastructure.database.models import IntegrationEvent
from app.infrastructure.database.session import get_db

router = APIRouter(prefix="/api/v1/webhooks", tags=["webhooks"])


class SupportWebhookPayload(BaseModel):
    source: str = Field(..., min_length=2, max_length=64)
    external_event_id: str = Field(..., min_length=2, max_length=128)
    event_type: str = Field(..., min_length=2, max_length=64)
    order_number: str | None = None
    customer_claim: str | None = None
    payload: dict[str, object] = Field(default_factory=dict)


class WebhookAckResponse(BaseModel):
    status: str
    duplicate: bool
    external_event_id: str


@router.post("/support", response_model=WebhookAckResponse)
def receive_support_webhook(
    payload: SupportWebhookPayload,
    request: Request,
    db: Session = Depends(get_db),
) -> WebhookAckResponse:
    """Persist and deduplicate inbound support webhooks by (source, external_event_id)."""
    settings = get_settings()
    client_ip = request.client.host if request.client else "unknown"
    rate_limiter.check(
        scope="webhook_ip",
        identifier=client_ip,
        limit=settings.api_rate_limit_per_min,
        window_seconds=60,
    )

    existing = db.scalar(
        select(IntegrationEvent).where(
            IntegrationEvent.source == payload.source,
            IntegrationEvent.external_event_id == payload.external_event_id,
        )
    )
    if existing is not None:
        return WebhookAckResponse(
            status="acknowledged",
            duplicate=True,
            external_event_id=payload.external_event_id,
        )

    tenant = get_default_tenant(db)
    event = IntegrationEvent(
        tenant_id=tenant.id if tenant else None,
        source=payload.source,
        external_event_id=payload.external_event_id,
        event_type=payload.event_type,
        payload_json={
            "order_number": payload.order_number,
            "customer_claim": payload.customer_claim,
            **payload.payload,
        },
        processing_status="processed",
        received_at=datetime.now(UTC),
        processed_at=datetime.now(UTC),
    )
    db.add(event)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        return WebhookAckResponse(
            status="acknowledged",
            duplicate=True,
            external_event_id=payload.external_event_id,
        )

    return WebhookAckResponse(
        status="accepted",
        duplicate=False,
        external_event_id=payload.external_event_id,
    )
