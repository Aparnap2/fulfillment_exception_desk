"""Deterministic failure injector and stateful simulated 3PL provider."""

from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Literal

from app.core.exceptions import IntegrationError
from app.infrastructure.integrations.interfaces import WarehouseCommunicationProvider
from app.schemas.integrations import (
    WarehouseFollowUpDispatchResult,
    WarehouseFollowUpPollResult,
)

FailureMode = Literal[
    "none",
    "rate_limit_429",
    "outage_503",
    "server_error_500",
    "expired_credentials_401",
    "timeout",
    "accept_then_drop_response",
]


@dataclass
class SimulatedProviderState:
    """Tracks external actions received by the simulated 3PL to detect duplicates."""

    accepted_actions: dict[str, dict[str, object]] = field(default_factory=dict)
    total_http_attempts: int = 0
    failure_sequence: list[FailureMode] = field(default_factory=list)

    def next_mode(self) -> FailureMode:
        self.total_http_attempts += 1
        if self.failure_sequence:
            return self.failure_sequence.pop(0)
        return "none"


class SimulatedWarehouseProvider(WarehouseCommunicationProvider):
    """Simulates 3PL HTTP behavior including 429, 503, 401, and accept-then-drop."""

    def __init__(self, state: SimulatedProviderState) -> None:
        self.state = state

    def send_follow_up(
        self,
        *,
        case_number: str,
        warehouse_id: str,
        recipient: str | None,
        message: str,
    ) -> WarehouseFollowUpDispatchResult:
        mode = self.state.next_mode()
        idem_key = f"{warehouse_id}:{case_number}:{hash(message)}"

        if mode == "rate_limit_429":
            raise IntegrationError(
                "simulated_3pl",
                "HTTP 429 Too Many Requests (Retry-After: 2)",
                details={"status_code": 429, "retry_after": 2},
            )
        if mode == "outage_503":
            raise IntegrationError(
                "simulated_3pl", "HTTP 503 Service Unavailable", details={"status_code": 503}
            )
        if mode == "server_error_500":
            raise IntegrationError(
                "simulated_3pl", "HTTP 500 Internal Server Error", details={"status_code": 500}
            )
        if mode == "expired_credentials_401":
            raise IntegrationError(
                "simulated_3pl", "HTTP 401 Unauthorized (expired credentials)", details={"status_code": 401}
            )
        if mode == "timeout":
            raise IntegrationError(
                "simulated_3pl", "Network timeout waiting for 3PL", details={"timeout": True}
            )
        if mode == "accept_then_drop_response":
            # Provider actually accepted the action, then network dropped before response!
            self.state.accepted_actions.setdefault(
                idem_key,
                {
                    "case_number": case_number,
                    "warehouse_id": warehouse_id,
                    "accepted_at": datetime.now(UTC).isoformat(),
                },
            )
            raise IntegrationError(
                "simulated_3pl",
                "Connection reset after provider accepted request",
                details={"connection_reset": True},
            )

        self.state.accepted_actions.setdefault(
            idem_key,
            {
                "case_number": case_number,
                "warehouse_id": warehouse_id,
                "accepted_at": datetime.now(UTC).isoformat(),
            },
        )
        return WarehouseFollowUpDispatchResult(
            accepted=True,
            external_reference=f"SIM-WH-{case_number}",
            message="Accepted by simulated 3PL.",
        )

    def poll_follow_up_response(self, *, external_reference: str) -> WarehouseFollowUpPollResult:
        return WarehouseFollowUpPollResult(
            responded=True,
            response=f"Simulated 3PL response for {external_reference}.",
            responded_at=datetime.now(UTC),
        )
