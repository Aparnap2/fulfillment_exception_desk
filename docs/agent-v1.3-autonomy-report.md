# V1.3 Agentic Autonomy & Hardening Report

## 1. Agent State Machine

```mermaid
stateDiagram-v2
    [*] --> running: start_agent_investigation
    running --> running: execute permitted tool
    running --> waiting_for_approval: draft follow-up / request human review
    running --> waiting_for_external_evidence: awaiting warehouse reply
    running --> completed: sufficient evidence & conclusion
    running --> timed_out: iteration / tool / wall-clock / cost budget reached
    running --> failed: invalid tool or unrecoverable error
    waiting_for_approval --> running: resume_agent_investigation
    waiting_for_external_evidence --> running: warehouse.evidence_received / resume
    waiting_for_approval --> cancelled: cancel_agent_investigation
    waiting_for_external_evidence --> cancelled: cancel_agent_investigation
    completed --> [*]
    timed_out --> [*]
    failed --> [*]
    cancelled --> [*]
```

## 2. Tool Registry & Autonomy Matrix

| Tool | Level | Permission | Purpose |
| --- | --- | --- | --- |
| `get_order` | L1: Investigate | Read | Order header & timestamps |
| `get_order_items` | L1: Investigate | Read | Ordered SKUs & quantities |
| `get_fulfillments` | L1: Investigate | Read | 3PL fulfillment allocations |
| `get_packages` | L1: Investigate | Read | Physical package statuses |
| `get_tracking_events` | L1: Investigate | Read | Carrier event history |
| `get_customer_complaints` | L1: Investigate | Read | Customer complaint records |
| `get_warehouse_evidence` | L1: Investigate | Read | Warehouse evidence & follow-ups |
| `find_related_cases` | L1: Investigate | Read | Duplicate/related case detection |
| `search_evidence` | L1: Investigate | Read | Hybrid FTS + vector RRF search |
| `compare_fulfillment_quantities` | L1: Investigate | Deterministic | Split/partial/shortage math |
| `validate_evidence_references` | L1: Investigate | Deterministic | Verify persisted evidence IDs |
| `evaluate_tracking_freshness` | L1: Investigate | Deterministic | Stale tracking detection |
| `create_investigation_note` | L2: Coordinate | Restricted Write | Grounded investigation note |
| `create_followup_draft` | L2: Coordinate | Draft Only | Warehouse follow-up draft (requires approval to send) |
| `request_human_review` | L2: Coordinate | Escalation | Pause for human decision |
| *Refunds / Replacements / Case Closure* | L3: Resolve | **Human Only** | Never exposed as agent tools |

## 3. Counterfactual & Behavioral Verification (`tests/test_v13_agentic_autonomy.py`)

- **Test B (Counterfactual Split Shipment):**
  - *Case A (`package 2 = in_transit`):* Agent inspects `get_packages` & `get_tracking_events`, concludes `monitor_in_transit_package` (`completed`), and does **not** draft a warehouse follow-up.
  - *Case B (`package 2 = delivered`, 1 item short):* Agent inspects `get_packages` & `get_warehouse_evidence`, drafts a warehouse follow-up, and pauses at `waiting_for_approval`.
- **Test C (Conflicting Evidence):** Preserves contradiction and pauses at `waiting_for_approval`.
- **Test D (Resume Continuity):** Resuming after warehouse response skips already-completed `get_order_items` / `get_fulfillments` calls and inspects `get_warehouse_evidence`.
- **Test E (Insufficient Information):** Recognizes missing order/SKU context and requests human clarification.
- **Guardrails:** Enforces `max_iterations`, `max_tool_calls`, `max_wall_clock_seconds`, and `max_cost_usd` (`timed_out`).

## 4. Remaining Limitations

- Live 50-case OpenRouter evaluation (`test_live_llm.py`) requires a low-latency paid model for full 50/50 completion within CI timeouts.
- Live Shopify, Gorgias/Zendesk, and 3PL API adapters remain simulated via Mockoon until pilot onboarding.
