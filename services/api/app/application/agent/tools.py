"""Typed, tenant-scoped, read-and-draft-only tools for the Fulfillment Investigation Agent."""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from uuid import UUID

from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.application.services.audit_service import record_activity
from app.core.security import redact_pii
from app.domain.fulfillment.shipment_service import assess_order_fulfillment_discrepancy
from app.infrastructure.database.models import (
    Case,
    Investigation,
    Order,
    Package,
    RetrievalCandidate,
    RetrievalRun,
    WarehouseFollowUp,
)


@dataclass(frozen=True)
class ToolContext:
    """Server-enforced tenant and case boundary for all agent tools."""

    db: Session
    tenant_id: UUID
    case_id: UUID
    actor: str


class EmptyToolInput(BaseModel):
    """Input for tools operating on the current case."""


class ValidateEvidenceInput(BaseModel):
    evidence_ids: list[str] = Field(default_factory=list, max_length=30)


class CreateNoteInput(BaseModel):
    note: str = Field(..., min_length=3, max_length=1500)


class CreateFollowUpDraftInput(BaseModel):
    warehouse_id: str = Field(..., min_length=1, max_length=128)
    message: str = Field(..., min_length=5, max_length=2000)


class RequestHumanReviewInput(BaseModel):
    reason: str = Field(..., min_length=3, max_length=1000)
    recommended_action: str = Field(..., min_length=2, max_length=64)


class SearchEvidenceInput(BaseModel):
    query: str = Field(..., min_length=2, max_length=500)
    top_k: int = Field(default=5, ge=1, le=20)


def _get_scoped_case(ctx: ToolContext) -> Case:
    case = ctx.db.scalar(
        select(Case)
        .options(
            selectinload(Case.order).selectinload(Order.items),
            selectinload(Case.order).selectinload(Order.fulfillments),
            selectinload(Case.evidence_items),
            selectinload(Case.follow_ups),
        )
        .where(Case.id == ctx.case_id, Case.tenant_id == ctx.tenant_id)
    )
    if case is None:
        raise ValueError(f"Case {ctx.case_id} not found in tenant {ctx.tenant_id}.")
    return case


def tool_get_order(ctx: ToolContext, _args: EmptyToolInput) -> dict[str, object]:
    case = _get_scoped_case(ctx)
    if not case.order:
        return {"found": False, "order": None}
    o = case.order
    return {
        "found": True,
        "order": {
            "order_number": o.order_number,
            "ordered_at": o.ordered_at.isoformat(),
            "currency": o.currency,
            "order_total": str(o.order_total),
            "source": o.source,
        },
    }


def tool_get_order_items(ctx: ToolContext, _args: EmptyToolInput) -> dict[str, object]:
    case = _get_scoped_case(ctx)
    if not case.order:
        return {"items": []}
    return {
        "items": [
            {
                "sku": item.sku,
                "product_name": item.product_name,
                "ordered_quantity": item.ordered_quantity,
                "fulfilled_quantity": item.fulfilled_quantity,
            }
            for item in case.order.items
        ]
    }


def tool_get_fulfillments(ctx: ToolContext, _args: EmptyToolInput) -> dict[str, object]:
    case = _get_scoped_case(ctx)
    if not case.order:
        return {"fulfillments": []}
    return {
        "fulfillments": [
            {
                "external_id": f.external_id,
                "warehouse_id": f.warehouse_id,
                "tracking_number": f.tracking_number,
                "carrier": f.carrier,
                "shipped_at": f.shipped_at.isoformat() if f.shipped_at else None,
                "status": f.status,
            }
            for f in case.order.fulfillments
        ]
    }


def tool_get_packages(ctx: ToolContext, _args: EmptyToolInput) -> dict[str, object]:
    case = _get_scoped_case(ctx)
    if not case.order:
        return {"packages": []}
    ful_ids = [f.id for f in case.order.fulfillments]
    if not ful_ids:
        return {"packages": []}
    pkgs = ctx.db.scalars(select(Package).where(Package.fulfillment_id.in_(ful_ids))).all()
    return {
        "packages": [
            {
                "id": str(p.id),
                "tracking_number": p.tracking_number,
                "carrier": p.carrier,
                "status": p.status,
                "last_event_at": p.last_event_at.isoformat() if p.last_event_at else None,
            }
            for p in pkgs
        ]
    }


def tool_get_tracking_events(ctx: ToolContext, _args: EmptyToolInput) -> dict[str, object]:
    case = _get_scoped_case(ctx)
    if not case.order:
        return {"events": []}
    ful_ids = [f.id for f in case.order.fulfillments]
    if not ful_ids:
        return {"events": []}
    pkgs = ctx.db.scalars(
        select(Package).options(selectinload(Package.events)).where(Package.fulfillment_id.in_(ful_ids))
    ).all()
    events = []
    for p in pkgs:
        for ev in p.events:
            events.append(
                {
                    "tracking_number": ev.tracking_number,
                    "source": ev.source,
                    "normalized_status": ev.normalized_status,
                    "event_time": ev.event_time.isoformat(),
                }
            )
    return {"events": events}


def tool_get_customer_complaints(ctx: ToolContext, _args: EmptyToolInput) -> dict[str, object]:
    case = _get_scoped_case(ctx)
    support_evidence = [
        {
            "evidence_id": str(e.id),
            "provenance": e.provenance,
            "description": redact_pii(e.description),
            "observed_at": e.observed_at.isoformat(),
        }
        for e in case.evidence_items
        if e.provenance == "customer_reported" or "ticket" in e.evidence_type
    ]
    return {"case_summary": redact_pii(case.summary), "complaints": support_evidence}


def tool_get_warehouse_evidence(ctx: ToolContext, _args: EmptyToolInput) -> dict[str, object]:
    case = _get_scoped_case(ctx)
    return {
        "evidence": [
            {
                "evidence_id": str(e.id),
                "evidence_type": e.evidence_type,
                "provenance": e.provenance,
                "source": e.source,
                "description": redact_pii(e.description),
            }
            for e in case.evidence_items
        ],
        "follow_ups": [
            {
                "id": str(fu.id),
                "warehouse_id": fu.warehouse_id,
                "status": fu.status,
                "response": redact_pii(fu.response) if fu.response else None,
                "responded_at": fu.responded_at.isoformat() if fu.responded_at else None,
            }
            for fu in case.follow_ups
        ],
    }


def tool_find_related_cases(ctx: ToolContext, _args: EmptyToolInput) -> dict[str, object]:
    case = _get_scoped_case(ctx)
    if not case.order_id:
        return {"related_cases": []}
    others = ctx.db.scalars(
        select(Case).where(
            Case.tenant_id == ctx.tenant_id,
            Case.order_id == case.order_id,
            Case.id != case.id,
        )
    ).all()
    return {
        "related_cases": [
            {"case_number": c.case_number, "status": c.status, "exception_type": c.exception_type}
            for c in others
        ]
    }


def tool_compare_fulfillment_quantities(
    ctx: ToolContext, _args: EmptyToolInput
) -> dict[str, object]:
    case = _get_scoped_case(ctx)
    if not case.order:
        return {"order_linked": False}
    for f in case.order.fulfillments:
        ctx.db.refresh(f, ["line_items"])
    assessment = assess_order_fulfillment_discrepancy(case.order)
    return {
        "order_linked": True,
        "is_split_shipment": assessment.is_split_shipment,
        "is_legitimate_partial": assessment.is_legitimate_partial,
        "has_unaccounted_shortage": assessment.has_unaccounted_shortage,
        "short_skus": assessment.short_skus,
        "over_fulfilled_skus": assessment.over_fulfilled_skus,
    }


def tool_validate_evidence_references(
    ctx: ToolContext, args: ValidateEvidenceInput
) -> dict[str, object]:
    case = _get_scoped_case(ctx)
    valid_ids = {str(e.id) for e in case.evidence_items}
    valid = [eid for eid in args.evidence_ids if eid in valid_ids]
    invalid = [eid for eid in args.evidence_ids if eid not in valid_ids]
    return {"valid_ids": valid, "invalid_ids": invalid, "all_valid": len(invalid) == 0}


def tool_evaluate_tracking_freshness(ctx: ToolContext, _args: EmptyToolInput) -> dict[str, object]:
    case = _get_scoped_case(ctx)
    if not case.order or not case.order.fulfillments:
        return {"has_tracking": False, "stale": False}
    now = datetime.now(UTC)
    stale = False
    for f in case.order.fulfillments:
        if f.shipped_at and f.status != "delivered" and (now - f.shipped_at) > timedelta(days=5):
            stale = True
    return {"has_tracking": True, "stale": stale}


def tool_create_investigation_note(ctx: ToolContext, args: CreateNoteInput) -> dict[str, object]:
    case = _get_scoped_case(ctx)
    inv = Investigation(
        case_id=case.id,
        summary="Agent investigation note",
        findings=args.note,
        ai_assisted=True,
    )
    ctx.db.add(inv)
    record_activity(
        ctx.db,
        case_id=case.id,
        actor=f"agent:{ctx.actor}",
        action_type="agent_investigation_note",
        description=args.note,
        metadata={"ai_assisted": True},
    )
    ctx.db.flush()
    return {"recorded": True, "investigation_id": str(inv.id)}


def tool_create_followup_draft(
    ctx: ToolContext, args: CreateFollowUpDraftInput
) -> dict[str, object]:
    case = _get_scoped_case(ctx)
    existing = ctx.db.scalar(
        select(WarehouseFollowUp).where(
            WarehouseFollowUp.case_id == case.id,
            WarehouseFollowUp.warehouse_id == args.warehouse_id,
            WarehouseFollowUp.status.in_(["draft", "sent", "waiting_for_response"]),
        )
    )
    if existing is not None:
        return {
            "draft_created": False,
            "reused_existing": True,
            "follow_up_id": str(existing.id),
            "requires_human_approval": True,
        }
    fu = WarehouseFollowUp(
        case_id=case.id,
        warehouse_id=args.warehouse_id,
        message=args.message,
        status="draft",
    )
    ctx.db.add(fu)
    record_activity(
        ctx.db,
        case_id=case.id,
        actor=f"agent:{ctx.actor}",
        action_type="agent_followup_drafted",
        description=f"Agent drafted warehouse follow-up for {args.warehouse_id} (awaiting approval).",
        metadata={"warehouse_id": args.warehouse_id},
    )
    ctx.db.flush()
    return {
        "draft_created": True,
        "follow_up_id": str(fu.id),
        "requires_human_approval": True,
    }


def tool_request_human_review(
    ctx: ToolContext, args: RequestHumanReviewInput
) -> dict[str, object]:
    case = _get_scoped_case(ctx)
    record_activity(
        ctx.db,
        case_id=case.id,
        actor=f"agent:{ctx.actor}",
        action_type="agent_requested_human_review",
        description=f"Agent requested human review ({args.recommended_action}): {args.reason}",
        metadata={"recommended_action": args.recommended_action},
    )
    ctx.db.flush()
    return {"human_review_requested": True, "recommended_action": args.recommended_action}


def tool_search_evidence(ctx: ToolContext, args: SearchEvidenceInput) -> dict[str, object]:
    import time

    from app.infrastructure.retrieval.hybrid_retriever import hybrid_retriever

    t0 = time.monotonic()
    chunks = hybrid_retriever.search(
        ctx.db,
        tenant_id=ctx.tenant_id,
        case_id=ctx.case_id,
        query=args.query,
        top_k=args.top_k,
    )
    dur_ms = int((time.monotonic() - t0) * 1000)
    ret_run = RetrievalRun(
        tenant_id=ctx.tenant_id,
        case_id=ctx.case_id,
        query=args.query,
        normalized_query=args.query.strip().lower(),
        lexical_retriever="postgres_fts_ts_rank_cd",
        embedding_model="deterministic_hash_384",
        lexical_candidates_count=len(chunks),
        vector_candidates_count=len(chunks),
        final_context_count=len(chunks),
        latency_ms=dur_ms,
    )
    ctx.db.add(ret_run)
    ctx.db.flush()
    for idx, c in enumerate(chunks, start=1):
        ctx.db.add(
            RetrievalCandidate(
                retrieval_run_id=ret_run.id,
                source_type=c.source_type,
                source_id=c.source_record_id,
                title=f"{c.source_type}:{c.source_record_id}",
                lexical_rank=idx if "fts" in c.retrieval_method or "hybrid" in c.retrieval_method else None,
                vector_rank=idx if "vector" in c.retrieval_method or "hybrid" in c.retrieval_method else None,
                rrf_score=float(c.score),
                final_rank=idx,
                selected=True,
            )
        )
    ctx.db.flush()
    return {
        "retrieval_run_id": str(ret_run.id),
        "lexical_retriever": "postgres_fts_ts_rank_cd",
        "results": [
            {
                "document_id": str(c.document_id),
                "source_type": c.source_type,
                "source_record_id": c.source_record_id,
                "provenance": c.provenance,
                "content": redact_pii(c.content),
                "retrieval_method": c.retrieval_method,
                "score": c.score,
            }
            for c in chunks
        ]
    }


@dataclass(frozen=True)
class ToolSpec:
    name: str
    description: str
    input_model: type[BaseModel]
    handler: Callable[[ToolContext, BaseModel], dict[str, object]]
    permission_level: str = "read"
    timeout_seconds: float = 10.0
    idempotent: bool = True


TOOL_REGISTRY: dict[str, ToolSpec] = {
    "get_order": ToolSpec(
        "get_order", "Read order header", EmptyToolInput, tool_get_order, permission_level="read"  # type: ignore[arg-type]
    ),
    "get_order_items": ToolSpec(
        "get_order_items", "Read ordered SKUs", EmptyToolInput, tool_get_order_items, permission_level="read"  # type: ignore[arg-type]
    ),
    "get_fulfillments": ToolSpec(
        "get_fulfillments", "Read 3PL fulfillments", EmptyToolInput, tool_get_fulfillments, permission_level="read"  # type: ignore[arg-type]
    ),
    "get_packages": ToolSpec(
        "get_packages", "Read physical packages", EmptyToolInput, tool_get_packages, permission_level="read"  # type: ignore[arg-type]
    ),
    "get_tracking_events": ToolSpec(
        "get_tracking_events", "Read tracking events", EmptyToolInput, tool_get_tracking_events, permission_level="read"  # type: ignore[arg-type]
    ),
    "get_customer_complaints": ToolSpec(
        "get_customer_complaints",
        "Read complaints",
        EmptyToolInput,
        tool_get_customer_complaints,  # type: ignore[arg-type]
        permission_level="read",
    ),
    "get_warehouse_evidence": ToolSpec(
        "get_warehouse_evidence",
        "Read warehouse evidence",
        EmptyToolInput,
        tool_get_warehouse_evidence,  # type: ignore[arg-type]
        permission_level="read",
    ),
    "find_related_cases": ToolSpec(
        "find_related_cases", "Find related cases", EmptyToolInput, tool_find_related_cases, permission_level="read"  # type: ignore[arg-type]
    ),
    "compare_fulfillment_quantities": ToolSpec(
        "compare_fulfillment_quantities",
        "Compare ordered vs allocated quantities",
        EmptyToolInput,
        tool_compare_fulfillment_quantities,  # type: ignore[arg-type]
        permission_level="calc",
    ),
    "validate_evidence_references": ToolSpec(
        "validate_evidence_references",
        "Verify evidence IDs exist",
        ValidateEvidenceInput,
        tool_validate_evidence_references,  # type: ignore[arg-type]
        permission_level="calc",
    ),
    "evaluate_tracking_freshness": ToolSpec(
        "evaluate_tracking_freshness",
        "Check if tracking is stale",
        EmptyToolInput,
        tool_evaluate_tracking_freshness,  # type: ignore[arg-type]
        permission_level="calc",
    ),
    "create_investigation_note": ToolSpec(
        "create_investigation_note",
        "Record grounded investigation note",
        CreateNoteInput,
        tool_create_investigation_note,  # type: ignore[arg-type]
        permission_level="restricted_write",
        idempotent=False,
    ),
    "create_followup_draft": ToolSpec(
        "create_followup_draft",
        "Draft warehouse follow-up (never dispatches)",
        CreateFollowUpDraftInput,
        tool_create_followup_draft,  # type: ignore[arg-type]
        permission_level="draft_only",
        idempotent=True,
    ),
    "request_human_review": ToolSpec(
        "request_human_review",
        "Pause for human operator review",
        RequestHumanReviewInput,
        tool_request_human_review,  # type: ignore[arg-type]
        permission_level="workflow",
        idempotent=True,
    ),
    "search_evidence": ToolSpec(
        "search_evidence",
        "Hybrid lexical+vector search over case evidence",
        SearchEvidenceInput,
        tool_search_evidence,  # type: ignore[arg-type]
        permission_level="read",
    ),
}


def get_tool_catalog() -> list[dict[str, object]]:
    """Return structured metadata and Pydantic input schemas for all permitted agent tools."""
    return [
        {
            "name": spec.name,
            "description": spec.description,
            "permission_level": spec.permission_level,
            "timeout_seconds": spec.timeout_seconds,
            "idempotent": spec.idempotent,
            "input_schema": spec.input_model.model_json_schema(),
        }
        for spec in TOOL_REGISTRY.values()
    ]
