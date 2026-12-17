"""API routes for the constrained LangGraph Fulfillment Investigation Agent."""

from datetime import datetime
from decimal import Decimal
from uuid import UUID

from fastapi import APIRouter, Depends, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.api.dependencies import get_auth_context
from app.application.agent.investigator import (
    cancel_agent_investigation,
    resume_agent_investigation,
    start_agent_investigation,
)
from app.application.services.auth_service import AuthContext
from app.core.config import get_settings
from app.infrastructure.cache.rate_limiter import rate_limiter
from app.infrastructure.database.models import AgentRun
from app.infrastructure.database.session import get_db
from app.schemas.common import APIModel

router = APIRouter(prefix="/api/v1/cases/{case_id}/agent", tags=["agent"])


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
    prompt_tokens: int
    completion_tokens: int
    estimated_cost_usd: Decimal
    failure_reason: str | None
    started_at: datetime | None
    completed_at: datetime | None
    created_at: datetime
    steps: list[AgentStepRead] = []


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
