"""
Classification Schemas.
Pydantic request and response DTOs for explainable document classification
and human-in-the-loop classification review.
"""
from datetime import datetime
from typing import List, Optional
from pydantic import BaseModel, ConfigDict, Field


class ClassificationResponse(BaseModel):
    """
    Response schema for document classification results (POST /classify, GET /classification, PATCH /classification).
    """
    model_config = ConfigDict(from_attributes=True)

    id: int = Field(..., description="Unique classification record ID")
    document_id: int = Field(..., description="Associated document ID")
    document_type: str = Field(..., description="Active document category")
    predicted_document_type: Optional[str] = Field(
        default=None,
        description="Machine-predicted document category (preserved separately from human override)",
    )
    confidence_score: float = Field(..., description="Evidence-derived confidence score between 0.0 and 1.0")
    matched_keywords: List[str] = Field(default_factory=list, description="Matched evidence keywords and signals")
    classification_reason: Optional[str] = Field(
        default=None,
        description="Human-readable explanation citing matched evidence",
    )
    needs_review: bool = Field(..., description="Whether human review is required")
    is_manually_reviewed: bool = Field(
        default=False,
        description="Whether a human reviewer has confirmed or overridden the classification",
    )
    reviewed_at: Optional[datetime] = Field(default=None, description="Timestamp of manual classification review")
    processing_time_ms: Optional[float] = Field(default=None, description="Classification execution time in milliseconds")
    created_at: datetime = Field(..., description="Record creation timestamp")
    updated_at: datetime = Field(..., description="Last update timestamp")


class ClassificationReviewRequest(BaseModel):
    """
    Request schema for human confirmation or override of document classification.
    """
    document_type: Optional[str] = Field(
        default=None,
        description="Approved or corrected document category. If omitted, confirms the current predicted category.",
    )
    classification_reason: Optional[str] = Field(
        default=None,
        max_length=1000,
        description="Optional reviewer note explaining the manual classification decision",
    )

