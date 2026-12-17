"""PostgreSQL-backed background job queue using FOR UPDATE SKIP LOCKED."""

from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.infrastructure.database.models import BackgroundJob


def enqueue_job(
    db: Session,
    *,
    job_type: str,
    idempotency_key: str,
    payload: dict[str, object],
    max_attempts: int = 5,
) -> BackgroundJob:
    """Enqueue a job idempotently within the caller's transaction."""
    existing = db.scalar(
        select(BackgroundJob).where(BackgroundJob.idempotency_key == idempotency_key)
    )
    if existing is not None:
        return existing

    job = BackgroundJob(
        job_type=job_type,
        idempotency_key=idempotency_key,
        payload_json=payload,
        status="pending",
        attempts=0,
        max_attempts=max_attempts,
        next_run_at=datetime.now(UTC),
    )
    db.add(job)
    return job


def claim_next_job(db: Session) -> BackgroundJob | None:
    """Claim one due pending job using row-level lock with SKIP LOCKED."""
    now = datetime.now(UTC)
    stmt = (
        select(BackgroundJob)
        .where(
            BackgroundJob.status == "pending",
            BackgroundJob.next_run_at <= now,
        )
        .order_by(BackgroundJob.next_run_at.asc())
        .with_for_update(skip_locked=True)
        .limit(1)
    )
    job = db.scalar(stmt)
    if job is None:
        return None

    job.status = "running"
    job.attempts += 1
    job.updated_at = now
    db.flush()
    return job


def mark_job_completed(db: Session, job: BackgroundJob) -> None:
    """Mark job as completed."""
    job.status = "completed"
    job.updated_at = datetime.now(UTC)
    db.flush()


def mark_job_failed(db: Session, job: BackgroundJob, error: str) -> None:
    """Schedule bounded exponential backoff retry or move to dead_letter."""
    now = datetime.now(UTC)
    job.last_error = error[:2000]
    job.updated_at = now
    if job.attempts >= job.max_attempts:
        job.status = "dead_letter"
    else:
        backoff_seconds = min(300, 2**job.attempts)
        job.status = "pending"
        job.next_run_at = now + timedelta(seconds=backoff_seconds)
    db.flush()


def recover_stale_jobs(db: Session, *, lease_timeout_seconds: int = 300) -> int:
    """Recover jobs stuck in 'running' after a worker crash."""
    now = datetime.now(UTC)
    cutoff = now - timedelta(seconds=lease_timeout_seconds)
    stale = db.scalars(
        select(BackgroundJob)
        .where(
            BackgroundJob.status == "running",
            BackgroundJob.updated_at <= cutoff,
        )
        .with_for_update(skip_locked=True)
    ).all()
    for job in stale:
        job.status = "pending" if job.attempts < job.max_attempts else "dead_letter"
        job.last_error = "Recovered from expired worker lease."
        job.updated_at = now
    db.flush()
    return len(stale)


def replay_dead_letter_job(db: Session, job: BackgroundJob) -> BackgroundJob:
    """Safely reset a dead-lettered job for manual operator replay."""
    job.status = "pending"
    job.attempts = 0
    job.next_run_at = datetime.now(UTC)
    job.last_error = None
    job.updated_at = datetime.now(UTC)
    db.flush()
    return job


def claim_next_job_partitioned(db: Session) -> BackgroundJob | None:
    """Selective FIFO: claim next due job only if no other job with the same partition_key is running."""
    now = datetime.now(UTC)
    running_partitions = {
        str(j.payload_json.get("partition_key"))
        for j in db.scalars(select(BackgroundJob).where(BackgroundJob.status == "running")).all()
        if j.payload_json.get("partition_key")
    }
    candidates = db.scalars(
        select(BackgroundJob)
        .where(
            BackgroundJob.status == "pending",
            BackgroundJob.next_run_at <= now,
        )
        .order_by(BackgroundJob.created_at.asc())
        .with_for_update(skip_locked=True)
        .limit(20)
    ).all()

    for job in candidates:
        pkey = job.payload_json.get("partition_key")
        if pkey and str(pkey) in running_partitions:
            continue
        job.status = "running"
        job.attempts += 1
        job.updated_at = now
        db.flush()
        return job
    return None
