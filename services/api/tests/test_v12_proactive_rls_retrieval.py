"""Tests for event-driven proactive agent, hybrid RRF retrieval, citations, bound approvals, and RLS."""

import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.application.agent.citations import (
    EvidenceCitation,
    Finding,
    sanitize_findings,
    validate_citations,
)
from app.application.services.approval_service import (
    create_approval_request,
    verify_approval_for_execution,
)
from app.application.services.event_service import ingest_and_process_event
from app.core.exceptions import ConflictError, ValidationDomainError
from app.infrastructure.database.models import (
    ActionApproval,
    AgentRun,
    Case,
    ImportJob,
    InboxEvent,
    Order,
    OutboxEvent,
)
from app.infrastructure.database.session import set_tenant_rls_context
from app.infrastructure.retrieval.hybrid_retriever import hybrid_retriever, index_document
from app.schemas.events import EventEnvelope
from app.seed import DEFAULT_TENANT_ID, SECOND_TENANT_ID


def test_proactive_event_triggers_agent_and_resumes_on_warehouse_evidence(
    client: TestClient,
) -> None:
    # Seed short-shipped order via CSV
    csv_body = (
        "external_id,order_number,customer_email,customer_name,currency,order_total,"
        "ordered_at,source,sku,product_name,ordered_quantity,fulfilled_quantity\n"
        "ext-ev-1,ORD-EV-1001,ev@example.com,Eve Lin,USD,120.00,"
        "2026-12-10T10:00:00Z,shopify_csv,SKU-EV-1,Linen Shirt,2,1\n"
    )
    client.post(
        "/api/v1/imports/orders",
        files={"file": ("orders.csv", csv_body.encode("utf-8"), "text/csv")},
    )

    # 1. Ingest complaint.received -> proactively starts AgentRun
    evt1 = {
        "event_id": str(uuid.uuid4()),
        "event_type": "complaint.received",
        "schema_version": 1,
        "tenant_id": str(DEFAULT_TENANT_ID),
        "source": "gorgias",
        "external_event_id": "gorgias-evt-1001",
        "occurred_at": datetime.now(UTC).isoformat(),
        "correlation_id": str(uuid.uuid4()),
        "payload": {
            "order_number": "ORD-EV-1001",
            "customer_claim": "Only 1 Linen Shirt arrived in my box.",
        },
    }
    r1 = client.post("/api/v1/events/ingest", json=evt1)
    assert r1.status_code == 200, r1.text
    assert r1.json()["duplicate"] is False
    assert r1.json()["agent_run_id"] is not None

    # Duplicate event -> deduplicated cleanly
    r_dup = client.post("/api/v1/events/ingest", json=evt1)
    assert r_dup.status_code == 200
    assert r_dup.json()["duplicate"] is True

    # Find case & verify agent paused at waiting_for_approval / waiting_for_external_evidence
    cases = client.get("/api/v1/cases?search=ORD-EV-1001").json()["items"]
    case_id = cases[0]["id"]
    runs = client.get(f"/api/v1/cases/{case_id}/agent/runs").json()
    assert len(runs) == 1
    assert runs[0]["status"] in {"waiting_for_approval", "waiting_for_external_evidence"}

    # 2. Ingest warehouse.evidence_received -> automatically resumes the waiting AgentRun
    evt2 = {
        "event_id": str(uuid.uuid4()),
        "event_type": "warehouse.evidence_received",
        "schema_version": 1,
        "tenant_id": str(DEFAULT_TENANT_ID),
        "source": "3pl_webhook",
        "external_event_id": "3pl-evt-2002",
        "occurred_at": datetime.now(UTC).isoformat(),
        "correlation_id": str(uuid.uuid4()),
        "payload": {
            "case_id": case_id,
            "description": "Scale weight check confirms 1 shirt packed.",
        },
    }
    r2 = client.post("/api/v1/events/ingest", json=evt2)
    assert r2.status_code == 200
    assert r2.json()["agent_run_id"] == runs[0]["id"]


def test_hybrid_rrf_retrieval_and_tenant_isolation(db_session: Session) -> None:
    now = datetime.now(UTC)
    index_document(
        db_session,
        tenant_id=DEFAULT_TENANT_ID,
        case_id=None,
        source_type="warehouse_response",
        source_record_id="ev-t1-1",
        provenance="provider_reported",
        content="Pack station scale weight 0.82 lb confirms Linen Shirt Blue M omitted.",
        observed_at=now,
    )
    index_document(
        db_session,
        tenant_id=SECOND_TENANT_ID,
        case_id=None,
        source_type="warehouse_response",
        source_record_id="ev-t2-1",
        provenance="provider_reported",
        content="Secret Tenant 2 Linen Shirt Blue M pack station record.",
        observed_at=now,
    )
    db_session.commit()

    hits = hybrid_retriever.search(
        db_session,
        tenant_id=DEFAULT_TENANT_ID,
        case_id=None,
        query="Linen Shirt scale weight",
        top_k=5,
    )
    assert len(hits) == 1
    assert hits[0].source_record_id == "ev-t1-1"
    assert hits[0].retrieval_method == "hybrid_rrf"


def test_citation_validation_rejects_fabricated_or_cross_tenant_ids(
    client: TestClient, db_session: Session
) -> None:
    case = client.post(
        "/api/v1/cases",
        json={"exception_type": "missing_item", "priority": "medium", "summary": "Citation test"},
    ).json()
    ev = client.post(
        f"/api/v1/cases/{case['id']}/evidence",
        json={
            "evidence_type": "support_ticket",
            "provenance": "customer_reported",
            "description": "Box was sealed.",
            "source": "gorgias",
        },
    ).json()

    valid_c = EvidenceCitation(
        evidence_id=uuid.UUID(ev["id"]),
        source_type="support_ticket",
        source_id=ev["id"],
        field="description",
        quoted_value="Box was sealed",
    )
    mismatched_c = EvidenceCitation(
        evidence_id=uuid.UUID(ev["id"]),
        source_type="support_ticket",
        source_id=ev["id"],
        field="description",
        quoted_value="Warehouse confirmed 2 items packed",
    )
    fake_c = EvidenceCitation(
        evidence_id=uuid.uuid4(),
        source_type="support_ticket",
        source_id="fake",
        field="description",
    )
    supported, unsupported = validate_citations(
        db_session,
        tenant_id=DEFAULT_TENANT_ID,
        case_id=uuid.UUID(case["id"]),
        citations=[valid_c, mismatched_c, fake_c],
    )
    assert len(supported) == 1
    assert len(unsupported) == 2

    sanitized = sanitize_findings(
        db_session,
        tenant_id=DEFAULT_TENANT_ID,
        case_id=uuid.UUID(case["id"]),
        findings=[
            Finding(
                finding="AI thinks box was tampered.",
                classification="ai_inferred",
                citations=[valid_c],
            )
        ],
    )
    assert sanitized[0].verification_status == "unverified"


def test_payload_bound_approval_rejects_tampered_payload_and_expiry(
    client: TestClient, db_session: Session
) -> None:
    case = client.post(
        "/api/v1/cases",
        json={"exception_type": "missing_item", "priority": "high", "summary": "Approval test"},
    ).json()
    case_id = uuid.UUID(case["id"])

    payload = {"warehouse_id": "3PL-NJ-EAST", "message": "Check bin 12"}
    ap = create_approval_request(
        db_session,
        tenant_id=DEFAULT_TENANT_ID,
        case_id=case_id,
        run_id=None,
        action_type="send_warehouse_followup",
        payload=payload,
    )
    db_session.commit()

    dec = client.post(
        f"/api/v1/cases/{case_id}/approvals/{ap.id}/decide",
        json={"approved": True},
    )
    assert dec.status_code == 200

    # Exact payload passes
    verified = verify_approval_for_execution(
        db_session,
        approval_id=ap.id,
        tenant_id=DEFAULT_TENANT_ID,
        case_id=case_id,
        payload=payload,
    )
    assert verified.status == "approved"

    # Tampered payload -> 409 Conflict
    with pytest.raises(ConflictError):
        verify_approval_for_execution(
            db_session,
            approval_id=ap.id,
            tenant_id=DEFAULT_TENANT_ID,
            case_id=case_id,
            payload={"warehouse_id": "3PL-NJ-EAST", "message": "TAMPERED"},
        )

    # Expired approval -> 422
    ap.expires_at = datetime.now(UTC) - timedelta(minutes=1)
    db_session.commit()
    with pytest.raises(ValidationDomainError):
        verify_approval_for_execution(
            db_session,
            approval_id=ap.id,
            tenant_id=DEFAULT_TENANT_ID,
            case_id=case_id,
            payload=payload,
        )


def test_inbox_dedup_is_tenant_scoped(db_session: Session) -> None:
    """Two tenants using the same external_event_id from the same source must not collide."""
    now = datetime.now(UTC)
    env1 = EventEnvelope(
        event_id=uuid.uuid4(),
        event_type="order.imported",
        schema_version=1,
        tenant_id=DEFAULT_TENANT_ID,
        source="shopify",
        external_event_id="shared-ext-100",
        occurred_at=now,
        correlation_id=uuid.uuid4(),
        payload={},
    )
    env2 = EventEnvelope(
        event_id=uuid.uuid4(),
        event_type="order.imported",
        schema_version=1,
        tenant_id=SECOND_TENANT_ID,
        source="shopify",
        external_event_id="shared-ext-100",
        occurred_at=now,
        correlation_id=uuid.uuid4(),
        payload={},
    )
    _, dup1, _ = ingest_and_process_event(db_session, env1)
    _, dup2, _ = ingest_and_process_event(db_session, env2)
    assert dup1 is False
    assert dup2 is False


def test_postgres_rls_enforces_tenant_isolation_across_all_tables(db_session: Session) -> None:
    """Direct SQL under non-superuser fed_app_user with set_config blocks cross-tenant reads on all 8 RLS tables."""
    now = datetime.now(UTC)
    for tid, suffix in [(DEFAULT_TENANT_ID, "T1"), (SECOND_TENANT_ID, "T2")]:
        c = Case(
            tenant_id=tid,
            case_number=f"FED-RLS-{suffix}",
            exception_type="missing_item",
            status="new",
            priority="low",
            summary=f"{suffix} case",
        )
        o = Order(
            tenant_id=tid,
            external_id=f"ext-rls-{suffix}",
            order_number=f"ORD-RLS-{suffix}",
            customer_email=f"{suffix}@example.com",
            customer_name=suffix,
            currency="USD",
            order_total=Decimal("10.00"),
            ordered_at=now,
            source="shopify",
        )
        db_session.add_all([c, o])
        db_session.flush()
        db_session.add_all(
            [
                ImportJob(tenant_id=tid, source="orders_csv", status="completed"),
                AgentRun(tenant_id=tid, case_id=c.id, goal="test", status="completed"),
                ActionApproval(
                    tenant_id=tid,
                    case_id=c.id,
                    action_type="test",
                    payload_hash=f"h-{suffix}",
                    payload_json={},
                    expires_at=now + timedelta(hours=1),
                ),
                InboxEvent(
                    event_id=uuid.uuid4(),
                    event_type="order.imported",
                    tenant_id=tid,
                    source="shopify",
                    external_event_id=f"rls-evt-{suffix}",
                    correlation_id=uuid.uuid4(),
                    occurred_at=now,
                ),
                OutboxEvent(
                    tenant_id=tid,
                    aggregate_type="case",
                    aggregate_id=str(c.id),
                    event_type="dispatch",
                    idempotency_key=f"rls-out-{suffix}",
                    payload_json={},
                ),
            ]
        )
        index_document(
            db_session,
            tenant_id=tid,
            case_id=c.id,
            source_type="note",
            source_record_id=f"doc-{suffix}",
            provenance="system_derived",
            content=f"{suffix} secret doc",
            observed_at=now,
        )
    db_session.commit()

    rls_tables = [
        "orders",
        "cases",
        "import_jobs",
        "agent_runs",
        "retrieved_documents",
        "action_approvals",
        "inbox_events",
        "outbox_events",
    ]
    db_session.execute(
        text(
            """
            DO $$
            BEGIN
                IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'fed_app_user') THEN
                    CREATE ROLE fed_app_user NOSUPERUSER NOCREATEDB NOCREATEROLE;
                END IF;
            END$$;
            GRANT USAGE ON SCHEMA public TO fed_app_user;
            """
        )
    )
    for tbl in rls_tables:
        db_session.execute(
            text(
                f"""
                GRANT SELECT, INSERT, UPDATE, DELETE ON {tbl} TO fed_app_user;
                ALTER TABLE {tbl} ENABLE ROW LEVEL SECURITY;
                ALTER TABLE {tbl} FORCE ROW LEVEL SECURITY;
                DROP POLICY IF EXISTS tenant_isolation_{tbl} ON {tbl};
                CREATE POLICY tenant_isolation_{tbl} ON {tbl}
                USING (
                    current_setting('app.tenant_id', true) IS NULL
                    OR current_setting('app.tenant_id', true) = ''
                    OR tenant_id = current_setting('app.tenant_id', true)::uuid
                );
                """
            )
        )

    db_session.execute(text("SET LOCAL ROLE fed_app_user"))
    set_tenant_rls_context(db_session, DEFAULT_TENANT_ID)
    for tbl in rls_tables:
        tids = db_session.execute(text(f"SELECT DISTINCT tenant_id FROM {tbl}")).scalars().all()
        assert all(str(t) == str(DEFAULT_TENANT_ID) for t in tids), f"RLS leak in {tbl}: {tids}"
    db_session.rollback()
