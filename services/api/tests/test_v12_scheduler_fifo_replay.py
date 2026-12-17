"""Tests for selective FIFO job partitioning, idempotent scheduled sweeps, and event replay."""

import uuid
from datetime import UTC, datetime, timedelta

from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.application.services.scheduler_service import (
    sweep_overdue_warehouse_followups,
    sweep_stale_tracking,
)
from app.infrastructure.database.models import (
    ActionApproval,
    Case,
    WarehouseFollowUp,
)
from app.infrastructure.jobs.job_queue import claim_next_job_partitioned, enqueue_job
from app.seed import DEFAULT_TENANT_ID


def test_selective_fifo_blocks_same_partition_allows_different_partitions(
    db_session: Session,
) -> None:
    j1 = enqueue_job(
        db_session,
        job_type="order_sync",
        idempotency_key="fifo-1",
        payload={"partition_key": "t1:order:A"},
    )
    enqueue_job(
        db_session,
        job_type="order_sync",
        idempotency_key="fifo-2",
        payload={"partition_key": "t1:order:A"},
    )
    j3 = enqueue_job(
        db_session,
        job_type="order_sync",
        idempotency_key="fifo-3",
        payload={"partition_key": "t1:order:B"},
    )
    db_session.commit()

    claimed1 = claim_next_job_partitioned(db_session)
    assert claimed1 is not None and claimed1.id == j1.id

    # Second job for order:A must wait; job for order:B proceeds concurrently!
    claimed2 = claim_next_job_partitioned(db_session)
    assert claimed2 is not None and claimed2.id == j3.id

    claimed3 = claim_next_job_partitioned(db_session)
    assert claimed3 is None

    # Poison job fails & dead-letters -> must NOT permanently block order:A's second job
    from app.infrastructure.jobs.job_queue import mark_job_failed

    claimed1.max_attempts = 1
    mark_job_failed(db_session, claimed1, "Poison payload")
    db_session.commit()
    assert claimed1.status == "dead_letter"

    unblocked = claim_next_job_partitioned(db_session)
    assert unblocked is not None and unblocked.idempotency_key == "fifo-2"


def test_idempotent_overdue_warehouse_sweep_and_stale_tracking(db_session: Session) -> None:
    case = Case(
        tenant_id=DEFAULT_TENANT_ID,
        case_number="FED-SWEEP-1",
        exception_type="missing_item",
        status="waiting_for_warehouse",
        priority="high",
        summary="Overdue sweep test",
    )
    db_session.add(case)
    db_session.flush()

    fu = WarehouseFollowUp(
        case_id=case.id,
        warehouse_id="3PL-NJ-EAST",
        message="Check pack.",
        status="waiting_for_response",
        due_at=datetime.now(UTC) - timedelta(hours=4),
    )
    db_session.add(fu)
    db_session.commit()

    count1 = sweep_overdue_warehouse_followups(db_session)
    assert count1 == 1
    db_session.refresh(fu)
    assert fu.status == "overdue"

    # Second sweep is idempotent (creates 0 duplicate approvals)
    count2 = sweep_overdue_warehouse_followups(db_session)
    assert count2 == 0
    ap_count = db_session.scalar(
        select(func.count())
        .select_from(ActionApproval)
        .where(ActionApproval.case_id == case.id)
    )
    assert ap_count == 1
    assert sweep_stale_tracking(db_session) == 0


def test_admin_event_replay(client: TestClient) -> None:
    evt_id = str(uuid.uuid4())
    evt = {
        "event_id": evt_id,
        "event_type": "complaint.received",
        "schema_version": 1,
        "tenant_id": str(DEFAULT_TENANT_ID),
        "source": "gorgias",
        "external_event_id": f"replay-{evt_id}",
        "occurred_at": datetime.now(UTC).isoformat(),
        "correlation_id": str(uuid.uuid4()),
        "payload": {"order_number": "ORD-REPLAY-1", "customer_claim": "Missing scarf."},
    }
    r1 = client.post("/api/v1/events/ingest", json=evt)
    assert r1.status_code == 200

    replay = client.post(f"/api/v1/events/{evt_id}/replay")
    assert replay.status_code == 200
    assert replay.json()["processing_status"] == "processed"
