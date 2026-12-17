"""End-to-end backend tests for case lifecycle, follow-ups, resolutions, and audit trail."""

from fastapi.testclient import TestClient

from app.api.dependencies import get_warehouse_comms_provider
from app.core.exceptions import IntegrationError
from app.infrastructure.integrations.interfaces import WarehouseCommunicationProvider
from app.main import app
from app.schemas.integrations import WarehouseFollowUpDispatchResult, WarehouseFollowUpPollResult


class StubWarehouseProviderSuccess(WarehouseCommunicationProvider):
    def send_follow_up(
        self, *, case_number: str, warehouse_id: str, recipient: str | None, message: str
    ) -> WarehouseFollowUpDispatchResult:
        return WarehouseFollowUpDispatchResult(
            accepted=True,
            external_reference=f"WH-STUB-{case_number}",
            message="Accepted by stub",
        )

    def poll_follow_up_response(self, *, external_reference: str) -> WarehouseFollowUpPollResult:
        return WarehouseFollowUpPollResult(responded=False)


class StubWarehouseProviderFailure(WarehouseCommunicationProvider):
    def send_follow_up(
        self, *, case_number: str, warehouse_id: str, recipient: str | None, message: str
    ) -> WarehouseFollowUpDispatchResult:
        raise IntegrationError("warehouse_comms_provider", "Mockoon 503 unavailable")

    def poll_follow_up_response(self, *, external_reference: str) -> WarehouseFollowUpPollResult:
        raise IntegrationError("warehouse_comms_provider", "Mockoon 503 unavailable")


def test_full_case_investigation_to_verified_closure_and_reopen(client: TestClient) -> None:
    app.dependency_overrides[get_warehouse_comms_provider] = lambda: StubWarehouseProviderSuccess()

    try:
        # 1. Create case
        create_resp = client.post(
            "/api/v1/cases",
            json={
                "customer_email": "alex.mercer@example.com",
                "customer_name": "Alex Mercer",
                "exception_type": "missing_item",
                "priority": "high",
                "summary": "Customer reports 1 missing Linen Shirt.",
            },
        )
        assert create_resp.status_code == 201, create_resp.text
        case = create_resp.json()
        case_id = case["id"]
        assert case["status"] == "new"
        assert case["version"] == 1

        # 2. Assign case
        assign_resp = client.post(
            f"/api/v1/cases/{case_id}/assign",
            json={"assigned_to": "ops.manager@brand.example", "version": 1},
        )
        assert assign_resp.status_code == 200
        assert assign_resp.json()["assigned_to"] == "ops.manager@brand.example"
        version = assign_resp.json()["version"]

        # 3. Stale version conflict check
        stale_resp = client.post(
            f"/api/v1/cases/{case_id}/transition",
            json={"target_status": "investigating", "version": 1},
        )
        assert stale_resp.status_code == 409

        # 4. Transition to investigating
        tr1 = client.post(
            f"/api/v1/cases/{case_id}/transition",
            json={"target_status": "investigating", "version": version},
        )
        assert tr1.status_code == 200
        version = tr1.json()["version"]

        # 5. Add evidence & investigation
        ev_resp = client.post(
            f"/api/v1/cases/{case_id}/evidence",
            json={
                "evidence_type": "support_ticket",
                "description": "Customer confirmed box was sealed.",
                "source": "gorgias",
                "source_reference": "TKT-101",
            },
        )
        assert ev_resp.status_code == 201

        inv_resp = client.post(f"/api/v1/cases/{case_id}/investigations", json={})
        assert inv_resp.status_code == 201

        # 6. Transition to waiting_for_warehouse & send follow-up
        tr2 = client.post(
            f"/api/v1/cases/{case_id}/transition",
            json={"target_status": "waiting_for_warehouse", "version": version},
        )
        assert tr2.status_code == 200
        version = tr2.json()["version"]

        fu_resp = client.post(
            f"/api/v1/cases/{case_id}/follow-ups",
            json={
                "warehouse_id": "3PL-NJ-EAST",
                "recipient": "3pl@example.com",
                "message": "Please check pack-station weight.",
                "send_immediately": True,
            },
        )
        assert fu_resp.status_code == 201
        follow_up = fu_resp.json()
        assert follow_up["status"] == "waiting_for_response"
        assert follow_up["external_reference"] == f"WH-STUB-{case['case_number']}"

        # 7. Record warehouse response
        fu_reply = client.post(
            f"/api/v1/cases/{case_id}/follow-ups/{follow_up['id']}/response",
            json={
                "response": "Scale weight confirms 1 unit omitted.",
                "mark_resolved": True,
                "evidence_description": "Pack station weight 0.82 lb vs 1.24 lb expected.",
            },
        )
        assert fu_reply.status_code == 200
        assert fu_reply.json()["status"] == "resolved"

        # 8. Propose resolution -> cannot verify before approval
        res_resp = client.post(
            f"/api/v1/cases/{case_id}/resolutions",
            json={
                "resolution_type": "replacement_recommended",
                "recommendation": "Ship 1 replacement Linen Shirt.",
            },
        )
        assert res_resp.status_code == 201
        res_id = res_resp.json()["id"]

        unapproved_verify = client.post(
            f"/api/v1/cases/{case_id}/resolutions/{res_id}/verify",
            json={"verification_notes": "Tried skipping approval", "close_case": True},
        )
        assert unapproved_verify.status_code == 422

        # 9. Approve resolution
        app_resp = client.post(
            f"/api/v1/cases/{case_id}/resolutions/{res_id}/approve",
            json={"approved": True, "notes": "Approved by ops manager"},
        )
        assert app_resp.status_code == 200
        assert app_resp.json()["approval_status"] == "approved"

        # 10. Transition to executing_resolution, then verify & close
        tr3 = client.post(
            f"/api/v1/cases/{case_id}/transition",
            json={"target_status": "resolution_proposed", "version": version},
        )
        version = tr3.json()["version"]
        tr4 = client.post(
            f"/api/v1/cases/{case_id}/transition",
            json={"target_status": "executing_resolution", "version": version},
        )
        version = tr4.json()["version"]

        verify_resp = client.post(
            f"/api/v1/cases/{case_id}/resolutions/{res_id}/verify",
            json={"verification_notes": "Replacement shipped & delivered.", "close_case": True},
        )
        assert verify_resp.status_code == 200
        assert verify_resp.json()["execution_status"] == "executed"

        # 11. Reopen closed case
        detail = client.get(f"/api/v1/cases/{case_id}").json()
        assert detail["status"] == "verified_closed"
        reopen_resp = client.post(
            f"/api/v1/cases/{case_id}/transition",
            json={"target_status": "reopened", "version": detail["version"], "reason": "Follow-up check"},
        )
        assert reopen_resp.status_code == 200
        assert reopen_resp.json()["status"] == "reopened"

        # 12. Audit timeline reflects all actions
        activity_resp = client.get(f"/api/v1/cases/{case_id}/activity")
        assert activity_resp.status_code == 200
        action_types = {a["action_type"] for a in activity_resp.json()}
        assert {
            "case_created",
            "case_assigned",
            "status_changed",
            "evidence_added",
            "investigation_recorded",
            "follow_up_sent",
            "follow_up_response_recorded",
            "resolution_proposed",
            "resolution_approved",
            "resolution_verified",
        }.issubset(action_types)
    finally:
        app.dependency_overrides.pop(get_warehouse_comms_provider, None)


def test_warehouse_provider_failure_preserves_failed_follow_up(client: TestClient) -> None:
    app.dependency_overrides[get_warehouse_comms_provider] = lambda: StubWarehouseProviderFailure()
    try:
        case = client.post(
            "/api/v1/cases",
            json={
                "exception_type": "missing_item",
                "priority": "medium",
                "summary": "Missing accessory in order.",
            },
        ).json()

        fu_resp = client.post(
            f"/api/v1/cases/{case['id']}/follow-ups",
            json={
                "warehouse_id": "3PL-CA-WEST",
                "message": "Check pack-station logs.",
                "send_immediately": True,
            },
        )
        assert fu_resp.status_code == 201
        data = fu_resp.json()
        assert data["status"] == "failed"
        assert "503" in data["error_message"]
        assert data["sent_at"] is None
    finally:
        app.dependency_overrides.pop(get_warehouse_comms_provider, None)
