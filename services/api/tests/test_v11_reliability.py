"""V1.1 Reliability, Failure-Injection, Idempotency, Concurrency, and LLM Safety tests."""

from unittest.mock import patch

from fastapi.testclient import TestClient
from redis.exceptions import ConnectionError as RedisConnectionError
from sqlalchemy.orm import Session

from app.application.services import llm_service
from app.infrastructure.cache.redis_cache import cache_backend
from app.infrastructure.llm.circuit_breaker import llm_circuit_breaker
from app.infrastructure.llm.provider import LLMProvider, LLMProviderError


class FailingLLMProvider(LLMProvider):
    def __init__(self, category: str, retryable: bool) -> None:
        self._category = category
        self._retryable = retryable

    @property
    def provider_name(self) -> str:
        return "failing_stub"

    @property
    def model_name(self) -> str:
        return "stub-model"

    def generate_structured(self, **_kwargs):  # type: ignore[no-untyped-def]
        raise LLMProviderError("Simulated failure", category=self._category, retryable=self._retryable)


class HallucinatingEvidenceLLMProvider(LLMProvider):
    @property
    def provider_name(self) -> str:
        return "hallucinating_stub"

    @property
    def model_name(self) -> str:
        return "stub-model"

    def generate_structured(self, *, response_model, **_kwargs):  # type: ignore[no-untyped-def]
        from decimal import Decimal

        from app.infrastructure.llm.provider import LLMCallUsage

        parsed = response_model.model_validate(
            {
                "facts_established": ["Claimed fact"],
                "discrepancies": ["Short 1"],
                "missing_evidence": [],
                "unverified_assumptions": [],
                "suggested_next_step": "Review",
                "evidence_references": ["00000000-0000-0000-0000-999999999999"],
            }
        )
        return parsed, LLMCallUsage("hallucinating_stub", "stub-model", 10, 10, 10, Decimal("0"))


def test_redis_outage_bypasses_cache_without_breaking_api(client: TestClient) -> None:
    with patch.object(cache_backend, "_get_client", side_effect=RedisConnectionError("Redis down")):
        resp = client.get("/api/v1/dashboard")
        assert resp.status_code == 200
        assert "total_open_cases" in resp.json()


def test_idempotency_key_replay_and_conflict(client: TestClient) -> None:
    headers = {"Idempotency-Key": "idem-case-001"}
    payload = {
        "exception_type": "missing_item",
        "priority": "medium",
        "summary": "Idempotent case creation test.",
    }
    r1 = client.post("/api/v1/cases", json=payload, headers=headers)
    assert r1.status_code == 201
    r2 = client.post("/api/v1/cases", json=payload, headers=headers)
    assert r2.status_code == 201
    assert r2.json()["id"] == r1.json()["id"]

    # Same key + different payload -> 409 Conflict
    r3 = client.post(
        "/api/v1/cases",
        json={**payload, "summary": "Different summary"},
        headers=headers,
    )
    assert r3.status_code == 409


def test_duplicate_webhook_deduplication(client: TestClient) -> None:
    payload = {
        "source": "gorgias",
        "external_event_id": "evt-998877",
        "event_type": "ticket.created",
        "order_number": "ORD-10482",
        "customer_claim": "Missing 1 shirt",
    }
    r1 = client.post("/api/v1/webhooks/support", json=payload)
    assert r1.status_code == 200
    assert r1.json()["duplicate"] is False

    r2 = client.post("/api/v1/webhooks/support", json=payload)
    assert r2.status_code == 200
    assert r2.json()["duplicate"] is True


def test_concurrent_double_approval_prevented(client: TestClient) -> None:
    case = client.post(
        "/api/v1/cases",
        json={"exception_type": "missing_item", "priority": "high", "summary": "Double approve test"},
    ).json()
    res = client.post(
        f"/api/v1/cases/{case['id']}/resolutions",
        json={"resolution_type": "refund_recommended", "recommendation": "Refund $78."},
    ).json()

    a1 = client.post(
        f"/api/v1/cases/{case['id']}/resolutions/{res['id']}/approve",
        json={"approved": True},
    )
    assert a1.status_code == 200

    a2 = client.post(
        f"/api/v1/cases/{case['id']}/resolutions/{res['id']}/approve",
        json={"approved": True},
    )
    assert a2.status_code == 422


def test_llm_timeout_and_circuit_breaker_fallback(db_session: Session) -> None:
    failing = FailingLLMProvider(category="timeout_or_network", retryable=True)
    for _ in range(3):
        res = llm_service.classify_complaint(
            db_session,
            complaint_text="I ordered 2 shirts, only 1 arrived.",
            primary_provider=failing,
        )
        assert res.provider_used == "deterministic_fallback"
        assert res.requires_human_review is True
    assert llm_circuit_breaker.state == "open"


def test_llm_auth_error_does_not_open_circuit_breaker_and_falls_back(db_session: Session) -> None:
    failing = FailingLLMProvider(category="auth_error", retryable=False)
    res = llm_service.classify_complaint(
        db_session,
        complaint_text="Missing item in parcel.",
        primary_provider=failing,
    )
    assert res.provider_used == "deterministic_fallback"
    assert llm_circuit_breaker.state == "closed"


def test_llm_rejects_fabricated_evidence_id(client: TestClient, db_session: Session) -> None:
    from sqlalchemy import select

    from app.infrastructure.database.models import Case

    case_data = client.post(
        "/api/v1/cases",
        json={"exception_type": "missing_item", "priority": "medium", "summary": "Missing item"},
    ).json()
    case = db_session.scalar(select(Case).where(Case.id == case_data["id"]))
    assert case is not None

    res = llm_service.generate_investigation_summary(
        db_session,
        case=case,
        primary_provider=HallucinatingEvidenceLLMProvider(),
    )
    # Hallucinated evidence ID must be rejected and replaced by deterministic fallback
    assert res.provider_used == "deterministic_fallback"
    assert res.evidence_references == []
