"""V1.1 Security tests: Auth, RBAC, CSRF, tenant isolation, and login rate limiting."""

from datetime import UTC, datetime, timedelta

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.infrastructure.database.models import UserSession


def test_unauthenticated_access_rejected(unauth_client: TestClient) -> None:
    resp = unauth_client.get("/api/v1/cases")
    assert resp.status_code == 401


def test_invalid_credentials_rejected(unauth_client: TestClient) -> None:
    resp = unauth_client.post(
        "/api/v1/auth/login",
        json={"email": "ops.manager@brand.example", "password": "WrongPassword!"},
    )
    assert resp.status_code == 401


def test_csrf_required_on_cookie_mutations(unauth_client: TestClient) -> None:
    login = unauth_client.post(
        "/api/v1/auth/login",
        json={"email": "ops.manager@brand.example", "password": "DemoPassword123!"},
    )
    assert login.status_code == 200

    # Without X-CSRF-Token header -> 403 Forbidden
    resp = unauth_client.post(
        "/api/v1/cases",
        json={"exception_type": "missing_item", "priority": "low", "summary": "CSRF check"},
    )
    assert resp.status_code == 403


def test_expired_and_revoked_sessions_rejected(
    unauth_client: TestClient, db_session: Session
) -> None:
    login = unauth_client.post(
        "/api/v1/auth/login",
        json={"email": "ops.manager@brand.example", "password": "DemoPassword123!"},
    )
    assert login.status_code == 200

    # Expire session in DB
    sess = db_session.scalar(select(UserSession).order_by(UserSession.created_at.desc()))
    assert sess is not None
    sess.expires_at = datetime.now(UTC) - timedelta(minutes=5)
    db_session.commit()

    assert unauth_client.get("/api/v1/auth/me").status_code == 401

    # Login again and logout (revokes session)
    login2 = unauth_client.post(
        "/api/v1/auth/login",
        json={"email": "ops.manager@brand.example", "password": "DemoPassword123!"},
    )
    assert login2.status_code == 200
    unauth_client.post("/api/v1/auth/logout")
    assert unauth_client.get("/api/v1/auth/me").status_code == 401


def test_operator_cannot_approve_resolution_or_access_admin_endpoints(
    unauth_client: TestClient,
) -> None:
    # Login as operator without approval permission
    login = unauth_client.post(
        "/api/v1/auth/login",
        json={"email": "ops.associate@brand.example", "password": "DemoPassword123!"},
    )
    assert login.status_code == 200
    unauth_client.headers.update({"X-CSRF-Token": login.json()["csrf_token"]})

    # Admin-only integration preview -> 403
    assert unauth_client.get("/api/v1/integrations/mockoon/orders/ext-ord-10482").status_code == 403

    # Create case & propose resolution, then attempt approval -> 403
    case = unauth_client.post(
        "/api/v1/cases",
        json={"exception_type": "missing_item", "priority": "medium", "summary": "Test RBAC"},
    ).json()
    res = unauth_client.post(
        f"/api/v1/cases/{case['id']}/resolutions",
        json={"resolution_type": "replacement_recommended", "recommendation": "Ship 1 unit."},
    ).json()

    approve_resp = unauth_client.post(
        f"/api/v1/cases/{case['id']}/resolutions/{res['id']}/approve",
        json={"approved": True},
    )
    assert approve_resp.status_code == 403


def test_cross_tenant_isolation_prevents_enumeration(
    client: TestClient, unauth_client: TestClient
) -> None:
    # Tenant 1 creates a case
    case = client.post(
        "/api/v1/cases",
        json={"exception_type": "missing_item", "priority": "high", "summary": "Tenant 1 secret"},
    ).json()

    # Tenant 2 logs in and tries to access Tenant 1's case -> 404
    login2 = unauth_client.post(
        "/api/v1/auth/login",
        json={"email": "other@secondbrand.example", "password": "DemoPassword123!"},
    )
    assert login2.status_code == 200
    assert unauth_client.get(f"/api/v1/cases/{case['id']}").status_code == 404


def test_login_brute_force_rate_limited(unauth_client: TestClient) -> None:
    statuses = []
    for _ in range(12):
        r = unauth_client.post(
            "/api/v1/auth/login",
            json={"email": "ops.manager@brand.example", "password": "BadPassword"},
        )
        statuses.append(r.status_code)
    assert 429 in statuses
