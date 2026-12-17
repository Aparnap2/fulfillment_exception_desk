"""CSV import and deterministic short-shipment exception detection service."""

import csv
import io
from datetime import UTC, datetime, timedelta
from decimal import Decimal, InvalidOperation
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.application.services.audit_service import record_activity
from app.core.exceptions import NotFoundError, ValidationDomainError
from app.domain.cases.state_machine import OPEN_STATUSES, CaseStatus
from app.infrastructure.cache.redis_cache import cache_backend
from app.infrastructure.database.models import (
    Case,
    Evidence,
    Fulfillment,
    ImportJob,
    Order,
    OrderItem,
)

REQUIRED_ORDER_HEADERS = {
    "external_id",
    "order_number",
    "customer_email",
    "customer_name",
    "currency",
    "order_total",
    "ordered_at",
    "source",
    "sku",
    "product_name",
    "ordered_quantity",
    "fulfilled_quantity",
}

REQUIRED_FULFILLMENT_HEADERS = {
    "order_number",
    "external_id",
    "warehouse_id",
    "tracking_number",
    "carrier",
    "shipped_at",
    "status",
}


def _parse_iso_dt(value: str, field_name: str) -> datetime:
    try:
        dt = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=UTC)
        return dt
    except ValueError as exc:
        raise ValueError(f"Invalid ISO datetime for '{field_name}': {value}") from exc


def _detect_short_shipment_for_order(
    db: Session,
    order: Order,
    *,
    source: str,
    actor: str | None = None,
    tenant_id: UUID | None = None,
) -> Case | None:
    """Create a missing_item case deterministically if fulfilled < ordered and no open case exists."""
    short_items = [
        item for item in order.items if item.fulfilled_quantity < item.ordered_quantity
    ]
    if not short_items:
        return None

    existing_open = db.scalar(
        select(Case).where(
            Case.order_id == order.id,
            Case.exception_type == "missing_item",
            Case.status.in_([s.value for s in OPEN_STATUSES]),
        )
    )
    if existing_open is not None:
        return None

    count_stmt = select(func.count()).select_from(Case)
    if tenant_id is not None:
        count_stmt = count_stmt.where(Case.tenant_id == tenant_id)
    count = db.scalar(count_stmt) or 0
    case_number = f"FED-{1001 + int(count)}"
    short_desc = "; ".join(
        f"{item.product_name} ({item.sku}): ordered {item.ordered_quantity}, fulfilled {item.fulfilled_quantity}"
        for item in short_items
    )

    case = Case(
        tenant_id=tenant_id,
        case_number=case_number,
        order_id=order.id,
        customer_email=order.customer_email,
        customer_name=order.customer_name,
        exception_type="missing_item",
        status=CaseStatus.NEW.value,
        priority="high",
        summary=f"Short-shipment signal detected on {order.order_number}: {short_desc}",
        due_at=datetime.now(UTC) + timedelta(days=2),
        version=1,
    )
    db.add(case)
    db.flush()

    db.add(
        Evidence(
            case_id=case.id,
            evidence_type="quantity_discrepancy",
            description=f"Automated deterministic check: {short_desc}. Signal requires operator verification.",
            source=source,
            source_reference=order.order_number,
            observed_at=datetime.now(UTC),
        )
    )
    record_activity(
        db,
        case_id=case.id,
        actor=actor or "system:short-shipment-detector",
        action_type="case_created",
        description=f"Detected potential short-shipment on {order.order_number}.",
        metadata={"order_number": order.order_number, "source": source},
    )
    return case


def import_orders_csv(
    db: Session,
    content: bytes,
    *,
    actor: str | None = None,
    tenant_id: UUID | None = None,
) -> ImportJob:
    """Validate and idempotently import orders + order items from CSV."""
    try:
        text = content.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise ValidationDomainError("CSV file must be valid UTF-8.") from exc

    reader = csv.DictReader(io.StringIO(text))
    if not reader.fieldnames:
        raise ValidationDomainError("CSV file is empty or missing headers.")

    headers = {h.strip() for h in reader.fieldnames if h}
    missing = sorted(REQUIRED_ORDER_HEADERS - headers)
    if missing:
        raise ValidationDomainError(
            f"Missing required CSV headers: {', '.join(missing)}",
            details={"missing_headers": missing},
        )

    job = ImportJob(tenant_id=tenant_id, source="orders_csv", status="processing")
    db.add(job)
    db.flush()

    errors: list[dict[str, object]] = []
    total_rows = 0
    successful_rows = 0
    touched_order_ids: set[UUID] = set()

    for idx, raw_row in enumerate(reader, start=2):
        total_rows += 1
        row = {k.strip(): (v.strip() if v is not None else "") for k, v in raw_row.items() if k}
        identifier = row.get("order_number") or row.get("external_id") or f"row-{idx}"

        try:
            if not row.get("external_id") or not row.get("order_number"):
                raise ValueError("external_id and order_number are required.")
            if not row.get("customer_email") or "@" not in row["customer_email"]:
                raise ValueError("Valid customer_email is required.")
            if not row.get("sku") or not row.get("product_name"):
                raise ValueError("sku and product_name are required.")

            try:
                order_total = Decimal(row["order_total"])
            except InvalidOperation as exc:
                raise ValueError(f"Invalid order_total: {row['order_total']}") from exc
            if order_total < 0:
                raise ValueError("order_total must be >= 0.")

            ordered_qty = int(row["ordered_quantity"])
            fulfilled_qty = int(row["fulfilled_quantity"])
            if ordered_qty <= 0 or fulfilled_qty < 0:
                raise ValueError("ordered_quantity must be > 0 and fulfilled_quantity >= 0.")

            ordered_at = _parse_iso_dt(row["ordered_at"], "ordered_at")
            source = row.get("source") or "csv"

            with db.begin_nested():
                order_stmt = select(Order).where(
                    Order.source == source, Order.external_id == row["external_id"]
                )
                if tenant_id is not None:
                    order_stmt = order_stmt.where(Order.tenant_id == tenant_id)
                order = db.scalar(order_stmt)
                if order is None:
                    num_stmt = select(Order).where(Order.order_number == row["order_number"])
                    if tenant_id is not None:
                        num_stmt = num_stmt.where(Order.tenant_id == tenant_id)
                    order = db.scalar(num_stmt)
                if order is None:
                    order = Order(
                        tenant_id=tenant_id,
                        external_id=row["external_id"],
                        order_number=row["order_number"],
                        customer_email=row["customer_email"],
                        customer_name=row["customer_name"] or row["customer_email"],
                        currency=(row.get("currency") or "USD").upper(),
                        order_total=order_total,
                        ordered_at=ordered_at,
                        source=source,
                    )
                    db.add(order)
                    db.flush()

                item = db.scalar(
                    select(OrderItem).where(
                        OrderItem.order_id == order.id, OrderItem.sku == row["sku"]
                    )
                )
                if item is None:
                    item = OrderItem(
                        order_id=order.id,
                        sku=row["sku"],
                        product_name=row["product_name"],
                        ordered_quantity=ordered_qty,
                        fulfilled_quantity=fulfilled_qty,
                    )
                    db.add(item)
                else:
                    item.product_name = row["product_name"]
                    item.ordered_quantity = ordered_qty
                    item.fulfilled_quantity = fulfilled_qty

                db.flush()
                touched_order_ids.add(order.id)
                successful_rows += 1

        except Exception as exc:
            errors.append({"row_number": idx, "identifier": identifier, "error": str(exc)})

    for order_id in touched_order_ids:
        order = db.scalar(select(Order).where(Order.id == order_id))
        if order:
            db.refresh(order, ["items"])
            _detect_short_shipment_for_order(
                db, order, source="orders_csv", actor=actor, tenant_id=tenant_id
            )

    job.total_rows = total_rows
    job.successful_rows = successful_rows
    job.failed_rows = len(errors)
    job.error_summary = errors
    job.status = "completed_with_errors" if errors else "completed"
    job.completed_at = datetime.now(UTC)

    db.commit()
    db.refresh(job)
    cache_backend.delete(f"dashboard:{tenant_id}" if tenant_id else "dashboard:global")
    return job


def import_fulfillments_csv(
    db: Session, content: bytes, *, tenant_id: UUID | None = None
) -> ImportJob:
    """Validate and idempotently import fulfillments from CSV."""
    try:
        text = content.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise ValidationDomainError("CSV file must be valid UTF-8.") from exc

    reader = csv.DictReader(io.StringIO(text))
    if not reader.fieldnames:
        raise ValidationDomainError("CSV file is empty or missing headers.")

    headers = {h.strip() for h in reader.fieldnames if h}
    missing = sorted(REQUIRED_FULFILLMENT_HEADERS - headers)
    if missing:
        raise ValidationDomainError(
            f"Missing required CSV headers: {', '.join(missing)}",
            details={"missing_headers": missing},
        )

    job = ImportJob(tenant_id=tenant_id, source="fulfillments_csv", status="processing")
    db.add(job)
    db.flush()

    errors: list[dict[str, object]] = []
    total_rows = 0
    successful_rows = 0

    for idx, raw_row in enumerate(reader, start=2):
        total_rows += 1
        row = {k.strip(): (v.strip() if v is not None else "") for k, v in raw_row.items() if k}
        identifier = row.get("external_id") or row.get("order_number") or f"row-{idx}"

        try:
            if not row.get("order_number") or not row.get("external_id") or not row.get("warehouse_id"):
                raise ValueError("order_number, external_id, and warehouse_id are required.")

            order_stmt = select(Order).where(Order.order_number == row["order_number"])
            if tenant_id is not None:
                order_stmt = order_stmt.where(Order.tenant_id == tenant_id)
            order = db.scalar(order_stmt)
            if order is None:
                raise ValueError(f"Referenced order_number '{row['order_number']}' not found.")

            shipped_at = (
                _parse_iso_dt(row["shipped_at"], "shipped_at") if row.get("shipped_at") else None
            )

            with db.begin_nested():
                existing = db.scalar(
                    select(Fulfillment).where(
                        Fulfillment.order_id == order.id,
                        Fulfillment.external_id == row["external_id"],
                    )
                )
                if existing is None:
                    db.add(
                        Fulfillment(
                            order_id=order.id,
                            external_id=row["external_id"],
                            warehouse_id=row["warehouse_id"],
                            tracking_number=row.get("tracking_number") or None,
                            carrier=row.get("carrier") or None,
                            shipped_at=shipped_at,
                            status=row.get("status") or "shipped",
                        )
                    )
                else:
                    existing.warehouse_id = row["warehouse_id"]
                    existing.tracking_number = row.get("tracking_number") or None
                    existing.carrier = row.get("carrier") or None
                    existing.shipped_at = shipped_at
                    existing.status = row.get("status") or existing.status

                db.flush()
                successful_rows += 1

        except Exception as exc:
            errors.append({"row_number": idx, "identifier": identifier, "error": str(exc)})

    job.total_rows = total_rows
    job.successful_rows = successful_rows
    job.failed_rows = len(errors)
    job.error_summary = errors
    job.status = "completed_with_errors" if errors else "completed"
    job.completed_at = datetime.now(UTC)

    db.commit()
    db.refresh(job)
    return job


def get_import_job_or_404(
    db: Session, job_id: UUID, *, tenant_id: UUID | None = None
) -> ImportJob:
    """Fetch an ImportJob by ID or raise NotFoundError."""
    stmt = select(ImportJob).where(ImportJob.id == job_id)
    if tenant_id is not None:
        stmt = stmt.where(ImportJob.tenant_id == tenant_id)
    job = db.scalar(stmt)
    if job is None:
        raise NotFoundError(f"Import job {job_id} not found.")
    return job
