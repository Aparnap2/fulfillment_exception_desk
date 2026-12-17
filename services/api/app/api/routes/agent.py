"""API routes for the constrained LangGraph Fulfillment Investigation Agent."""

import asyncio
import json
from collections.abc import AsyncGenerator
from datetime import datetime
from decimal import Decimal
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Query, status
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.api.dependencies import get_auth_context
from app.application.agent.events import list_agent_events
from app.application.agent.investigator import (
    cancel_agent_investigation,
    resume_agent_investigation,
    start_agent_investigation,
)
from app.application.agent.tools import get_tool_catalog
from app.application.services.auth_service import AuthContext
from app.core.config import get_settings
from app.infrastructure.cache.rate_limiter import rate_limiter
from app.infrastructure.database.models import (
    ActionApproval,
    AgentRun,
    BusinessTransaction,
    Case,
    InvestigationFinding,
    LLMTelemetry,
    RetrievalRun,
    TraceSpan,
)
from app.infrastructure.database.session import get_db
from app.schemas.common import APIModel

router = APIRouter(prefix="/api/v1/cases/{case_id}/agent", tags=["agent"])
global_router = APIRouter(prefix="/api/v1/agent", tags=["agent"])


class AgentStepRead(APIModel):
    id: UUID
    step_number: int
    decision_category: str
    tool_name: str | None
    tool_input_json: dict[str, object]
    result_summary: str | None
    duration_ms: int
    outcome: str
    error_category: str | None
    created_at: datetime


class AgentRunRead(APIModel):
    id: UUID
    case_id: UUID
    goal: str
    status: str
    result_json: dict[str, object] | None
    iteration_count: int
    tool_call_count: int
    max_iterations: int
    max_tool_calls: int
    model_provider: str | None
    model_name: str | None
    execution_mode: str
    prompt_version: str = "v1.5"
    fallback_reason: str | None = None
    stopping_reason: str | None = None
    checkpoint_version: int = 1
    current_hypothesis: str | None = None
    current_plan_json: list[str] = []
    next_intended_action: str | None = None
    prompt_tokens: int
    completion_tokens: int
    estimated_cost_usd: Decimal
    failure_reason: str | None
    started_at: datetime | None
    completed_at: datetime | None
    created_at: datetime
    steps: list[AgentStepRead] = []


class AgentEventRead(APIModel):
    id: UUID
    case_id: UUID
    agent_run_id: UUID
    sequence_number: int
    event_type: str
    correlation_id: UUID | None
    payload_json: dict[str, object]
    occurred_at: datetime


class StartAgentRunRequest(BaseModel):
    goal: str = Field(
        default="Investigate why the customer reports a missing item and determine the next operational step.",
        min_length=5,
        max_length=1000,
    )
    max_iterations: int = Field(default=8, ge=1, le=20)
    max_tool_calls: int = Field(default=12, ge=1, le=30)


class ResumeAgentRunRequest(BaseModel):
    event_note: str | None = Field(default=None, max_length=1000)


@router.get("/runs", response_model=list[AgentRunRead])
def list_agent_runs(
    case_id: UUID,
    ctx: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> list[AgentRunRead]:
    runs = db.scalars(
        select(AgentRun)
        .options(selectinload(AgentRun.steps))
        .where(AgentRun.case_id == case_id, AgentRun.tenant_id == ctx.tenant_id)
        .order_by(AgentRun.created_at.desc())
    ).all()
    return [AgentRunRead.model_validate(r) for r in runs]


@router.post("/run", response_model=AgentRunRead, status_code=status.HTTP_201_CREATED)
def start_run(
    case_id: UUID,
    payload: StartAgentRunRequest,
    ctx: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> AgentRunRead:
    settings = get_settings()
    rate_limiter.check(
        scope="agent_run",
        identifier=f"{ctx.tenant_id}:{ctx.user_id}",
        limit=settings.llm_rate_limit_per_min,
        window_seconds=60,
    )
    run = start_agent_investigation(
        db,
        tenant_id=ctx.tenant_id,
        case_id=case_id,
        actor=ctx.email,
        goal=payload.goal,
        max_iterations=payload.max_iterations,
        max_tool_calls=payload.max_tool_calls,
    )
    return AgentRunRead.model_validate(run)


@router.post("/runs/{run_id}/resume", response_model=AgentRunRead)
def resume_run(
    case_id: UUID,
    run_id: UUID,
    payload: ResumeAgentRunRequest,
    ctx: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> AgentRunRead:
    run = resume_agent_investigation(
        db,
        run_id=run_id,
        tenant_id=ctx.tenant_id,
        case_id=case_id,
        actor=ctx.email,
        event_note=payload.event_note,
        human_assisted=bool(payload.event_note),
    )
    return AgentRunRead.model_validate(run)


@router.post("/runs/{run_id}/cancel", response_model=AgentRunRead)
def cancel_run(
    case_id: UUID,
    run_id: UUID,
    ctx: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> AgentRunRead:
    run = cancel_agent_investigation(
        db, run_id=run_id, tenant_id=ctx.tenant_id, case_id=case_id
    )
    return AgentRunRead.model_validate(run)


@router.get("/events", response_model=list[AgentEventRead])
def list_events(
    case_id: UUID,
    after_seq: int = Query(default=0, ge=0),
    ctx: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> list[AgentEventRead]:
    """List persisted agent execution events for a case after a sequence cursor."""
    events = list_agent_events(db, tenant_id=ctx.tenant_id, case_id=case_id, after_seq=after_seq)
    return [AgentEventRead.model_validate(e) for e in events]


@router.get("/explorer")
def get_investigation_explorer(
    case_id: UUID,
    ctx: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> dict[str, object]:
    """Return all 5 connected Investigation Explorer views from persisted PostgreSQL records."""
    runs = list(
        db.scalars(
            select(AgentRun)
            .options(selectinload(AgentRun.steps))
            .where(AgentRun.case_id == case_id, AgentRun.tenant_id == ctx.tenant_id)
            .order_by(AgentRun.created_at.desc())
        ).all()
    )
    events = list_agent_events(db, tenant_id=ctx.tenant_id, case_id=case_id)
    ret_runs = list(
        db.scalars(
            select(RetrievalRun)
            .options(selectinload(RetrievalRun.candidates))
            .where(RetrievalRun.case_id == case_id, RetrievalRun.tenant_id == ctx.tenant_id)
            .order_by(RetrievalRun.created_at.desc())
            .limit(20)
        ).all()
    )
    findings = list(
        db.scalars(
            select(InvestigationFinding)
            .options(selectinload(InvestigationFinding.citations))
            .where(
                InvestigationFinding.case_id == case_id,
                InvestigationFinding.tenant_id == ctx.tenant_id,
            )
            .order_by(InvestigationFinding.created_at.desc())
            .limit(30)
        ).all()
    )
    spans = list(
        db.scalars(
            select(TraceSpan)
            .where(TraceSpan.case_id == case_id, TraceSpan.tenant_id == ctx.tenant_id)
            .order_by(TraceSpan.started_at.asc())
            .limit(100)
        ).all()
    )
    txns = list(
        db.scalars(
            select(BusinessTransaction)
            .where(
                BusinessTransaction.case_id == case_id,
                BusinessTransaction.tenant_id == ctx.tenant_id,
            )
            .order_by(BusinessTransaction.created_at.desc())
            .limit(50)
        ).all()
    )
    llm_calls = list(
        db.scalars(
            select(LLMTelemetry)
            .where(LLMTelemetry.tenant_id == ctx.tenant_id)
            .order_by(LLMTelemetry.created_at.desc())
            .limit(20)
        ).all()
    )

    return {
        "runs": [AgentRunRead.model_validate(r).model_dump(mode="json") for r in runs],
        "events": [AgentEventRead.model_validate(e).model_dump(mode="json") for e in events],
        "retrieval_runs": [
            {
                "id": str(rr.id),
                "query": rr.query,
                "normalized_query": rr.normalized_query,
                "lexical_retriever": rr.lexical_retriever,
                "embedding_model": rr.embedding_model,
                "lexical_candidates_count": rr.lexical_candidates_count,
                "vector_candidates_count": rr.vector_candidates_count,
                "final_context_count": rr.final_context_count,
                "latency_ms": rr.latency_ms,
                "created_at": rr.created_at.isoformat(),
                "candidates": [
                    {
                        "id": str(c.id),
                        "source_type": c.source_type,
                        "source_id": c.source_id,
                        "title": c.title,
                        "lexical_rank": c.lexical_rank,
                        "vector_rank": c.vector_rank,
                        "rrf_score": float(c.rrf_score),
                        "final_rank": c.final_rank,
                        "selected": c.selected,
                    }
                    for c in sorted(rr.candidates, key=lambda x: x.final_rank)
                ],
            }
            for rr in ret_runs
        ],
        "findings": [
            {
                "id": str(f.id),
                "finding_type": f.finding_type,
                "statement": f.statement,
                "verification_status": f.verification_status,
                "provenance": f.provenance,
                "created_at": f.created_at.isoformat(),
                "citations": [
                    {
                        "id": str(cit.id),
                        "evidence_id": str(cit.evidence_id) if cit.evidence_id else None,
                        "source_type": cit.source_type,
                        "source_id": cit.source_id,
                        "field": cit.field,
                        "value_snapshot": cit.value_snapshot,
                        "provenance": cit.provenance,
                        "verification_status": cit.verification_status,
                        "retrieval_path": cit.retrieval_path,
                    }
                    for cit in f.citations
                ],
            }
            for f in findings
        ],
        "trace_spans": [
            {
                "id": str(s.id),
                "trace_id": s.trace_id,
                "span_id": s.span_id,
                "parent_span_id": s.parent_span_id,
                "operation_name": s.operation_name,
                "duration_ms": s.duration_ms,
                "status": s.status,
                "attributes_json": s.attributes_json,
                "started_at": s.started_at.isoformat(),
            }
            for s in spans
        ],
        "business_transactions": [
            {
                "id": str(t.id),
                "operation": t.operation,
                "entity_type": t.entity_type,
                "entity_id": t.entity_id,
                "actor_type": t.actor_type,
                "status": t.status,
                "trace_id": t.trace_id,
                "created_at": t.created_at.isoformat(),
            }
            for t in txns
        ],
        "llm_calls": [
            {
                "id": str(lc.id),
                "operation": lc.operation,
                "provider": lc.provider,
                "model": lc.model,
                "outcome": lc.outcome,
                "latency_ms": lc.latency_ms,
                "prompt_tokens": lc.prompt_tokens,
                "completion_tokens": lc.completion_tokens,
                "estimated_cost_usd": str(lc.estimated_cost_usd),
                "failure_category": lc.failure_category,
                "created_at": lc.created_at.isoformat(),
            }
            for lc in llm_calls
        ],
    }


@router.get("/stream")
async def stream_events(
    case_id: UUID,
    after_seq: int = Query(default=0, ge=0),
    once: bool = Query(default=False),
    last_event_id: str | None = Header(default=None, alias="Last-Event-ID"),
    ctx: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> StreamingResponse:
    """Tenant-authorized SSE stream backed by persisted PostgreSQL agent_events."""
    cursor = after_seq
    if last_event_id and last_event_id.isdigit():
        cursor = max(cursor, int(last_event_id))

    async def event_generator() -> AsyncGenerator[str, None]:
        nonlocal cursor
        polls = 0
        max_polls = 1 if once else 30
        while polls < max_polls:
            polls += 1
            db.expire_all()
            events = list_agent_events(
                db, tenant_id=ctx.tenant_id, case_id=case_id, after_seq=cursor
            )
            for ev in events:
                cursor = ev.sequence_number
                payload = AgentEventRead.model_validate(ev).model_dump(mode="json")
                yield (
                    f"id: {ev.sequence_number}\n"
                    f"event: {ev.event_type}\n"
                    f"data: {json.dumps(payload)}\n\n"
                )
            if once:
                break
            active = db.scalar(
                select(func.count(AgentRun.id)).where(
                    AgentRun.case_id == case_id,
                    AgentRun.tenant_id == ctx.tenant_id,
                    AgentRun.status == "running",
                )
            )
            if not active and polls >= 2:
                yield "event: heartbeat\ndata: {}\n\n"
                break
            await asyncio.sleep(0.8)

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@global_router.get("/tools")
def list_agent_tools(ctx: AuthContext = Depends(get_auth_context)) -> list[dict[str, object]]:
    """Return the typed tool registry catalog and permission levels."""
    return get_tool_catalog()


@global_router.get("/command-center")
def get_command_center(
    ctx: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> dict[str, object]:
    """Return agent-centric workload metrics, recent runs, and attention cases."""
    runs = list(
        db.scalars(
            select(AgentRun)
            .where(AgentRun.tenant_id == ctx.tenant_id)
            .order_by(AgentRun.updated_at.desc())
            .limit(40)
        ).all()
    )
    case_ids = {r.case_id for r in runs}
    cases_map: dict[UUID, Case] = {}
    if case_ids:
        for c in db.scalars(
            select(Case)
            .options(selectinload(Case.order))
            .where(Case.id.in_(case_ids), Case.tenant_id == ctx.tenant_id)
        ):
            cases_map[c.id] = c

    running_count = sum(1 for r in runs if r.status == "running")
    waiting_evidence = sum(1 for r in runs if r.status == "waiting_for_external_evidence")
    waiting_approval = sum(1 for r in runs if r.status == "waiting_for_approval")
    completed_count = sum(1 for r in runs if r.status == "completed")
    failed_count = sum(1 for r in runs if r.status in {"failed", "timed_out"})
    active_investigations = running_count + waiting_evidence + waiting_approval
    pending_approvals = int(
        db.scalar(
            select(func.count(ActionApproval.id)).where(
                ActionApproval.tenant_id == ctx.tenant_id,
                ActionApproval.status == "pending",
            )
        )
        or 0
    )
    total_cost = sum(Decimal(str(r.estimated_cost_usd)) for r in runs)
    durations = [
        (r.completed_at - r.started_at).total_seconds()
        for r in runs
        if r.started_at is not None and r.completed_at is not None
    ]
    avg_duration = round(sum(durations) / len(durations), 2) if durations else 0.0

    run_summaries = []
    for r in runs[:20]:
        case_obj = cases_map.get(r.case_id)
        order_obj = case_obj.order if case_obj is not None else None
        run_summaries.append(
            {
                "id": str(r.id),
                "case_id": str(r.case_id),
                "case_number": case_obj.case_number if case_obj is not None else "—",
                "order_number": order_obj.order_number if order_obj is not None else "—",
                "status": r.status,
                "execution_mode": r.execution_mode,
                "model_provider": r.model_provider,
                "model_name": r.model_name,
                "iteration_count": r.iteration_count,
                "tool_call_count": r.tool_call_count,
                "estimated_cost_usd": str(r.estimated_cost_usd),
                "current_hypothesis": r.current_hypothesis,
                "stopping_reason": r.stopping_reason,
                "next_intended_action": r.next_intended_action,
                "updated_at": r.updated_at.isoformat(),
            }
        )

    return {
        "metrics": {
            "active_investigations": active_investigations,
            "running_agents": running_count,
            "waiting_for_external_evidence": waiting_evidence,
            "pending_human_approvals": pending_approvals,
            "completed_investigations": completed_count,
            "failed_investigations": failed_count,
            "total_cost_usd": f"{total_cost:.6f}",
            "avg_duration_seconds": avg_duration,
        },
        "recent_runs": run_summaries,
    }
