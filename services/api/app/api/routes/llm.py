"""AI-assisted case analysis routes (never execute financial/status mutations directly)."""

from uuid import UUID

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.api.dependencies import get_auth_context
from app.application.services import case_service, llm_service
from app.application.services.auth_service import AuthContext
from app.core.config import get_settings
from app.infrastructure.cache.rate_limiter import rate_limiter
from app.infrastructure.database.session import get_db
from app.schemas.llm import (
    ComplaintClassificationResult,
    InvestigationSummaryLLMResult,
    ResolutionRecommendationLLMResult,
    WarehouseFollowUpDraftResult,
)

router = APIRouter(prefix="/api/v1/cases/{case_id}/ai", tags=["ai"])


class ClassifyRequest(BaseModel):
    complaint_text: str | None = None


def _check_llm_rate_limit(ctx: AuthContext) -> None:
    settings = get_settings()
    rate_limiter.check(
        scope="llm_user",
        identifier=f"{ctx.tenant_id}:{ctx.user_id}",
        limit=settings.llm_rate_limit_per_min,
        window_seconds=60,
    )


@router.post("/classify", response_model=ComplaintClassificationResult)
def ai_classify_complaint(
    case_id: UUID,
    payload: ClassifyRequest,
    request: Request,
    ctx: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> ComplaintClassificationResult:
    _check_llm_rate_limit(ctx)
    case = case_service.get_case_or_404(db, case_id, tenant_id=ctx.tenant_id, load_relations=True)
    allowed_skus = {i.sku for i in case.order.items} if case.order else None
    order_ctx = (
        f"Order {case.order.order_number}: "
        + ", ".join(f"{i.sku} ({i.product_name})" for i in case.order.items)
        if case.order
        else "No order linked."
    )
    res = llm_service.classify_complaint(
        db,
        complaint_text=payload.complaint_text or case.summary,
        order_context=order_ctx,
        allowed_skus=allowed_skus,
        tenant_id=ctx.tenant_id,
        actor_id=ctx.email,
        correlation_id=getattr(request.state, "correlation_id", None),
    )
    db.commit()
    return res


@router.post("/investigation", response_model=InvestigationSummaryLLMResult)
def ai_investigation_summary(
    case_id: UUID,
    request: Request,
    ctx: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> InvestigationSummaryLLMResult:
    _check_llm_rate_limit(ctx)
    case = case_service.get_case_or_404(db, case_id, tenant_id=ctx.tenant_id, load_relations=True)
    res = llm_service.generate_investigation_summary(
        db,
        case=case,
        tenant_id=ctx.tenant_id,
        actor_id=ctx.email,
        correlation_id=getattr(request.state, "correlation_id", None),
    )
    db.commit()
    return res


@router.post("/follow-up-draft", response_model=WarehouseFollowUpDraftResult)
def ai_follow_up_draft(
    case_id: UUID,
    request: Request,
    ctx: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> WarehouseFollowUpDraftResult:
    _check_llm_rate_limit(ctx)
    case = case_service.get_case_or_404(db, case_id, tenant_id=ctx.tenant_id, load_relations=True)
    res = llm_service.generate_follow_up_draft(
        db,
        case=case,
        tenant_id=ctx.tenant_id,
        actor_id=ctx.email,
        correlation_id=getattr(request.state, "correlation_id", None),
    )
    db.commit()
    return res


@router.post("/resolution-recommendation", response_model=ResolutionRecommendationLLMResult)
def ai_resolution_recommendation(
    case_id: UUID,
    request: Request,
    ctx: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> ResolutionRecommendationLLMResult:
    _check_llm_rate_limit(ctx)
    case = case_service.get_case_or_404(db, case_id, tenant_id=ctx.tenant_id, load_relations=True)
    res = llm_service.generate_resolution_recommendation(
        db,
        case=case,
        tenant_id=ctx.tenant_id,
        actor_id=ctx.email,
        correlation_id=getattr(request.state, "correlation_id", None),
    )
    db.commit()
    return res
