"""Mockoon-backed integration adapter implementations."""

from dataclasses import dataclass, field
from datetime import UTC, datetime
from decimal import Decimal

import httpx
from tenacity import retry, retry_if_exception_type, stop_after_attempt, wait_exponential

from app.core.config import get_settings
from app.core.exceptions import IntegrationError
from app.core.logging import get_logger
from app.infrastructure.integrations.interfaces import (
    EcommerceProvider,
    FulfillmentProvider,
    SupportProvider,
    WarehouseCommunicationProvider,
)
from app.schemas.integrations import (
    AdapterStatusRead,
    ExternalFulfillmentDTO,
    ExternalOrderDTO,
    ExternalOrderItemDTO,
    ExternalSupportTicketDTO,
    WarehouseFollowUpDispatchResult,
    WarehouseFollowUpPollResult,
)

logger = get_logger(__name__)


@dataclass
class AdapterMetrics:
    """In-memory status tracker for integration health visibility."""

    last_success: dict[str, datetime] = field(default_factory=dict)
    last_error: dict[str, str] = field(default_factory=dict)

    def record_success(self, adapter_name: str) -> None:
        self.last_success[adapter_name] = datetime.now(UTC)
        self.last_error.pop(adapter_name, None)

    def record_error(self, adapter_name: str, error: str) -> None:
        self.last_error[adapter_name] = error


adapter_metrics = AdapterMetrics()


class BaseMockoonClient:
    """Shared HTTP client with explicit error handling and retry for transient network errors."""

    def __init__(self, adapter_name: str, base_url: str, timeout_seconds: float) -> None:
        self.adapter_name = adapter_name
        self.base_url = base_url.rstrip("/")
        self.timeout_seconds = timeout_seconds

    @retry(
        reraise=True,
        stop=stop_after_attempt(2),
        wait=wait_exponential(multiplier=0.2, min=0.2, max=1.0),
        retry=retry_if_exception_type(httpx.TransportError),
    )
    def _request(
        self,
        method: str,
        path: str,
        *,
        json_body: dict[str, object] | None = None,
    ) -> dict[str, object]:
        url = f"{self.base_url}{path}"
        try:
            with httpx.Client(timeout=self.timeout_seconds) as client:
                response = client.request(method, url, json=json_body)
            if response.status_code >= 400:
                msg = f"HTTP {response.status_code} from {url}"
                adapter_metrics.record_error(self.adapter_name, msg)
                raise IntegrationError(
                    self.adapter_name,
                    msg,
                    details={"status_code": response.status_code, "url": url},
                )
            data = response.json()
            adapter_metrics.record_success(self.adapter_name)
            return data if isinstance(data, dict) else {"items": data}
        except httpx.HTTPError as exc:
            msg = f"Network error calling {url}: {exc}"
            adapter_metrics.record_error(self.adapter_name, msg)
            logger.warning("integration_http_error", adapter=self.adapter_name, url=url, error=str(exc))
            raise IntegrationError(self.adapter_name, msg, details={"url": url}) from exc


class MockoonEcommerceProvider(BaseMockoonClient, EcommerceProvider):
    """Mockoon adapter for ecommerce orders."""

    def __init__(self, base_url: str | None = None, timeout_seconds: float | None = None) -> None:
        settings = get_settings()
        super().__init__(
            "ecommerce_provider",
            base_url or settings.ecommerce_provider_base_url,
            timeout_seconds or settings.integration_timeout_seconds,
        )

    def fetch_order(self, external_id: str) -> ExternalOrderDTO:
        payload = self._request("GET", f"/ecommerce/orders/{external_id}")
        raw_items = payload.get("items", [])
        items = [
            ExternalOrderItemDTO(
                sku=str(item["sku"]),
                product_name=str(item["product_name"]),
                ordered_quantity=int(item["ordered_quantity"]),
                fulfilled_quantity=int(item.get("fulfilled_quantity", 0)),
            )
            for item in (raw_items if isinstance(raw_items, list) else [])
        ]
        return ExternalOrderDTO(
            external_id=str(payload["external_id"]),
            order_number=str(payload["order_number"]),
            customer_email=str(payload["customer_email"]),
            customer_name=str(payload["customer_name"]),
            currency=str(payload.get("currency", "USD")),
            order_total=Decimal(str(payload["order_total"])),
            ordered_at=datetime.fromisoformat(str(payload["ordered_at"]).replace("Z", "+00:00")),
            source=str(payload.get("source", "mockoon_shopify")),
            items=items,
        )


class MockoonFulfillmentProvider(BaseMockoonClient, FulfillmentProvider):
    """Mockoon adapter for 3PL fulfillment records."""

    def __init__(self, base_url: str | None = None, timeout_seconds: float | None = None) -> None:
        settings = get_settings()
        super().__init__(
            "fulfillment_provider",
            base_url or settings.fulfillment_provider_base_url,
            timeout_seconds or settings.integration_timeout_seconds,
        )

    def fetch_fulfillments_for_order(self, order_external_id: str) -> list[ExternalFulfillmentDTO]:
        payload = self._request("GET", f"/fulfillment/orders/{order_external_id}/fulfillments")
        raw_list = payload.get("fulfillments", [])
        if not isinstance(raw_list, list):
            return []
        results: list[ExternalFulfillmentDTO] = []
        for item in raw_list:
            shipped_raw = item.get("shipped_at")
            shipped_at = (
                datetime.fromisoformat(str(shipped_raw).replace("Z", "+00:00"))
                if shipped_raw
                else None
            )
            results.append(
                ExternalFulfillmentDTO(
                    external_id=str(item["external_id"]),
                    order_external_id=str(item.get("order_external_id", order_external_id)),
                    warehouse_id=str(item["warehouse_id"]),
                    tracking_number=item.get("tracking_number"),
                    carrier=item.get("carrier"),
                    shipped_at=shipped_at,
                    status=str(item.get("status", "shipped")),
                )
            )
        return results


class MockoonSupportProvider(BaseMockoonClient, SupportProvider):
    """Mockoon adapter for support tickets."""

    def __init__(self, base_url: str | None = None, timeout_seconds: float | None = None) -> None:
        settings = get_settings()
        super().__init__(
            "support_provider",
            base_url or settings.support_provider_base_url,
            timeout_seconds or settings.integration_timeout_seconds,
        )

    def fetch_ticket(self, ticket_id: str) -> ExternalSupportTicketDTO:
        payload = self._request("GET", f"/support/tickets/{ticket_id}")
        return ExternalSupportTicketDTO(
            external_id=str(payload["external_id"]),
            order_number=str(payload["order_number"]),
            customer_email=str(payload["customer_email"]),
            subject=str(payload["subject"]),
            description=str(payload["description"]),
            created_at=datetime.fromisoformat(str(payload["created_at"]).replace("Z", "+00:00")),
        )


class MockoonWarehouseCommunicationProvider(
    BaseMockoonClient, WarehouseCommunicationProvider
):
    """Mockoon adapter for sending and polling warehouse follow-ups."""

    def __init__(self, base_url: str | None = None, timeout_seconds: float | None = None) -> None:
        settings = get_settings()
        super().__init__(
            "warehouse_comms_provider",
            base_url or settings.warehouse_comms_provider_base_url,
            timeout_seconds or settings.integration_timeout_seconds,
        )

    def send_follow_up(
        self,
        *,
        case_number: str,
        warehouse_id: str,
        recipient: str | None,
        message: str,
    ) -> WarehouseFollowUpDispatchResult:
        payload = self._request(
            "POST",
            "/warehouse/investigations",
            json_body={
                "case_number": case_number,
                "warehouse_id": warehouse_id,
                "recipient": recipient,
                "message": message,
            },
        )
        return WarehouseFollowUpDispatchResult(
            accepted=bool(payload.get("accepted", True)),
            external_reference=str(payload.get("external_reference") or f"WH-REQ-{case_number}"),
            message=str(payload.get("status_message", "Warehouse investigation queued.")),
        )

    def poll_follow_up_response(
        self,
        *,
        external_reference: str,
    ) -> WarehouseFollowUpPollResult:
        payload = self._request("GET", f"/warehouse/investigations/{external_reference}")
        responded = bool(payload.get("responded", False))
        responded_raw = payload.get("responded_at")
        responded_at = (
            datetime.fromisoformat(str(responded_raw).replace("Z", "+00:00"))
            if responded_raw
            else None
        )
        return WarehouseFollowUpPollResult(
            responded=responded,
            response=str(payload["response"]) if payload.get("response") else None,
            responded_at=responded_at,
        )


def check_integrations_status() -> list[AdapterStatusRead]:
    """Probe actual business endpoints for each configured adapter (not just /health)."""
    settings = get_settings()
    adapters = [
        (
            "ecommerce_provider",
            settings.ecommerce_provider_base_url,
            ["GET /ecommerce/orders/{external_id}"],
            "/ecommerce/orders/ORD-10482",
        ),
        (
            "fulfillment_provider",
            settings.fulfillment_provider_base_url,
            ["GET /fulfillment/orders/{order_external_id}/fulfillments"],
            "/fulfillment/orders/ORD-10482/fulfillments",
        ),
        (
            "support_provider",
            settings.support_provider_base_url,
            ["GET /support/tickets/{ticket_id}"],
            "/support/tickets/TKT-9001",
        ),
        (
            "warehouse_comms_provider",
            settings.warehouse_comms_provider_base_url,
            [
                "POST /warehouse/investigations",
                "GET /warehouse/investigations/{external_reference}",
            ],
            "/warehouse/investigations/WH-REQ-1",
        ),
    ]

    results: list[AdapterStatusRead] = []
    for name, base_url, endpoints, probe_path in adapters:
        healthy = False
        err = adapter_metrics.last_error.get(name)
        try:
            with httpx.Client(timeout=2.0) as client:
                resp = client.get(f"{base_url.rstrip('/')}{probe_path}")
                healthy = resp.status_code < 400
                if healthy:
                    adapter_metrics.record_success(name)
                    err = None
                else:
                    err = f"HTTP {resp.status_code} from {probe_path}"
                    adapter_metrics.record_error(name, err)
        except httpx.HTTPError as exc:
            err = f"Unreachable ({exc.__class__.__name__})"
            adapter_metrics.record_error(name, err)

        results.append(
            AdapterStatusRead(
                name=name,
                base_url=base_url,
                healthy=healthy,
                last_successful_request=adapter_metrics.last_success.get(name),
                last_error=err,
                endpoints=endpoints,
            )
        )
    return results
