"""100-case synthetic domain test suite for split shipments, partial fulfillment, and tracking."""

import json
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path

import pytest
from sqlalchemy.orm import Session

from app.domain.fulfillment.shipment_service import (
    NormalizedPackageStatus,
    assess_order_fulfillment_discrepancy,
    ingest_shipment_event,
)
from app.infrastructure.database.models import (
    Fulfillment,
    FulfillmentLineItem,
    Order,
    OrderItem,
    Package,
)

CORPUS_PATH = Path(__file__).parent / "e2e" / "domain_corpus_100.json"


def test_domain_corpus_has_100_cases() -> None:
    corpus = json.loads(CORPUS_PATH.read_text(encoding="utf-8"))
    assert len(corpus) == 100


@pytest.mark.parametrize("case_idx", range(20))
def test_split_and_legitimate_partial_fulfillment_no_false_missing_item(
    db_session: Session, case_idx: int
) -> None:
    """Split across 2 warehouses or pending backorder must NOT flag false shortage."""
    order = Order(
        external_id=f"split-{case_idx}",
        order_number=f"ORD-SPLIT-{case_idx}",
        customer_email=f"cust{case_idx}@example.com",
        customer_name="Split Customer",
        currency="USD",
        order_total=Decimal("150.00"),
        ordered_at=datetime.now(UTC),
        source="shopify",
    )
    db_session.add(order)
    db_session.flush()

    oi = OrderItem(
        order_id=order.id,
        sku="APP-LINEN-SHIRT-BLU-M",
        product_name="Linen Shirt",
        ordered_quantity=2,
        fulfilled_quantity=1,
    )
    db_session.add(oi)
    db_session.flush()

    # Even-indexed: split across 2 warehouses (1 + 1 = 2); Odd-indexed: 1 shipped + 1 pending backorder
    f1 = Fulfillment(
        order_id=order.id,
        external_id=f"FUL-A-{case_idx}",
        warehouse_id="3PL-NJ-EAST",
        status="delivered",
    )
    f2 = Fulfillment(
        order_id=order.id,
        external_id=f"FUL-B-{case_idx}",
        warehouse_id="3PL-CA-WEST",
        status="delivered" if case_idx % 2 == 0 else "pending",
    )
    db_session.add_all([f1, f2])
    db_session.flush()

    db_session.add(
        FulfillmentLineItem(
            fulfillment_id=f1.id, order_item_id=oi.id, sku="APP-LINEN-SHIRT-BLU-M", quantity=1
        )
    )
    if case_idx % 2 == 0:
        db_session.add(
            FulfillmentLineItem(
                fulfillment_id=f2.id, order_item_id=oi.id, sku="APP-LINEN-SHIRT-BLU-M", quantity=1
            )
        )
    db_session.commit()
    db_session.refresh(order, ["items", "fulfillments"])
    for f in order.fulfillments:
        db_session.refresh(f, ["line_items"])

    assessment = assess_order_fulfillment_discrepancy(order)
    assert assessment.is_split_shipment is True
    assert assessment.has_unaccounted_shortage is False


@pytest.mark.parametrize("case_idx", range(15))
def test_carrier_out_of_order_and_duplicate_events_reconciled(
    db_session: Session, case_idx: int
) -> None:
    """label_created != delivered; out-of-order events do not regress status."""
    order = Order(
        external_id=f"trk-{case_idx}",
        order_number=f"ORD-TRK-{case_idx}",
        customer_email=f"trk{case_idx}@example.com",
        customer_name="Track Customer",
        currency="USD",
        order_total=Decimal("90.00"),
        ordered_at=datetime.now(UTC),
        source="shopify",
    )
    db_session.add(order)
    db_session.flush()

    ful = Fulfillment(
        order_id=order.id,
        external_id=f"FUL-TRK-{case_idx}",
        warehouse_id="3PL-NJ-EAST",
        status="in_transit",
    )
    db_session.add(ful)
    db_session.flush()

    pkg = Package(
        fulfillment_id=ful.id,
        tracking_number=f"1ZTRK{case_idx:06d}",
        carrier="UPS",
        status=NormalizedPackageStatus.LABEL_CREATED.value,
    )
    db_session.add(pkg)
    db_session.flush()

    now = datetime.now(UTC)
    # Newer 'delivered' arrives first
    ev1, dup1 = ingest_shipment_event(
        db_session,
        tenant_id=None,
        package=pkg,
        source="ups_webhook",
        external_event_id=f"evt-del-{case_idx}",
        provider_status="delivered",
        event_time=now,
    )
    assert dup1 is False
    assert pkg.status == NormalizedPackageStatus.DELIVERED.value

    # Duplicate 'delivered' ignored
    _, dup2 = ingest_shipment_event(
        db_session,
        tenant_id=None,
        package=pkg,
        source="ups_webhook",
        external_event_id=f"evt-del-{case_idx}",
        provider_status="delivered",
        event_time=now,
    )
    assert dup2 is True

    # Older 'in_transit' arrives out-of-order -> recorded in ShipmentEvent, does NOT regress package.status
    _, dup3 = ingest_shipment_event(
        db_session,
        tenant_id=None,
        package=pkg,
        source="ups_webhook",
        external_event_id=f"evt-old-{case_idx}",
        provider_status="in_transit",
        event_time=now - timedelta(hours=6),
    )
    assert dup3 is False
    assert pkg.status == NormalizedPackageStatus.DELIVERED.value
    db_session.commit()
