"""Application service for case lifecycle, investigation, follow-ups, resolutions, and dashboard."""

from datetime import UTC, datetime, timedelta
from statistics import median
from uuid import UUID

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, selectinload

from app.application.services.audit_service import record_activity, resolve_actor
from app.application.services.auth_service import AuthContext, require_resolution_approval_permission
from app.application.services.outbox_service import (
    dispatch_warehouse_follow_up_outbox,
    enqueue_outbox_event,
)
from app.core.exceptions import (
    ConflictError,
    NotFoundError,
    ValidationDomainError,
)
from app.domain.cases.state_machine import (
    CLOSED_STATUSES,
    OPEN_STATUSES,
    CaseStatus,
    validate_transition,
)
from app.infrastructure.cache.redis_cache import cache_backend
from app.infrastructure.database.models import (
    Activity,
    Case,
    Evidence,
    Investigation,
    Order,
    Resolution,
    WarehouseFollowUp,
)
from app.infrastructure.integrations.interfaces import WarehouseCommunicationProvider
from app.schemas.cases import (
    ActivityRead,
    CaseAssignRequest,
    CaseCreate,
    CaseNoteRequest,
    CaseSummaryRead,
    CaseTransitionRequest,
    CaseUpdate,
    DashboardRead,
    EvidenceCreate,
    FollowUpCreate,
    FollowUpResponseCreate,
    InvestigationCreate,
    ResolutionApproveRequest,
    ResolutionCreate,
    ResolutionVerifyRequest,
    StatusCount,
)


def _invalidate_dashboard_cache(tenant_id: UUID | None) -> None:
    key = f"dashboard:{tenant_id}" if tenant_id else "dashboard:global"
    cache_backend.delete(key)


def _generate_case_number(db: Session, tenant_id: UUID | None = None) -> str:
    stmt = select(func.count()).select_from(Case)
    if tenant_id is not None:
        stmt = stmt.where(Case.tenant_id == tenant_id)
    count = db.scalar(stmt) or 0
    return f"FED-{1001 + int(count)}"


def _is_overdue(case: Case, now: datetime) -> bool:
    return (
        case.due_at is not None
        and case.status in {s.value for s in OPEN_STATUSES}
        and case.due_at < now
    )


def to_case_summary(case: Case, now: datetime | None = None) -> CaseSummaryRead:
    """Convert ORM Case to CaseSummaryRead with computed overdue flag."""
    ref_now = now or datetime.now(UTC)
    return CaseSummaryRead(
        id=case.id,
        case_number=case.case_number,
        order_id=case.order_id,
        order_number=case.order.order_number if case.order else None,
        customer_email=case.customer_email,
        customer_name=case.customer_name,
        exception_type=case.exception_type,
        status=case.status,
        priority=case.priority,
        assigned_to=case.assigned_to,
        summary=case.summary,
        due_at=case.due_at,
        is_overdue=_is_overdue(case, ref_now),
        created_at=case.created_at,
        updated_at=case.updated_at,
        closed_at=case.closed_at,
        version=case.version,
    )


def get_case_or_404(
    db: Session,
    case_id: UUID,
    *,
    tenant_id: UUID | None = None,
    load_relations: bool = False,
) -> Case:
    """Fetch a tenant-scoped case by ID or raise NotFoundError."""
    stmt = select(Case).where(Case.id == case_id)
    if tenant_id is not None:
        stmt = stmt.where(Case.tenant_id == tenant_id)
    if load_relations:
        stmt = stmt.options(
            selectinload(Case.order).selectinload(Order.items),
            selectinload(Case.order).selectinload(Order.fulfillments),
            selectinload(Case.evidence_items),
            selectinload(Case.investigations),
            selectinload(Case.follow_ups),
            selectinload(Case.resolutions),
            selectinload(Case.activities),
        )
    else:
        stmt = stmt.options(selectinload(Case.order))
    case = db.scalar(stmt)
    if case is None:
        raise NotFoundError(f"Case {case_id} not found.")
    return case


def list_cases(
    db: Session,
    *,
    tenant_id: UUID | None = None,
    status: str | None = None,
    exception_type: str | None = None,
    priority: str | None = None,
    assigned_to: str | None = None,
    search: str | None = None,
    date_from: datetime | None = None,
    date_to: datetime | None = None,
    page: int = 1,
    page_size: int = 20,
) -> tuple[list[CaseSummaryRead], int]:
    """List paginated tenant-scoped cases with filters."""
    stmt = select(Case).options(selectinload(Case.order))
    if tenant_id is not None:
        stmt = stmt.where(Case.tenant_id == tenant_id)

    if status:
        stmt = stmt.where(Case.status == status)
    if exception_type:
        stmt = stmt.where(Case.exception_type == exception_type)
    if priority:
        stmt = stmt.where(Case.priority == priority)
    if assigned_to:
        stmt = stmt.where(Case.assigned_to == assigned_to)
    if date_from:
        stmt = stmt.where(Case.created_at >= date_from)
    if date_to:
        stmt = stmt.where(Case.created_at <= date_to)
    if search and search.strip():
        pattern = f"%{search.strip()}%"
        stmt = stmt.outerjoin(Order, Case.order_id == Order.id).where(
            or_(
                Case.case_number.ilike(pattern),
                Case.customer_name.ilike(pattern),
                Case.customer_email.ilike(pattern),
                Order.order_number.ilike(pattern),
            )
        )

    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    rows = db.scalars(
        stmt.order_by(Case.updated_at.desc()).offset((page - 1) * page_size).limit(page_size)
    ).all()
    now = datetime.now(UTC)
    return [to_case_summary(c, now) for c in rows], int(total)


def create_case(db: Session, payload: CaseCreate, *, tenant_id: UUID | None = None) -> Case:
    """Create a new tenant-scoped case, linking order if provided and checking for open duplicates."""
    order: Order | None = None
    if payload.order_id:
        stmt = select(Order).where(Order.id == payload.order_id)
        if tenant_id is not None:
            stmt = stmt.where(Order.tenant_id == tenant_id)
        order = db.scalar(stmt)
        if order is None:
            raise NotFoundError(f"Order {payload.order_id} not found.")
    elif payload.order_number:
        stmt = select(Order).where(Order.order_number == payload.order_number.strip())
        if tenant_id is not None:
            stmt = stmt.where(Order.tenant_id == tenant_id)
        order = db.scalar(stmt)

    if order is not None:
        existing_open = db.scalar(
            select(Case).where(
                Case.order_id == order.id,
                Case.exception_type == payload.exception_type,
                Case.status.in_([s.value for s in OPEN_STATUSES]),
            )
        )
        if existing_open is not None:
            raise ConflictError(
                f"An open {payload.exception_type} case ({existing_open.case_number}) "
                f"already exists for order {order.order_number}.",
                details={"existing_case_id": str(existing_open.id)},
            )

    case_number = _generate_case_number(db, tenant_id=tenant_id)
    case = Case(
        tenant_id=tenant_id,
        case_number=case_number,
        order_id=order.id if order else None,
        customer_email=payload.customer_email or (order.customer_email if order else None),
        customer_name=payload.customer_name or (order.customer_name if order else None),
        exception_type=payload.exception_type,
        status=CaseStatus.NEW.value,
        priority=payload.priority,
        assigned_to=payload.assigned_to,
        summary=payload.summary,
        due_at=payload.due_at or (datetime.now(UTC) + timedelta(days=2)),
        version=1,
    )
    db.add(case)
    db.flush()

    record_activity(
        db,
        case_id=case.id,
        actor=payload.actor,
        action_type="case_created",
        description=f"Case {case.case_number} created ({case.exception_type}).",
        metadata={"priority": case.priority, "order_number": order.order_number if order else None},
    )
    db.commit()
    _invalidate_dashboard_cache(tenant_id)
    return get_case_or_404(db, case.id, tenant_id=tenant_id, load_relations=True)


def update_case(
    db: Session, case_id: UUID, payload: CaseUpdate, *, tenant_id: UUID | None = None
) -> Case:
    """Update non-status case fields with optimistic concurrency control."""
    case = get_case_or_404(db, case_id, tenant_id=tenant_id)
    if case.version != payload.version:
        raise ConflictError(
            "Case was modified by another operator. Reload and retry.",
            details={"expected_version": payload.version, "current_version": case.version},
        )

    changes: dict[str, object] = {}
    if payload.priority is not None and payload.priority != case.priority:
        changes["priority"] = {"from": case.priority, "to": payload.priority}
        case.priority = payload.priority
    if payload.summary is not None and payload.summary != case.summary:
        changes["summary"] = "updated"
        case.summary = payload.summary
    if payload.due_at is not None and payload.due_at != case.due_at:
        changes["due_at"] = payload.due_at.isoformat()
        case.due_at = payload.due_at

    if changes:
        case.version += 1
        case.updated_at = datetime.now(UTC)
        record_activity(
            db,
            case_id=case.id,
            actor=payload.actor,
            action_type="case_updated",
            description="Case details updated.",
            metadata=changes,
        )
        db.commit()
        _invalidate_dashboard_cache(case.tenant_id)
    return get_case_or_404(db, case.id, tenant_id=tenant_id, load_relations=True)


def transition_case(
    db: Session, case_id: UUID, payload: CaseTransitionRequest, *, tenant_id: UUID | None = None
) -> Case:
    """Execute a centralized state transition with optimistic concurrency and audit log."""
    case = get_case_or_404(db, case_id, tenant_id=tenant_id)
    if case.version != payload.version:
        raise ConflictError(
            "Case was modified by another operator. Reload and retry.",
            details={"expected_version": payload.version, "current_version": case.version},
        )

    previous_status = case.status
    target = validate_transition(previous_status, payload.target_status.value)

    now = datetime.now(UTC)
    case.status = target.value
    case.version += 1
    case.updated_at = now
    if target in CLOSED_STATUSES:
        case.closed_at = now
    elif target == CaseStatus.REOPENED:
        case.closed_at = None

    reason_suffix = f" Reason: {payload.reason}" if payload.reason else ""
    record_activity(
        db,
        case_id=case.id,
        actor=payload.actor,
        action_type="status_changed",
        description=f"Status transitioned from {previous_status} to {target.value}.{reason_suffix}",
        metadata={
            "from_status": previous_status,
            "to_status": target.value,
            "reason": payload.reason,
        },
    )
    db.commit()
    _invalidate_dashboard_cache(case.tenant_id)
    return get_case_or_404(db, case.id, tenant_id=tenant_id, load_relations=True)


def assign_case(
    db: Session, case_id: UUID, payload: CaseAssignRequest, *, tenant_id: UUID | None = None
) -> Case:
    """Assign or unassign a case."""
    case = get_case_or_404(db, case_id, tenant_id=tenant_id)
    if case.version != payload.version:
        raise ConflictError(
            "Case was modified by another operator. Reload and retry.",
            details={"expected_version": payload.version, "current_version": case.version},
        )

    previous_assignee = case.assigned_to
    case.assigned_to = payload.assigned_to.strip() if payload.assigned_to else None
    case.version += 1
    case.updated_at = datetime.now(UTC)

    record_activity(
        db,
        case_id=case.id,
        actor=payload.actor,
        action_type="case_assigned",
        description=f"Assigned case to {case.assigned_to or 'unassigned'}.",
        metadata={"from": previous_assignee, "to": case.assigned_to},
    )
    db.commit()
    _invalidate_dashboard_cache(case.tenant_id)
    return get_case_or_404(db, case.id, tenant_id=tenant_id, load_relations=True)


def add_case_note(
    db: Session, case_id: UUID, payload: CaseNoteRequest, *, tenant_id: UUID | None = None
) -> Activity:
    """Record an internal operator note in the audit timeline."""
    case = get_case_or_404(db, case_id, tenant_id=tenant_id)
    case.updated_at = datetime.now(UTC)
    entry = record_activity(
        db,
        case_id=case.id,
        actor=payload.actor,
        action_type="note_added",
        description=payload.note,
    )
    db.commit()
    db.refresh(entry)
    _invalidate_dashboard_cache(case.tenant_id)
    return entry


def add_evidence(
    db: Session, case_id: UUID, payload: EvidenceCreate, *, tenant_id: UUID | None = None
) -> Evidence:
    """Attach an immutable evidence record to a case."""
    case = get_case_or_404(db, case_id, tenant_id=tenant_id)
    evidence = Evidence(
        case_id=case.id,
        evidence_type=payload.evidence_type,
        provenance=payload.provenance,
        description=payload.description,
        source=payload.source,
        source_reference=payload.source_reference,
        file_reference=payload.file_reference,
        observed_at=payload.observed_at or datetime.now(UTC),
    )
    db.add(evidence)
    case.updated_at = datetime.now(UTC)
    record_activity(
        db,
        case_id=case.id,
        actor=payload.actor,
        action_type="evidence_added",
        description=f"Added {payload.evidence_type} evidence from {payload.source}.",
        metadata={
            "evidence_type": payload.evidence_type,
            "source": payload.source,
            "source_reference": payload.source_reference,
        },
    )
    db.commit()
    db.refresh(evidence)
    return evidence


def create_or_refresh_investigation(
    db: Session, case_id: UUID, payload: InvestigationCreate, *, tenant_id: UUID | None = None
) -> Investigation:
    """Assemble deterministic investigation context from order, fulfillment, and evidence."""
    case = get_case_or_404(db, case_id, tenant_id=tenant_id, load_relations=True)

    discrepancy_lines: list[str] = []
    missing_info_lines: list[str] = []

    if case.order:
        for item in case.order.items:
            if item.fulfilled_quantity < item.ordered_quantity:
                short_qty = item.ordered_quantity - item.fulfilled_quantity
                discrepancy_lines.append(
                    f"{item.product_name} ({item.sku}): ordered {item.ordered_quantity}, "
                    f"fulfilled {item.fulfilled_quantity} (short {short_qty})."
                )
        if not case.order.fulfillments:
            missing_info_lines.append("No fulfillment/tracking record linked to order.")
    else:
        missing_info_lines.append("No order linked to this case.")

    if not case.evidence_items:
        missing_info_lines.append("Warehouse packing/scale evidence is missing.")

    auto_summary = (
        f"Deterministic assessment for {case.case_number}"
        + (f" (Order {case.order.order_number})" if case.order else "")
        + ". Discrepancy is a factual signal and not proof of warehouse fault."
    )
    auto_findings = (
        "\n".join(discrepancy_lines)
        if discrepancy_lines
        else "No SKU quantity discrepancy detected in current order items."
    )
    auto_missing = "\n".join(missing_info_lines) if missing_info_lines else None

    investigation = Investigation(
        case_id=case.id,
        summary=payload.summary or auto_summary,
        findings=payload.findings or auto_findings,
        missing_information=payload.missing_information or auto_missing,
    )
    db.add(investigation)
    case.updated_at = datetime.now(UTC)
    record_activity(
        db,
        case_id=case.id,
        actor=payload.actor,
        action_type="investigation_recorded",
        description="Investigation summary assembled.",
    )
    db.commit()
    db.refresh(investigation)
    return investigation


def create_follow_up(
    db: Session,
    case_id: UUID,
    payload: FollowUpCreate,
    warehouse_provider: WarehouseCommunicationProvider,
    *,
    tenant_id: UUID | None = None,
) -> WarehouseFollowUp:
    """Create a warehouse follow-up using transactional outbox, then dispatch outside DB tx."""
    case = get_case_or_404(db, case_id, tenant_id=tenant_id)
    follow_up = WarehouseFollowUp(
        case_id=case.id,
        warehouse_id=payload.warehouse_id,
        recipient=payload.recipient,
        message=payload.message,
        status="draft",
        due_at=payload.due_at or (datetime.now(UTC) + timedelta(hours=24)),
    )
    db.add(follow_up)
    db.flush()

    outbox_id: UUID | None = None
    if payload.send_immediately:
        outbox = enqueue_outbox_event(
            db,
            tenant_id=case.tenant_id,
            aggregate_type="warehouse_follow_up",
            aggregate_id=str(follow_up.id),
            event_type="dispatch_follow_up",
            idempotency_key=f"follow_up:{follow_up.id}",
            payload={
                "case_number": case.case_number,
                "warehouse_id": payload.warehouse_id,
                "recipient": payload.recipient,
                "message": payload.message,
            },
        )
        db.flush()
        outbox_id = outbox.id
    else:
        record_activity(
            db,
            case_id=case.id,
            actor=payload.actor,
            action_type="follow_up_drafted",
            description=f"Warehouse follow-up drafted for {payload.warehouse_id}.",
            metadata={"follow_up_id": str(follow_up.id)},
        )

    case.updated_at = datetime.now(UTC)
    db.commit()

    if outbox_id is not None:
        follow_up = dispatch_warehouse_follow_up_outbox(
            db,
            outbox_id=outbox_id,
            follow_up_id=follow_up.id,
            warehouse_provider=warehouse_provider,
        )
        record_activity(
            db,
            case_id=case.id,
            actor=payload.actor,
            action_type="follow_up_sent" if follow_up.status == "waiting_for_response" else "follow_up_failed",
            description=(
                f"Warehouse follow-up sent to {payload.warehouse_id}."
                if follow_up.status == "waiting_for_response"
                else f"Warehouse follow-up dispatch failed: {follow_up.error_message}"
            ),
            metadata={
                "follow_up_id": str(follow_up.id),
                "external_reference": follow_up.external_reference,
                "error": follow_up.error_message,
            },
        )
        db.commit()
        db.refresh(follow_up)

    _invalidate_dashboard_cache(case.tenant_id)
    return follow_up


def record_follow_up_response(
    db: Session,
    case_id: UUID,
    follow_up_id: UUID,
    payload: FollowUpResponseCreate,
    *,
    tenant_id: UUID | None = None,
) -> WarehouseFollowUp:
    """Record a warehouse response and optionally attach evidence."""
    case = get_case_or_404(db, case_id, tenant_id=tenant_id)
    follow_up = db.scalar(
        select(WarehouseFollowUp).where(
            WarehouseFollowUp.id == follow_up_id, WarehouseFollowUp.case_id == case.id
        )
    )
    if follow_up is None:
        raise NotFoundError(f"Follow-up {follow_up_id} not found for case {case_id}.")

    now = datetime.now(UTC)
    follow_up.response = payload.response
    follow_up.responded_at = now
    follow_up.status = "resolved" if payload.mark_resolved else "response_received"
    follow_up.updated_at = now

    if payload.evidence_description:
        db.add(
            Evidence(
                case_id=case.id,
                evidence_type="warehouse_response",
                description=payload.evidence_description,
                source="warehouse",
                source_reference=follow_up.external_reference or str(follow_up.id),
                observed_at=now,
            )
        )

    record_activity(
        db,
        case_id=case.id,
        actor=payload.actor,
        action_type="follow_up_response_recorded",
        description=f"Warehouse response recorded for {follow_up.warehouse_id}.",
        metadata={"follow_up_id": str(follow_up.id), "status": follow_up.status},
    )
    case.updated_at = now
    db.commit()
    db.refresh(follow_up)
    return follow_up


def create_resolution(
    db: Session, case_id: UUID, payload: ResolutionCreate, *, tenant_id: UUID | None = None
) -> Resolution:
    """Propose a resolution; customer-impacting actions require human approval."""
    case = get_case_or_404(db, case_id, tenant_id=tenant_id)
    resolution = Resolution(
        case_id=case.id,
        resolution_type=payload.resolution_type,
        recommendation=payload.recommendation,
        customer_message_draft=payload.customer_message_draft,
        approval_status="pending",
        execution_status="pending",
    )
    db.add(resolution)
    case.updated_at = datetime.now(UTC)
    record_activity(
        db,
        case_id=case.id,
        actor=payload.actor,
        action_type="resolution_proposed",
        description=f"Proposed resolution: {payload.resolution_type}.",
        metadata={"resolution_type": payload.resolution_type},
    )
    db.commit()
    db.refresh(resolution)
    return resolution


def approve_resolution(
    db: Session,
    case_id: UUID,
    resolution_id: UUID,
    payload: ResolutionApproveRequest,
    *,
    tenant_id: UUID | None = None,
    auth_ctx: AuthContext | None = None,
) -> Resolution:
    """Approve or reject a proposed resolution atomically (row-locked against double approval)."""
    if auth_ctx is not None:
        require_resolution_approval_permission(auth_ctx)

    case = get_case_or_404(db, case_id, tenant_id=tenant_id)
    resolution = db.scalar(
        select(Resolution)
        .where(Resolution.id == resolution_id, Resolution.case_id == case.id)
        .with_for_update()
    )
    if resolution is None:
        raise NotFoundError(f"Resolution {resolution_id} not found for case {case_id}.")
    if resolution.approval_status != "pending":
        raise ValidationDomainError(
            f"Resolution is already '{resolution.approval_status}' and cannot be re-approved."
        )

    now = datetime.now(UTC)
    actor = auth_ctx.email if auth_ctx else resolve_actor(payload.actor)
    resolution.approval_status = "approved" if payload.approved else "rejected"
    resolution.approved_by = actor
    resolution.approved_at = now
    resolution.updated_at = now

    record_activity(
        db,
        case_id=case.id,
        actor=actor,
        action_type="resolution_approved" if payload.approved else "resolution_rejected",
        description=(
            f"Resolution {resolution.resolution_type} "
            f"{'approved' if payload.approved else 'rejected'}."
        ),
        metadata={"resolution_id": str(resolution.id), "notes": payload.notes},
    )
    case.updated_at = now
    db.commit()
    db.refresh(resolution)
    return resolution


def verify_resolution(
    db: Session,
    case_id: UUID,
    resolution_id: UUID,
    payload: ResolutionVerifyRequest,
    *,
    tenant_id: UUID | None = None,
) -> Resolution:
    """Verify execution of an approved resolution and optionally close the case."""
    case = get_case_or_404(db, case_id, tenant_id=tenant_id)
    resolution = db.scalar(
        select(Resolution).where(Resolution.id == resolution_id, Resolution.case_id == case.id)
    )
    if resolution is None:
        raise NotFoundError(f"Resolution {resolution_id} not found for case {case_id}.")
    if resolution.approval_status != "approved":
        raise ValidationDomainError(
            "Cannot verify a resolution before it has been explicitly approved."
        )

    now = datetime.now(UTC)
    actor = resolve_actor(payload.actor)
    resolution.execution_status = "executed"
    resolution.executed_at = now
    resolution.verification_notes = payload.verification_notes
    resolution.verified_by = actor
    resolution.verified_at = now
    resolution.updated_at = now

    record_activity(
        db,
        case_id=case.id,
        actor=actor,
        action_type="resolution_verified",
        description=f"Resolution verified: {payload.verification_notes}",
        metadata={"resolution_id": str(resolution.id)},
    )

    if payload.close_case and case.status != CaseStatus.VERIFIED_CLOSED.value:
        previous_status = case.status
        validate_transition(previous_status, CaseStatus.VERIFIED_CLOSED.value)
        case.status = CaseStatus.VERIFIED_CLOSED.value
        case.closed_at = now
        case.version += 1
        record_activity(
            db,
            case_id=case.id,
            actor=actor,
            action_type="status_changed",
            description=f"Status transitioned from {previous_status} to verified_closed.",
            metadata={"from_status": previous_status, "to_status": "verified_closed"},
        )

    case.updated_at = now
    db.commit()
    db.refresh(resolution)
    _invalidate_dashboard_cache(case.tenant_id)
    return resolution


def get_dashboard_metrics(db: Session, *, tenant_id: UUID | None = None) -> DashboardRead:
    """Compute operational dashboard KPIs using Redis cache-aside with PostgreSQL truth."""
    cache_key = f"dashboard:{tenant_id}" if tenant_id else "dashboard:global"
    cached = cache_backend.get(cache_key)
    if isinstance(cached, dict):
        return DashboardRead.model_validate(cached)

    now = datetime.now(UTC)
    month_start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    open_status_values = [s.value for s in OPEN_STATUSES]

    stmt = select(Case).options(selectinload(Case.order))
    if tenant_id is not None:
        stmt = stmt.where(Case.tenant_id == tenant_id)
    all_cases = db.scalars(stmt).all()

    total_open = sum(1 for c in all_cases if c.status in open_status_values)
    new_cases = sum(1 for c in all_cases if c.status == CaseStatus.NEW.value)
    waiting_wh = sum(1 for c in all_cases if c.status == CaseStatus.WAITING_FOR_WAREHOUSE.value)
    overdue_cases = sum(1 for c in all_cases if _is_overdue(c, now))
    resolved_month = sum(
        1
        for c in all_cases
        if c.status == CaseStatus.VERIFIED_CLOSED.value
        and c.closed_at is not None
        and c.closed_at >= month_start
    )

    durations_hours = [
        (c.closed_at - c.created_at).total_seconds() / 3600.0
        for c in all_cases
        if c.closed_at is not None
    ]
    median_hours = round(float(median(durations_hours)), 1) if durations_hours else None

    counts_by_status: dict[str, int] = {}
    for c in all_cases:
        counts_by_status[c.status] = counts_by_status.get(c.status, 0) + 1
    breakdown = [
        StatusCount(status=k, count=v)
        for k, v in sorted(counts_by_status.items(), key=lambda x: x[0])
    ]

    attention = [
        to_case_summary(c, now)
        for c in sorted(
            [c for c in all_cases if c.status in open_status_values],
            key=lambda c: (not _is_overdue(c, now), c.priority != "urgent", c.updated_at),
        )[:6]
    ]

    act_stmt = select(Activity).join(Case, Activity.case_id == Case.id)
    if tenant_id is not None:
        act_stmt = act_stmt.where(Case.tenant_id == tenant_id)
    recent_acts = db.scalars(act_stmt.order_by(Activity.created_at.desc()).limit(10)).all()

    result = DashboardRead(
        total_open_cases=total_open,
        new_cases=new_cases,
        waiting_for_warehouse=waiting_wh,
        overdue_cases=overdue_cases,
        resolved_this_month=resolved_month,
        median_resolution_hours=median_hours,
        status_breakdown=breakdown,
        attention_cases=attention,
        recent_activity=[ActivityRead.model_validate(a) for a in recent_acts],
    )
    cache_backend.set(cache_key, result.model_dump(mode="json"), ttl=30)
    return result
