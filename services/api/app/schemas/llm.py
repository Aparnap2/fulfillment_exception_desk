"""Strict Pydantic output schemas for V1.1 LLM operations."""

from typing import Literal

from pydantic import BaseModel, Field

ExceptionCategory = Literal[
    "missing_item",
    "short_shipment",
    "damaged_item",
    "wrong_item",
    "ambiguous",
    "non_fulfillment",
]

ResolutionSuggestionType = Literal[
    "no_action_required",
    "replacement_recommended",
    "refund_recommended",
    "warehouse_investigation",
    "escalation",
]


class ComplaintClassificationResult(BaseModel):
    exception_type: ExceptionCategory
    confidence: float = Field(..., ge=0.0, le=1.0)
    customer_claim: str = Field(..., min_length=1, max_length=500)
    mentioned_skus: list[str] = Field(default_factory=list, max_length=20)
    mentioned_quantities: list[int] = Field(default_factory=list, max_length=20)
    requires_human_review: bool = True
    ai_assisted: bool = True
    provider_used: str = "deterministic_fallback"


class StructuredExtractionResult(BaseModel):
    sku: str | None = Field(default=None, max_length=128)
    product_description: str | None = Field(default=None, max_length=255)
    quantity_claimed_missing: int | None = Field(default=None, ge=0, le=1000)
    order_reference: str | None = Field(default=None, max_length=64)
    shipment_reference: str | None = Field(default=None, max_length=128)
    customer_reported_issue: str = Field(..., min_length=1, max_length=500)
    source_quotes: list[str] = Field(default_factory=list, max_length=10)
    ai_assisted: bool = True
    provider_used: str = "deterministic_fallback"


class InvestigationSummaryLLMResult(BaseModel):
    facts_established: list[str] = Field(default_factory=list, max_length=15)
    discrepancies: list[str] = Field(default_factory=list, max_length=15)
    missing_evidence: list[str] = Field(default_factory=list, max_length=15)
    unverified_assumptions: list[str] = Field(default_factory=list, max_length=15)
    suggested_next_step: str = Field(..., min_length=3, max_length=500)
    evidence_references: list[str] = Field(default_factory=list, max_length=20)
    ai_assisted: bool = True
    provider_used: str = "deterministic_fallback"


class WarehouseFollowUpDraftResult(BaseModel):
    subject: str = Field(..., min_length=3, max_length=200)
    draft_message: str = Field(..., min_length=10, max_length=2000)
    requested_evidence: list[str] = Field(default_factory=list, max_length=10)
    ai_assisted: bool = True
    provider_used: str = "deterministic_fallback"


class ResolutionRecommendationLLMResult(BaseModel):
    suggested_resolution: ResolutionSuggestionType
    reason: str = Field(..., min_length=5, max_length=1000)
    supporting_evidence_references: list[str] = Field(default_factory=list, max_length=20)
    confidence: float = Field(..., ge=0.0, le=1.0)
    remaining_uncertainty: str = Field(..., min_length=3, max_length=500)
    human_approval_required: bool = True
    ai_assisted: bool = True
    provider_used: str = "deterministic_fallback"
