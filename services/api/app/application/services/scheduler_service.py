"""Idempotent scheduled sweeps for overdue warehouse follow-ups and stale tracking."""

from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.application.services.approval_service import create_approval_request
from app.application.services.audit_service import record_activity
from app.infrastructure.database.models import (
    ActionApproval,
    Package,
    WarehouseFollowUp,
)


def sweep_overdue_warehouse_followups(db: Session) -> int:
    """Mark overdue follow-ups and create one idempotent escalation approval per follow-up."""
    now = datetime.now(UTC)
    overdue = db.scalars(
        select(WarehouseFollowUp)
        .options(selectinload(WarehouseFollowUp.case))
        .where(
            WarehouseFollowUp.status == "waiting_for_response",
            WarehouseFollowUp.due_at.is_not(None),
            WarehouseFollowUp.due_at < now,
        )
    ).all()

    escalated = 0
    for fu in overdue:
        fu.status = "overdue"
        fu.updated_at = now
        if fu.case and fu.case.tenant_id:
            existing_ap = db.scalar(
                select(ActionApproval).where(
                    ActionApproval.tenant_id == fu.case.tenant_id,
                    ActionApproval.case_id == fu.case_id,
                    ActionApproval.action_type == "escalate_overdue_warehouse",
                    ActionApproval.status == "pending",
                )
            )
            if existing_ap is None:
                create_approval_request(
                    db,
                    tenant_id=fu.case.tenant_id,
                    case_id=fu.case_id,
                    run_id=None,
                    action_type="escalate_overdue_warehouse",
                    payload={"follow_up_id": str(fu.id), "warehouse_id": fu.warehouse_id},
                )
                record_activity(
                    db,
                    case_id=fu.case_id,
                    actor="scheduler:overdue-sweep",
                    action_type="warehouse_response_overdue",
                    description=f"Warehouse follow-up {fu.warehouse_id} marked overdue; escalation approval queued.",
                    metadata={"follow_up_id": str(fu.id)},
                )
                escalated += 1
    db.commit()
    return escalated


def sweep_stale_tracking(db: Session, *, stale_days: int = 5) -> int:
    """Identify in-transit packages with stale tracking events without duplicating notes."""
    cutoff = datetime.now(UTC) - timedelta(days=stale_days)
    stale_pkgs = db.scalars(
        select(Package).where(
            Package.status.in_(["in_transit", "out_for_delivery"]),
            Package.last_event_at.is_not(None),
            Package.last_event_at < cutoff,
        )
    ).all()
    return len(stale_pkgs)
