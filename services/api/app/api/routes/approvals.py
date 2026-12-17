"""Payload-bound human approval routes."""

from datetime import datetime
from uuid import UUID

from fastapi import APIRouter, Depends, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.api.dependencies import get_auth_context
from app.application.services.approval_service import create_approval_request, decide_approval
from app.application.services.auth_service import AuthContext
from app.infrastructure.database.models import ActionApproval, Case
from app.infrastructure.database.session import get_db
from app.schemas.common import APIModel

router = APIRouter(prefix="/api/v1/cases/{case_id}/approvals", tags=["approvals"])
global_router = APIRouter(prefix="/api/v1/approvals", tags=["approvals"])


class ActionApprovalRead(APIModel):
    id: UUID
    case_id: UUID
    run_id: UUID | None
    action_type: str
    payload_hash: str
    payload_json: dict[str, object]
    status: str
    approved_by: str | None
    approved_at: datetime | None
    expires_at: datetime
    created_at: datetime


class CreateApprovalInput(BaseModel):
    action_type: str = Field(..., min_length=2, max_length=64)
    payload: dict[str, object] = Field(default_factory=dict)
    run_id: UUID | None = None


class DecideApprovalInput(BaseModel):
    approved: bool


@router.get("", response_model=list[ActionApprovalRead])
def list_approvals(
    case_id: UUID,
    ctx: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> list[ActionApprovalRead]:
    rows = db.scalars(
        select(ActionApproval)
        .where(ActionApproval.case_id == case_id, ActionApproval.tenant_id == ctx.tenant_id)
        .order_by(ActionApproval.created_at.desc())
    ).all()
    return [ActionApprovalRead.model_validate(r) for r in rows]


@router.post("", response_model=ActionApprovalRead, status_code=status.HTTP_201_CREATED)
def create_approval(
    case_id: UUID,
    body: CreateApprovalInput,
    ctx: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> ActionApprovalRead:
    approval = create_approval_request(
        db,
        tenant_id=ctx.tenant_id,
        case_id=case_id,
        run_id=body.run_id,
        action_type=body.action_type,
        payload=body.payload,
    )
    db.commit()
    db.refresh(approval)
    return ActionApprovalRead.model_validate(approval)


@router.post("/{approval_id}/decide", response_model=ActionApprovalRead)
def decide_case_approval(
    case_id: UUID,
    approval_id: UUID,
    body: DecideApprovalInput,
    ctx: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> ActionApprovalRead:
    approval = decide_approval(
        db,
        approval_id=approval_id,
        case_id=case_id,
        auth_ctx=ctx,
        approved=body.approved,
    )
    return ActionApprovalRead.model_validate(approval)


class GlobalApprovalRead(ActionApprovalRead):
    case_number: str
    order_number: str | None
    case_status: str


@global_router.get("", response_model=list[GlobalApprovalRead])
def list_tenant_approvals(
    status_filter: str | None = None,
    ctx: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> list[GlobalApprovalRead]:
    """List all human approval requests across the authenticated tenant."""
    stmt = (
        select(ActionApproval, Case)
        .join(Case, ActionApproval.case_id == Case.id)
        .options(selectinload(Case.order))
        .where(ActionApproval.tenant_id == ctx.tenant_id)
    )
    if status_filter:
        stmt = stmt.where(ActionApproval.status == status_filter)
    rows = db.execute(stmt.order_by(ActionApproval.created_at.desc()).limit(100)).all()
    return [
        GlobalApprovalRead(
            **ActionApprovalRead.model_validate(app_row).model_dump(),
            case_number=case_row.case_number,
            order_number=case_row.order.order_number if case_row.order else None,
            case_status=case_row.status,
        )
        for app_row, case_row in rows
    ]
