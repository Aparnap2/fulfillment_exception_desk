"""Deterministic synthetic seed script for Fulfillment Exception Desk V1."""

import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal

from sqlalchemy import select

from app.core.logging import configure_logging, get_logger
from app.core.security import hash_password
from app.domain.cases.state_machine import CaseStatus
from app.infrastructure.database.models import (
    Activity,
    Case,
    Evidence,
    Fulfillment,
    Investigation,
    Order,
    OrderItem,
    Resolution,
    Tenant,
    TenantMembership,
    User,
    WarehouseFollowUp,
)
from app.infrastructure.database.session import SessionLocal

DEFAULT_TENANT_ID = uuid.UUID("00000000-0000-0000-0000-000000000001")
SECOND_TENANT_ID = uuid.UUID("00000000-0000-0000-0000-000000000002")

logger = get_logger(__name__)

APPAREL_CATALOG = [
    ("APP-LINEN-SHIRT-BLU-M", "Linen Shirt — Blue / M", Decimal("78.00")),
    ("APP-COTTON-TROUSER-BLK-32", "Cotton Trousers — Black / 32", Decimal("58.00")),
    ("APP-MERINO-KNIT-OAT-S", "Merino Crewneck — Oat / S", Decimal("110.00")),
    ("APP-SILK-SCARF-NVY-OS", "Silk Twill Scarf — Navy / OS", Decimal("39.00")),
    ("APP-DENIM-JACKET-IND-L", "Selvedge Denim Jacket — Indigo / L", Decimal("142.00")),
    ("APP-OXFORD-SHIRT-WHT-M", "Oxford Button-Down — White / M", Decimal("84.00")),
    ("APP-CHINO-SHORT-KHK-30", "Twill Chino Shorts — Khaki / 30", Decimal("54.00")),
    ("APP-WOOL-BEANIE-CHR-OS", "Ribbed Wool Beanie — Charcoal / OS", Decimal("32.00")),
    ("APP-LEATHER-BELT-BRN-34", "Full-Grain Leather Belt — Brown / 34", Decimal("65.00")),
    ("APP-CANVAS-TOTE-OLV-OS", "Heavy Canvas Tote — Olive / OS", Decimal("48.00")),
]

CUSTOMERS = [
    ("Maya Lin", "maya.lin@example.com"),
    ("Jordan Vance", "jordan.vance@example.com"),
    ("Elena Rostova", "elena.rostova@example.com"),
    ("Marcus Holloway", "marcus.holloway@example.com"),
    ("Priya Nair", "priya.nair@example.com"),
    ("Liam O'Connor", "liam.oconnor@example.com"),
    ("Chloe Kim", "chloe.kim@example.com"),
    ("Noah Alvarez", "noah.alvarez@example.com"),
    ("Hannah Brooks", "hannah.brooks@example.com"),
    ("Ethan Patel", "ethan.patel@example.com"),
]

WAREHOUSES = ["3PL-NJ-EAST", "3PL-CA-WEST", "3PL-TX-CENTRAL"]
CARRIERS = ["UPS", "FedEx", "USPS"]


def ensure_demo_auth_bootstrap(db) -> Tenant:  # type: ignore[no-untyped-def]
    """Idempotently ensure demo tenants and Argon2id users exist."""
    tenant = db.scalar(select(Tenant).where(Tenant.slug == "default-apparel-brand"))
    if tenant is None:
        tenant = Tenant(
            id=DEFAULT_TENANT_ID,
            slug="default-apparel-brand",
            name="Default Apparel Brand (Demo)",
        )
        db.add(tenant)
        db.flush()

    second_tenant = db.scalar(select(Tenant).where(Tenant.slug == "second-apparel-brand"))
    if second_tenant is None:
        second_tenant = Tenant(
            id=SECOND_TENANT_ID,
            slug="second-apparel-brand",
            name="Second Apparel Brand (Demo)",
        )
        db.add(second_tenant)
        db.flush()

    demo_users = [
        ("ops.manager@brand.example", "Ops Manager", tenant.id, "admin", True),
        ("ops.associate@brand.example", "Ops Associate", tenant.id, "operator", False),
        ("other@secondbrand.example", "Other Brand Admin", second_tenant.id, "admin", True),
    ]
    for email, full_name, tid, role, can_approve in demo_users:
        user = db.scalar(select(User).where(User.email == email))
        if user is None:
            user = User(
                email=email,
                full_name=full_name,
                password_hash=hash_password("DemoPassword123!"),
            )
            db.add(user)
            db.flush()
        membership = db.scalar(
            select(TenantMembership).where(
                TenantMembership.tenant_id == tid, TenantMembership.user_id == user.id
            )
        )
        if membership is None:
            db.add(
                TenantMembership(
                    tenant_id=tid,
                    user_id=user.id,
                    role=role,
                    can_approve_resolutions=can_approve,
                )
            )
    db.flush()
    assert tenant is not None
    return tenant  # type: ignore[no-any-return]


def seed_demo_data() -> None:
    """Seed 50 orders, 100 items, 40 fulfillments, and 15 exception cases idempotently."""
    configure_logging("INFO")
    now = datetime(2026, 12, 16, 15, 0, 0, tzinfo=UTC)

    with SessionLocal() as db:
        tenant = ensure_demo_auth_bootstrap(db)
        existing_demo = db.scalar(select(Order).where(Order.order_number == "ORD-10482"))
        if existing_demo is not None:
            db.commit()
            logger.info("seed_already_present", message="Demo dataset already seeded; auth ensured.")
            return

        orders: list[Order] = []
        for idx in range(50):
            if idx == 0:
                order_num = "ORD-10482"
                ext_id = "ext-ord-10482"
                cust_name, cust_email = CUSTOMERS[0]
            else:
                num = 10483 + idx
                order_num = f"ORD-{num}"
                ext_id = f"ext-ord-{num}"
                cust_name, cust_email = CUSTOMERS[idx % len(CUSTOMERS)]

            item_a = APPAREL_CATALOG[idx % len(APPAREL_CATALOG)]
            item_b = APPAREL_CATALOG[(idx + 1) % len(APPAREL_CATALOG)]

            qty_a = 2 if idx < 15 else 1
            fulfilled_a = 1 if idx < 15 else 1
            qty_b = 1
            fulfilled_b = 1

            total = item_a[2] * qty_a + item_b[2] * qty_b
            order = Order(
                tenant_id=tenant.id,
                external_id=ext_id,
                order_number=order_num,
                customer_email=cust_email,
                customer_name=cust_name,
                currency="USD",
                order_total=total,
                ordered_at=now - timedelta(days=2 + (idx % 12)),
                source="synthetic_shopify",
            )
            db.add(order)
            db.flush()

            db.add(
                OrderItem(
                    order_id=order.id,
                    sku=item_a[0],
                    product_name=item_a[1],
                    ordered_quantity=qty_a,
                    fulfilled_quantity=fulfilled_a,
                )
            )
            db.add(
                OrderItem(
                    order_id=order.id,
                    sku=item_b[0],
                    product_name=item_b[1],
                    ordered_quantity=qty_b,
                    fulfilled_quantity=fulfilled_b,
                )
            )

            if idx < 40:
                db.add(
                    Fulfillment(
                        order_id=order.id,
                        external_id=f"FUL-{order_num}-1",
                        warehouse_id=WAREHOUSES[idx % len(WAREHOUSES)],
                        tracking_number=f"1Z999AA1012345{6784 + idx:04d}",
                        carrier=CARRIERS[idx % len(CARRIERS)],
                        shipped_at=now - timedelta(days=1 + (idx % 10)),
                        status="delivered" if idx < 30 else "in_transit",
                    )
                )

            orders.append(order)

        db.flush()

        case_specs = [
            # 0: Signature demo case ORD-10482
            (CaseStatus.WAITING_FOR_WAREHOUSE, "high", "ops.manager@brand.example", -6, True, True, False),
            # 1-4: 4 more waiting_for_warehouse (total 5)
            (CaseStatus.WAITING_FOR_WAREHOUSE, "urgent", "ops.associate@brand.example", -12, True, True, False),
            (CaseStatus.WAITING_FOR_WAREHOUSE, "medium", "ops.associate@brand.example", 18, False, True, False),
            (CaseStatus.WAITING_FOR_WAREHOUSE, "high", "ops.manager@brand.example", 24, True, True, False),
            (CaseStatus.WAITING_FOR_WAREHOUSE, "medium", None, 36, False, True, False),
            # 5-6: new
            (CaseStatus.NEW, "high", None, 24, False, False, False),
            (CaseStatus.NEW, "medium", None, 48, False, False, False),
            # 7: investigating
            (CaseStatus.INVESTIGATING, "high", "ops.associate@brand.example", 12, True, False, False),
            # 8: evidence_received
            (CaseStatus.EVIDENCE_RECEIVED, "medium", "ops.manager@brand.example", 16, True, True, False),
            # 9-11: resolution_proposed / awaiting_approval (3 proposed resolutions)
            (CaseStatus.RESOLUTION_PROPOSED, "high", "ops.manager@brand.example", 8, True, True, True),
            (CaseStatus.AWAITING_APPROVAL, "urgent", "ops.manager@brand.example", 4, True, True, True),
            (CaseStatus.RESOLUTION_PROPOSED, "medium", "ops.associate@brand.example", 20, True, False, True),
            # 12-13: verified_closed
            (CaseStatus.VERIFIED_CLOSED, "medium", "ops.manager@brand.example", -48, True, True, True),
            (CaseStatus.VERIFIED_CLOSED, "low", "ops.associate@brand.example", -72, True, True, True),
            # 14: reopened
            (CaseStatus.REOPENED, "high", "ops.manager@brand.example", 10, True, True, False),
        ]

        for idx, (
            status,
            priority,
            assignee,
            due_offset_hours,
            with_evidence,
            with_followup,
            with_resolution,
        ) in enumerate(case_specs):
            order = orders[idx]
            case_num = f"FED-{1001 + idx}"
            created_at = now - timedelta(days=3 + (idx % 5))
            closed_at = (now - timedelta(hours=6 + idx)) if status == CaseStatus.VERIFIED_CLOSED else None

            case = Case(
                tenant_id=tenant.id,
                case_number=case_num,
                order_id=order.id,
                customer_email=order.customer_email,
                customer_name=order.customer_name,
                exception_type="missing_item",
                status=status.value,
                priority=priority,
                assigned_to=assignee,
                summary=(
                    f"Customer reports one missing item from delivered order {order.order_number}."
                ),
                due_at=now + timedelta(hours=due_offset_hours),
                created_at=created_at,
                updated_at=now - timedelta(hours=idx),
                closed_at=closed_at,
                version=2 if status != CaseStatus.NEW else 1,
            )
            db.add(case)
            db.flush()

            db.add(
                Activity(
                    case_id=case.id,
                    actor="system:synthetic-seed",
                    action_type="case_created",
                    description=f"Case {case_num} created for order {order.order_number} (synthetic demo).",
                    metadata_json={"order_number": order.order_number, "synthetic": True},
                    created_at=created_at,
                )
            )

            db.add(
                Investigation(
                    case_id=case.id,
                    summary=(
                        f"Order confirms 2 units ordered; fulfillment record shows 1 unit "
                        f"packed for {order.order_number}."
                    ),
                    findings=(
                        "Quantity discrepancy detected on primary SKU. "
                        "Discrepancy is not proof of warehouse fault."
                    ),
                    missing_information="Warehouse packing scan / carton weight check"
                    if status == CaseStatus.WAITING_FOR_WAREHOUSE
                    else None,
                    created_at=created_at + timedelta(minutes=15),
                )
            )

            if with_evidence:
                db.add(
                    Evidence(
                        case_id=case.id,
                        evidence_type="support_ticket",
                        description=(
                            f"Customer ticket confirms outer parcel was sealed on delivery "
                            f"for {order.order_number}."
                        ),
                        source="gorgias_synthetic",
                        source_reference=f"TKT-{9001 + idx}",
                        observed_at=created_at + timedelta(minutes=10),
                    )
                )

            if with_followup:
                responded = status in {
                    CaseStatus.EVIDENCE_RECEIVED,
                    CaseStatus.RESOLUTION_PROPOSED,
                    CaseStatus.AWAITING_APPROVAL,
                    CaseStatus.VERIFIED_CLOSED,
                }
                db.add(
                    WarehouseFollowUp(
                        case_id=case.id,
                        warehouse_id=WAREHOUSES[idx % len(WAREHOUSES)],
                        recipient="3pl-ops@warehouse.example",
                        message=f"Please verify pack-station scan and carton weight for {order.order_number}.",
                        status="resolved" if responded else "waiting_for_response",
                        due_at=now + timedelta(hours=due_offset_hours),
                        sent_at=created_at + timedelta(hours=1),
                        responded_at=(created_at + timedelta(hours=5)) if responded else None,
                        response=(
                            "Carton weight 0.82 lb vs expected 1.24 lb; confirms 1 unit omitted at pack station."
                            if responded
                            else None
                        ),
                        external_reference=f"WH-INV-{case_num}",
                    )
                )
                db.add(
                    Activity(
                        case_id=case.id,
                        actor=assignee or "ops.manager@brand.example",
                        action_type="follow_up_sent",
                        description=f"Warehouse follow-up sent to {WAREHOUSES[idx % len(WAREHOUSES)]}.",
                        metadata_json={"external_reference": f"WH-INV-{case_num}"},
                        created_at=created_at + timedelta(hours=1),
                    )
                )

            if with_resolution:
                is_closed = status == CaseStatus.VERIFIED_CLOSED
                is_awaiting = status == CaseStatus.AWAITING_APPROVAL
                db.add(
                    Resolution(
                        case_id=case.id,
                        resolution_type="replacement_recommended",
                        recommendation="Ship 1 replacement unit via expedited ground; 3PL confirmed short-pack.",
                        customer_message_draft=(
                            f"Hi {order.customer_name}, our warehouse team confirmed one item was omitted "
                            f"from {order.order_number}. We are preparing a replacement shipment."
                        ),
                        approval_status="approved" if is_closed else "pending",
                        approved_by="ops.manager@brand.example" if is_closed else None,
                        approved_at=(now - timedelta(hours=8)) if is_closed else None,
                        execution_status="executed" if is_closed else "pending",
                        executed_at=(now - timedelta(hours=7)) if is_closed else None,
                        verification_notes="Replacement tracking confirmed delivered." if is_closed else None,
                        verified_by="ops.manager@brand.example" if is_closed else None,
                        verified_at=closed_at,
                    )
                )
                if is_awaiting:
                    db.add(
                        Activity(
                            case_id=case.id,
                            actor="ops.associate@brand.example",
                            action_type="resolution_proposed",
                            description="Proposed replacement_recommended; awaiting manager approval.",
                            metadata_json={},
                            created_at=now - timedelta(hours=2),
                        )
                    )

        db.commit()
        logger.info("seed_completed", orders=50, items=100, fulfillments=40, cases=15)


if __name__ == "__main__":
    seed_demo_data()
