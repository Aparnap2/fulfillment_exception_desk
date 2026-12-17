"""Tests for dashboard metrics, duplicate case prevention, and error responses."""

from fastapi.testclient import TestClient


def test_dashboard_metrics_reflect_persisted_cases(client: TestClient) -> None:
    empty_dash = client.get("/api/v1/dashboard").json()
    assert empty_dash["total_open_cases"] == 0

    client.post(
        "/api/v1/cases",
        json={
            "exception_type": "missing_item",
            "priority": "high",
            "summary": "Missing item 1.",
        },
    )
    dash = client.get("/api/v1/dashboard").json()
    assert dash["total_open_cases"] == 1
    assert dash["new_cases"] == 1


def test_duplicate_open_case_for_same_order_is_rejected(client: TestClient) -> None:
    orders_csv = (
        "external_id,order_number,customer_email,customer_name,currency,order_total,ordered_at,source,sku,product_name,ordered_quantity,fulfilled_quantity\n"
        "ext-55,ORD-55555,pat@example.com,Pat Kim,USD,80.00,2026-12-10T10:00:00Z,shopify_csv,SKU-55,Scarf,1,1\n"
    )
    client.post(
        "/api/v1/imports/orders",
        files={"file": ("orders.csv", orders_csv.encode("utf-8"), "text/csv")},
    )

    first = client.post(
        "/api/v1/cases",
        json={
            "order_number": "ORD-55555",
            "exception_type": "missing_item",
            "priority": "medium",
            "summary": "First complaint for ORD-55555.",
        },
    )
    assert first.status_code == 201

    duplicate = client.post(
        "/api/v1/cases",
        json={
            "order_number": "ORD-55555",
            "exception_type": "missing_item",
            "priority": "medium",
            "summary": "Duplicate complaint for ORD-55555.",
        },
    )
    assert duplicate.status_code == 409
    assert duplicate.json()["code"] == "conflict"


def test_health_and_not_found_error_format(client: TestClient) -> None:
    health = client.get("/api/v1/health")
    assert health.status_code == 200
    assert health.json()["status"] == "ok"

    missing = client.get("/api/v1/cases/00000000-0000-0000-0000-000000000000")
    assert missing.status_code == 404
    assert missing.json()["code"] == "not_found"
