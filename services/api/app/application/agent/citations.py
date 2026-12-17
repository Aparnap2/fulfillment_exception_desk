"""Strict evidence citation schemas and semantic backend grounding validation."""

from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.infrastructure.database.models import Case, Evidence

ALLOWED_EVIDENCE_FIELDS = frozenset(
    {"description", "evidence_type", "source", "source_reference", "provenance"}
)


class EvidenceCitation(BaseModel):
    model_config = ConfigDict(extra="forbid")

    evidence_id: UUID
    source_type: str = Field(..., min_length=1, max_length=64)
    source_id: str = Field(..., min_length=1, max_length=128)
    field: str = Field(..., min_length=1, max_length=64)
    quoted_value: str | None = Field(default=None, max_length=500)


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
    """Verify citation existence, tenant/case scope, field existence, and quoted value match."""
    if not citations:
        return [], []

    ev_rows = db.scalars(
        select(Evidence)
        .join(Case, Evidence.case_id == Case.id)
        .where(Case.tenant_id == tenant_id, Case.id == case_id)
    ).all()
    ev_map = {e.id: e for e in ev_rows}

    supported: list[EvidenceCitation] = []
    unsupported: list[EvidenceCitation] = []
    for c in citations:
        ev = ev_map.get(c.evidence_id)
        if ev is None or c.field not in ALLOWED_EVIDENCE_FIELDS:
            unsupported.append(c)
            continue
        persisted_val = str(getattr(ev, c.field) or "")
        if c.quoted_value is not None and c.quoted_value.strip().lower() not in persisted_val.lower():
            unsupported.append(c)
            continue
        supported.append(c)
    return supported, unsupported


def sanitize_findings(
    db: Session,
    *,
    tenant_id: UUID,
    case_id: UUID,
    findings: list[Finding],
) -> list[Finding]:
    """Downgrade findings with unsupported citations or ai_inferred classification."""
    sanitized: list[Finding] = []
    for f in findings:
        supported, unsupported = validate_citations(
            db, tenant_id=tenant_id, case_id=case_id, citations=f.citations
        )
        if unsupported or not supported:
            status_val: Literal["verified", "unverified", "unsupported"] = "unsupported"
        elif f.classification == "ai_inferred":
            status_val = "unverified"
        else:
            status_val = "verified"
        sanitized.append(
            f.model_copy(update={"citations": supported, "verification_status": status_val})
        )
    return sanitized
