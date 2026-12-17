"""Integration adapter status and Mockoon connectivity routes."""

from fastapi import APIRouter, Depends

from app.api.dependencies import (
    get_auth_context,
    get_ecommerce_provider,
    get_fulfillment_provider,
    require_admin,
)
from app.application.services.auth_service import AuthContext
from app.infrastructure.integrations.interfaces import EcommerceProvider, FulfillmentProvider
from app.infrastructure.integrations.mockoon_adapters import check_integrations_status
from app.schemas.integrations import (
    AdapterStatusRead,
    ExternalFulfillmentDTO,
    ExternalOrderDTO,
)

router = APIRouter(prefix="/api/v1/integrations", tags=["integrations"])


@router.get("/status", response_model=list[AdapterStatusRead])
def get_integration_status(
    _ctx: AuthContext = Depends(get_auth_context),
) -> list[AdapterStatusRead]:
    """Check connectivity and recent request status for configured adapters."""
    return check_integrations_status()


@router.get("/mockoon/orders/{external_id}", response_model=ExternalOrderDTO)
def preview_mockoon_order(
    external_id: str,
    _ctx: AuthContext = Depends(require_admin),
    ecommerce_provider: EcommerceProvider = Depends(get_ecommerce_provider),
) -> ExternalOrderDTO:
    """Admin-only preview of an order from the configured EcommerceProvider adapter."""
    return ecommerce_provider.fetch_order(external_id)


@router.get(
    "/mockoon/orders/{order_external_id}/fulfillments",
    response_model=list[ExternalFulfillmentDTO],
)
def preview_mockoon_fulfillments(
    order_external_id: str,
    _ctx: AuthContext = Depends(require_admin),
    fulfillment_provider: FulfillmentProvider = Depends(get_fulfillment_provider),
) -> list[ExternalFulfillmentDTO]:
    """Admin-only preview of fulfillments from the configured FulfillmentProvider adapter."""
    return fulfillment_provider.fetch_fulfillments_for_order(order_external_id)
