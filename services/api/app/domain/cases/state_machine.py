"""Centralized Case lifecycle state machine."""

from enum import StrEnum

from app.core.exceptions import InvalidTransitionError


class CaseStatus(StrEnum):
    """Explicit case lifecycle statuses."""

    NEW = "new"
    CONTEXT_GATHERING = "context_gathering"
    INVESTIGATING = "investigating"
    WAITING_FOR_WAREHOUSE = "waiting_for_warehouse"
    EVIDENCE_RECEIVED = "evidence_received"
    RESOLUTION_PROPOSED = "resolution_proposed"
    AWAITING_APPROVAL = "awaiting_approval"
    EXECUTING_RESOLUTION = "executing_resolution"
    VERIFIED_CLOSED = "verified_closed"
    UNABLE_TO_RESOLVE = "unable_to_resolve"
    CANCELLED = "cancelled"
    DUPLICATE = "duplicate"
    REOPENED = "reopened"


CLOSED_STATUSES: frozenset[CaseStatus] = frozenset(
    {
        CaseStatus.VERIFIED_CLOSED,
        CaseStatus.UNABLE_TO_RESOLVE,
        CaseStatus.CANCELLED,
        CaseStatus.DUPLICATE,
    }
)

OPEN_STATUSES: frozenset[CaseStatus] = frozenset(CaseStatus) - CLOSED_STATUSES

ALLOWED_TRANSITIONS: dict[CaseStatus, frozenset[CaseStatus]] = {
    CaseStatus.NEW: frozenset(
        {
            CaseStatus.CONTEXT_GATHERING,
            CaseStatus.INVESTIGATING,
            CaseStatus.DUPLICATE,
            CaseStatus.CANCELLED,
        }
    ),
    CaseStatus.CONTEXT_GATHERING: frozenset(
        {
            CaseStatus.INVESTIGATING,
            CaseStatus.WAITING_FOR_WAREHOUSE,
            CaseStatus.DUPLICATE,
            CaseStatus.CANCELLED,
        }
    ),
    CaseStatus.INVESTIGATING: frozenset(
        {
            CaseStatus.WAITING_FOR_WAREHOUSE,
            CaseStatus.EVIDENCE_RECEIVED,
            CaseStatus.RESOLUTION_PROPOSED,
            CaseStatus.UNABLE_TO_RESOLVE,
            CaseStatus.DUPLICATE,
            CaseStatus.CANCELLED,
        }
    ),
    CaseStatus.WAITING_FOR_WAREHOUSE: frozenset(
        {
            CaseStatus.EVIDENCE_RECEIVED,
            CaseStatus.INVESTIGATING,
            CaseStatus.RESOLUTION_PROPOSED,
            CaseStatus.UNABLE_TO_RESOLVE,
            CaseStatus.CANCELLED,
        }
    ),
    CaseStatus.EVIDENCE_RECEIVED: frozenset(
        {
            CaseStatus.INVESTIGATING,
            CaseStatus.WAITING_FOR_WAREHOUSE,
            CaseStatus.RESOLUTION_PROPOSED,
            CaseStatus.UNABLE_TO_RESOLVE,
        }
    ),
    CaseStatus.RESOLUTION_PROPOSED: frozenset(
        {
            CaseStatus.AWAITING_APPROVAL,
            CaseStatus.EXECUTING_RESOLUTION,
            CaseStatus.INVESTIGATING,
            CaseStatus.VERIFIED_CLOSED,
        }
    ),
    CaseStatus.AWAITING_APPROVAL: frozenset(
        {
            CaseStatus.EXECUTING_RESOLUTION,
            CaseStatus.INVESTIGATING,
            CaseStatus.RESOLUTION_PROPOSED,
            CaseStatus.CANCELLED,
        }
    ),
    CaseStatus.EXECUTING_RESOLUTION: frozenset(
        {
            CaseStatus.VERIFIED_CLOSED,
            CaseStatus.INVESTIGATING,
            CaseStatus.UNABLE_TO_RESOLVE,
        }
    ),
    CaseStatus.VERIFIED_CLOSED: frozenset({CaseStatus.REOPENED}),
    CaseStatus.UNABLE_TO_RESOLVE: frozenset({CaseStatus.REOPENED}),
    CaseStatus.CANCELLED: frozenset({CaseStatus.REOPENED}),
    CaseStatus.DUPLICATE: frozenset({CaseStatus.REOPENED}),
    CaseStatus.REOPENED: frozenset(
        {
            CaseStatus.CONTEXT_GATHERING,
            CaseStatus.INVESTIGATING,
            CaseStatus.WAITING_FOR_WAREHOUSE,
            CaseStatus.RESOLUTION_PROPOSED,
            CaseStatus.CANCELLED,
        }
    ),
}


def validate_transition(current_status: str, target_status: str) -> CaseStatus:
    """Validate that a transition from current_status to target_status is permitted."""
    try:
        current = CaseStatus(current_status)
        target = CaseStatus(target_status)
    except ValueError as exc:
        raise InvalidTransitionError(current_status, target_status) from exc

    if target not in ALLOWED_TRANSITIONS.get(current, frozenset()):
        raise InvalidTransitionError(current.value, target.value)
    return target
