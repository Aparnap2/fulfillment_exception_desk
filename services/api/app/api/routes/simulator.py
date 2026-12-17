"""Development/test-only API routes for running V1.4 integration simulation scenarios."""

from dataclasses import asdict

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.dependencies import require_admin
from app.application.services.auth_service import AuthContext
from app.infrastructure.database.session import get_db
from app.simulator.runner import SCENARIO_CATALOG, run_all_scenarios, run_scenario

router = APIRouter(prefix="/api/v1/simulator", tags=["simulator"])


@router.get("/scenarios")
def list_scenarios(_ctx: AuthContext = Depends(require_admin)) -> dict[str, str]:
    return SCENARIO_CATALOG


@router.post("/run/{scenario_id}")
def execute_scenario(
    scenario_id: str,
    _ctx: AuthContext = Depends(require_admin),
    db: Session = Depends(get_db),
) -> dict[str, object]:
    return asdict(run_scenario(db, scenario_id))


@router.post("/run-all")
def execute_all_scenarios(
    _ctx: AuthContext = Depends(require_admin),
    db: Session = Depends(get_db),
) -> list[dict[str, object]]:
    return [asdict(r) for r in run_all_scenarios(db)]
