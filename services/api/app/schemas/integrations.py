"""Schemas for integration adapter status and external provider responses."""

from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel


class ExternalOrderItemDTO(BaseModel):
    sku: str
    product_name: str
    ordered_quantity: int
    fulfilled_quantity: int


class ExternalOrderDTO(BaseModel):
    external_id: str
    order_number: str
    customer_email: str
    customer_name: str
    currency: str
    order_total: Decimal
    ordered_at: datetime
    source: str
    items: list[ExternalOrderItemDTO]


class ExternalFulfillmentDTO(BaseModel):
    external_id: str
    order_external_id: str
    warehouse_id: str
    tracking_number: str | None
    carrier: str | None
    shipped_at: datetime | None
    status: str


class ExternalSupportTicketDTO(BaseModel):
    external_id: str
    order_number: str
    customer_email: str
    subject: str
    description: str
    created_at: datetime


class WarehouseFollowUpDispatchResult(BaseModel):
    accepted: bool
    external_reference: str | None = None
    message: str


class WarehouseFollowUpPollResult(BaseModel):
    responded: bool
    response: str | None = None
    responded_at: datetime | None = None


class AdapterStatusRead(BaseModel):
    name: str
    base_url: str
    healthy: bool
    last_successful_request: datetime | None = None
    last_error: str | None = None
    endpoints: list[str]
