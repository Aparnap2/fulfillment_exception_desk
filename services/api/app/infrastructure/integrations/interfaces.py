"""Abstract adapter interfaces for external systems (Shopify, 3PL, Gorgias, Warehouse Comms)."""

from abc import ABC, abstractmethod

from app.schemas.integrations import (
    ExternalFulfillmentDTO,
    ExternalOrderDTO,
    ExternalSupportTicketDTO,
    WarehouseFollowUpDispatchResult,
    WarehouseFollowUpPollResult,
)


class EcommerceProvider(ABC):
    """Interface for fetching orders from an ecommerce platform."""

    @abstractmethod
    def fetch_order(self, external_id: str) -> ExternalOrderDTO:
        """Fetch an order by external ID."""


class FulfillmentProvider(ABC):
    """Interface for fetching fulfillment records from a 3PL or OMS."""

    @abstractmethod
    def fetch_fulfillments_for_order(self, order_external_id: str) -> list[ExternalFulfillmentDTO]:
        """Fetch fulfillments for an order."""


class SupportProvider(ABC):
    """Interface for fetching support ticket context (e.g., Gorgias, Zendesk)."""

    @abstractmethod
    def fetch_ticket(self, ticket_id: str) -> ExternalSupportTicketDTO:
        """Fetch support ticket by ID."""


class WarehouseCommunicationProvider(ABC):
    """Interface for sending and polling warehouse investigation follow-ups."""

    @abstractmethod
    def send_follow_up(
        self,
        *,
        case_number: str,
        warehouse_id: str,
        recipient: str | None,
        message: str,
    ) -> WarehouseFollowUpDispatchResult:
        """Dispatch an investigation follow-up to a warehouse."""

    @abstractmethod
    def poll_follow_up_response(
        self,
        *,
        external_reference: str,
    ) -> WarehouseFollowUpPollResult:
        """Poll for a warehouse response using the external reference."""
