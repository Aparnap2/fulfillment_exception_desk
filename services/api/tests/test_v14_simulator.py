"""V1.4 Production Integration Simulator tests (15 scenarios + production safety guard)."""

from types import SimpleNamespace
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core.exceptions import ForbiddenError
from app.simulator.runner import SCENARIO_CATALOG, ensure_simulator_allowed, run_scenario


@pytest.mark.parametrize("scenario_id", list(SCENARIO_CATALOG.keys()))
def test_simulator_scenario_passes(db_session: Session, scenario_id: str) -> None:
    report = run_scenario(db_session, scenario_id)
    assert report.passed is True
    assert report.duplicate_side_effects == 0


def test_simulator_blocked_in_production_env() -> None:
    with patch(
        "app.simulator.runner.get_settings",
        return_value=SimpleNamespace(app_env="production"),
    ):
        with pytest.raises(ForbiddenError):
            ensure_simulator_allowed()


def test_simulator_api_endpoint_executes_scenario(client: TestClient) -> None:
    resp = client.post("/api/v1/simulator/run/split_shipment_in_transit")
    assert resp.status_code == 200
    assert resp.json()["passed"] is True
