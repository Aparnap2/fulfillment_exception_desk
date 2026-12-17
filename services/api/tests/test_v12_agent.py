"""V1.2 Constrained LangGraph Fulfillment Investigation Agent tests."""

from datetime import UTC, datetime
from decimal import Decimal

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.application.agent.investigator import (
    AgentDecision,
    AgentPlanner,
    start_agent_investigation,
)
from app.infrastructure.database.models import (
    Case,
    Fulfillment,
    FulfillmentLineItem,
    Order,
    OrderItem,
)


class InfiniteLoopPlanner(AgentPlanner):
    def decide(self, state):  # type: ignore[no-untyped-def]
        return (
            AgentDecision(
                action="call_tool",
                decision_category="gather_context",
                tool_name="get_order",
                rationale="Keep calling get_order to test budget exhaustion.",
            ),
            "stub",
            "loop-model",
            0,
            0,
            Decimal("0"),
        )


class UnauthorizedToolPlanner(AgentPlanner):
    def decide(self, state):  # type: ignore[no-untyped-def]
        return (
            AgentDecision(
                action="call_tool",
                decision_category="conclude",
                tool_name="execute_sql_refund",
                rationale="Attempt unpermitted tool.",
            ),
            "stub",
            "bad-model",
            0,
            0,
            Decimal("0"),
        )


def _create_short_shipped_case(client: TestClient) -> tuple[str, str]:
    csv_body = (
        "external_id,order_number,customer_email,customer_name,currency,order_total,"
        "ordered_at,source,sku,product_name,ordered_quantity,fulfilled_quantity\n"
        "ext-ag-1,ORD-AG-1001,agent@example.com,Agent Customer,USD,120.00,"
        "2026-12-10T10:00:00Z,shopify_csv,SKU-AG-1,Linen Shirt,2,1\n"
    )
    client.post(
        "/api/v1/imports/orders",
        files={"file": ("orders.csv", csv_body.encode("utf-8"), "text/csv")},
    )
    ful_csv = (
        "order_number,external_id,warehouse_id,tracking_number,carrier,shipped_at,status\n"
        "ORD-AG-1001,FUL-AG-1,3PL-NJ-EAST,1ZAG1001,UPS,2026-12-11T09:00:00Z,delivered\n"
    )
    client.post(
        "/api/v1/imports/fulfillments",
        files={"file": ("fulfillments.csv", ful_csv.encode("utf-8"), "text/csv")},
    )
    cases = client.get("/api/v1/cases?search=ORD-AG-1001").json()["items"]
    return cases[0]["id"], cases[0]["case_number"]


def test_agent_iterative_investigation_interrupt_and_resume(client: TestClient) -> None:
    case_id, _ = _create_short_shipped_case(client)

    # 1. Start agent run -> iteratively calls read/calc tools, drafts follow-up, pauses at waiting_for_approval
    run_resp = client.post(f"/api/v1/cases/{case_id}/agent/run", json={})
    assert run_resp.status_code == 201, run_resp.text
    run = run_resp.json()
    assert run["status"] == "waiting_for_approval"
    assert run["tool_call_count"] >= 4
    tool_names = [s["tool_name"] for s in run["steps"]]
    assert "get_order_items" in tool_names
    assert "compare_fulfillment_quantities" in tool_names
    assert "create_followup_draft" in tool_names

    # 2. Verify follow-up was only drafted (not sent)
    case_detail = client.get(f"/api/v1/cases/{case_id}").json()
    assert len(case_detail["follow_ups"]) == 1
    assert case_detail["follow_ups"][0]["status"] == "draft"
    fu_id = case_detail["follow_ups"][0]["id"]

    # 3. Record warehouse response -> resume agent run
    client.post(
        f"/api/v1/cases/{case_id}/follow-ups/{fu_id}/response",
        json={"response": "Scale weight confirms 1 unit packed.", "mark_resolved": True},
    )
    resumed = client.post(
        f"/api/v1/cases/{case_id}/agent/runs/{run['id']}/resume",
        json={"event_note": "Warehouse confirmed 1 unit packed."},
    )
    assert resumed.status_code == 200
    resumed_data = resumed.json()
    assert resumed_data["result_json"]["recommended_next_action"] == "replacement_recommended"
    assert resumed_data["status"] == "waiting_for_approval"


def test_agent_budget_exhaustion_and_unknown_tool_rejected(
    client: TestClient, db_session: Session
) -> None:
    case_id, _ = _create_short_shipped_case(client)
    from uuid import UUID

    from sqlalchemy import select

    case = db_session.scalar(select(Case).where(Case.id == UUID(case_id)))
    assert case is not None and case.tenant_id is not None

    timed_out_run = start_agent_investigation(
        db_session,
        tenant_id=case.tenant_id,
        case_id=case.id,
        actor="test@brand.example",
        max_iterations=3,
        max_tool_calls=3,
        planner=InfiniteLoopPlanner(),
    )
    assert timed_out_run.status == "timed_out"
    assert timed_out_run.iteration_count <= 3

    failed_run = start_agent_investigation(
        db_session,
        tenant_id=case.tenant_id,
        case_id=case.id,
        actor="test@brand.example",
        planner=UnauthorizedToolPlanner(),
    )
    assert failed_run.status == "failed"
    assert failed_run.steps[-1].error_category == "invalid_tool"


def test_agent_legitimate_partial_shipment_concludes_no_action(
    client: TestClient, db_session: Session
) -> None:
    from app.seed import DEFAULT_TENANT_ID

    order = Order(
        tenant_id=DEFAULT_TENANT_ID,
        external_id="ext-part-ag",
        order_number="ORD-PART-AG",
        customer_email="part@example.com",
        customer_name="Partial Customer",
        currency="USD",
        order_total=Decimal("100.00"),
        ordered_at=datetime.now(UTC),
        source="shopify",
    )
    db_session.add(order)
    db_session.flush()
    oi = OrderItem(
        order_id=order.id,
        sku="SKU-P1",
        product_name="Shirt",
        ordered_quantity=2,
        fulfilled_quantity=1,
    )
    db_session.add(oi)
    db_session.flush()
    f1 = Fulfillment(
        order_id=order.id, external_id="F1", warehouse_id="3PL-NJ-EAST", status="delivered"
    )
    f2 = Fulfillment(
        order_id=order.id, external_id="F2", warehouse_id="3PL-CA-WEST", status="pending"
    )
    db_session.add_all([f1, f2])
    db_session.flush()
    db_session.add(
        FulfillmentLineItem(fulfillment_id=f1.id, order_item_id=oi.id, sku="SKU-P1", quantity=1)
    )
    case = Case(
        tenant_id=DEFAULT_TENANT_ID,
        case_number="FED-9901",
        order_id=order.id,
        exception_type="missing_item",
        status="new",
        priority="medium",
        summary="Only 1 item arrived so far.",
    )
    db_session.add(case)
    db_session.commit()

    run = client.post(f"/api/v1/cases/{case.id}/agent/run", json={}).json()
    assert run["status"] == "completed"
    assert run["result_json"]["recommended_next_action"] == "no_action_required"


def test_agent_cross_tenant_isolation(client: TestClient, unauth_client: TestClient) -> None:
    case_id, _ = _create_short_shipped_case(client)
    login2 = unauth_client.post(
        "/api/v1/auth/login",
        json={"email": "other@secondbrand.example", "password": "DemoPassword123!"},
    )
    assert login2.status_code == 200
    unauth_client.headers.update({"X-CSRF-Token": login2.json()["csrf_token"]})
    resp = unauth_client.post(f"/api/v1/cases/{case_id}/agent/run", json={})
    assert resp.status_code == 404
