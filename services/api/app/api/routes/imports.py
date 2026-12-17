"""CSV import endpoints and import job history."""

from uuid import UUID

from fastapi import APIRouter, Depends, File, UploadFile, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.dependencies import get_auth_context
from app.application.services import import_service
from app.application.services.auth_service import AuthContext
from app.core.config import get_settings
from app.core.exceptions import ValidationDomainError
from app.infrastructure.cache.rate_limiter import rate_limiter
from app.infrastructure.database.models import ImportJob
from app.infrastructure.database.session import get_db
from app.schemas.imports import ImportJobRead

router = APIRouter(prefix="/api/v1/imports", tags=["imports"])


def _validate_csv_upload(file: UploadFile, content: bytes) -> None:
    settings = get_settings()
    if len(content) > settings.max_upload_bytes:
        raise ValidationDomainError(
            f"Uploaded CSV exceeds maximum size of {settings.max_upload_bytes} bytes."
        )
    if file.filename and not file.filename.lower().endswith(".csv"):
        raise ValidationDomainError("Uploaded file must have a .csv extension.")


@router.get("", response_model=list[ImportJobRead])
def list_import_jobs(
    ctx: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> list[ImportJobRead]:
    jobs = db.scalars(
        select(ImportJob)
        .where(ImportJob.tenant_id == ctx.tenant_id)
        .order_by(ImportJob.created_at.desc())
        .limit(50)
    ).all()
    return [ImportJobRead.model_validate(j) for j in jobs]


@router.post("/orders", response_model=ImportJobRead, status_code=status.HTTP_201_CREATED)
def import_orders(
    file: UploadFile = File(...),
    ctx: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> ImportJobRead:
    rate_limiter.check(scope="csv_import", identifier=str(ctx.tenant_id), limit=30, window_seconds=60)
    content = file.file.read()
    _validate_csv_upload(file, content)
    job = import_service.import_orders_csv(
        db, content, actor=ctx.email, tenant_id=ctx.tenant_id
    )
    return ImportJobRead.model_validate(job)


@router.post("/fulfillments", response_model=ImportJobRead, status_code=status.HTTP_201_CREATED)
def import_fulfillments(
    file: UploadFile = File(...),
    ctx: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> ImportJobRead:
    rate_limiter.check(scope="csv_import", identifier=str(ctx.tenant_id), limit=30, window_seconds=60)
    content = file.file.read()
    _validate_csv_upload(file, content)
    job = import_service.import_fulfillments_csv(db, content, tenant_id=ctx.tenant_id)
    return ImportJobRead.model_validate(job)


@router.get("/{job_id}", response_model=ImportJobRead)
def get_import_job(
    job_id: UUID,
    ctx: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> ImportJobRead:
    job = import_service.get_import_job_or_404(db, job_id, tenant_id=ctx.tenant_id)
    return ImportJobRead.model_validate(job)
