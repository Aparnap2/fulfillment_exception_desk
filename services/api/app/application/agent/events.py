"""Persisted, sequence-ordered agent event stream for real-time SSE and auditability."""

from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.infrastructure.database.models import AgentEvent

AGENT_EVENT_TYPES = {
    "agent.run.started",
    "agent.plan.created",
    "agent.plan.revised",
    "agent.tool.selected",
    "agent.tool.started",
    "agent.tool.completed",
    "agent.evidence.discovered",
    "agent.hypothesis.updated",
    "agent.awaiting_external_evidence",
    "agent.approval.requested",
    "agent.run.completed",
    "agent.run.failed",
}


def emit_agent_event(
    db: Session,
    *,
    tenant_id: UUID,
    case_id: UUID,
    agent_run_id: UUID,
    event_type: str,
    payload: dict[str, object] | None = None,
    correlation_id: UUID | None = None,
    commit: bool = False,
) -> AgentEvent:
    """Persist an ordered agent lifecycle event in PostgreSQL."""
    current_max = db.scalar(
        select(func.coalesce(func.max(AgentEvent.sequence_number), 0)).where(
            AgentEvent.case_id == case_id
        )
    )
    next_seq = int(current_max or 0) + 1
    evt = AgentEvent(
        tenant_id=tenant_id,
        case_id=case_id,
        agent_run_id=agent_run_id,
        sequence_number=next_seq,
        event_type=event_type,
        correlation_id=correlation_id,
        payload_json=payload or {},
        occurred_at=datetime.now(UTC),
    )
    db.add(evt)
    if commit:
        db.commit()
        db.refresh(evt)
    else:
        db.flush()
    return evt


def list_agent_events(
    db: Session,
    *,
    tenant_id: UUID,
    case_id: UUID,
    after_seq: int = 0,
    limit: int = 200,
) -> list[AgentEvent]:
    """Return persisted agent events for a case after a given sequence cursor."""
    return list(
        db.scalars(
            select(AgentEvent)
            .where(
                AgentEvent.tenant_id == tenant_id,
                AgentEvent.case_id == case_id,
                AgentEvent.sequence_number > after_seq,
            )
            .order_by(AgentEvent.sequence_number.asc())
            .limit(limit)
        ).all()
    )
