"""Tests for CSV import validation, idempotency, and short-shipment detection."""

from fastapi.testclient import TestClient


def test_order_csv_import_validation_idempotency_and_detection(client: TestClient) -> None:
    csv_body = (
        "external_id,order_number,customer_email,customer_name,currency,order_total,ordered_at,source,sku,product_name,ordered_quantity,fulfilled_quantity\n"
        "ext-1,ORD-90001,jane@example.com,Jane Doe,USD,120.00,2026-12-10T10:00:00Z,shopify_csv,SKU-1,Linen Shirt,2,1\n"
        "ext-2,ORD-90002,bad-email,Bad Row,USD,50.00,2026-12-10T10:00:00Z,shopify_csv,SKU-2,Belt,1,1\n"
    )

    resp = client.post(
        "/api/v1/imports/orders",
        files={"file": ("orders.csv", csv_body.encode("utf-8"), "text/csv")},
    )
    assert resp.status_code == 201, resp.text
    job = resp.json()
    assert job["total_rows"] == 2
    assert job["successful_rows"] == 1
    assert job["failed_rows"] == 1
    assert job["status"] == "completed_with_errors"
    assert len(job["error_summary"]) == 1
    assert job["error_summary"][0]["row_number"] == 3

    # Verify short-shipment case was automatically created
    cases_resp = client.get("/api/v1/cases?search=ORD-90001").json()
    assert cases_resp["total"] == 1
    assert cases_resp["items"][0]["exception_type"] == "missing_item"

    # Re-import same CSV idempotently -> must not create duplicate order or duplicate case
    resp2 = client.post(
        "/api/v1/imports/orders",
        files={"file": ("orders.csv", csv_body.encode("utf-8"), "text/csv")},
    )
    assert resp2.status_code == 201
    cases_resp2 = client.get("/api/v1/cases?search=ORD-90001").json()
    assert cases_resp2["total"] == 1


def test_fulfillment_csv_import_and_missing_order_error(client: TestClient) -> None:
    orders_csv = (
        "external_id,order_number,customer_email,customer_name,currency,order_total,ordered_at,source,sku,product_name,ordered_quantity,fulfilled_quantity\n"
        "ext-10,ORD-90010,sam@example.com,Sam Lee,USD,99.00,2026-12-10T10:00:00Z,shopify_csv,SKU-10,Tote,1,1\n"
    )
    client.post(
        "/api/v1/imports/orders",
        files={"file": ("orders.csv", orders_csv.encode("utf-8"), "text/csv")},
    )

    ful_csv = (
        "order_number,external_id,warehouse_id,tracking_number,carrier,shipped_at,status\n"
        "ORD-90010,FUL-90010,3PL-NJ-EAST,1Z999,UPS,2026-12-11T09:00:00Z,delivered\n"
        "ORD-MISSING,FUL-MISSING,3PL-NJ-EAST,1Z000,UPS,2026-12-11T09:00:00Z,delivered\n"
    )
    resp = client.post(
        "/api/v1/imports/fulfillments",
        files={"file": ("fulfillments.csv", ful_csv.encode("utf-8"), "text/csv")},
    )
    assert resp.status_code == 201
    job = resp.json()
    assert job["successful_rows"] == 1
    assert job["failed_rows"] == 1
