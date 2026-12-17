"""Append-only application-level audit trail service."""

from uuid import UUID

from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.infrastructure.database.models import Activity


def resolve_actor(actor: str | None) -> str:
    """Return explicit actor or configured development default operator."""
    if actor and actor.strip():
        return actor.strip()
    return get_settings().dev_default_operator


def record_activity(
    db: Session,
    *,
    case_id: UUID,
    actor: str | None,
    action_type: str,
    description: str,
    metadata: dict[str, object] | None = None,
) -> Activity:
    """Append an immutable audit trail entry within the current DB transaction."""
    entry = Activity(
        case_id=case_id,
        actor=resolve_actor(actor),
        action_type=action_type,
        description=description,
        metadata_json=metadata or {},
    )
    db.add(entry)
    return entry
