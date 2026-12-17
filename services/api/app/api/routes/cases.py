"""Case management, investigation, follow-up, resolution, and audit routes."""

from datetime import datetime
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Query, status
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from app.api.dependencies import get_auth_context, get_warehouse_comms_provider
from app.application.services import case_service, idempotency_service
from app.application.services.auth_service import AuthContext
from app.infrastructure.database.session import get_db
from app.infrastructure.integrations.interfaces import WarehouseCommunicationProvider
from app.schemas.cases import (
    ActivityRead,
    CaseAssignRequest,
    CaseCreate,
    CaseDetailRead,
    CaseNoteRequest,
    CaseSummaryRead,
    CaseTransitionRequest,
    CaseUpdate,
    EvidenceCreate,
    EvidenceRead,
    FollowUpCreate,
    FollowUpRead,
    FollowUpResponseCreate,
    InvestigationCreate,
    InvestigationRead,
    ResolutionApproveRequest,
    ResolutionCreate,
    ResolutionRead,
    ResolutionVerifyRequest,
)
from app.schemas.common import PaginatedResponse

router = APIRouter(prefix="/api/v1/cases", tags=["cases"])


def _serialize_detail(case: object) -> CaseDetailRead:
    summary = case_service.to_case_summary(case)  # type: ignore[arg-type]
    return CaseDetailRead.model_validate(
        {
            **summary.model_dump(),
            "order": case.order,  # type: ignore[attr-defined]
            "evidence_items": case.evidence_items,  # type: ignore[attr-defined]
            "investigations": case.investigations,  # type: ignore[attr-defined]
            "follow_ups": case.follow_ups,  # type: ignore[attr-defined]
            "resolutions": case.resolutions,  # type: ignore[attr-defined]
            "activities": case.activities,  # type: ignore[attr-defined]
        }
    )


@router.get("", response_model=PaginatedResponse[CaseSummaryRead])
def list_cases(
    status_filter: str | None = Query(default=None, alias="status"),
    exception_type: str | None = Query(default=None),
    priority: str | None = Query(default=None),
    assigned_to: str | None = Query(default=None),
    search: str | None = Query(default=None),
    date_from: datetime | None = Query(default=None),
    date_to: datetime | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    ctx: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> PaginatedResponse[CaseSummaryRead]:
    items, total = case_service.list_cases(
        db,
        tenant_id=ctx.tenant_id,
        status=status_filter,
        exception_type=exception_type,
        priority=priority,
        assigned_to=assigned_to,
        search=search,
        date_from=date_from,
        date_to=date_to,
        page=page,
        page_size=page_size,
    )
    return PaginatedResponse(items=items, total=total, page=page, page_size=page_size)


@router.post("", response_model=CaseDetailRead, status_code=status.HTTP_201_CREATED)
def create_case(
    payload: CaseCreate,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    ctx: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> CaseDetailRead | JSONResponse:
    idem_rec, stored_body, stored_status = idempotency_service.check_or_begin_idempotency(
        db,
        tenant_id=ctx.tenant_id,
        actor_id=ctx.email,
        idempotency_key=idempotency_key,
        payload={"op": "create_case", **payload.model_dump(mode="json")},
    )
    if stored_body is not None:
        return JSONResponse(status_code=stored_status or 201, content=stored_body)

    payload.actor = ctx.email
    case = case_service.create_case(db, payload, tenant_id=ctx.tenant_id)
    detail = _serialize_detail(case)
    idempotency_service.complete_idempotency(
        db,
        idem_rec,
        response_status=status.HTTP_201_CREATED,
        response_body=detail.model_dump(mode="json"),
    )
    db.commit()
    return detail


@router.get("/{case_id}", response_model=CaseDetailRead)
def get_case(
    case_id: UUID,
    ctx: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> CaseDetailRead:
    case = case_service.get_case_or_404(
        db, case_id, tenant_id=ctx.tenant_id, load_relations=True
    )
    return _serialize_detail(case)


@router.patch("/{case_id}", response_model=CaseDetailRead)
def update_case(
    case_id: UUID,
    payload: CaseUpdate,
    ctx: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> CaseDetailRead:
    payload.actor = ctx.email
    case = case_service.update_case(db, case_id, payload, tenant_id=ctx.tenant_id)
    return _serialize_detail(case)


@router.post("/{case_id}/transition", response_model=CaseDetailRead)
def transition_case(
    case_id: UUID,
    payload: CaseTransitionRequest,
    ctx: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> CaseDetailRead:
    payload.actor = ctx.email
    case = case_service.transition_case(db, case_id, payload, tenant_id=ctx.tenant_id)
    return _serialize_detail(case)


@router.post("/{case_id}/assign", response_model=CaseDetailRead)
def assign_case(
    case_id: UUID,
    payload: CaseAssignRequest,
    ctx: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> CaseDetailRead:
    payload.actor = ctx.email
    case = case_service.assign_case(db, case_id, payload, tenant_id=ctx.tenant_id)
    return _serialize_detail(case)


@router.post("/{case_id}/notes", response_model=ActivityRead, status_code=status.HTTP_201_CREATED)
def add_note(
    case_id: UUID,
    payload: CaseNoteRequest,
    ctx: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> ActivityRead:
    payload.actor = ctx.email
    entry = case_service.add_case_note(db, case_id, payload, tenant_id=ctx.tenant_id)
    return ActivityRead.model_validate(entry)


@router.get("/{case_id}/activity", response_model=list[ActivityRead])
def get_activity(
    case_id: UUID,
    ctx: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> list[ActivityRead]:
    case = case_service.get_case_or_404(
        db, case_id, tenant_id=ctx.tenant_id, load_relations=True
    )
    return [ActivityRead.model_validate(a) for a in case.activities]


@router.post(
    "/{case_id}/evidence", response_model=EvidenceRead, status_code=status.HTTP_201_CREATED
)
def add_evidence(
    case_id: UUID,
    payload: EvidenceCreate,
    ctx: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> EvidenceRead:
    payload.actor = ctx.email
    item = case_service.add_evidence(db, case_id, payload, tenant_id=ctx.tenant_id)
    return EvidenceRead.model_validate(item)


@router.post(
    "/{case_id}/investigations",
    response_model=InvestigationRead,
    status_code=status.HTTP_201_CREATED,
)
def create_investigation(
    case_id: UUID,
    payload: InvestigationCreate,
    ctx: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> InvestigationRead:
    payload.actor = ctx.email
    inv = case_service.create_or_refresh_investigation(
        db, case_id, payload, tenant_id=ctx.tenant_id
    )
    return InvestigationRead.model_validate(inv)


@router.post(
    "/{case_id}/follow-ups", response_model=FollowUpRead, status_code=status.HTTP_201_CREATED
)
def create_follow_up(
    case_id: UUID,
    payload: FollowUpCreate,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    ctx: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
    warehouse_provider: WarehouseCommunicationProvider = Depends(get_warehouse_comms_provider),
) -> FollowUpRead | JSONResponse:
    idem_rec, stored_body, stored_status = idempotency_service.check_or_begin_idempotency(
        db,
        tenant_id=ctx.tenant_id,
        actor_id=ctx.email,
        idempotency_key=idempotency_key,
        payload={"op": "create_follow_up", "case_id": str(case_id), **payload.model_dump(mode="json")},
    )
    if stored_body is not None:
        return JSONResponse(status_code=stored_status or 201, content=stored_body)

    payload.actor = ctx.email
    follow_up = case_service.create_follow_up(
        db, case_id, payload, warehouse_provider, tenant_id=ctx.tenant_id
    )
    res = FollowUpRead.model_validate(follow_up)
    idempotency_service.complete_idempotency(
        db,
        idem_rec,
        response_status=status.HTTP_201_CREATED,
        response_body=res.model_dump(mode="json"),
    )
    db.commit()
    return res


@router.post("/{case_id}/follow-ups/{follow_up_id}/response", response_model=FollowUpRead)
def record_follow_up_response(
    case_id: UUID,
    follow_up_id: UUID,
    payload: FollowUpResponseCreate,
    ctx: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> FollowUpRead:
    payload.actor = ctx.email
    follow_up = case_service.record_follow_up_response(
        db, case_id, follow_up_id, payload, tenant_id=ctx.tenant_id
    )
    return FollowUpRead.model_validate(follow_up)


@router.post(
    "/{case_id}/resolutions", response_model=ResolutionRead, status_code=status.HTTP_201_CREATED
)
def create_resolution(
    case_id: UUID,
    payload: ResolutionCreate,
    ctx: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> ResolutionRead:
    payload.actor = ctx.email
    resolution = case_service.create_resolution(db, case_id, payload, tenant_id=ctx.tenant_id)
    return ResolutionRead.model_validate(resolution)


@router.post("/{case_id}/resolutions/{resolution_id}/approve", response_model=ResolutionRead)
def approve_resolution(
    case_id: UUID,
    resolution_id: UUID,
    payload: ResolutionApproveRequest,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    ctx: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> ResolutionRead | JSONResponse:
    idem_rec, stored_body, stored_status = idempotency_service.check_or_begin_idempotency(
        db,
        tenant_id=ctx.tenant_id,
        actor_id=ctx.email,
        idempotency_key=idempotency_key,
        payload={
            "op": "approve_resolution",
            "case_id": str(case_id),
            "resolution_id": str(resolution_id),
            **payload.model_dump(mode="json"),
        },
    )
    if stored_body is not None:
        return JSONResponse(status_code=stored_status or 200, content=stored_body)

    payload.actor = ctx.email
    resolution = case_service.approve_resolution(
        db, case_id, resolution_id, payload, tenant_id=ctx.tenant_id, auth_ctx=ctx
    )
    res = ResolutionRead.model_validate(resolution)
    idempotency_service.complete_idempotency(
        db,
        idem_rec,
        response_status=status.HTTP_200_OK,
        response_body=res.model_dump(mode="json"),
    )
    db.commit()
    return res


@router.post("/{case_id}/resolutions/{resolution_id}/verify", response_model=ResolutionRead)
def verify_resolution(
    case_id: UUID,
    resolution_id: UUID,
    payload: ResolutionVerifyRequest,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    ctx: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> ResolutionRead | JSONResponse:
    idem_rec, stored_body, stored_status = idempotency_service.check_or_begin_idempotency(
        db,
        tenant_id=ctx.tenant_id,
        actor_id=ctx.email,
        idempotency_key=idempotency_key,
        payload={
            "op": "verify_resolution",
            "case_id": str(case_id),
            "resolution_id": str(resolution_id),
            **payload.model_dump(mode="json"),
        },
    )
    if stored_body is not None:
        return JSONResponse(status_code=stored_status or 200, content=stored_body)

    payload.actor = ctx.email
    resolution = case_service.verify_resolution(
        db, case_id, resolution_id, payload, tenant_id=ctx.tenant_id
    )
    res = ResolutionRead.model_validate(resolution)
    idempotency_service.complete_idempotency(
        db,
        idem_rec,
        response_status=status.HTTP_200_OK,
        response_body=res.model_dump(mode="json"),
    )
    db.commit()
    return res
