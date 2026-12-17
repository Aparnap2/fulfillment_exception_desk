"""Schemas for CSV import jobs and row validation."""

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel

from app.schemas.common import APIModel


class ImportErrorItem(BaseModel):
    row_number: int
    identifier: str | None = None
    error: str


class ImportJobRead(APIModel):
    id: UUID
    source: str
    status: str
    total_rows: int
    successful_rows: int
    failed_rows: int
    error_summary: list[dict[str, object]]
    created_at: datetime
    completed_at: datetime | None
