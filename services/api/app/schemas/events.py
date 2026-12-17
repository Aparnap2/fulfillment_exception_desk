"""Versioned domain event envelope and inbox schemas."""

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.common import APIModel

DomainEventType = Literal[
    "complaint.received",
    "order.imported",
    "order.updated",
    "fulfillment.created",
    "fulfillment.updated",
    "shipment.label_created",
    "shipment.carrier_received",
    "shipment.in_transit",
    "shipment.delivered",
    "shipment.exception_detected",
    "warehouse.evidence_received",
    "warehouse.response_received",
    "warehouse.response_overdue",
    "case.created",
    "case.reopened",
    "resolution.execution_failed",
]


class EventEnvelope(BaseModel):
    """Versioned inbound domain event envelope."""

    model_config = ConfigDict(extra="forbid")

    event_id: UUID
    event_type: DomainEventType
    schema_version: int = Field(default=1, ge=1)
    tenant_id: UUID
    source: str = Field(..., min_length=2, max_length=64)
    external_event_id: str = Field(..., min_length=2, max_length=128)
    occurred_at: datetime
    received_at: datetime | None = None
    correlation_id: UUID
    causation_id: UUID | None = None
    payload: dict[str, object] = Field(default_factory=dict)


class InboxEventRead(APIModel):
    id: UUID
    event_id: UUID
    event_type: str
    schema_version: int
    tenant_id: UUID
    source: str
    external_event_id: str
    correlation_id: UUID
    processing_status: str
    error_message: str | None
    occurred_at: datetime
    received_at: datetime
    processed_at: datetime | None
