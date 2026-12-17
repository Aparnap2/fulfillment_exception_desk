"""Dashboard metrics route."""

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.dependencies import get_auth_context
from app.application.services import case_service
from app.application.services.auth_service import AuthContext
from app.infrastructure.database.session import get_db
from app.schemas.cases import DashboardRead

router = APIRouter(prefix="/api/v1/dashboard", tags=["dashboard"])


@router.get("", response_model=DashboardRead)
def get_dashboard(
    ctx: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> DashboardRead:
    """Return persisted tenant-scoped dashboard KPIs and operational queues."""
    return case_service.get_dashboard_metrics(db, tenant_id=ctx.tenant_id)
