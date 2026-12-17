"""Pytest fixtures using real PostgreSQL test database and authenticated sessions."""

import os
from collections.abc import Generator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

TEST_DB_URL = os.getenv(
    "TEST_DATABASE_URL",
    "postgresql+psycopg://fed_user:fed_dev_password@localhost:5432/fulfillment_exception_desk_test",
)

engine = create_engine(TEST_DB_URL, pool_pre_ping=True)
TestingSessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)

from app.core.config import get_settings  # noqa: E402
from app.infrastructure.cache.rate_limiter import rate_limiter  # noqa: E402
from app.infrastructure.cache.redis_cache import cache_backend  # noqa: E402
from app.infrastructure.database.session import Base, get_db  # noqa: E402
from app.infrastructure.llm.circuit_breaker import llm_circuit_breaker  # noqa: E402
from app.main import app  # noqa: E402
from app.seed import ensure_demo_auth_bootstrap  # noqa: E402


@pytest.fixture(autouse=True)
def _isolate_unit_tests_from_live_llm() -> Generator[None, None, None]:
    """Ensure standard pytest runs stay fast and deterministic instead of calling live OpenRouter."""
    if os.getenv("RUN_LIVE_LLM_TESTS", "").lower() == "true":
        yield
        return
    settings = get_settings()
    orig_llm_key = settings.llm_api_key
    orig_or_key = settings.openrouter_api_key
    settings.llm_api_key = ""
    settings.openrouter_api_key = ""
    try:
        yield
    finally:
        settings.llm_api_key = orig_llm_key
        settings.openrouter_api_key = orig_or_key


@pytest.fixture(scope="session", autouse=True)
def setup_test_schema() -> Generator[None, None, None]:
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    yield
    Base.metadata.drop_all(bind=engine)


@pytest.fixture()
def db_session() -> Generator[Session, None, None]:
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    rate_limiter._local_buckets.clear()
    try:
        client_r = cache_backend._get_client()
        keys = client_r.keys("fed:*")
        if keys:
            client_r.delete(*keys)
    except Exception:
        pass
    llm_circuit_breaker.record_success()
    db = TestingSessionLocal()
    try:
        ensure_demo_auth_bootstrap(db)
        db.commit()
        yield db
    finally:
        db.close()


@pytest.fixture()
def unauth_client(db_session: Session) -> Generator[TestClient, None, None]:
    def override_get_db() -> Generator[Session, None, None]:
        yield db_session

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()


@pytest.fixture()
def client(unauth_client: TestClient) -> TestClient:
    """Authenticated admin client with session cookie and X-CSRF-Token header."""
    resp = unauth_client.post(
        "/api/v1/auth/login",
        json={"email": "ops.manager@brand.example", "password": "DemoPassword123!"},
    )
    assert resp.status_code == 200, resp.text
    csrf_token = resp.json()["csrf_token"]
    unauth_client.headers.update({"X-CSRF-Token": csrf_token})
    return unauth_client
