"""Strict evidence citation schemas and backend grounding validation."""

from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.infrastructure.database.models import Case, Evidence


class EvidenceCitation(BaseModel):
    model_config = ConfigDict(extra="forbid")

    evidence_id: UUID
    source_type: str = Field(..., min_length=1, max_length=64)
    source_id: str = Field(..., min_length=1, max_length=128)
    field: str = Field(..., min_length=1, max_length=64)


class Finding(BaseModel):
    model_config = ConfigDict(extra="forbid")

    finding: str = Field(..., min_length=3, max_length=1000)
    classification: Literal[
        "customer_reported",
        "provider_reported",
        "system_derived",
        "human_verified",
        "ai_inferred",
    ]
    citations: list[EvidenceCitation] = Field(default_factory=list)
    verification_status: Literal["verified", "unverified", "unsupported"] = "unverified"


class InvestigationResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: Literal[
        "investigating",
        "waiting_for_evidence",
        "requires_human_review",
        "completed",
        "insufficient_information",
    ]
    verified_facts: list[Finding] = Field(default_factory=list)
    unverified_claims: list[Finding] = Field(default_factory=list)
    contradictions: list[Finding] = Field(default_factory=list)
    missing_evidence: list[str] = Field(default_factory=list)
    recommended_next_action: str | None = None
    citations: list[EvidenceCitation] = Field(default_factory=list)
    requires_approval: bool = True


def validate_citations(
    db: Session,
    *,
    tenant_id: UUID,
    case_id: UUID,
    citations: list[EvidenceCitation],
) -> tuple[list[EvidenceCitation], list[EvidenceCitation]]:
    """Verify every citation exists in PostgreSQL and belongs to (tenant_id, case_id)."""
    if not citations:
        return [], []

    valid_ids = set(
        db.scalars(
            select(Evidence.id)
            .join(Case, Evidence.case_id == Case.id)
            .where(Case.tenant_id == tenant_id, Case.id == case_id)
        ).all()
    )
    supported: list[EvidenceCitation] = []
    unsupported: list[EvidenceCitation] = []
    for c in citations:
        if c.evidence_id in valid_ids:
            supported.append(c)
        else:
            unsupported.append(c)
    return supported, unsupported
