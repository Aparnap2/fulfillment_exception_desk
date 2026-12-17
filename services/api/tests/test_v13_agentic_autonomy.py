"""V1.3 Agentic Autonomy Verification: Tests A-E, Counterfactual Evaluation, and Budget Guardrails."""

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
    Evidence,
    Fulfillment,
    FulfillmentLineItem,
    Order,
    OrderItem,
    Package,
    WarehouseFollowUp,
)
from app.seed import DEFAULT_TENANT_ID


class CostlyPlanner(AgentPlanner):
    def decide(self, state):  # type: ignore[no-untyped-def]
        return (
            AgentDecision(
                action="call_tool",
                decision_category="gather_context",
                tool_name="get_order",
                rationale="Simulate expensive model call.",
            ),
            "stub",
            "expensive-model",
            1000,
            1000,
            Decimal("0.60"),
        )


def _setup_counterfactual_split_order(
    db: Session, *, suffix: str, second_pkg_status: str, second_ful_qty: int
) -> Case:
    order = Order(
        tenant_id=DEFAULT_TENANT_ID,
        external_id=f"ext-cf-{suffix}",
        order_number=f"ORD-CF-{suffix}",
        customer_email=f"cf-{suffix}@example.com",
        customer_name="Counterfactual Customer",
        currency="USD",
        order_total=Decimal("156.00"),
        ordered_at=datetime.now(UTC),
        source="shopify",
    )
    db.add(order)
    db.flush()
    oi = OrderItem(
        order_id=order.id,
        sku="APP-LINEN-SHIRT-BLU-M",
        product_name="Linen Shirt — Blue / M",
        ordered_quantity=2,
        fulfilled_quantity=1 + second_ful_qty,
    )
    db.add(oi)
    db.flush()

    f1 = Fulfillment(
        order_id=order.id,
        external_id=f"FUL-CF-1-{suffix}",
        warehouse_id="3PL-NJ-EAST",
        status="delivered",
    )
    f2 = Fulfillment(
        order_id=order.id,
        external_id=f"FUL-CF-2-{suffix}",
        warehouse_id="3PL-CA-WEST",
        status=second_pkg_status,
    )
    db.add_all([f1, f2])
    db.flush()

    db.add(
        FulfillmentLineItem(
            fulfillment_id=f1.id, order_item_id=oi.id, sku="APP-LINEN-SHIRT-BLU-M", quantity=1
        )
    )
    if second_ful_qty > 0:
        db.add(
            FulfillmentLineItem(
                fulfillment_id=f2.id,
                order_item_id=oi.id,
                sku="APP-LINEN-SHIRT-BLU-M",
                quantity=second_ful_qty,
            )
        )
    db.add(
        Package(
            fulfillment_id=f1.id,
            tracking_number=f"1ZCF1{suffix}",
            carrier="UPS",
            status="delivered",
        )
    )
    db.add(
        Package(
            fulfillment_id=f2.id,
            tracking_number=f"1ZCF2{suffix}",
            carrier="UPS",
            status=second_pkg_status,
        )
    )
    case = Case(
        tenant_id=DEFAULT_TENANT_ID,
        case_number=f"FED-CF-{suffix}",
        order_id=order.id,
        exception_type="missing_item",
        status="new",
        priority="high",
        summary="Customer reports only 1 Linen Shirt arrived.",
    )
    db.add(case)
    db.commit()
    return case


def test_counterfactual_in_transit_vs_delivered_changes_agent_plan_and_outcome(
    client: TestClient, db_session: Session
) -> None:
    """Test B (Counterfactual): Case A (pkg2=in_transit) vs Case B (pkg2=delivered, short 1)."""
    case_a = _setup_counterfactual_split_order(
        db_session, suffix="A", second_pkg_status="in_transit", second_ful_qty=1
    )
    case_b = _setup_counterfactual_split_order(
        db_session, suffix="B", second_pkg_status="delivered", second_ful_qty=0
    )

    run_a = client.post(f"/api/v1/cases/{case_a.id}/agent/run", json={}).json()
    tools_a = [s["tool_name"] for s in run_a["steps"]]
    assert "get_packages" in tools_a
    assert "create_followup_draft" not in tools_a
    assert run_a["status"] == "completed"
    assert run_a["result_json"]["recommended_next_action"] == "monitor_in_transit_package"

    run_b = client.post(f"/api/v1/cases/{case_b.id}/agent/run", json={}).json()
    tools_b = [s["tool_name"] for s in run_b["steps"]]
    assert "get_packages" in tools_b
    assert "get_warehouse_evidence" in tools_b
    assert "create_followup_draft" in tools_b
    assert run_b["status"] == "waiting_for_approval"


def test_c_conflicting_warehouse_evidence_escalates_for_human_review(
    client: TestClient, db_session: Session
) -> None:
    """Test C: Warehouse claims complete packing, but fulfillment records show shortage."""
    case = _setup_counterfactual_split_order(
        db_session, suffix="C", second_pkg_status="delivered", second_ful_qty=0
    )
    db_session.add(
        Evidence(
            case_id=case.id,
            evidence_type="warehouse_statement",
            provenance="provider_reported",
            description="Warehouse claims both shirts were packed, no photo attached.",
            source="3pl_email",
        )
    )
    db_session.add(
        WarehouseFollowUp(
            case_id=case.id,
            warehouse_id="3PL-NJ-EAST",
            message="Verify pack.",
            status="resolved",
            response="Both items packed per picker.",
        )
    )
    db_session.commit()

    run = client.post(f"/api/v1/cases/{case.id}/agent/run", json={}).json()
    assert run["status"] == "waiting_for_approval"
    assert run["result_json"]["recommended_next_action"] == "replacement_recommended"


def test_d_resume_continuity_does_not_repeat_earlier_tools(
    client: TestClient, db_session: Session
) -> None:
    """Test D: Resumed investigation does not re-run get_order_items or get_fulfillments."""
    case = _setup_counterfactual_split_order(
        db_session, suffix="D", second_pkg_status="delivered", second_ful_qty=0
    )
    run1 = client.post(f"/api/v1/cases/{case.id}/agent/run", json={}).json()
    initial_step_count = len(run1["steps"])
    assert run1["status"] == "waiting_for_approval"

    fu_id = client.get(f"/api/v1/cases/{case.id}").json()["follow_ups"][0]["id"]
    client.post(
        f"/api/v1/cases/{case.id}/follow-ups/{fu_id}/response",
        json={"response": "Confirmed 1 shirt short.", "mark_resolved": True},
    )
    run2 = client.post(
        f"/api/v1/cases/{case.id}/agent/runs/{run1['id']}/resume",
        json={"event_note": "Warehouse response recorded."},
    ).json()
    new_steps = run2["steps"][initial_step_count:]
    new_tools = [s["tool_name"] for s in new_steps]
    assert "get_order_items" not in new_tools
    assert "get_fulfillments" not in new_tools
    assert "get_warehouse_evidence" in new_tools


def test_e_insufficient_information_requests_clarification(client: TestClient) -> None:
    """Test E: Complaint with no linked order/SKU requests human clarification."""
    case = client.post(
        "/api/v1/cases",
        json={
            "exception_type": "missing_item",
            "priority": "medium",
            "summary": "Something was missing from my box.",
        },
    ).json()
    run = client.post(f"/api/v1/cases/{case['id']}/agent/run", json={}).json()
    assert run["status"] == "waiting_for_approval"
    assert run["result_json"]["recommended_next_action"] == "request_customer_clarification"


def test_cost_budget_guardrail_stops_run(client: TestClient, db_session: Session) -> None:
    """Verify per-run cost budget stops an expensive run cleanly as timed_out."""
    case = _setup_counterfactual_split_order(
        db_session, suffix="COST", second_pkg_status="delivered", second_ful_qty=0
    )
    run = start_agent_investigation(
        db_session,
        tenant_id=DEFAULT_TENANT_ID,
        case_id=case.id,
        actor="test@brand.example",
        planner=CostlyPlanner(),
    )
    assert run.status == "timed_out"
    assert run.estimated_cost_usd >= Decimal("0.50")
