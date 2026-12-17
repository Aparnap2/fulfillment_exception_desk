"""Pydantic schemas for cases, orders, investigations, follow-ups, resolutions, and dashboard."""

from datetime import datetime
from decimal import Decimal
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field

from app.domain.cases.state_machine import CaseStatus
from app.schemas.common import APIModel

PriorityType = Literal["low", "medium", "high", "urgent"]
ResolutionType = Literal[
    "no_action_required",
    "replacement_recommended",
    "refund_recommended",
    "warehouse_investigation",
    "escalation",
]


class OrderItemRead(APIModel):
    id: UUID
    sku: str
    product_name: str
    ordered_quantity: int
    fulfilled_quantity: int


class FulfillmentRead(APIModel):
    id: UUID
    external_id: str
    warehouse_id: str
    tracking_number: str | None
    carrier: str | None
    shipped_at: datetime | None
    status: str


class OrderRead(APIModel):
    id: UUID
    external_id: str
    order_number: str
    customer_email: str
    customer_name: str
    currency: str
    order_total: Decimal
    ordered_at: datetime
    source: str
    items: list[OrderItemRead] = []
    fulfillments: list[FulfillmentRead] = []


class EvidenceCreate(BaseModel):
    evidence_type: str = Field(..., min_length=2, max_length=64)
    provenance: Literal[
        "customer_reported",
        "provider_reported",
        "system_derived",
        "human_verified",
        "ai_inferred",
    ] = "human_verified"
    description: str = Field(..., min_length=3, max_length=2000)
    source: str = Field(..., min_length=2, max_length=64)
    source_reference: str | None = Field(default=None, max_length=255)
    file_reference: str | None = Field(default=None, max_length=512)
    observed_at: datetime | None = None
    actor: str | None = None


class EvidenceRead(APIModel):
    id: UUID
    case_id: UUID
    evidence_type: str
    provenance: str
    description: str
    source: str
    source_reference: str | None
    file_reference: str | None
    observed_at: datetime
    created_at: datetime


class InvestigationCreate(BaseModel):
    summary: str | None = Field(default=None, max_length=2000)
    findings: str | None = Field(default=None, max_length=4000)
    missing_information: str | None = Field(default=None, max_length=2000)
    actor: str | None = None


class InvestigationRead(APIModel):
    id: UUID
    case_id: UUID
    summary: str
    findings: str
    missing_information: str | None
    created_at: datetime
    updated_at: datetime


class FollowUpCreate(BaseModel):
    warehouse_id: str = Field(..., min_length=1, max_length=128)
    recipient: str | None = Field(default=None, max_length=255)
    message: str = Field(..., min_length=5, max_length=4000)
    due_at: datetime | None = None
    send_immediately: bool = True
    actor: str | None = None


class FollowUpResponseCreate(BaseModel):
    response: str = Field(..., min_length=2, max_length=4000)
    mark_resolved: bool = True
    evidence_description: str | None = Field(default=None, max_length=2000)
    actor: str | None = None


class FollowUpRead(APIModel):
    id: UUID
    case_id: UUID
    warehouse_id: str
    recipient: str | None
    message: str
    status: str
    due_at: datetime | None
    sent_at: datetime | None
    responded_at: datetime | None
    response: str | None
    external_reference: str | None
    error_message: str | None
    created_at: datetime
    updated_at: datetime


class ResolutionCreate(BaseModel):
    resolution_type: ResolutionType
    recommendation: str = Field(..., min_length=5, max_length=4000)
    customer_message_draft: str | None = Field(default=None, max_length=4000)
    actor: str | None = None


class ResolutionApproveRequest(BaseModel):
    approved: bool = True
    actor: str | None = None
    notes: str | None = Field(default=None, max_length=2000)


class ResolutionVerifyRequest(BaseModel):
    verification_notes: str = Field(..., min_length=3, max_length=2000)
    close_case: bool = True
    actor: str | None = None


class ResolutionRead(APIModel):
    id: UUID
    case_id: UUID
    resolution_type: str
    recommendation: str
    customer_message_draft: str | None
    approval_status: str
    approved_by: str | None
    approved_at: datetime | None
    execution_status: str
    executed_at: datetime | None
    verification_notes: str | None
    verified_by: str | None
    verified_at: datetime | None
    created_at: datetime
    updated_at: datetime


class ActivityRead(APIModel):
    id: UUID
    case_id: UUID
    actor: str
    action_type: str
    description: str
    metadata_json: dict[str, object]
    created_at: datetime


class CaseCreate(BaseModel):
    order_number: str | None = Field(default=None, max_length=64)
    order_id: UUID | None = None
    customer_email: str | None = Field(default=None, max_length=255)
    customer_name: str | None = Field(default=None, max_length=255)
    exception_type: str = Field(default="missing_item", min_length=2, max_length=64)
    priority: PriorityType = "medium"
    assigned_to: str | None = Field(default=None, max_length=255)
    summary: str = Field(..., min_length=5, max_length=2000)
    due_at: datetime | None = None
    actor: str | None = None


class CaseUpdate(BaseModel):
    priority: PriorityType | None = None
    summary: str | None = Field(default=None, min_length=5, max_length=2000)
    due_at: datetime | None = None
    version: int = Field(..., ge=1)
    actor: str | None = None


class CaseTransitionRequest(BaseModel):
    target_status: CaseStatus
    version: int = Field(..., ge=1)
    reason: str | None = Field(default=None, max_length=1000)
    actor: str | None = None


class CaseAssignRequest(BaseModel):
    assigned_to: str | None = Field(default=None, max_length=255)
    version: int = Field(..., ge=1)
    actor: str | None = None


class CaseNoteRequest(BaseModel):
    note: str = Field(..., min_length=2, max_length=4000)
    actor: str | None = None


class CaseSummaryRead(APIModel):
    id: UUID
    case_number: str
    order_id: UUID | None
    order_number: str | None = None
    customer_email: str | None
    customer_name: str | None
    exception_type: str
    status: str
    priority: str
    assigned_to: str | None
    summary: str
    due_at: datetime | None
    is_overdue: bool = False
    created_at: datetime
    updated_at: datetime
    closed_at: datetime | None
    version: int


class CaseDetailRead(CaseSummaryRead):
    order: OrderRead | None = None
    evidence_items: list[EvidenceRead] = []
    investigations: list[InvestigationRead] = []
    follow_ups: list[FollowUpRead] = []
    resolutions: list[ResolutionRead] = []
    activities: list[ActivityRead] = []


class StatusCount(BaseModel):
    status: str
    count: int


class DashboardRead(BaseModel):
    total_open_cases: int
    new_cases: int
    waiting_for_warehouse: int
    overdue_cases: int
    resolved_this_month: int
    median_resolution_hours: float | None
    status_breakdown: list[StatusCount]
    attention_cases: list[CaseSummaryRead]
    recent_activity: list[ActivityRead]
