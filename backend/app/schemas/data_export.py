"""
Structured Data Export Pydantic Schemas (Phase 16).
"""
from datetime import datetime
import re
from typing import Any, Dict, List, Literal, Optional
from pydantic import BaseModel, ConfigDict, Field, field_validator

FIELD_NAME_RE = re.compile(r"^[a-z][a-z0-9_]{0,63}$")


class ExportOptionsSchema(BaseModel):
    """Quality, review, privacy-safe evidence, and field selection options."""
    model_config = ConfigDict(extra="forbid")

    approved_only: bool = Field(default=False, description="Export only manually approved documents (not pending re-review)")
    completed_workflows_only: bool = Field(default=False, description="Export only documents with completed or approved workflows")
    validated_fields_only: bool = Field(default=False, description="Include only validated extracted fields")
    exclude_fields_needing_review: bool = Field(default=False, description="Exclude fields with validation failure or low confidence")
    include_confidence: bool = Field(default=True, description="Include confidence metadata in export")
    include_evidence: bool = Field(default=False, description="Include sanitized source snippets and verified page numbers")
    include_workflow: bool = Field(default=True, description="Include workflow status and queue metadata")
    include_archived: bool = Field(default=False, description="Allow inclusion of archived documents")
    selected_fields: Optional[List[str]] = Field(default=None, max_length=60, description="Optional subset of field names to export")
    category: Optional[str] = Field(default=None, description="Optional category filter")

    @field_validator("selected_fields")
    @classmethod
    def validate_selected_fields(cls, value: Optional[List[str]]) -> Optional[List[str]]:
        if value is None:
            return None
        cleaned: List[str] = []
        for item in value:
            norm = (item or "").strip().lower()
            if not norm or not FIELD_NAME_RE.fullmatch(norm):
                raise ValueError(f"Invalid selected field identifier '{item}'.")
            if norm not in cleaned:
                cleaned.append(norm)
        return cleaned or None


class ExportFilterCriteria(BaseModel):
    """Validated Phase 15 filter criteria reused for 'filtered' export scope."""
    model_config = ConfigDict(extra="forbid")

    search: Optional[str] = Field(default=None, max_length=250)
    search_scope: str = Field(default="all")
    document_type: Optional[str] = None
    status: Optional[str] = None
    file_format: Optional[str] = None
    date_from: Optional[str] = None
    date_to: Optional[str] = None
    confidence_min: Optional[float] = Field(default=None, ge=0.0, le=1.0)
    confidence_max: Optional[float] = Field(default=None, ge=0.0, le=1.0)
    needs_review: Optional[bool] = None
    classification_reviewed: Optional[bool] = None
    unclassified: Optional[bool] = None
    extraction_method: Optional[str] = None
    has_extraction: Optional[bool] = None
    has_fields_needing_review: Optional[bool] = None
    has_edited_fields: Optional[bool] = None
    has_approved_fields: Optional[bool] = None
    workflow_status: Optional[str] = None
    assigned_queue: Optional[str] = None
    review_required_after_reprocess: Optional[bool] = None
    job_status: Optional[str] = None
    has_active_job: Optional[bool] = None
    sort_by: Optional[str] = None
    sort_order: str = "desc"


class ExportRequest(BaseModel):
    """Unified request payload for `POST /api/v1/exports`."""
    model_config = ConfigDict(extra="forbid")

    format: Literal["csv", "json", "xlsx"] = Field(..., description="Export output format")
    scope: Literal["single", "selected", "filtered", "category"] = Field(..., description="Export selection scope")
    document_id: Optional[int] = Field(default=None, ge=1, description="Target document ID when scope='single'")
    document_ids: Optional[List[int]] = Field(default=None, max_length=1000, description="Target IDs when scope='selected'")
    category: Optional[str] = Field(default=None, description="Document category when scope='category'")
    filters: Optional[ExportFilterCriteria] = Field(default=None, description="Phase 15 filter criteria when scope='filtered'")
    options: ExportOptionsSchema = Field(default_factory=ExportOptionsSchema)


class ExportHistoryItemResponse(BaseModel):
    """Metadata-only audit record returned by `GET /api/v1/exports/history`."""
    model_config = ConfigDict(from_attributes=True)

    id: int
    export_format: str
    export_scope: str
    status: str
    requested_documents: int
    exported_documents: int
    exported_records: int
    download_filename: Optional[str] = None
    failure_reason: Optional[str] = None
    options_summary: Dict[str, Any] = Field(default_factory=dict)
    created_at: datetime
    completed_at: Optional[datetime] = None


class ExportHistoryListResponse(BaseModel):
    """Paginated tenant-isolated export history."""
    total: int
    skip: int = 0
    limit: int = 25
    history: List[ExportHistoryItemResponse] = Field(default_factory=list)


class ExportCapabilitiesResponse(BaseModel):
    """Self-describing export limits, formats, scopes, and canonical category schemas."""
    schema_version: str
    formats: List[str]
    scopes: List[str]
    max_documents: int
    max_records: int
    max_evidence_length: int
    categories: List[str]
    category_fields: Dict[str, List[str]]
