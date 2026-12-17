"""Application configuration loaded from environment variables."""

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Typed application settings validated at startup."""

    model_config = SettingsConfigDict(
        env_file=(".env", "../../.env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_env: Literal["development", "test", "production"] = "development"
    app_name: str = "Fulfillment Exception Desk"
    log_level: str = "INFO"

    database_url: str = Field(
        default="postgresql+psycopg://fed_user:fed_dev_password@localhost:5432/fulfillment_exception_desk"
    )

    # Redis (disposable cache & rate limiting)
    redis_url: str = "redis://localhost:6379/0"
    redis_connect_timeout_seconds: float = 1.5
    redis_socket_timeout_seconds: float = 1.5
    redis_max_connections: int = 20

    # Security & Sessions
    session_cookie_name: str = "fed_session"
    csrf_cookie_name: str = "fed_csrf"
    session_ttl_hours: int = 12
    cookie_secure: bool = False
    cookie_samesite: Literal["lax", "strict", "none"] = "lax"
    auth_login_rate_limit_per_min: int = 10
    api_rate_limit_per_min: int = 120
    llm_rate_limit_per_min: int = 20

    api_host: str = "0.0.0.0"
    api_port: int = 8000
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"

    storage_base_path: Path = Path("./data/uploads")
    max_upload_bytes: int = 5 * 1024 * 1024

    mockoon_base_url: str = "http://localhost:3001"
    ecommerce_provider_base_url: str = "http://localhost:3001"
    fulfillment_provider_base_url: str = "http://localhost:3001"
    support_provider_base_url: str = "http://localhost:3001"
    warehouse_comms_provider_base_url: str = "http://localhost:3001"
    integration_timeout_seconds: float = 5.0

    # LLM configuration (OpenAI-compatible / OpenRouter)
    llm_enabled: bool = True
    llm_provider: str = "openrouter"
    llm_base_url: str = "https://openrouter.ai/api/v1"
    llm_api_key: str = ""
    openrouter_api_key: str = ""
    llm_model: str = ""
    model_name: str = ""
    llm_secondary_base_url: str = ""
    llm_secondary_api_key: str = ""
    llm_secondary_model: str = ""
    llm_timeout_seconds: float = 30.0
    llm_max_retries: int = 2
    llm_max_output_tokens: int = 1200
    llm_daily_tenant_budget_usd: float = 5.0
    llm_daily_user_quota: int = 100
    llm_max_concurrency: int = 5
    llm_fallback_enabled: bool = True

    dev_default_operator: str = "ops.manager@brand.example"

    @field_validator("cors_origins")
    @classmethod
    def validate_cors(cls, value: str) -> str:
        return value.strip()

    @property
    def cors_origin_list(self) -> list[str]:
        return [item.strip() for item in self.cors_origins.split(",") if item.strip()]

    @property
    def effective_llm_api_key(self) -> str:
        return self.llm_api_key.strip() or self.openrouter_api_key.strip()

    @property
    def effective_llm_model(self) -> str:
        return self.llm_model.strip() or self.model_name.strip() or "openai/gpt-4o-mini"


@lru_cache
def get_settings() -> Settings:
    """Return cached settings instance."""
    return Settings()
