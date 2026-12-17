"""Domain service for package-level shipment events, out-of-order reconciliation, and split-shipment checks."""

from dataclasses import dataclass
from datetime import UTC, datetime
from enum import StrEnum
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.infrastructure.database.models import Order, Package, ShipmentEvent


class NormalizedPackageStatus(StrEnum):
    LABEL_CREATED = "label_created"
    CARRIER_RECEIVED = "carrier_received"
    IN_TRANSIT = "in_transit"
    OUT_FOR_DELIVERY = "out_for_delivery"
    DELIVERED = "delivered"
    DELIVERY_EXCEPTION = "delivery_exception"
    RETURNED_TO_SENDER = "returned_to_sender"
    LOST = "lost"
    CANCELLED = "cancelled"
    UNKNOWN = "unknown"


_PROVIDER_STATUS_MAP: dict[str, NormalizedPackageStatus] = {
    "label_created": NormalizedPackageStatus.LABEL_CREATED,
    "pre_transit": NormalizedPackageStatus.LABEL_CREATED,
    "carrier_received": NormalizedPackageStatus.CARRIER_RECEIVED,
    "accepted": NormalizedPackageStatus.CARRIER_RECEIVED,
    "in_transit": NormalizedPackageStatus.IN_TRANSIT,
    "out_for_delivery": NormalizedPackageStatus.OUT_FOR_DELIVERY,
    "delivered": NormalizedPackageStatus.DELIVERED,
    "exception": NormalizedPackageStatus.DELIVERY_EXCEPTION,
    "delivery_exception": NormalizedPackageStatus.DELIVERY_EXCEPTION,
    "returned_to_sender": NormalizedPackageStatus.RETURNED_TO_SENDER,
    "lost": NormalizedPackageStatus.LOST,
    "cancelled": NormalizedPackageStatus.CANCELLED,
}


def normalize_provider_status(raw_status: str) -> NormalizedPackageStatus:
    return _PROVIDER_STATUS_MAP.get(raw_status.strip().lower(), NormalizedPackageStatus.UNKNOWN)


def ingest_shipment_event(
    db: Session,
    *,
    tenant_id: UUID | None,
    package: Package,
    source: str,
    external_event_id: str,
    provider_status: str,
    event_time: datetime,
    tracking_number: str | None = None,
    payload: dict[str, object] | None = None,
) -> tuple[ShipmentEvent, bool]:
    """Idempotently ingest a shipment event and reconcile out-of-order timestamps."""
    existing = db.scalar(
        select(ShipmentEvent).where(
            ShipmentEvent.source == source,
            ShipmentEvent.external_event_id == external_event_id,
        )
    )
    if existing is not None:
        return existing, True

    normalized = normalize_provider_status(provider_status)
    event = ShipmentEvent(
        tenant_id=tenant_id,
        package_id=package.id,
        source=source,
        external_event_id=external_event_id,
        normalized_status=normalized.value,
        provider_status=provider_status,
        tracking_number=tracking_number or package.tracking_number,
        event_time=event_time,
        received_at=datetime.now(UTC),
        payload_json=payload or {},
    )
    db.add(event)

    # Only advance package current status if this event is newer than last_event_at
    if package.last_event_at is None or event_time >= package.last_event_at:
        package.status = normalized.value
        package.provider_status = provider_status
        package.last_event_at = event_time
        if normalized == NormalizedPackageStatus.CARRIER_RECEIVED and package.shipped_at is None:
            package.shipped_at = event_time
        if normalized == NormalizedPackageStatus.DELIVERED:
            package.delivered_at = event_time

    db.flush()
    return event, False


@dataclass(frozen=True)
class OrderFulfillmentAssessment:
    is_split_shipment: bool
    is_legitimate_partial: bool
    has_unaccounted_shortage: bool
    short_skus: dict[str, int]
    over_fulfilled_skus: dict[str, int]


def assess_order_fulfillment_discrepancy(order: Order) -> OrderFulfillmentAssessment:
    """Assess SKU quantities across all fulfillments/line-items without false missing-item flags."""
    allocated_by_sku: dict[str, int] = {}
    has_line_items = False
    for ful in order.fulfillments:
        for li in ful.line_items:
            has_line_items = True
            allocated_by_sku[li.sku] = allocated_by_sku.get(li.sku, 0) + li.quantity

    short_skus: dict[str, int] = {}
    over_fulfilled_skus: dict[str, int] = {}
    for item in order.items:
        allocated = allocated_by_sku.get(item.sku, 0) if has_line_items else item.fulfilled_quantity
        if allocated < item.ordered_quantity:
            short_skus[item.sku] = item.ordered_quantity - allocated
        elif allocated > item.ordered_quantity:
            over_fulfilled_skus[item.sku] = allocated - item.ordered_quantity

    pending_fulfillments = any(
        f.status in {"pending", "backordered", "label_created"} for f in order.fulfillments
    )
    is_split = len(order.fulfillments) > 1
    is_legitimate_partial = bool(short_skus) and pending_fulfillments
    has_unaccounted_shortage = bool(short_skus) and not is_legitimate_partial

    return OrderFulfillmentAssessment(
        is_split_shipment=is_split,
        is_legitimate_partial=is_legitimate_partial,
        has_unaccounted_shortage=has_unaccounted_shortage,
        short_skus=short_skus,
        over_fulfilled_skus=over_fulfilled_skus,
    )
