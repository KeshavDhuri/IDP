"""
Document Schemas.
Pydantic schemas for document upload, metadata retrieval, and listing.
Excludes internal server paths and sensitive storage details.
"""
from datetime import datetime
from typing import List, Optional
from pydantic import BaseModel, ConfigDict, Field


class DocumentResponse(BaseModel):
    """
    Public Document metadata response schema.
    Guarantees no internal filesystem paths or server secrets are exposed.
    """
    model_config = ConfigDict(from_attributes=True)

    id: int = Field(..., description="Unique document identifier")
    filename: str = Field(..., description="Original uploaded filename")
    file_size: int = Field(..., description="File size in bytes")
    mime_type: str = Field(..., description="Validated MIME/content type")
    status: str = Field(..., description="Current processing status (e.g. 'uploaded')")
    document_type: str = Field(..., description="Document type classification (e.g. 'unknown')")
    classification_confidence: Optional[float] = Field(
        default=None,
        description="Confidence score for document classification (null until classified)",
    )
    classification_needs_review: Optional[bool] = Field(
        default=None,
        description="Whether classification confidence is below threshold and awaits human review",
    )
    is_classification_reviewed: bool = Field(
        default=False,
        description="Whether classification has been manually verified by a reviewer",
    )
    classification_reason: Optional[str] = Field(
        default=None,
        description="Explainable classification rationale",
    )
    matched_keywords: Optional[List[str]] = Field(
        default=None,
        description="Matched classification evidence keywords",
    )
    workflow_status: Optional[str] = Field(
        default=None,
        description="Current Phase 10 workflow lifecycle status",
    )
    assigned_queue: Optional[str] = Field(
        default=None,
        description="Current Phase 10 assigned routing queue",
    )
    workflow_routing_reason: Optional[str] = Field(
        default=None,
        description="Current Phase 10 routing explanation",
    )
    created_at: datetime = Field(..., description="Document upload timestamp")
    updated_at: datetime = Field(..., description="Last status update timestamp")


class DocumentListResponse(BaseModel):
    """
    Paginated/structured list of documents belonging to the authenticated user.
    """
    total: int = Field(..., description="Total count of documents owned by the user")
    documents: List[DocumentResponse] = Field(default_factory=list, description="List of document metadata items")
