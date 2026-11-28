"""
Workflow Schemas.
Pydantic request and response DTOs for workflow execution, queue summaries,
status transitions, and audit history.
"""
from datetime import datetime
from typing import Any, Dict, List, Optional
from pydantic import BaseModel, ConfigDict, Field


class WorkflowResponse(BaseModel):
    """Response schema for a single document workflow."""
    model_config = ConfigDict(from_attributes=True)

    id: int = Field(..., description="Unique workflow record ID")
    document_id: int = Field(..., description="Associated document ID")
    user_id: int = Field(..., description="Owner user ID")
    workflow_status: str = Field(..., description="Current workflow lifecycle state")
    assigned_queue: str = Field(..., description="Assigned processing or review queue")
    routing_reason: Optional[str] = Field(default=None, description="Explainable routing decision reason")
    rejection_reason: Optional[str] = Field(default=None, description="Reason recorded if workflow was rejected")
    is_manually_reviewed: bool = Field(default=False, description="Whether a human reviewer made a workflow decision")
    reviewed_by: Optional[int] = Field(default=None, description="Reviewer user ID")
    reviewed_at: Optional[datetime] = Field(default=None, description="Timestamp of manual workflow decision")
    workflow_metadata: Dict[str, Any] = Field(default_factory=dict, description="Structured rule and context metadata")
    created_at: datetime = Field(..., description="Workflow creation timestamp")
    updated_at: datetime = Field(..., description="Last update timestamp")
    completed_at: Optional[datetime] = Field(default=None, description="Workflow completion timestamp")


class WorkflowWithDocumentResponse(WorkflowResponse):
    """Workflow response enriched with document & classification summary metadata."""
    filename: str = Field(..., description="Original document filename")
    document_status: str = Field(..., description="Underlying OCR/processing status")
    document_type: str = Field(..., description="Active document classification")
    classification_confidence: Optional[float] = Field(default=None, description="Classification confidence score")
    classification_needs_review: Optional[bool] = Field(default=None, description="Whether classification needs review")


class WorkflowListResponse(BaseModel):
    """Paginated list of workflows owned by the authenticated user."""
    total: int = Field(..., description="Total matching workflow count")
    workflows: List[WorkflowWithDocumentResponse] = Field(default_factory=list)


class QueueSummaryItem(BaseModel):
    """Document count summary for a single routing queue."""
    queue_name: str = Field(..., description="Routing queue name")
    count: int = Field(..., description="Total workflows assigned to this queue")


class WorkflowQueuesSummaryResponse(BaseModel):
    """Aggregated workflow status and queue distribution for the authenticated user."""
    total_workflows: int = Field(..., description="Total workflows owned by user")
    status_counts: Dict[str, int] = Field(default_factory=dict, description="Counts per workflow status")
    queues: List[QueueSummaryItem] = Field(default_factory=list, description="Counts per assigned queue")


class WorkflowUpdateRequest(BaseModel):
    """Request schema for updating workflow status or queue assignment."""
    workflow_status: Optional[str] = Field(
        default=None,
        description="Target workflow status (validated against permitted state transitions)",
    )
    assigned_queue: Optional[str] = Field(
        default=None,
        min_length=1,
        max_length=100,
        description="Optional new queue assignment",
    )
    reason: Optional[str] = Field(
        default=None,
        max_length=1000,
        description="Audit reason for status or queue update",
    )
    rejection_reason: Optional[str] = Field(
        default=None,
        max_length=1000,
        description="Explicit rejection reason when transitioning to rejected",
    )


class WorkflowHistoryResponse(BaseModel):
    """Response schema for a single workflow audit history event."""
    model_config = ConfigDict(from_attributes=True)

    id: int = Field(..., description="History event ID")
    workflow_id: int = Field(..., description="Associated workflow ID")
    document_id: int = Field(..., description="Associated document ID")
    user_id: Optional[int] = Field(default=None, description="Actor user ID")
    action: str = Field(..., description="Audit action identifier")
    previous_status: Optional[str] = Field(default=None, description="Status before event")
    new_status: str = Field(..., description="Status after event")
    previous_queue: Optional[str] = Field(default=None, description="Queue before event")
    new_queue: Optional[str] = Field(default=None, description="Queue after event")
    reason: Optional[str] = Field(default=None, description="Explanation or decision note")
    event_metadata: Optional[Dict[str, Any]] = Field(default=None, description="Structured event metadata")
    created_at: datetime = Field(..., description="Event timestamp")


class WorkflowHistoryListResponse(BaseModel):
    """List of audit events for a document's workflow."""
    document_id: int = Field(..., description="Associated document ID")
    workflow_id: int = Field(..., description="Associated workflow ID")
    total: int = Field(..., description="Total number of history events")
    history: List[WorkflowHistoryResponse] = Field(default_factory=list)

