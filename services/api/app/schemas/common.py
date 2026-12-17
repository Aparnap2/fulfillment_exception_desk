"""Shared Pydantic schemas for responses, pagination, and errors."""

from datetime import datetime
from typing import Generic, TypeVar

from pydantic import BaseModel, ConfigDict

T = TypeVar("T")


class APIModel(BaseModel):
    """Base schema with strict ORM attribute mapping."""

    model_config = ConfigDict(from_attributes=True)


class PaginatedResponse(BaseModel, Generic[T]):
    """Standard paginated list wrapper."""

    items: list[T]
    total: int
    page: int
    page_size: int


class ErrorResponse(BaseModel):
    """Consistent API error response."""

    code: str
    message: str
    details: dict[str, object] = {}


class HealthResponse(BaseModel):
    """Health and readiness probe response."""

    status: str
    app_name: str
    environment: str
    timestamp: datetime
    database: str | None = None
