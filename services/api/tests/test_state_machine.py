"""Tests for centralized case state machine."""

import pytest

from app.core.exceptions import InvalidTransitionError
from app.domain.cases.state_machine import CaseStatus, validate_transition


def test_valid_transitions() -> None:
    assert validate_transition("new", "investigating") == CaseStatus.INVESTIGATING
    assert (
        validate_transition("investigating", "waiting_for_warehouse")
        == CaseStatus.WAITING_FOR_WAREHOUSE
    )
    assert (
        validate_transition("waiting_for_warehouse", "evidence_received")
        == CaseStatus.EVIDENCE_RECEIVED
    )
    assert (
        validate_transition("evidence_received", "resolution_proposed")
        == CaseStatus.RESOLUTION_PROPOSED
    )
    assert (
        validate_transition("resolution_proposed", "awaiting_approval")
        == CaseStatus.AWAITING_APPROVAL
    )
    assert (
        validate_transition("awaiting_approval", "executing_resolution")
        == CaseStatus.EXECUTING_RESOLUTION
    )
    assert (
        validate_transition("executing_resolution", "verified_closed")
        == CaseStatus.VERIFIED_CLOSED
    )
    assert validate_transition("verified_closed", "reopened") == CaseStatus.REOPENED


@pytest.mark.parametrize(
    ("current", "target"),
    [
        ("new", "verified_closed"),
        ("new", "awaiting_approval"),
        ("verified_closed", "investigating"),
        ("cancelled", "executing_resolution"),
        ("new", "nonexistent_status"),
    ],
)
def test_invalid_transitions_rejected(current: str, target: str) -> None:
    with pytest.raises(InvalidTransitionError):
        validate_transition(current, target)
