"""Payload-bound, expiring human-in-the-loop approval service."""

import hashlib
import json
from datetime import UTC, datetime, timedelta
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.application.services.audit_service import record_activity
from app.application.services.auth_service import (
    AuthContext,
    require_resolution_approval_permission,
)
from app.core.exceptions import ConflictError, NotFoundError, ValidationDomainError
from app.infrastructure.database.models import ActionApproval, Case


def compute_payload_hash(payload: dict[str, object]) -> str:
    canonical = json.dumps(payload, sort_keys=True, default=str)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def create_approval_request(
    db: Session,
    *,
    tenant_id: UUID,
    case_id: UUID,
    run_id: UUID | None,
    action_type: str,
    payload: dict[str, object],
    ttl_hours: int = 24,
) -> ActionApproval:
    """Create a pending payload-bound approval request (agent cannot approve its own request)."""
    case = db.scalar(select(Case).where(Case.id == case_id, Case.tenant_id == tenant_id))
    if case is None:
        raise NotFoundError(f"Case {case_id} not found.")

    approval = ActionApproval(
        tenant_id=tenant_id,
        case_id=case_id,
        run_id=run_id,
        action_type=action_type,
        payload_hash=compute_payload_hash(payload),
        payload_json=payload,
        status="pending",
        expires_at=datetime.now(UTC) + timedelta(hours=ttl_hours),
    )
    db.add(approval)
    db.flush()
    return approval


def decide_approval(
    db: Session,
    *,
    approval_id: UUID,
    case_id: UUID,
    auth_ctx: AuthContext,
    approved: bool,
) -> ActionApproval:
    """Explicitly approve or reject a payload-bound action."""
    require_resolution_approval_permission(auth_ctx)
    approval = db.scalar(
        select(ActionApproval)
        .where(
            ActionApproval.id == approval_id,
            ActionApproval.case_id == case_id,
            ActionApproval.tenant_id == auth_ctx.tenant_id,
        )
        .with_for_update()
    )
    if approval is None:
        raise NotFoundError(f"Approval {approval_id} not found.")
    if approval.status != "pending":
        raise ValidationDomainError(f"Approval is already '{approval.status}'.")
    if approval.expires_at <= datetime.now(UTC):
        approval.status = "expired"
        db.commit()
        raise ValidationDomainError("Approval request has expired.")

    approval.status = "approved" if approved else "rejected"
    approval.approved_by = auth_ctx.email
    approval.approved_at = datetime.now(UTC)
    record_activity(
        db,
        case_id=case_id,
        actor=auth_ctx.email,
        action_type="action_approved" if approved else "action_rejected",
        description=f"Action '{approval.action_type}' {'approved' if approved else 'rejected'}.",
        metadata={"approval_id": str(approval.id), "payload_hash": approval.payload_hash},
    )
    db.commit()
    db.refresh(approval)
    return approval


def verify_approval_for_execution(
    db: Session,
    *,
    approval_id: UUID,
    tenant_id: UUID,
    case_id: UUID,
    payload: dict[str, object],
) -> ActionApproval:
    """Ensure approval is valid, unexpired, and matches the exact payload hash."""
    approval = db.scalar(
        select(ActionApproval).where(
            ActionApproval.id == approval_id,
            ActionApproval.case_id == case_id,
            ActionApproval.tenant_id == tenant_id,
        )
    )
    if approval is None:
        raise NotFoundError(f"Approval {approval_id} not found.")
    if approval.status != "approved":
        raise ValidationDomainError(f"Approval status is '{approval.status}', not 'approved'.")
    if approval.expires_at <= datetime.now(UTC):
        raise ValidationDomainError("Approval has expired; re-approval required.")
    if approval.payload_hash != compute_payload_hash(payload):
        raise ConflictError("Action payload changed after approval; re-approval required.")
    return approval
