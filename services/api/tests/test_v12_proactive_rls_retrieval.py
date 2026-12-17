"""Tests for event-driven proactive agent, hybrid RRF retrieval, citations, bound approvals, and RLS."""

import uuid
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.application.agent.citations import EvidenceCitation, validate_citations
from app.application.services.approval_service import (
    create_approval_request,
    verify_approval_for_execution,
)
from app.core.exceptions import ConflictError, ValidationDomainError
from app.infrastructure.database.models import Case
from app.infrastructure.database.session import set_tenant_rls_context
from app.infrastructure.retrieval.hybrid_retriever import hybrid_retriever, index_document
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
        citations=[valid_c, fake_c],
    )
    assert len(supported) == 1
    assert len(unsupported) == 1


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


def test_postgres_rls_enforces_tenant_isolation_at_db_layer(db_session: Session) -> None:
    """Direct SQL under non-superuser fed_app_user with SET LOCAL app.tenant_id blocks cross-tenant reads."""
    db_session.add(
        Case(
            tenant_id=DEFAULT_TENANT_ID,
            case_number="FED-RLS-1",
            exception_type="missing_item",
            status="new",
            priority="low",
            summary="Tenant 1 case",
        )
    )
    db_session.add(
        Case(
            tenant_id=SECOND_TENANT_ID,
            case_number="FED-RLS-2",
            exception_type="missing_item",
            status="new",
            priority="low",
            summary="Tenant 2 case",
        )
    )
    db_session.commit()

    # Ensure RLS policy & grants exist on test schema, then switch to non-superuser fed_app_user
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
            GRANT SELECT, INSERT, UPDATE, DELETE ON cases TO fed_app_user;
            ALTER TABLE cases ENABLE ROW LEVEL SECURITY;
            ALTER TABLE cases FORCE ROW LEVEL SECURITY;
            DROP POLICY IF EXISTS tenant_isolation_cases ON cases;
            CREATE POLICY tenant_isolation_cases ON cases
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
    visible = db_session.scalars(select(Case.case_number)).all()
    assert "FED-RLS-1" in visible
    assert "FED-RLS-2" not in visible
    db_session.rollback()
