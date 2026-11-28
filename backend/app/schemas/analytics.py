"""
Analytics & Reporting Schemas.
Pydantic response models for document, processing, classification, workflow,
human-review, and trend analytics endpoints.
"""
from typing import Dict, List, Optional
from pydantic import BaseModel, Field


class DateRangeMetadata(BaseModel):
    """Normalized date range metadata applied to an analytics or report query."""
    range_preset: str = Field(..., description="Preset used (today, 7d, 30d, 90d, custom, all)")
    start_date: Optional[str] = Field(default=None, description="Inclusive ISO-8601 start timestamp")
    end_date: Optional[str] = Field(default=None, description="Inclusive ISO-8601 end timestamp")


class CategoryCountItem(BaseModel):
    category: str
    count: int


class StatusCountItem(BaseModel):
    status: str
    count: int


class QueueCountItem(BaseModel):
    queue_name: str
    count: int


class DocumentAnalyticsResponse(BaseModel):
    date_range: DateRangeMetadata
    total_documents: int
    processed_documents: int
    failed_documents: int
    pending_documents: int
    awaiting_review_documents: int
    completed_workflows: int
    by_classification: List[CategoryCountItem] = Field(default_factory=list)
    by_workflow_status: List[StatusCountItem] = Field(default_factory=list)
    by_queue: List[QueueCountItem] = Field(default_factory=list)


class ExtractionMethodCountItem(BaseModel):
    method: str
    count: int
    avg_extraction_time_ms: Optional[float] = None


class ProcessingTrendPoint(BaseModel):
    date: str
    attempts: int
    completed: int
    failed: int
    avg_processing_time_ms: Optional[float] = None


class ProcessingAnalyticsResponse(BaseModel):
    date_range: DateRangeMetadata
    total_processing_attempts: int
    successful_attempts: int
    failed_attempts: int
    success_rate: Optional[float] = Field(default=None, description="Percentage (0-100) or null if no attempts")
    failure_rate: Optional[float] = Field(default=None, description="Percentage (0-100) or null if no attempts")
    avg_processing_time_ms: Optional[float] = Field(default=None, description="Mean processing time or null if unavailable")
    avg_extraction_time_ms: Optional[float] = Field(default=None, description="Mean extraction time or null if unavailable")
    ocr_documents: int
    native_pdf_documents: int
    other_method_documents: int
    by_method: List[ExtractionMethodCountItem] = Field(default_factory=list)
    trends: List[ProcessingTrendPoint] = Field(default_factory=list)


class ClassificationCategoryStats(BaseModel):
    category: str
    count: int
    avg_confidence: Optional[float] = None


class ClassificationTrendPoint(BaseModel):
    date: str
    total_classified: int
    high_confidence: int
    low_confidence: int
    avg_confidence: Optional[float] = None


class ClassificationAnalyticsResponse(BaseModel):
    date_range: DateRangeMetadata
    total_classified: int
    confidence_threshold: float
    avg_confidence: Optional[float] = None
    high_confidence_count: int
    low_confidence_count: int
    needs_review_count: int
    human_corrected_count: int
    overridden_category_count: int
    distribution: List[ClassificationCategoryStats] = Field(default_factory=list)
    trends: List[ClassificationTrendPoint] = Field(default_factory=list)


class WorkflowBottleneckItem(BaseModel):
    queue_name: str
    waiting_count: int
    awaiting_review_count: int
    failed_count: int
    pending_count: int
    avg_age_seconds: Optional[float] = None


class WorkflowAnalyticsResponse(BaseModel):
    date_range: DateRangeMetadata
    total_in_workflows: int
    status_counts: Dict[str, int] = Field(default_factory=dict)
    queue_distribution: List[QueueCountItem] = Field(default_factory=list)
    avg_time_awaiting_review_seconds: Optional[float] = None
    avg_completion_time_seconds: Optional[float] = None
    bottlenecks: List[WorkflowBottleneckItem] = Field(default_factory=list)


class ValidationFailureItem(BaseModel):
    field_name: str
    validation_message: str
    failure_count: int


class HumanReviewAnalyticsResponse(BaseModel):
    date_range: DateRangeMetadata
    total_fields: int
    fields_requiring_review: int
    fields_approved: int
    fields_edited: int
    documents_awaiting_review: int
    documents_approved: int
    documents_rejected: int
    avg_review_completion_time_seconds: Optional[float] = None
    common_validation_failures: List[ValidationFailureItem] = Field(default_factory=list)


class UnifiedTrendPoint(BaseModel):
    date: str
    uploads: int
    processing_attempts: int
    processing_completed: int
    processing_failed: int
    classifications: int
    workflows_created: int
    workflows_completed: int


class TrendsAnalyticsResponse(BaseModel):
    date_range: DateRangeMetadata
    trends: List[UnifiedTrendPoint] = Field(default_factory=list)


class AnalyticsOverviewResponse(BaseModel):
    date_range: DateRangeMetadata
    documents: DocumentAnalyticsResponse
    processing: ProcessingAnalyticsResponse
    classification: ClassificationAnalyticsResponse
    workflows: WorkflowAnalyticsResponse
    reviews: HumanReviewAnalyticsResponse

