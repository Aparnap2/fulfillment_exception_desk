"""Persistent HTTP mutation idempotency service."""

import hashlib
import json
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.exceptions import ConflictError
from app.infrastructure.database.models import IdempotencyRecord


def compute_request_hash(payload: Any) -> str:
    """Compute a deterministic SHA-256 hash for a JSON-serializable payload."""
    canonical = json.dumps(payload, sort_keys=True, default=str)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def check_or_begin_idempotency(
    db: Session,
    *,
    tenant_id: UUID,
    actor_id: str,
    idempotency_key: str | None,
    payload: Any,
    ttl_hours: int = 24,
) -> tuple[IdempotencyRecord | None, dict[str, object] | None, int | None]:
    """Check if an Idempotency-Key was already processed or start a new record.

    Returns:
        (record, stored_body, stored_status)
        If stored_body is not None, the caller should return the stored response immediately.
    """
    if not idempotency_key or not idempotency_key.strip():
        return None, None, None

    key = idempotency_key.strip()
    req_hash = compute_request_hash(payload)
    now = datetime.now(UTC)

    existing = db.scalar(
        select(IdempotencyRecord).where(
            IdempotencyRecord.tenant_id == tenant_id,
            IdempotencyRecord.actor_id == actor_id,
            IdempotencyRecord.idempotency_key == key,
        )
    )
    if existing is not None:
        if existing.request_hash != req_hash:
            raise ConflictError(
                "Idempotency-Key was already used with a different request payload.",
                details={"idempotency_key": key},
            )
        if existing.status == "completed" and existing.response_body is not None:
            return existing, existing.response_body, existing.response_status or 200
        raise ConflictError(
            "A concurrent request with this Idempotency-Key is currently in progress.",
            details={"idempotency_key": key},
        )

    record = IdempotencyRecord(
        tenant_id=tenant_id,
        actor_id=actor_id,
        idempotency_key=key,
        request_hash=req_hash,
        status="processing",
        expires_at=now + timedelta(hours=ttl_hours),
    )
    db.add(record)
    try:
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        raise ConflictError(
            "Concurrent request detected for this Idempotency-Key.",
            details={"idempotency_key": key},
        ) from exc
    return record, None, None


def complete_idempotency(
    db: Session,
    record: IdempotencyRecord | None,
    *,
    response_status: int,
    response_body: dict[str, object],
) -> None:
    """Persist the completed response on the idempotency record."""
    if record is None:
        return
    record.status = "completed"
    record.response_status = response_status
    record.response_body = json.loads(json.dumps(response_body, default=str))
    db.flush()
