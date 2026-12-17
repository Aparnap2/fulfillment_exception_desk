"""Event-driven domain event ingestion and replay endpoints."""

from uuid import UUID

from fastapi import APIRouter, Depends, Header, Request
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.dependencies import get_auth_context, require_admin
from app.application.services.auth_service import AuthContext
from app.application.services.event_service import (
    _dispatch_domain_handler,
    ingest_and_process_event,
    verify_webhook_signature,
)
from app.core.exceptions import NotFoundError
from app.infrastructure.database.models import InboxEvent
from app.infrastructure.database.session import get_db
from app.schemas.events import EventEnvelope, InboxEventRead

router = APIRouter(prefix="/api/v1/events", tags=["events"])


class EventIngestResponse(BaseModel):
    event_id: UUID
    duplicate: bool
    processing_status: str
    agent_run_id: UUID | None = None


@router.get("", response_model=list[InboxEventRead])
def list_inbox_events(
    ctx: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> list[InboxEventRead]:
    rows = db.scalars(
        select(InboxEvent)
        .where(InboxEvent.tenant_id == ctx.tenant_id)
        .order_by(InboxEvent.received_at.desc())
        .limit(50)
    ).all()
    return [InboxEventRead.model_validate(r) for r in rows]


@router.post("/ingest", response_model=EventIngestResponse)
async def ingest_event(
    envelope: EventEnvelope,
    request: Request,
    x_webhook_signature: str | None = Header(default=None, alias="X-Webhook-Signature"),
    ctx: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> EventIngestResponse:
    """Durably ingest a domain event, deduplicate it, and trigger proactive investigation."""
    raw_body = await request.body()
    verify_webhook_signature(raw_body, x_webhook_signature, secret=None)
    # Enforce authenticated tenant boundary over payload tenant_id
    scoped_envelope = envelope.model_copy(update={"tenant_id": ctx.tenant_id})
    from app.infrastructure.retrieval.hybrid_retriever import index_document

    inbox, duplicate, run_id = ingest_and_process_event(
        db, scoped_envelope, index_document_fn=index_document
    )
    return EventIngestResponse(
        event_id=inbox.event_id,
        duplicate=duplicate,
        processing_status=inbox.processing_status,
        agent_run_id=run_id,
    )


@router.post("/{event_id}/replay", response_model=EventIngestResponse)
def replay_event(
    event_id: UUID,
    ctx: AuthContext = Depends(require_admin),
    db: Session = Depends(get_db),
) -> EventIngestResponse:
    """Admin-only controlled replay of a persisted InboxEvent."""
    inbox = db.scalar(
        select(InboxEvent).where(
            InboxEvent.event_id == event_id, InboxEvent.tenant_id == ctx.tenant_id
        )
    )
    if inbox is None:
        raise NotFoundError(f"Event {event_id} not found.")

    envelope = EventEnvelope(
        event_id=inbox.event_id,
        event_type=inbox.event_type,  # type: ignore[arg-type]
        schema_version=inbox.schema_version,
        tenant_id=inbox.tenant_id,
        source=inbox.source,
        external_event_id=inbox.external_event_id,
        occurred_at=inbox.occurred_at,
        received_at=inbox.received_at,
        correlation_id=inbox.correlation_id,
        causation_id=inbox.causation_id,
        payload=inbox.payload_json,
    )
    from app.infrastructure.retrieval.hybrid_retriever import index_document

    run_id = _dispatch_domain_handler(db, envelope, index_document_fn=index_document)
    inbox.processing_status = "processed"
    db.commit()
    return EventIngestResponse(
        event_id=inbox.event_id,
        duplicate=False,
        processing_status=inbox.processing_status,
        agent_run_id=run_id,
    )
