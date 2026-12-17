"""Transactional outbox service for reliable external side effects."""

from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.exceptions import IntegrationError
from app.core.logging import get_logger
from app.infrastructure.database.models import OutboxEvent, WarehouseFollowUp
from app.infrastructure.integrations.interfaces import WarehouseCommunicationProvider

logger = get_logger(__name__)


def enqueue_outbox_event(
    db: Session,
    *,
    tenant_id: UUID | None,
    aggregate_type: str,
    aggregate_id: str,
    event_type: str,
    idempotency_key: str,
    payload: dict[str, object],
) -> OutboxEvent:
    """Persist an outbox event inside the same transaction as the domain mutation."""
    existing = db.scalar(
        select(OutboxEvent).where(OutboxEvent.idempotency_key == idempotency_key)
    )
    if existing is not None:
        return existing

    event = OutboxEvent(
        tenant_id=tenant_id,
        aggregate_type=aggregate_type,
        aggregate_id=aggregate_id,
        event_type=event_type,
        idempotency_key=idempotency_key,
        payload_json=payload,
        status="pending",
    )
    db.add(event)
    return event


def dispatch_warehouse_follow_up_outbox(
    db: Session,
    *,
    outbox_id: UUID,
    follow_up_id: UUID,
    warehouse_provider: WarehouseCommunicationProvider,
) -> WarehouseFollowUp:
    """Dispatch a committed outbox event outside the initial domain transaction.

    Never assumes a network timeout means the remote operation failed; preserves
    uncertain/failed states for reconciliation instead of blindly marking sent.
    """
    outbox = db.scalar(select(OutboxEvent).where(OutboxEvent.id == outbox_id))
    follow_up = db.scalar(select(WarehouseFollowUp).where(WarehouseFollowUp.id == follow_up_id))
    if outbox is None or follow_up is None:
        raise ValueError("Outbox or follow-up record missing.")

    if outbox.status == "dispatched":
        return follow_up

    payload = outbox.payload_json
    outbox.attempts += 1
    try:
        result = warehouse_provider.send_follow_up(
            case_number=str(payload["case_number"]),
            warehouse_id=str(payload["warehouse_id"]),
            recipient=str(payload["recipient"]) if payload.get("recipient") else None,
            message=str(payload["message"]),
        )
        if result.accepted:
            now = datetime.now(UTC)
            outbox.status = "dispatched"
            outbox.dispatched_at = now
            follow_up.status = "waiting_for_response"
            follow_up.sent_at = now
            follow_up.external_reference = result.external_reference
        else:
            outbox.status = "failed"
            outbox.last_error = result.message
            follow_up.status = "failed"
            follow_up.error_message = result.message
    except IntegrationError as exc:
        outbox.status = "failed"
        outbox.last_error = exc.message
        follow_up.status = "failed"
        follow_up.error_message = exc.message
        logger.warning(
            "outbox_dispatch_failed",
            outbox_id=str(outbox.id),
            follow_up_id=str(follow_up.id),
            error=exc.message,
        )

    db.commit()
    db.refresh(follow_up)
    return follow_up
