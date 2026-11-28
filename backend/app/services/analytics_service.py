"""
Analytics Service.
Provides tenant-isolated SQL aggregation queries for document, processing,
classification, workflow, human-review, and trend analytics.
"""
from dataclasses import dataclass
from datetime import datetime, time, timedelta
from typing import Any, Dict, List, Optional, Tuple
from sqlalchemy import and_, case, func, or_
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.exceptions import ValidationException
from app.models.classification import DocumentClassification
from app.models.document import Document
from app.models.extraction import DocumentExtraction, ExtractedField
from app.models.log import ProcessingLog
from app.models.workflow import DocumentWorkflow, WorkflowHistory
from app.schemas.analytics import (
    AnalyticsOverviewResponse,
    CategoryCountItem,
    ClassificationAnalyticsResponse,
    ClassificationCategoryStats,
    ClassificationTrendPoint,
    DateRangeMetadata,
    DocumentAnalyticsResponse,
    ExtractionMethodCountItem,
    HumanReviewAnalyticsResponse,
    ProcessingAnalyticsResponse,
    ProcessingTrendPoint,
    QueueCountItem,
    StatusCountItem,
    TrendsAnalyticsResponse,
    UnifiedTrendPoint,
    ValidationFailureItem,
    WorkflowAnalyticsResponse,
    WorkflowBottleneckItem,
)
from app.workflows import SUPPORTED_WORKFLOW_STATUSES, WorkflowStatus

settings = get_settings()

ALLOWED_RANGE_PRESETS = {"today", "7d", "30d", "90d", "custom", "all"}


@dataclass(frozen=True)
class DateRangeFilter:
    """Normalized inclusive date boundaries matching MySQL server local clock."""
    range_preset: str
    start_dt: Optional[datetime]
    end_dt: Optional[datetime]
    start_iso: Optional[str]
    end_iso: Optional[str]

    def to_metadata(self) -> DateRangeMetadata:
        return DateRangeMetadata(
            range_preset=self.range_preset,
            start_date=self.start_iso,
            end_date=self.end_iso,
        )


def _parse_iso_to_local_naive(value: str, is_end: bool = False) -> datetime:
    """
    Parses YYYY-MM-DD or ISO-8601 datetime strings into naive local datetimes
    consistent with MySQL CURRENT_TIMESTAMP storage.
    """
    raw = value.strip()
    if not raw:
        raise ValidationException(message="Date parameter cannot be empty.")

    # Handle pure YYYY-MM-DD date strings cleanly
    if len(raw) == 10 and raw[4] == "-" and raw[7] == "-":
        try:
            parsed_date = datetime.strptime(raw, "%Y-%m-%d").date()
        except ValueError as exc:
            raise ValidationException(
                message=f"Invalid date format '{value}'. Expected YYYY-MM-DD or ISO-8601.",
            ) from exc
        dt_part = datetime.combine(parsed_date, time.max if is_end else time.min)
        return dt_part

    normalized = raw[:-1] + "+00:00" if raw.endswith("Z") else raw
    try:
        dt = datetime.fromisoformat(normalized)
    except ValueError as exc:
        raise ValidationException(
            message=f"Invalid datetime format '{value}'. Expected YYYY-MM-DD or ISO-8601.",
        ) from exc

    if dt.tzinfo is not None:
        dt = dt.astimezone().replace(tzinfo=None)
    return dt


def parse_date_range(
    range_preset: Optional[str] = "all",
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
) -> DateRangeFilter:
    """
    Validates and normalizes date filter presets and custom date boundaries.
    """
    preset = (range_preset or "all").strip().lower()
    if (start_date or end_date) and preset == "all":
        preset = "custom"

    if preset not in ALLOWED_RANGE_PRESETS:
        raise ValidationException(
            message=f"Unsupported range preset '{range_preset}'.",
            details={"allowed_ranges": sorted(ALLOWED_RANGE_PRESETS)},
        )

    now_local = datetime.now().astimezone()
    local_tz = now_local.tzinfo
    today_date = now_local.date()

    if preset == "all":
        return DateRangeFilter(
            range_preset="all",
            start_dt=None,
            end_dt=None,
            start_iso=None,
            end_iso=None,
        )

    if preset == "today":
        start_dt = datetime.combine(today_date, time.min)
        end_dt = datetime.combine(today_date, time.max)
    elif preset in {"7d", "30d", "90d"}:
        days = int(preset[:-1])
        start_dt = datetime.combine(today_date - timedelta(days=days - 1), time.min)
        end_dt = datetime.combine(today_date, time.max)
    else:  # custom
        if not start_date or not end_date:
            raise ValidationException(
                message="Both start_date and end_date are required when using custom date range.",
            )
        start_dt = _parse_iso_to_local_naive(start_date, is_end=False)
        end_dt = _parse_iso_to_local_naive(end_date, is_end=True)
        if start_dt > end_dt:
            raise ValidationException(
                message="start_date cannot be after end_date.",
                details={"start_date": start_date, "end_date": end_date},
            )

    start_iso = start_dt.replace(tzinfo=local_tz).isoformat()
    end_iso = end_dt.replace(tzinfo=local_tz).isoformat()

    return DateRangeFilter(
        range_preset=preset,
        start_dt=start_dt,
        end_dt=end_dt,
        start_iso=start_iso,
        end_iso=end_iso,
    )


def _apply_date_bounds(column: Any, date_filter: DateRangeFilter) -> List[Any]:
    conditions: List[Any] = []
    if date_filter.start_dt is not None:
        conditions.append(column >= date_filter.start_dt)
    if date_filter.end_dt is not None:
        conditions.append(column <= date_filter.end_dt)
    return conditions


def _round_opt(value: Optional[float], digits: int = 2) -> Optional[float]:
    return round(float(value), digits) if value is not None else None


class AnalyticsService:
    """
    Executes tenant-isolated SQL aggregation queries across documents, processing,
    classification, workflows, human reviews, and operational time-series trends.
    """

    def get_document_analytics(
        self,
        db: Session,
        user_id: int,
        date_filter: DateRangeFilter,
    ) -> DocumentAnalyticsResponse:
        doc_conditions = [
            Document.user_id == user_id,
            Document.is_archived.is_(False),
            *_apply_date_bounds(Document.created_at, date_filter),
        ]

        counts_row = (
            db.query(
                func.count(Document.id),
                func.coalesce(func.sum(case((Document.status == "completed", 1), else_=0)), 0),
                func.coalesce(func.sum(case((Document.status == "failed", 1), else_=0)), 0),
                func.coalesce(func.sum(case((Document.status.in_(["uploaded", "processing"]), 1), else_=0)), 0),
            )
            .filter(*doc_conditions)
            .first()
        )
        total_documents = int(counts_row[0] or 0)
        processed_documents = int(counts_row[1] or 0)
        failed_documents = int(counts_row[2] or 0)
        pending_documents = int(counts_row[3] or 0)

        awaiting_review_documents = int(
            db.query(func.count(func.distinct(Document.id)))
            .outerjoin(DocumentWorkflow, DocumentWorkflow.document_id == Document.id)
            .outerjoin(DocumentClassification, DocumentClassification.document_id == Document.id)
            .filter(
                *doc_conditions,
                or_(
                    DocumentWorkflow.workflow_status == WorkflowStatus.AWAITING_REVIEW.value,
                    and_(
                        DocumentWorkflow.id.is_(None),
                        DocumentClassification.needs_review.is_(True),
                    ),
                ),
            )
            .scalar()
            or 0
        )

        completed_workflows = int(
            db.query(func.count(DocumentWorkflow.id))
            .join(Document, Document.id == DocumentWorkflow.document_id)
            .filter(
                *doc_conditions,
                DocumentWorkflow.workflow_status == WorkflowStatus.COMPLETED.value,
            )
            .scalar()
            or 0
        )

        cls_rows = (
            db.query(Document.document_type, func.count(Document.id))
            .filter(*doc_conditions)
            .group_by(Document.document_type)
            .order_by(func.count(Document.id).desc(), Document.document_type.asc())
            .all()
        )
        by_classification = [
            CategoryCountItem(category=cat or "unknown", count=int(cnt))
            for cat, cnt in cls_rows
        ]

        wf_status_rows = (
            db.query(DocumentWorkflow.workflow_status, func.count(DocumentWorkflow.id))
            .join(Document, Document.id == DocumentWorkflow.document_id)
            .filter(*doc_conditions)
            .group_by(DocumentWorkflow.workflow_status)
            .order_by(func.count(DocumentWorkflow.id).desc())
            .all()
        )
        by_workflow_status = [
            StatusCountItem(status=st, count=int(cnt))
            for st, cnt in wf_status_rows
        ]

        queue_rows = (
            db.query(DocumentWorkflow.assigned_queue, func.count(DocumentWorkflow.id))
            .join(Document, Document.id == DocumentWorkflow.document_id)
            .filter(*doc_conditions)
            .group_by(DocumentWorkflow.assigned_queue)
            .order_by(func.count(DocumentWorkflow.id).desc())
            .all()
        )
        by_queue = [
            QueueCountItem(queue_name=q, count=int(cnt))
            for q, cnt in queue_rows
        ]

        return DocumentAnalyticsResponse(
            date_range=date_filter.to_metadata(),
            total_documents=total_documents,
            processed_documents=processed_documents,
            failed_documents=failed_documents,
            pending_documents=pending_documents,
            awaiting_review_documents=awaiting_review_documents,
            completed_workflows=completed_workflows,
            by_classification=by_classification,
            by_workflow_status=by_workflow_status,
            by_queue=by_queue,
        )

    def get_processing_analytics(
        self,
        db: Session,
        user_id: int,
        date_filter: DateRangeFilter,
    ) -> ProcessingAnalyticsResponse:
        log_conditions = [
            Document.user_id == user_id,
            Document.is_archived.is_(False),
            ProcessingLog.stage == "document_processing",
            *_apply_date_bounds(ProcessingLog.created_at, date_filter),
        ]

        log_agg = (
            db.query(
                func.count(ProcessingLog.id),
                func.coalesce(func.sum(case((ProcessingLog.status == "completed", 1), else_=0)), 0),
                func.coalesce(func.sum(case((ProcessingLog.status == "failed", 1), else_=0)), 0),
                func.avg(ProcessingLog.execution_time_ms),
            )
            .join(Document, Document.id == ProcessingLog.document_id)
            .filter(*log_conditions)
            .first()
        )
        total_attempts = int(log_agg[0] or 0)
        successful_attempts = int(log_agg[1] or 0)
        failed_attempts = int(log_agg[2] or 0)
        avg_processing_time_ms = _round_opt(log_agg[3], 2)

        success_rate = (
            round((successful_attempts / total_attempts) * 100.0, 2)
            if total_attempts > 0
            else None
        )
        failure_rate = (
            round((failed_attempts / total_attempts) * 100.0, 2)
            if total_attempts > 0
            else None
        )

        ext_conditions = [
            Document.user_id == user_id,
            Document.is_archived.is_(False),
            *_apply_date_bounds(DocumentExtraction.created_at, date_filter),
        ]
        avg_extraction_time_ms = _round_opt(
            db.query(func.avg(DocumentExtraction.processing_time_ms))
            .join(Document, Document.id == DocumentExtraction.document_id)
            .filter(*ext_conditions)
            .scalar(),
            2,
        )

        method_rows = (
            db.query(
                DocumentExtraction.extraction_method,
                func.count(DocumentExtraction.id),
                func.avg(DocumentExtraction.processing_time_ms),
            )
            .join(Document, Document.id == DocumentExtraction.document_id)
            .filter(*ext_conditions)
            .group_by(DocumentExtraction.extraction_method)
            .order_by(func.count(DocumentExtraction.id).desc())
            .all()
        )
        ocr_documents = 0
        native_pdf_documents = 0
        other_method_documents = 0
        by_method: List[ExtractionMethodCountItem] = []

        for method, cnt, avg_ms in method_rows:
            cnt_int = int(cnt or 0)
            m_lower = (method or "").lower()
            if "tesseract" in m_lower:
                ocr_documents += cnt_int
            elif m_lower == "pymupdf":
                native_pdf_documents += cnt_int
            else:
                other_method_documents += cnt_int
            by_method.append(
                ExtractionMethodCountItem(
                    method=method or "unknown",
                    count=cnt_int,
                    avg_extraction_time_ms=_round_opt(avg_ms, 2),
                )
            )

        trend_date = func.date(ProcessingLog.created_at)
        trend_rows = (
            db.query(
                trend_date,
                func.count(ProcessingLog.id),
                func.coalesce(func.sum(case((ProcessingLog.status == "completed", 1), else_=0)), 0),
                func.coalesce(func.sum(case((ProcessingLog.status == "failed", 1), else_=0)), 0),
                func.avg(ProcessingLog.execution_time_ms),
            )
            .join(Document, Document.id == ProcessingLog.document_id)
            .filter(*log_conditions)
            .group_by(trend_date)
            .order_by(trend_date.asc())
            .all()
        )
        trends = [
            ProcessingTrendPoint(
                date=str(dt),
                attempts=int(att or 0),
                completed=int(comp or 0),
                failed=int(fail or 0),
                avg_processing_time_ms=_round_opt(avg_ms, 2),
            )
            for dt, att, comp, fail, avg_ms in trend_rows
        ]

        return ProcessingAnalyticsResponse(
            date_range=date_filter.to_metadata(),
            total_processing_attempts=total_attempts,
            successful_attempts=successful_attempts,
            failed_attempts=failed_attempts,
            success_rate=success_rate,
            failure_rate=failure_rate,
            avg_processing_time_ms=avg_processing_time_ms,
            avg_extraction_time_ms=avg_extraction_time_ms,
            ocr_documents=ocr_documents,
            native_pdf_documents=native_pdf_documents,
            other_method_documents=other_method_documents,
            by_method=by_method,
            trends=trends,
        )

    def get_classification_analytics(
        self,
        db: Session,
        user_id: int,
        date_filter: DateRangeFilter,
    ) -> ClassificationAnalyticsResponse:
        threshold = settings.DEFAULT_CONFIDENCE_THRESHOLD
        cls_conditions = [
            Document.user_id == user_id,
            Document.is_archived.is_(False),
            *_apply_date_bounds(DocumentClassification.created_at, date_filter),
        ]

        agg = (
            db.query(
                func.count(DocumentClassification.id),
                func.avg(DocumentClassification.confidence_score),
                func.coalesce(
                    func.sum(case((DocumentClassification.confidence_score >= threshold, 1), else_=0)),
                    0,
                ),
                func.coalesce(
                    func.sum(case((DocumentClassification.confidence_score < threshold, 1), else_=0)),
                    0,
                ),
                func.coalesce(
                    func.sum(case((DocumentClassification.needs_review.is_(True), 1), else_=0)),
                    0,
                ),
                func.coalesce(
                    func.sum(case((DocumentClassification.is_manually_reviewed.is_(True), 1), else_=0)),
                    0,
                ),
                func.coalesce(
                    func.sum(
                        case(
                            (
                                and_(
                                    DocumentClassification.is_manually_reviewed.is_(True),
                                    DocumentClassification.predicted_document_type.isnot(None),
                                    DocumentClassification.predicted_document_type
                                    != DocumentClassification.document_type,
                                ),
                                1,
                            ),
                            else_=0,
                        )
                    ),
                    0,
                ),
            )
            .join(Document, Document.id == DocumentClassification.document_id)
            .filter(*cls_conditions)
            .first()
        )

        total_classified = int(agg[0] or 0)
        avg_confidence = _round_opt(agg[1], 4)
        high_confidence_count = int(agg[2] or 0)
        low_confidence_count = int(agg[3] or 0)
        needs_review_count = int(agg[4] or 0)
        human_corrected_count = int(agg[5] or 0)
        overridden_category_count = int(agg[6] or 0)

        dist_rows = (
            db.query(
                DocumentClassification.document_type,
                func.count(DocumentClassification.id),
                func.avg(DocumentClassification.confidence_score),
            )
            .join(Document, Document.id == DocumentClassification.document_id)
            .filter(*cls_conditions)
            .group_by(DocumentClassification.document_type)
            .order_by(func.count(DocumentClassification.id).desc())
            .all()
        )
        distribution = [
            ClassificationCategoryStats(
                category=cat,
                count=int(cnt),
                avg_confidence=_round_opt(avg_c, 4),
            )
            for cat, cnt, avg_c in dist_rows
        ]

        trend_date = func.date(DocumentClassification.created_at)
        trend_rows = (
            db.query(
                trend_date,
                func.count(DocumentClassification.id),
                func.coalesce(
                    func.sum(case((DocumentClassification.confidence_score >= threshold, 1), else_=0)),
                    0,
                ),
                func.coalesce(
                    func.sum(case((DocumentClassification.confidence_score < threshold, 1), else_=0)),
                    0,
                ),
                func.avg(DocumentClassification.confidence_score),
            )
            .join(Document, Document.id == DocumentClassification.document_id)
            .filter(*cls_conditions)
            .group_by(trend_date)
            .order_by(trend_date.asc())
            .all()
        )
        trends = [
            ClassificationTrendPoint(
                date=str(dt),
                total_classified=int(tot or 0),
                high_confidence=int(hi or 0),
                low_confidence=int(lo or 0),
                avg_confidence=_round_opt(avg_c, 4),
            )
            for dt, tot, hi, lo, avg_c in trend_rows
        ]

        return ClassificationAnalyticsResponse(
            date_range=date_filter.to_metadata(),
            total_classified=total_classified,
            confidence_threshold=threshold,
            avg_confidence=avg_confidence,
            high_confidence_count=high_confidence_count,
            low_confidence_count=low_confidence_count,
            needs_review_count=needs_review_count,
            human_corrected_count=human_corrected_count,
            overridden_category_count=overridden_category_count,
            distribution=distribution,
            trends=trends,
        )

    def _compute_workflow_durations(
        self,
        db: Session,
        user_id: int,
        date_filter: DateRangeFilter,
    ) -> Tuple[Optional[float], Optional[float], Optional[float]]:
        """
        Computes average awaiting-review duration, average workflow completion duration,
        and average review-decision duration strictly from WorkflowHistory timestamps
        (using the uniform MySQL CURRENT_TIMESTAMP clock).
        """
        wf_conditions = [
            DocumentWorkflow.user_id == user_id,
            Document.is_archived.is_(False),
            *_apply_date_bounds(DocumentWorkflow.created_at, date_filter),
        ]
        workflow_ids = [
            row[0]
            for row in db.query(DocumentWorkflow.id)
            .join(Document, Document.id == DocumentWorkflow.document_id)
            .filter(*wf_conditions)
            .all()
        ]
        if not workflow_ids:
            return None, None, None

        history_rows = (
            db.query(
                WorkflowHistory.workflow_id,
                WorkflowHistory.action,
                WorkflowHistory.previous_status,
                WorkflowHistory.new_status,
                WorkflowHistory.created_at,
            )
            .filter(WorkflowHistory.workflow_id.in_(workflow_ids))
            .order_by(WorkflowHistory.workflow_id.asc(), WorkflowHistory.id.asc())
            .all()
        )

        events_by_wf: Dict[int, List[Tuple[str, Optional[str], str, datetime]]] = {}
        for wf_id, action, prev_s, new_s, ts in history_rows:
            events_by_wf.setdefault(wf_id, []).append((action, prev_s, new_s, ts))

        awaiting_review_durations: List[float] = []
        completion_durations: List[float] = []
        review_decision_durations: List[float] = []

        for events in events_by_wf.values():
            created_ts: Optional[datetime] = None
            review_entered_ts: Optional[datetime] = None

            for action, prev_s, new_s, ts in events:
                if created_ts is None and action == "workflow_created":
                    created_ts = ts

                if new_s == WorkflowStatus.AWAITING_REVIEW.value and review_entered_ts is None:
                    review_entered_ts = ts
                elif (
                    review_entered_ts is not None
                    and new_s != WorkflowStatus.AWAITING_REVIEW.value
                ):
                    delta = max(0.0, (ts - review_entered_ts).total_seconds())
                    awaiting_review_durations.append(delta)
                    if new_s in {
                        WorkflowStatus.APPROVED.value,
                        WorkflowStatus.REJECTED.value,
                    }:
                        review_decision_durations.append(delta)
                    review_entered_ts = None

                if new_s == WorkflowStatus.COMPLETED.value and created_ts is not None:
                    completion_durations.append(max(0.0, (ts - created_ts).total_seconds()))

        avg_awaiting = (
            round(sum(awaiting_review_durations) / len(awaiting_review_durations), 2)
            if awaiting_review_durations
            else None
        )
        avg_completion = (
            round(sum(completion_durations) / len(completion_durations), 2)
            if completion_durations
            else None
        )
        avg_review_decision = (
            round(sum(review_decision_durations) / len(review_decision_durations), 2)
            if review_decision_durations
            else None
        )
        return avg_awaiting, avg_completion, avg_review_decision

    def get_workflow_analytics(
        self,
        db: Session,
        user_id: int,
        date_filter: DateRangeFilter,
    ) -> WorkflowAnalyticsResponse:
        wf_conditions = [
            DocumentWorkflow.user_id == user_id,
            Document.is_archived.is_(False),
            *_apply_date_bounds(DocumentWorkflow.created_at, date_filter),
        ]

        total_in_workflows = int(
            db.query(func.count(DocumentWorkflow.id))
            .join(Document, Document.id == DocumentWorkflow.document_id)
            .filter(*wf_conditions)
            .scalar()
            or 0
        )

        status_counts: Dict[str, int] = {st: 0 for st in SUPPORTED_WORKFLOW_STATUSES}
        status_rows = (
            db.query(DocumentWorkflow.workflow_status, func.count(DocumentWorkflow.id))
            .join(Document, Document.id == DocumentWorkflow.document_id)
            .filter(*wf_conditions)
            .group_by(DocumentWorkflow.workflow_status)
            .all()
        )
        for st, cnt in status_rows:
            status_counts[st] = int(cnt)

        queue_rows = (
            db.query(DocumentWorkflow.assigned_queue, func.count(DocumentWorkflow.id))
            .join(Document, Document.id == DocumentWorkflow.document_id)
            .filter(*wf_conditions)
            .group_by(DocumentWorkflow.assigned_queue)
            .order_by(func.count(DocumentWorkflow.id).desc())
            .all()
        )
        queue_distribution = [
            QueueCountItem(queue_name=q, count=int(cnt))
            for q, cnt in queue_rows
        ]

        avg_awaiting, avg_completion, _ = self._compute_workflow_durations(
            db, user_id, date_filter
        )

        # Bottleneck analysis: queues holding awaiting_review, failed, or pending items
        bottleneck_statuses = [
            WorkflowStatus.AWAITING_REVIEW.value,
            WorkflowStatus.FAILED.value,
            WorkflowStatus.PENDING.value,
        ]
        bottleneck_rows = (
            db.query(
                DocumentWorkflow.assigned_queue,
                func.count(DocumentWorkflow.id),
                func.coalesce(
                    func.sum(
                        case(
                            (DocumentWorkflow.workflow_status == WorkflowStatus.AWAITING_REVIEW.value, 1),
                            else_=0,
                        )
                    ),
                    0,
                ),
                func.coalesce(
                    func.sum(
                        case(
                            (DocumentWorkflow.workflow_status == WorkflowStatus.FAILED.value, 1),
                            else_=0,
                        )
                    ),
                    0,
                ),
                func.coalesce(
                    func.sum(
                        case(
                            (DocumentWorkflow.workflow_status == WorkflowStatus.PENDING.value, 1),
                            else_=0,
                        )
                    ),
                    0,
                ),
                func.avg(func.timestampdiff(text_unit("SECOND"), DocumentWorkflow.updated_at, func.now())),
            )
            .join(Document, Document.id == DocumentWorkflow.document_id)
            .filter(*wf_conditions, DocumentWorkflow.workflow_status.in_(bottleneck_statuses))
            .group_by(DocumentWorkflow.assigned_queue)
            .order_by(func.count(DocumentWorkflow.id).desc())
            .all()
        )
        bottlenecks = [
            WorkflowBottleneckItem(
                queue_name=q,
                waiting_count=int(wait_cnt or 0),
                awaiting_review_count=int(rev_cnt or 0),
                failed_count=int(fail_cnt or 0),
                pending_count=int(pend_cnt or 0),
                avg_age_seconds=max(0.0, round(float(avg_age), 2)) if avg_age is not None else None,
            )
            for q, wait_cnt, rev_cnt, fail_cnt, pend_cnt, avg_age in bottleneck_rows
        ]

        return WorkflowAnalyticsResponse(
            date_range=date_filter.to_metadata(),
            total_in_workflows=total_in_workflows,
            status_counts=status_counts,
            queue_distribution=queue_distribution,
            avg_time_awaiting_review_seconds=avg_awaiting,
            avg_completion_time_seconds=avg_completion,
            bottlenecks=bottlenecks,
        )

    def get_human_review_analytics(
        self,
        db: Session,
        user_id: int,
        date_filter: DateRangeFilter,
    ) -> HumanReviewAnalyticsResponse:
        threshold = settings.DEFAULT_CONFIDENCE_THRESHOLD
        field_conditions = [
            Document.user_id == user_id,
            Document.is_archived.is_(False),
            *_apply_date_bounds(ExtractedField.created_at, date_filter),
        ]

        needs_review_expr = or_(
            ExtractedField.is_validated.is_(False),
            and_(
                ExtractedField.confidence_score.isnot(None),
                ExtractedField.confidence_score < threshold,
            ),
        )
        approved_expr = and_(
            ExtractedField.is_validated.is_(True),
            or_(
                ExtractedField.confidence_score.is_(None),
                ExtractedField.confidence_score >= threshold,
            ),
        )

        field_agg = (
            db.query(
                func.count(ExtractedField.id),
                func.coalesce(func.sum(case((needs_review_expr, 1), else_=0)), 0),
                func.coalesce(func.sum(case((approved_expr, 1), else_=0)), 0),
                func.coalesce(func.sum(case((ExtractedField.is_edited.is_(True), 1), else_=0)), 0),
            )
            .join(DocumentExtraction, DocumentExtraction.id == ExtractedField.extraction_id)
            .join(Document, Document.id == DocumentExtraction.document_id)
            .filter(*field_conditions)
            .first()
        )
        total_fields = int(field_agg[0] or 0)
        fields_requiring_review = int(field_agg[1] or 0)
        fields_approved = int(field_agg[2] or 0)
        fields_edited = int(field_agg[3] or 0)

        wf_conditions = [
            DocumentWorkflow.user_id == user_id,
            Document.is_archived.is_(False),
            *_apply_date_bounds(DocumentWorkflow.created_at, date_filter),
        ]
        wf_review_agg = (
            db.query(
                func.coalesce(
                    func.sum(
                        case(
                            (DocumentWorkflow.workflow_status == WorkflowStatus.AWAITING_REVIEW.value, 1),
                            else_=0,
                        )
                    ),
                    0,
                ),
                func.coalesce(
                    func.sum(
                        case(
                            (
                                or_(
                                    DocumentWorkflow.workflow_status == WorkflowStatus.APPROVED.value,
                                    and_(
                                        DocumentWorkflow.workflow_status == WorkflowStatus.COMPLETED.value,
                                        DocumentWorkflow.is_manually_reviewed.is_(True),
                                    ),
                                ),
                                1,
                            ),
                            else_=0,
                        )
                    ),
                    0,
                ),
                func.coalesce(
                    func.sum(
                        case(
                            (DocumentWorkflow.workflow_status == WorkflowStatus.REJECTED.value, 1),
                            else_=0,
                        )
                    ),
                    0,
                ),
            )
            .join(Document, Document.id == DocumentWorkflow.document_id)
            .filter(*wf_conditions)
            .first()
        )
        documents_awaiting_review = int(wf_review_agg[0] or 0)
        documents_approved = int(wf_review_agg[1] or 0)
        documents_rejected = int(wf_review_agg[2] or 0)

        _, _, avg_review_time = self._compute_workflow_durations(db, user_id, date_filter)

        failure_rows = (
            db.query(
                ExtractedField.field_name,
                func.coalesce(ExtractedField.validation_message, "Validation rule failed"),
                func.count(ExtractedField.id),
            )
            .join(DocumentExtraction, DocumentExtraction.id == ExtractedField.extraction_id)
            .join(Document, Document.id == DocumentExtraction.document_id)
            .filter(*field_conditions, ExtractedField.is_validated.is_(False))
            .group_by(ExtractedField.field_name, ExtractedField.validation_message)
            .order_by(func.count(ExtractedField.id).desc())
            .limit(10)
            .all()
        )
        common_validation_failures = [
            ValidationFailureItem(
                field_name=fname,
                validation_message=vmsg,
                failure_count=int(cnt),
            )
            for fname, vmsg, cnt in failure_rows
        ]

        return HumanReviewAnalyticsResponse(
            date_range=date_filter.to_metadata(),
            total_fields=total_fields,
            fields_requiring_review=fields_requiring_review,
            fields_approved=fields_approved,
            fields_edited=fields_edited,
            documents_awaiting_review=documents_awaiting_review,
            documents_approved=documents_approved,
            documents_rejected=documents_rejected,
            avg_review_completion_time_seconds=avg_review_time,
            common_validation_failures=common_validation_failures,
        )

    def get_trends(
        self,
        db: Session,
        user_id: int,
        date_filter: DateRangeFilter,
    ) -> TrendsAnalyticsResponse:
        buckets: Dict[str, Dict[str, int]] = {}

        def _ensure_bucket(date_key: str) -> Dict[str, int]:
            if date_key not in buckets:
                buckets[date_key] = {
                    "uploads": 0,
                    "processing_attempts": 0,
                    "processing_completed": 0,
                    "processing_failed": 0,
                    "classifications": 0,
                    "workflows_created": 0,
                    "workflows_completed": 0,
                }
            return buckets[date_key]

        doc_date = func.date(Document.created_at)
        for dt, cnt in (
            db.query(doc_date, func.count(Document.id))
            .filter(
                Document.user_id == user_id,
                Document.is_archived.is_(False),
                *_apply_date_bounds(Document.created_at, date_filter),
            )
            .group_by(doc_date)
            .all()
        ):
            _ensure_bucket(str(dt))["uploads"] = int(cnt or 0)

        log_date = func.date(ProcessingLog.created_at)
        for dt, att, comp, fail in (
            db.query(
                log_date,
                func.count(ProcessingLog.id),
                func.coalesce(func.sum(case((ProcessingLog.status == "completed", 1), else_=0)), 0),
                func.coalesce(func.sum(case((ProcessingLog.status == "failed", 1), else_=0)), 0),
            )
            .join(Document, Document.id == ProcessingLog.document_id)
            .filter(
                Document.user_id == user_id,
                Document.is_archived.is_(False),
                ProcessingLog.stage == "document_processing",
                *_apply_date_bounds(ProcessingLog.created_at, date_filter),
            )
            .group_by(log_date)
            .all()
        ):
            b = _ensure_bucket(str(dt))
            b["processing_attempts"] = int(att or 0)
            b["processing_completed"] = int(comp or 0)
            b["processing_failed"] = int(fail or 0)

        cls_date = func.date(DocumentClassification.created_at)
        for dt, cnt in (
            db.query(cls_date, func.count(DocumentClassification.id))
            .join(Document, Document.id == DocumentClassification.document_id)
            .filter(
                Document.user_id == user_id,
                Document.is_archived.is_(False),
                *_apply_date_bounds(DocumentClassification.created_at, date_filter),
            )
            .group_by(cls_date)
            .all()
        ):
            _ensure_bucket(str(dt))["classifications"] = int(cnt or 0)

        wf_date = func.date(DocumentWorkflow.created_at)
        for dt, cnt in (
            db.query(wf_date, func.count(DocumentWorkflow.id))
            .join(Document, Document.id == DocumentWorkflow.document_id)
            .filter(
                DocumentWorkflow.user_id == user_id,
                Document.is_archived.is_(False),
                *_apply_date_bounds(DocumentWorkflow.created_at, date_filter),
            )
            .group_by(wf_date)
            .all()
        ):
            _ensure_bucket(str(dt))["workflows_created"] = int(cnt or 0)

        wf_comp_date = func.date(WorkflowHistory.created_at)
        for dt, cnt in (
            db.query(wf_comp_date, func.count(WorkflowHistory.id))
            .join(DocumentWorkflow, DocumentWorkflow.id == WorkflowHistory.workflow_id)
            .join(Document, Document.id == DocumentWorkflow.document_id)
            .filter(
                DocumentWorkflow.user_id == user_id,
                Document.is_archived.is_(False),
                WorkflowHistory.new_status == WorkflowStatus.COMPLETED.value,
                *_apply_date_bounds(WorkflowHistory.created_at, date_filter),
            )
            .group_by(wf_comp_date)
            .all()
        ):
            _ensure_bucket(str(dt))["workflows_completed"] = int(cnt or 0)

        trend_points = [
            UnifiedTrendPoint(date=date_key, **buckets[date_key])
            for date_key in sorted(buckets.keys())
        ]
        return TrendsAnalyticsResponse(
            date_range=date_filter.to_metadata(),
            trends=trend_points,
        )

    def get_overview(
        self,
        db: Session,
        user_id: int,
        date_filter: DateRangeFilter,
    ) -> AnalyticsOverviewResponse:
        return AnalyticsOverviewResponse(
            date_range=date_filter.to_metadata(),
            documents=self.get_document_analytics(db, user_id, date_filter),
            processing=self.get_processing_analytics(db, user_id, date_filter),
            classification=self.get_classification_analytics(db, user_id, date_filter),
            workflows=self.get_workflow_analytics(db, user_id, date_filter),
            reviews=self.get_human_review_analytics(db, user_id, date_filter),
        )


def text_unit(unit: str):
    """Helper returning a SQLAlchemy literal text keyword for MySQL TIMESTAMPDIFF."""
    from sqlalchemy import literal_column
    return literal_column(unit)


# Singleton instance
analytics_service = AnalyticsService()

