"""Event-driven inbox ingestion, deterministic handlers, and proactive agent triggers."""

import hashlib
import hmac
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.application.agent.investigator import (
    resume_agent_investigation,
    start_agent_investigation,
)
from app.application.services.audit_service import record_activity
from app.core.exceptions import UnauthorizedError
from app.core.logging import get_logger
from app.domain.cases.state_machine import OPEN_STATUSES, CaseStatus
from app.domain.fulfillment.shipment_service import ingest_shipment_event
from app.infrastructure.database.models import (
    AgentRun,
    Case,
    Evidence,
    InboxEvent,
    Order,
    Package,
)
from app.schemas.events import EventEnvelope

logger = get_logger(__name__)


def verify_webhook_signature(raw_body: bytes, signature: str | None, secret: str | None) -> None:
    """Verify HMAC-SHA256 webhook signature when a signing secret is configured."""
    if not secret:
        return
    if not signature:
        raise UnauthorizedError("Missing webhook signature.")
    expected = hmac.new(secret.encode("utf-8"), raw_body, hashlib.sha256).hexdigest()
    provided = signature.removeprefix("sha256=").strip()
    if not hmac.compare_digest(expected, provided):
        raise UnauthorizedError("Invalid webhook signature.")


def ingest_and_process_event(
    db: Session,
    envelope: EventEnvelope,
    *,
    index_document_fn: Callable[..., Any] | None = None,
) -> tuple[InboxEvent, bool, UUID | None]:
    """Durably ingest an event, deduplicate by (source, external_event_id), and trigger proactive handlers.

    Returns:
        (inbox_event, duplicate, agent_run_id)
    """
    existing = db.scalar(
        select(InboxEvent).where(
            InboxEvent.tenant_id == envelope.tenant_id,
            InboxEvent.source == envelope.source,
            InboxEvent.external_event_id == envelope.external_event_id,
        )
    )
    if existing is not None:
        return existing, True, None

    now = datetime.now(UTC)
    inbox = InboxEvent(
        event_id=envelope.event_id,
        event_type=envelope.event_type,
        schema_version=envelope.schema_version,
        tenant_id=envelope.tenant_id,
        source=envelope.source,
        external_event_id=envelope.external_event_id,
        correlation_id=envelope.correlation_id,
        causation_id=envelope.causation_id,
        payload_json=envelope.payload,
        processing_status="processing",
        occurred_at=envelope.occurred_at,
        received_at=envelope.received_at or now,
    )
    db.add(inbox)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        existing2 = db.scalar(
            select(InboxEvent).where(
                InboxEvent.tenant_id == envelope.tenant_id,
                InboxEvent.source == envelope.source,
                InboxEvent.external_event_id == envelope.external_event_id,
            )
        )
        assert existing2 is not None
        return existing2, True, None

    agent_run_id: UUID | None = None
    try:
        agent_run_id = _dispatch_domain_handler(
            db, envelope, index_document_fn=index_document_fn
        )
        inbox.processing_status = "processed"
        inbox.processed_at = datetime.now(UTC)
        db.commit()
        db.refresh(inbox)
    except Exception as exc:
        inbox.processing_status = "failed"
        inbox.error_message = str(exc)[:1000]
        db.commit()
        logger.error(
            "domain_event_handler_failed",
            event_type=envelope.event_type,
            event_id=str(envelope.event_id),
            error=str(exc),
        )
        raise

    return inbox, False, agent_run_id


def _dispatch_domain_handler(
    db: Session,
    envelope: EventEnvelope,
    *,
    index_document_fn: Callable[..., Any] | None = None,
) -> UUID | None:
    p = envelope.payload
    etype = envelope.event_type
    tid = envelope.tenant_id

    if etype == "complaint.received":
        order_num = str(p.get("order_number") or "")
        claim = str(p.get("customer_claim") or p.get("description") or "Customer reported missing item.")
        order = (
            db.scalar(
                select(Order).where(Order.tenant_id == tid, Order.order_number == order_num)
            )
            if order_num
            else None
        )

        # Correlate existing open case or create one
        case = None
        if order is not None:
            case = db.scalar(
                select(Case).where(
                    Case.tenant_id == tid,
                    Case.order_id == order.id,
                    Case.status.in_([s.value for s in OPEN_STATUSES]),
                )
            )
        if case is None:
            cnt = db.scalar(select(func.count()).select_from(Case).where(Case.tenant_id == tid)) or 0
            case = Case(
                tenant_id=tid,
                case_number=f"FED-{1001 + int(cnt)}",
                order_id=order.id if order else None,
                customer_email=str(p.get("customer_email") or (order.customer_email if order else "")) or None,
                customer_name=str(p.get("customer_name") or (order.customer_name if order else "")) or None,
                exception_type="missing_item",
                status=CaseStatus.NEW.value,
                priority="high",
                summary=claim[:500],
                due_at=datetime.now(UTC) + timedelta(days=2),
                version=1,
            )
            db.add(case)
            db.flush()
            record_activity(
                db,
                case_id=case.id,
                actor=f"event:{envelope.source}",
                action_type="case_created",
                description=f"Proactively created case {case.case_number} from {etype}.",
                metadata={"event_id": str(envelope.event_id)},
            )

        existing_ev = db.scalar(
            select(Evidence).where(Evidence.case_id == case.id, Evidence.description == claim)
        )
        if existing_ev is None:
            ev = Evidence(
                case_id=case.id,
                evidence_type="support_ticket",
                provenance="customer_reported",
                description=claim,
                source=envelope.source,
                source_reference=envelope.external_event_id,
                observed_at=envelope.occurred_at,
            )
            db.add(ev)
            db.flush()

            if index_document_fn is not None:
                index_document_fn(
                    db,
                    tenant_id=tid,
                    case_id=case.id,
                    source_type="customer_complaint",
                    source_record_id=str(ev.id),
                    provenance="customer_reported",
                    content=claim,
                    observed_at=envelope.occurred_at,
                )

        # Deduplicate active agent runs on the same case
        active_run = db.scalar(
            select(AgentRun).where(
                AgentRun.tenant_id == tid,
                AgentRun.case_id == case.id,
                AgentRun.status.in_(
                    ["queued", "running", "waiting_for_approval", "waiting_for_external_evidence"]
                ),
            )
        )
        if active_run is not None:
            return active_run.id

        run = start_agent_investigation(
            db,
            tenant_id=tid,
            case_id=case.id,
            actor=f"proactive:{envelope.source}",
            goal=f"Investigate complaint on {order_num or case.case_number}: {claim[:200]}",
        )
        return run.id

    if etype in {"warehouse.evidence_received", "warehouse.response_received"}:
        case_id_raw = p.get("case_id")
        if not case_id_raw:
            return None
        case_id = UUID(str(case_id_raw))
        case = db.scalar(select(Case).where(Case.id == case_id, Case.tenant_id == tid))
        if case is None:
            return None

        desc = str(p.get("description") or p.get("response") or "Warehouse evidence received.")
        ev = Evidence(
            case_id=case.id,
            evidence_type="warehouse_response",
            provenance="provider_reported",
            description=desc,
            source=envelope.source,
            source_reference=envelope.external_event_id,
            observed_at=envelope.occurred_at,
        )
        db.add(ev)
        db.flush()

        if index_document_fn is not None:
            index_document_fn(
                db,
                tenant_id=tid,
                case_id=case.id,
                source_type="warehouse_response",
                source_record_id=str(ev.id),
                provenance="provider_reported",
                content=desc,
                observed_at=envelope.occurred_at,
            )

        waiting_run = db.scalar(
            select(AgentRun)
            .where(
                AgentRun.tenant_id == tid,
                AgentRun.case_id == case.id,
                AgentRun.status.in_(["waiting_for_external_evidence", "waiting_for_approval"]),
            )
            .order_by(AgentRun.created_at.desc())
        )
        if waiting_run is not None:
            resumed = resume_agent_investigation(
                db,
                run_id=waiting_run.id,
                tenant_id=tid,
                case_id=case.id,
                actor=f"proactive:{envelope.source}",
                event_note=desc,
            )
            return resumed.id
        return None

    if etype in {
        "shipment.label_created",
        "shipment.carrier_received",
        "shipment.in_transit",
        "shipment.delivered",
        "shipment.exception_detected",
    }:
        tracking = str(p.get("tracking_number") or "")
        if tracking:
            pkg = db.scalar(select(Package).where(Package.tracking_number == tracking))
            if pkg is not None:
                status_str = etype.split(".", 1)[1]
                ingest_shipment_event(
                    db,
                    tenant_id=tid,
                    package=pkg,
                    source=envelope.source,
                    external_event_id=envelope.external_event_id,
                    provider_status=status_str,
                    event_time=envelope.occurred_at,
                    tracking_number=tracking,
                    payload=p,
                )
        return None

    if etype == "case.reopened":
        case_id_raw = p.get("case_id")
        if case_id_raw:
            case_id = UUID(str(case_id_raw))
            run = start_agent_investigation(
                db,
                tenant_id=tid,
                case_id=case_id,
                actor=f"proactive:{envelope.source}",
                goal="Re-investigate reopened case with updated context.",
            )
            return run.id
    return None
