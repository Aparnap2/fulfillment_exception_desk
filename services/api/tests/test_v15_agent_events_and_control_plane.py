"""V1.5 Agent-first backend tests: event stream, SSE cursor, execution modes, Command & Approval Centers."""

from decimal import Decimal

from fastapi.testclient import TestClient

from app.application.agent.investigator import (
    AgentDecision,
    AgentPlanner,
    start_agent_investigation,
)
from tests.test_v12_agent import _create_short_shipped_case


class StubLLMPlanner(AgentPlanner):
    """Simulates a real LLM planner dynamically selecting tools and revising plan."""

    def decide(self, state):  # type: ignore[no-untyped-def]
        obs = state["observations"]
        if "get_order_items" not in obs:
            return (
                AgentDecision(
                    action="call_tool",
                    decision_category="gather_context",
                    tool_name="get_order_items",
                    rationale="Inspect ordered SKUs.",
                    current_plan=["Inspect order items", "Compare quantities", "Check evidence"],
                    current_hypothesis="Possible missing item on delivered order.",
                ),
                "openrouter",
                "openrouter/free",
                120,
                45,
                Decimal("0.000100"),
            )
        return (
            AgentDecision(
                action="finish",
                decision_category="conclude",
                rationale="Initial order check complete; requesting human review.",
                current_plan=["Inspect order items", "Request human review"],
                plan_revision_reason="Shortage confirmed; escalate to operator.",
                current_hypothesis="Confirmed 1 unit short-shipped.",
                recommended_next_action="request_human_review",
                stopping_reason="sufficient_evidence",
                pause_status="waiting_for_approval",
            ),
            "openrouter",
            "openrouter/free",
            90,
            30,
            Decimal("0.000080"),
        )


def test_agent_event_stream_sse_and_cursor_resumption(client: TestClient) -> None:
    case_id, _ = _create_short_shipped_case(client)

    run_resp = client.post(f"/api/v1/cases/{case_id}/agent/run", json={})
    assert run_resp.status_code == 201, run_resp.text
    run = run_resp.json()
    assert run["execution_mode"] == "deterministic_fallback"
    assert run["prompt_version"] == "v1.5"

    events_resp = client.get(f"/api/v1/cases/{case_id}/agent/events")
    assert events_resp.status_code == 200
    events = events_resp.json()
    event_types = [e["event_type"] for e in events]
    assert "agent.run.started" in event_types
    assert "agent.tool.selected" in event_types
    assert "agent.tool.completed" in event_types

    # Cursor-based SSE stream (once=true returns immediately after delivering events)
    first_seq = events[0]["sequence_number"]
    sse_resp = client.get(
        f"/api/v1/cases/{case_id}/agent/stream?once=true",
        headers={"Last-Event-ID": str(first_seq)},
    )
    assert sse_resp.status_code == 200
    assert "text/event-stream" in sse_resp.headers["content-type"]
    assert f"id: {events[-1]['sequence_number']}" in sse_resp.text
    assert f"id: {first_seq}\n" not in sse_resp.text


def test_llm_execution_mode_and_plan_revision_events(
    client: TestClient, db_session  # type: ignore[no-untyped-def]
) -> None:
    case_id, _ = _create_short_shipped_case(client)
    from uuid import UUID

    run = start_agent_investigation(
        db_session,
        tenant_id=UUID("00000000-0000-0000-0000-000000000001"),
        case_id=UUID(case_id),
        actor="test@example.com",
        planner=StubLLMPlanner(),
    )
    assert run.execution_mode == "llm_agent"
    assert run.model_name == "openrouter/free"
    assert run.stopping_reason == "sufficient_evidence"
    assert len(run.current_plan_json) == 2

    events = client.get(f"/api/v1/cases/{case_id}/agent/events").json()
    types = [e["event_type"] for e in events]
    assert "agent.plan.created" in types
    assert "agent.plan.revised" in types
    assert "agent.hypothesis.updated" in types
    assert "agent.approval.requested" in types


def test_command_center_tools_and_global_approvals(client: TestClient) -> None:
    case_id, _ = _create_short_shipped_case(client)
    client.post(f"/api/v1/cases/{case_id}/agent/run", json={})
    client.post(
        f"/api/v1/cases/{case_id}/approvals",
        json={"action_type": "send_warehouse_followup", "payload": {"warehouse_id": "3PL-NJ-EAST"}},
    )

    cc = client.get("/api/v1/agent/command-center")
    assert cc.status_code == 200
    body = cc.json()
    assert body["metrics"]["pending_human_approvals"] >= 1
    assert len(body["recent_runs"]) >= 1

    tools = client.get("/api/v1/agent/tools")
    assert tools.status_code == 200
    assert any(t["name"] == "compare_fulfillment_quantities" for t in tools.json())

    approvals = client.get("/api/v1/approvals?status_filter=pending")
    assert approvals.status_code == 200
    assert len(approvals.json()) >= 1
    assert approvals.json()[0]["case_number"]

    explorer = client.get(f"/api/v1/cases/{case_id}/agent/explorer")
    assert explorer.status_code == 200
    ex = explorer.json()
    assert len(ex["runs"]) >= 1
    assert len(ex["events"]) >= 1
    assert len(ex["trace_spans"]) >= 1
    assert len(ex["findings"]) >= 1
