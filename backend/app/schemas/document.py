"""
Document Schemas (Extended for Phase 15 Search, Filtering, Management & Bulk Actions).
Pydantic schemas for document upload, metadata retrieval, search evidence,
listing pagination, rename/archive/delete responses, and bulk actions.
Excludes internal server paths and sensitive storage details.
"""
from datetime import datetime
from typing import List, Literal, Optional
from pydantic import BaseModel, ConfigDict, Field, computed_field


class SearchMatchMetadata(BaseModel):
    """
    Contextual, privacy-safe match evidence returned when searching documents.
    Snippets are strictly derived from sanitized text or non-sensitive fields;
    source_page is returned only when verified provenance exists.
    """
    matched_source: Literal["filename", "structured_field", "extracted_text", "metadata"]
    matched_field_name: Optional[str] = Field(
        default=None,
        description="Matched structured field name when matched_source is 'structured_field'",
    )
    snippet: Optional[str] = Field(
        default=None,
        description="Sanitized plain-text contextual excerpt (no unredacted sensitive data)",
    )
    matched_terms: List[str] = Field(
        default_factory=list,
        description="Normalized search terms matched (for safe client-side highlighting)",
    )
    relevance_score: Optional[float] = Field(
        default=None,
        description="Server-computed relevance score when searching",
    )
    source_page: Optional[int] = Field(
        default=None,
        description="Verified source page number if known, otherwise null",
    )


class DocumentResponse(BaseModel):
    """
    Public Document metadata response schema.
    Guarantees no internal filesystem paths or server secrets are exposed.
    """
    model_config = ConfigDict(from_attributes=True)

    id: int = Field(..., description="Unique document identifier")
    filename: str = Field(..., description="Original uploaded filename")
    display_name: Optional[str] = Field(
        default=None,
        description="User-defined display name (preserves original filename if set)",
    )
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
    is_archived: bool = Field(
        default=False,
        description="Whether document is archived from the active repository",
    )
    archived_at: Optional[datetime] = Field(
        default=None,
        description="Timestamp when document was archived",
    )
    latest_job_id: Optional[int] = Field(
        default=None,
        description="ID of the latest Phase 14 processing job if any",
    )
    latest_job_status: Optional[str] = Field(
        default=None,
        description="Status of the latest Phase 14 processing job if any",
    )
    latest_job_progress: Optional[int] = Field(
        default=None,
        description="Progress percentage (0-100) of the latest Phase 14 job",
    )
    extraction_method: Optional[str] = Field(
        default=None,
        description="Persisted text extraction method when available",
    )
    fields_count: int = Field(
        default=0,
        description="Count of structured fields extracted for this document",
    )
    fields_needing_review_count: int = Field(
        default=0,
        description="Count of extracted fields awaiting review or validation",
    )
    has_edited_fields: bool = Field(
        default=False,
        description="Whether any extracted field has been human-edited",
    )
    search_match: Optional[SearchMatchMetadata] = Field(
        default=None,
        description="Contextual match evidence populated during search queries",
    )
    created_at: datetime = Field(..., description="Document upload timestamp")
    updated_at: datetime = Field(..., description="Last status update timestamp")

    @computed_field
    @property
    def effective_name(self) -> str:
        """Display name if set, otherwise original uploaded filename."""
        return self.display_name or self.filename


class DocumentListResponse(BaseModel):
    """
    Paginated/structured list of documents belonging to the authenticated user.
    Preserves compatibility (`total`, `documents`) while exposing pagination metadata.
    """
    total: int = Field(..., description="Total count of matching documents owned by the user")
    skip: int = Field(default=0, description="Pagination offset applied")
    limit: int = Field(default=50, description="Page size applied")
    has_more: bool = Field(default=False, description="Whether additional matching pages follow")
    documents: List[DocumentResponse] = Field(default_factory=list, description="List of document metadata items")


class DocumentRenameRequest(BaseModel):
    """Validated payload for updating a document's display name."""
    model_config = ConfigDict(extra="forbid")

    display_name: str = Field(..., min_length=1, max_length=255, description="New human-readable document name")


class DocumentDeleteResponse(BaseModel):
    """Explicit result returned after permanent document deletion."""
    document_id: int
    deleted: bool
    file_deleted: bool
    cleanup_status: str
    message: str


class BulkDocumentActionRequest(BaseModel):
    """Validated payload for executing bulk operations across owned documents."""
    model_config = ConfigDict(extra="forbid")

    action: Literal["process", "retry", "route", "archive", "restore", "delete"]
    document_ids: List[int] = Field(..., min_length=1, max_length=100)
    extraction_mode: Optional[str] = Field(
        default=None,
        description="Optional extraction mode for bulk 'process' ('rule_based', 'ai', 'hybrid')",
    )
    force_reprocess: bool = Field(
        default=False,
        description="Optional force reprocess flag for bulk 'process'",
    )
    confirm_delete: bool = Field(
        default=False,
        description="Must be explicitly true when action='delete'",
    )


class BulkDocumentItemResult(BaseModel):
    """Per-document execution outcome for partial-success bulk operations."""
    document_id: int
    status: Literal["succeeded", "failed"]
    code: Optional[str] = None
    message: str
    job_id: Optional[int] = None


class BulkDocumentActionResponse(BaseModel):
    """Aggregated response describing per-document outcomes of a bulk operation."""
    action: str
    requested_count: int
    deduplicated_count: int
    succeeded_count: int
    failed_count: int
    results: List[BulkDocumentItemResult] = Field(default_factory=list)
