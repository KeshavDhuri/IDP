"""
Processing Job Schemas (Phase 14).
Pydantic request/response contracts for job submission, progress tracking,
retry/cancellation controls, and stage execution history.
"""
from datetime import datetime
from typing import Any, Dict, List, Optional
from pydantic import BaseModel, ConfigDict, Field, computed_field


class ProcessingJobCreateRequest(BaseModel):
    """Validated options for submitting a unified background processing job."""
    model_config = ConfigDict(extra="forbid")

    extraction_mode: Optional[str] = Field(
        default=None,
        description="Optional extraction mode: 'rule_based', 'ai', or 'hybrid'",
    )
    force_reprocess: bool = Field(
        default=False,
        description="Re-run text extraction/classification/extraction even if checkpoints exist",
    )
    category: Optional[str] = Field(
        default=None,
        description="Optional explicit document category override for specialized extraction",
    )


class ProcessingJobStageResponse(BaseModel):
    """Per-stage execution telemetry within a job attempt."""
    model_config = ConfigDict(from_attributes=True)

    id: int
    job_id: int
    document_id: int
    attempt_number: int
    stage_name: str
    status: str
    message: Optional[str] = None
    duration_ms: Optional[float] = None
    stage_metadata: Optional[Dict[str, Any]] = None
    started_at: Optional[datetime] = None
    completed_at: Optional[datetime] = None
    created_at: datetime


class ProcessingJobResponse(BaseModel):
    """Full status & progress contract for a single background processing job."""
    model_config = ConfigDict(from_attributes=True)

    id: int
    document_id: int
    user_id: int
    status: str
    current_stage: str
    completed_stages: List[str] = Field(default_factory=list)
    progress_percentage: int
    requested_extraction_mode: str
    executed_extraction_mode: Optional[str] = None
    processing_options: Dict[str, Any] = Field(default_factory=dict)
    attempt_count: int
    max_attempts: int
    error_code: Optional[str] = None
    error_message: Optional[str] = None
    worker_id: Optional[str] = None
    heartbeat_at: Optional[datetime] = None
    lease_expires_at: Optional[datetime] = None
    next_retry_at: Optional[datetime] = None
    cancellation_requested: bool = False
    created_at: datetime
    started_at: Optional[datetime] = None
    updated_at: datetime
    completed_at: Optional[datetime] = None

    @computed_field
    @property
    def duration_ms(self) -> Optional[float]:
        """Wall-clock execution duration in milliseconds if job has started."""
        if not self.started_at:
            return None
        end = self.completed_at or self.updated_at or self.started_at
        start_naive = self.started_at.replace(tzinfo=None) if self.started_at.tzinfo else self.started_at
        end_naive = end.replace(tzinfo=None) if end.tzinfo else end
        delta = (end_naive - start_naive).total_seconds() * 1000.0
        return round(max(delta, 0.0), 2)


class ProcessingJobWithDocumentResponse(ProcessingJobResponse):
    """Job summary enriched with document & workflow context for queues/dashboards."""
    filename: Optional[str] = None
    document_status: Optional[str] = None
    document_type: Optional[str] = None
    workflow_status: Optional[str] = None
    assigned_queue: Optional[str] = None


class ProcessingJobListResponse(BaseModel):
    """Paginated job listing with status counts scoped to authenticated user."""
    total: int
    status_counts: Dict[str, int] = Field(default_factory=dict)
    jobs: List[ProcessingJobWithDocumentResponse] = Field(default_factory=list)


class ProcessingJobHistoryResponse(BaseModel):
    """Stage-by-stage execution history for a processing job."""
    job_id: int
    document_id: int
    total: int
    history: List[ProcessingJobStageResponse] = Field(default_factory=list)
