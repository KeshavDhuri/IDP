"""
Unified Processing Pipeline Orchestrator (Phase 14).

Coordinates all document processing stages in a single backend-owned pipeline:
1. document_validation
2. text_extraction
3. layout_analysis
4. classification
5. structured_extraction (delegating to Phase 13 HybridExtractionOrchestrator once)
6. workflow_routing (with post-reprocess approval invalidation protection)

Supports worker lease checks, cooperative cancellation at safe boundaries,
idempotent checkpoint reuse, retry classification, and audit telemetry.
"""
from __future__ import annotations

import hashlib
import json
import logging
import time
from datetime import timedelta
from typing import Any, Dict, List, Optional, Tuple

from sqlalchemy.exc import OperationalError, SQLAlchemyError
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.exceptions import (
    AppException,
    DocumentProcessingException,
    ResourceNotFoundError,
    ValidationException,
)
from app.models.classification import DocumentClassification
from app.models.document import Document
from app.models.extraction import DocumentExtraction, ExtractedField
from app.models.job import ProcessingJob, ProcessingJobStage
from app.models.log import ProcessingLog
from app.models.workflow import DocumentWorkflow, WorkflowHistory
from app.processors.ai import AIProviderError, BaseAIProvider
from app.processors.layout_extractor import LayoutDocument, LayoutExtractionError, layout_extractor
from app.services.classification_service import classification_service
from app.services.document_processor import document_processor
from app.services.job_service import (
    JobStatus,
    job_service,
    utcnow_naive,
)
from app.services.structured_extractor import structured_extractor
from app.services.workflow_service import PROTECTED_HUMAN_STATUSES, workflow_service
from app.workflows import WorkflowQueue, WorkflowStatus

logger = logging.getLogger("idp.services.pipeline")

PIPELINE_STAGES: Tuple[Tuple[str, int], ...] = (
    ("document_validation", 10),
    ("text_extraction", 30),
    ("layout_analysis", 45),
    ("classification", 60),
    ("structured_extraction", 85),
    ("workflow_routing", 100),
)

PERMANENT_ERROR_CODES = {
    "RESOURCE_NOT_FOUND",
    "FILE_NOT_FOUND",
    "VALIDATION_ERROR",
    "INVALID_FILE",
    "INVALID_PDF",
    "PDF_PAGE_LIMIT_EXCEEDED",
    "IMAGE_PIXEL_LIMIT_EXCEEDED",
    "UNSUPPORTED_IMAGE_FORMAT",
    "UNSUPPORTED_FILE_FORMAT",
    "AI_DISABLED",
    "AI_EXTERNAL_TRANSMISSION_BLOCKED",
    "AI_PRIVACY_POLICY_BLOCKED",
    "AI_CONFIGURATION_INCOMPLETE",
    "AI_PROVIDER_UNSUPPORTED",
    "AI_SSRF_BLOCKED",
    "AI_UNSAFE_ENDPOINT_URL",
    "AI_REDIRECT_BLOCKED",
    "AI_RESPONSE_TOO_LARGE",
    "OCR_UNAVAILABLE",
}

RETRYABLE_AI_CODES = {
    "AI_TIMEOUT",
    "AI_CONNECTION_ERROR",
    "AI_MALFORMED_RESPONSE",
    "AI_PROVIDER_UNAVAILABLE",
}


class StaleWorkerLeaseError(Exception):
    """Raised when a worker loses its execution lease and must abort committing."""


class JobCancelledError(Exception):
    """Raised cooperatively when cancellation is requested at a stage boundary."""


class UnifiedProcessingPipeline:
    """
    Backend-owned end-to-end pipeline orchestrator designed to run within a worker
    unit of work using short transactions per stage checkpoint.
    """

    def _assert_lease_only(self, db: Session, job_id: int, worker_id: str) -> None:
        """
        Transactionally fences the current open DB session by acquiring an InnoDB row
        lock on `processing_jobs` via conditional UPDATE before domain `db.commit()`.
        """
        fenced = job_service.acquire_lease_fence(db, job_id, worker_id)
        if not fenced:
            raise StaleWorkerLeaseError(
                f"Worker '{worker_id}' lost active lease for job #{job_id} prior to commit."
            )

    def _assert_lease_and_not_cancelled(self, db: Session, job_id: int, worker_id: str) -> None:
        owns, cancelled = job_service.check_worker_control_state(db, job_id, worker_id)
        if not owns:
            raise StaleWorkerLeaseError(
                f"Worker '{worker_id}' no longer holds active lease for job #{job_id}."
            )
        if cancelled:
            raise JobCancelledError(f"Cancellation requested for job #{job_id}.")

    def _record_stage(
        self,
        db: Session,
        *,
        job_id: int,
        document_id: int,
        worker_id: str,
        attempt_number: int,
        stage_name: str,
        status: str,
        progress_percentage: int,
        message: str,
        duration_ms: float,
        metadata: Optional[Dict[str, Any]] = None,
        executed_mode: Optional[str] = None,
        mark_next_stage: Optional[str] = None,
    ) -> None:
        """
        Conditionally commits stage progress ONLY if worker_id still owns the job lease.
        Prevents progress regressions within the same attempt and blocks stale worker writes.
        """
        cfg = get_settings()
        now = utcnow_naive()
        lease_exp = now + timedelta(seconds=float(cfg.JOB_LEASE_TIMEOUT_SECONDS))

        job = db.query(ProcessingJob).populate_existing().filter(ProcessingJob.id == job_id).first()
        if not job or job.worker_id != worker_id or job.status not in {JobStatus.RUNNING.value, JobStatus.CANCELLING.value}:
            raise StaleWorkerLeaseError(f"Lost worker lease for job #{job_id} before committing stage '{stage_name}'.")

        existing_completed = list(job.completed_stages or [])
        if status in {"completed", "skipped"} and stage_name not in existing_completed:
            existing_completed.append(stage_name)

        safe_progress = max(int(job.progress_percentage or 0), int(progress_percentage))
        next_stage = mark_next_stage or stage_name

        update_values: Dict[Any, Any] = {
            ProcessingJob.completed_stages: existing_completed,
            ProcessingJob.progress_percentage: safe_progress,
            ProcessingJob.current_stage: next_stage,
            ProcessingJob.heartbeat_at: now,
            ProcessingJob.lease_expires_at: lease_exp,
        }
        if executed_mode is not None:
            update_values[ProcessingJob.executed_extraction_mode] = executed_mode

        updated = (
            db.query(ProcessingJob)
            .filter(
                ProcessingJob.id == job_id,
                ProcessingJob.worker_id == worker_id,
                ProcessingJob.status.in_([JobStatus.RUNNING.value, JobStatus.CANCELLING.value]),
            )
            .update(update_values, synchronize_session=False)
        )
        if updated != 1:
            db.rollback()
            raise StaleWorkerLeaseError(f"Conditional update failed for job #{job_id} (lease lost).")

        stage_row = ProcessingJobStage(
            job_id=job_id,
            document_id=document_id,
            attempt_number=attempt_number,
            stage_name=stage_name,
            status=status,
            message=message,
            duration_ms=round(duration_ms, 2),
            stage_metadata=metadata or {},
            started_at=now - timedelta(milliseconds=max(duration_ms, 0.0)),
            completed_at=now,
        )
        db.add(stage_row)
        db.commit()
        db.expire_all()

    @staticmethod
    def _compute_data_snapshot(db: Session, document: Document) -> Tuple[str, List[Tuple[str, Optional[str], str]], str]:
        """Captures an immutable comparable snapshot of extraction + fields + classification."""
        ext = (
            db.query(DocumentExtraction)
            .filter(DocumentExtraction.document_id == document.id)
            .first()
        )
        raw_hash = hashlib.sha256((ext.raw_text or "").encode("utf-8")).hexdigest() if ext else ""
        field_sigs: List[Tuple[str, Optional[str], str]] = []
        if ext is not None:
            fields = (
                db.query(ExtractedField)
                .filter(ExtractedField.extraction_id == ext.id)
                .order_by(ExtractedField.field_name.asc())
                .all()
            )
            for f in fields:
                sv_json = json.dumps(f.structured_value, sort_keys=True) if f.structured_value is not None else ""
                field_sigs.append((f.field_name, f.field_value, sv_json))
        cls = (
            db.query(DocumentClassification)
            .filter(DocumentClassification.document_id == document.id)
            .first()
        )
        cls_type = cls.document_type if cls else (document.document_type or "unknown")
        return raw_hash, field_sigs, cls_type

    @staticmethod
    def classify_failure(exc: Exception) -> Tuple[str, str, bool]:
        """
        Determines `(error_code, sanitized_message, is_retryable)` cleanly while avoiding
        exposure of secrets or full source text.
        """
        if isinstance(exc, AIProviderError):
            code = exc.error_code or "AI_PROVIDER_ERROR"
            if code in RETRYABLE_AI_CODES:
                return code, exc.message[:900], True
            if code == "AI_HTTP_ERROR" and exc.status_code in {429, 500, 502, 503, 504}:
                return code, exc.message[:900], True
            return code, exc.message[:900], False

        if isinstance(exc, AppException):
            code = exc.error_code or "APP_ERROR"
            msg = exc.message or str(exc)
            if code in PERMANENT_ERROR_CODES:
                return code, msg[:900], False
            if exc.status_code in {503, 504}:
                return code, msg[:900], True
            if isinstance(exc, DocumentProcessingException):
                lower_msg = msg.lower()
                if any(
                    term in lower_msg
                    for term in (
                        "missing from disk",
                        "not installed",
                        "tesseract ocr is not installed",
                        "no readable text",
                        "unsupported",
                        "invalid",
                        "exceed",
                        "safety validation",
                    )
                ):
                    return code, msg[:900], False
                return code, msg[:900], True
            return code, msg[:900], False

        if isinstance(exc, FileNotFoundError):
            return "FILE_NOT_FOUND", "Physical document file missing from storage.", False

        if isinstance(exc, LayoutExtractionError):
            return exc.error_code, exc.message[:900], False

        if isinstance(exc, (OperationalError, TimeoutError, IOError)):
            return "TRANSIENT_IO_OR_DB_ERROR", f"Transient execution error: {type(exc).__name__}", True

        if isinstance(exc, SQLAlchemyError):
            return "DATABASE_ERROR", f"Database error during processing: {type(exc).__name__}", True

        return "UNEXPECTED_PROCESSING_ERROR", f"Unexpected processing failure ({type(exc).__name__}): {str(exc)[:400]}", True

    def execute_job(
        self,
        db: Session,
        job_id: int,
        worker_id: str,
        *,
        provider_override: Optional[BaseAIProvider] = None,
    ) -> ProcessingJob:
        """
        Executes all pipeline stages for `job_id` under `worker_id`.
        Handles lease verification, cooperative cancellation, checkpoint reuse,
        failures/retries, and post-reprocess approval protection.
        """
        job = db.query(ProcessingJob).populate_existing().filter(ProcessingJob.id == job_id).first()
        if not job:
            raise ResourceNotFoundError(resource_name="ProcessingJob", resource_id=job_id)

        document_id = job.document_id
        user_id = job.user_id
        attempt = int(job.attempt_count or 1)
        requested_mode = job.requested_extraction_mode or "rule_based"
        options = dict(job.processing_options or {})
        force_reprocess = bool(options.get("force_reprocess", False))
        category_override = options.get("category_override")

        try:
            # ------------------------------------------------------------------
            # Stage 1: Document Validation & Storage Check
            # ------------------------------------------------------------------
            self._assert_lease_and_not_cancelled(db, job_id, worker_id)
            t0 = time.perf_counter()

            document = (
                db.query(Document)
                .filter(Document.id == document_id, Document.user_id == user_id)
                .first()
            )
            if not document:
                raise ResourceNotFoundError(resource_name="Document", resource_id=document_id)

            pre_workflow = (
                db.query(DocumentWorkflow)
                .filter(DocumentWorkflow.document_id == document.id)
                .first()
            )
            was_protected_workflow = bool(
                pre_workflow is not None
                and (
                    pre_workflow.is_manually_reviewed
                    or pre_workflow.workflow_status in PROTECTED_HUMAN_STATUSES
                )
            )
            pre_snapshot = self._compute_data_snapshot(db, document) if was_protected_workflow else None

            existing_extraction = (
                db.query(DocumentExtraction)
                .filter(DocumentExtraction.document_id == document.id)
                .first()
            )
            has_usable_text = bool(
                existing_extraction is not None
                and existing_extraction.raw_text
                and existing_extraction.raw_text.strip()
            )

            physical_path = None
            try:
                physical_path = document_processor.resolve_file_path(document)
            except FileNotFoundError:
                if not has_usable_text or force_reprocess:
                    raise

            self._record_stage(
                db,
                job_id=job_id,
                document_id=document_id,
                worker_id=worker_id,
                attempt_number=attempt,
                stage_name="document_validation",
                status="completed",
                progress_percentage=10,
                message=(
                    f"Document #{document.id} validated ({'physical file verified' if physical_path else 'using persisted text checkpoint'})."
                ),
                duration_ms=(time.perf_counter() - t0) * 1000,
                mark_next_stage="text_extraction",
            )

            # ------------------------------------------------------------------
            # Stage 2: Native PDF Text Extraction or OCR (Checkpoint-aware)
            # ------------------------------------------------------------------
            self._assert_lease_and_not_cancelled(db, job_id, worker_id)
            t0 = time.perf_counter()

            if has_usable_text and not force_reprocess:
                self._record_stage(
                    db,
                    job_id=job_id,
                    document_id=document_id,
                    worker_id=worker_id,
                    attempt_number=attempt,
                    stage_name="text_extraction",
                    status="skipped",
                    progress_percentage=30,
                    message="Reused existing persisted raw text extraction checkpoint.",
                    duration_ms=(time.perf_counter() - t0) * 1000,
                    metadata={"reused_checkpoint": True, "chars": len(existing_extraction.raw_text or "")},
                    mark_next_stage="layout_analysis",
                )
            else:
                proc_res = document_processor.process_document(
                    db=db,
                    document_id=document_id,
                    user_id=user_id,
                    lease_check=lambda: self._assert_lease_only(db, job_id, worker_id),
                )
                self._record_stage(
                    db,
                    job_id=job_id,
                    document_id=document_id,
                    worker_id=worker_id,
                    attempt_number=attempt,
                    stage_name="text_extraction",
                    status="completed",
                    progress_percentage=30,
                    message=f"Extracted {proc_res.raw_text_length} chars via {proc_res.extraction_method}.",
                    duration_ms=(time.perf_counter() - t0) * 1000,
                    metadata={"method": proc_res.extraction_method, "pages": proc_res.page_count},
                    mark_next_stage="layout_analysis",
                )

            # ------------------------------------------------------------------
            # Stage 3: Layout Analysis (When Applicable & Physical File Exists)
            # ------------------------------------------------------------------
            self._assert_lease_and_not_cancelled(db, job_id, worker_id)
            t0 = time.perf_counter()
            layout_doc: Optional[LayoutDocument] = None

            if requested_mode != "rule_based" and physical_path is not None:
                layout_doc = layout_extractor.extract_layout(
                    physical_path,
                    mime_type=document.mime_type,
                    safe=True,
                )
                if layout_doc is not None:
                    self._record_stage(
                        db,
                        job_id=job_id,
                        document_id=document_id,
                        worker_id=worker_id,
                        attempt_number=attempt,
                        stage_name="layout_analysis",
                        status="completed",
                        progress_percentage=45,
                        message=(
                            f"Extracted layout across {layout_doc.total_pages} page(s) via {layout_doc.extraction_method}."
                        ),
                        duration_ms=(time.perf_counter() - t0) * 1000,
                        metadata={"pages": layout_doc.total_pages, "method": layout_doc.extraction_method},
                        mark_next_stage="classification",
                    )
                else:
                    self._record_stage(
                        db,
                        job_id=job_id,
                        document_id=document_id,
                        worker_id=worker_id,
                        attempt_number=attempt,
                        stage_name="layout_analysis",
                        status="skipped",
                        progress_percentage=45,
                        message="Layout unavailable for file; continuing with raw_text fallback.",
                        duration_ms=(time.perf_counter() - t0) * 1000,
                        mark_next_stage="classification",
                    )
            else:
                skip_reason = (
                    "Skipped layout analysis in rule_based mode."
                    if requested_mode == "rule_based"
                    else "Physical source file unavailable; continuing safely with raw_text."
                )
                self._record_stage(
                    db,
                    job_id=job_id,
                    document_id=document_id,
                    worker_id=worker_id,
                    attempt_number=attempt,
                    stage_name="layout_analysis",
                    status="skipped",
                    progress_percentage=45,
                    message=skip_reason,
                    duration_ms=(time.perf_counter() - t0) * 1000,
                    mark_next_stage="classification",
                )

            # ------------------------------------------------------------------
            # Stage 4: Document Classification (Respects Manual Confirmations)
            # ------------------------------------------------------------------
            self._assert_lease_and_not_cancelled(db, job_id, worker_id)
            t0 = time.perf_counter()

            cls_record = classification_service.classify_document(
                db=db,
                document_id=document_id,
                user_id=user_id,
                force=False,  # Always respect manually confirmed classification
                lease_check=lambda: self._assert_lease_only(db, job_id, worker_id),
            )
            cls_status = "skipped" if cls_record.is_manually_reviewed else "completed"
            self._record_stage(
                db,
                job_id=job_id,
                document_id=document_id,
                worker_id=worker_id,
                attempt_number=attempt,
                stage_name="classification",
                status=cls_status,
                progress_percentage=60,
                message=(
                    f"Preserved manually reviewed category '{cls_record.document_type}'."
                    if cls_record.is_manually_reviewed
                    else f"Classified as '{cls_record.document_type}' (confidence={cls_record.confidence_score:.2f})."
                ),
                duration_ms=(time.perf_counter() - t0) * 1000,
                metadata={"document_type": cls_record.document_type, "manual": bool(cls_record.is_manually_reviewed)},
                mark_next_stage="structured_extraction",
            )

            # ------------------------------------------------------------------
            # Stage 5: Structured Extraction, Hybrid Orchestration, Verification,
            # Shared Domain Validation & Persistence (Single Non-Duplicated Run)
            # ------------------------------------------------------------------
            self._assert_lease_and_not_cancelled(db, job_id, worker_id)
            t0 = time.perf_counter()

            fields, _ext_ms, _extraction = structured_extractor.extract_fields(
                db=db,
                document_id=document_id,
                user_id=user_id,
                category=category_override,
                mode=requested_mode,
                provider_override=provider_override,
                layout_doc_override=layout_doc,
                lease_check=lambda: self._assert_lease_only(db, job_id, worker_id),
            )
            outcome = structured_extractor.get_last_outcome()
            executed_mode = outcome.mode_executed if outcome else requested_mode

            self._record_stage(
                db,
                job_id=job_id,
                document_id=document_id,
                worker_id=worker_id,
                attempt_number=attempt,
                stage_name="structured_extraction",
                status="completed",
                progress_percentage=85,
                message=(
                    outcome.summary_message
                    if outcome and outcome.summary_message
                    else f"Extracted and validated {len(fields)} structured field(s) ({executed_mode})."
                ),
                duration_ms=(time.perf_counter() - t0) * 1000,
                metadata={
                    "executed_mode": executed_mode,
                    "fields_count": len(fields),
                    "ai_invoked": bool(outcome.ai_invoked) if outcome else False,
                    "warnings": outcome.warnings if outcome else [],
                },
                executed_mode=executed_mode,
                mark_next_stage="workflow_routing",
            )

            # ------------------------------------------------------------------
            # Stage 6: Workflow Evaluation, Review Assignment & Completion
            # ------------------------------------------------------------------
            self._assert_lease_and_not_cancelled(db, job_id, worker_id)
            t0 = time.perf_counter()

            # Check if underlying extracted data changed for a previously approved/completed doc
            lease_fn = lambda: self._assert_lease_only(db, job_id, worker_id)
            if was_protected_workflow and pre_workflow is not None and pre_snapshot is not None:
                db.refresh(document)
                post_snapshot = self._compute_data_snapshot(db, document)
                data_changed = post_snapshot != pre_snapshot
                workflow = workflow_service.execute_workflow(
                    db=db,
                    document_id=document_id,
                    user_id=user_id,
                    force=False,
                    lease_check=lease_fn,
                )
                if data_changed and workflow.workflow_status == WorkflowStatus.APPROVED.value:
                    prev_wf_status = workflow.workflow_status
                    prev_wf_queue = workflow.assigned_queue
                    meta = dict(workflow.workflow_metadata or {})
                    meta["review_required_after_reprocess"] = True
                    meta["reprocessed_job_id"] = job_id
                    meta["previous_approved_status"] = prev_wf_status
                    workflow.workflow_metadata = meta
                    workflow.workflow_status = WorkflowStatus.AWAITING_REVIEW.value
                    workflow.assigned_queue = WorkflowQueue.HUMAN_REVIEW.value
                    workflow.is_manually_reviewed = False
                    workflow.routing_reason = (
                        "Underlying extracted data changed during reprocessing after prior approval; re-review required."
                    )
                    db.add(
                        WorkflowHistory(
                            workflow_id=workflow.id,
                            document_id=document.id,
                            user_id=user_id,
                            action="reprocess_review_required",
                            previous_status=prev_wf_status,
                            new_status=WorkflowStatus.AWAITING_REVIEW.value,
                            previous_queue=prev_wf_queue,
                            new_queue=WorkflowQueue.HUMAN_REVIEW.value,
                            reason=workflow.routing_reason,
                            event_metadata={"job_id": job_id},
                        )
                    )
                    db.add(
                        ProcessingLog(
                            document_id=document.id,
                            stage="human_review",
                            status="warning",
                            message=f"Reprocessing job #{job_id} changed data on approved document; routed for re-review.",
                            execution_time_ms=0.0,
                        )
                    )
                    lease_fn()
                    db.commit()
                    db.refresh(workflow)
                elif data_changed and workflow.workflow_status == WorkflowStatus.COMPLETED.value:
                    meta = dict(workflow.workflow_metadata or {})
                    meta["review_required_after_reprocess"] = True
                    meta["reprocessed_job_id"] = job_id
                    workflow.workflow_metadata = meta
                    workflow.routing_reason = (
                        f"{workflow.routing_reason or 'Completed'} (Data changed during reprocessing job #{job_id}; re-review indicated.)"
                    )
                    db.add(
                        WorkflowHistory(
                            workflow_id=workflow.id,
                            document_id=document.id,
                            user_id=user_id,
                            action="reprocess_review_required",
                            previous_status=WorkflowStatus.COMPLETED.value,
                            new_status=WorkflowStatus.COMPLETED.value,
                            previous_queue=workflow.assigned_queue,
                            new_queue=workflow.assigned_queue,
                            reason=f"Underlying extracted data changed during reprocessing job #{job_id}; review indicated.",
                            event_metadata={"job_id": job_id},
                        )
                    )
                    lease_fn()
                    db.commit()
                    db.refresh(workflow)
            else:
                workflow = workflow_service.execute_workflow(
                    db=db,
                    document_id=document_id,
                    user_id=user_id,
                    force=False,
                    lease_check=lease_fn,
                )

            self._record_stage(
                db,
                job_id=job_id,
                document_id=document_id,
                worker_id=worker_id,
                attempt_number=attempt,
                stage_name="workflow_routing",
                status="completed",
                progress_percentage=100,
                message=f"Workflow routed to '{workflow.assigned_queue}' ({workflow.workflow_status}).",
                duration_ms=(time.perf_counter() - t0) * 1000,
                metadata={"workflow_status": workflow.workflow_status, "assigned_queue": workflow.assigned_queue},
                mark_next_stage="completed",
            )

            # Final lease-verified completion commit
            done_time = utcnow_naive()
            finalized = (
                db.query(ProcessingJob)
                .filter(
                    ProcessingJob.id == job_id,
                    ProcessingJob.worker_id == worker_id,
                    ProcessingJob.status.in_([JobStatus.RUNNING.value, JobStatus.CANCELLING.value]),
                )
                .update(
                    {
                        ProcessingJob.status: JobStatus.SUCCEEDED.value,
                        ProcessingJob.active_lock_key: None,
                        ProcessingJob.current_stage: "completed",
                        ProcessingJob.progress_percentage: 100,
                        ProcessingJob.lease_expires_at: None,
                        ProcessingJob.completed_at: done_time,
                    },
                    synchronize_session=False,
                )
            )
            if finalized != 1:
                db.rollback()
                raise StaleWorkerLeaseError(f"Lost worker lease for job #{job_id} at final completion.")
            db.commit()
            db.expire_all()
            return db.query(ProcessingJob).populate_existing().filter(ProcessingJob.id == job_id).first()

        except StaleWorkerLeaseError:
            db.rollback()
            logger.warning("Worker '%s' aborted stale execution of job #%d.", worker_id, job_id)
            return db.query(ProcessingJob).populate_existing().filter(ProcessingJob.id == job_id).first()

        except JobCancelledError:
            db.rollback()
            now = utcnow_naive()
            db.query(ProcessingJob).filter(
                ProcessingJob.id == job_id,
                ProcessingJob.worker_id == worker_id,
            ).update(
                {
                    ProcessingJob.status: JobStatus.CANCELLED.value,
                    ProcessingJob.active_lock_key: None,
                    ProcessingJob.lease_expires_at: None,
                    ProcessingJob.completed_at: now,
                    ProcessingJob.error_code: "JOB_CANCELLED",
                    ProcessingJob.error_message: "Cancelled cleanly at stage boundary.",
                },
                synchronize_session=False,
            )
            db.add(
                ProcessingJobStage(
                    job_id=job_id,
                    document_id=document_id,
                    attempt_number=attempt,
                    stage_name="cancelled",
                    status="cancelled",
                    message="Job cancelled cooperatively at stage boundary.",
                    duration_ms=0.0,
                    started_at=now,
                    completed_at=now,
                )
            )
            db.commit()
            db.expire_all()
            logger.info("Job #%d cancelled cleanly at stage boundary by worker '%s'.", job_id, worker_id)
            return db.query(ProcessingJob).populate_existing().filter(ProcessingJob.id == job_id).first()

        except Exception as exc:
            db.rollback()
            error_code, error_msg, retryable = self.classify_failure(exc)
            now = utcnow_naive()

            fresh_job = db.query(ProcessingJob).populate_existing().filter(ProcessingJob.id == job_id).first()
            if not fresh_job or fresh_job.worker_id != worker_id:
                logger.warning("Worker '%s' lost lease on job #%d during failure handling.", worker_id, job_id)
                return fresh_job

            failed_stage = fresh_job.current_stage or "unknown"
            db.add(
                ProcessingJobStage(
                    job_id=job_id,
                    document_id=document_id,
                    attempt_number=attempt,
                    stage_name=failed_stage,
                    status="failed",
                    message=f"{error_code}: {error_msg}",
                    duration_ms=0.0,
                    started_at=now,
                    completed_at=now,
                )
            )

            can_retry = retryable and (int(fresh_job.attempt_count or 1) < int(fresh_job.max_attempts or 1))
            if fresh_job.cancellation_requested:
                db.query(ProcessingJob).filter(
                    ProcessingJob.id == job_id, ProcessingJob.worker_id == worker_id
                ).update(
                    {
                        ProcessingJob.status: JobStatus.CANCELLED.value,
                        ProcessingJob.active_lock_key: None,
                        ProcessingJob.lease_expires_at: None,
                        ProcessingJob.completed_at: now,
                        ProcessingJob.error_code: "JOB_CANCELLED",
                        ProcessingJob.error_message: "Cancelled during error handling.",
                    },
                    synchronize_session=False,
                )
            elif can_retry:
                delay_s = job_service.compute_backoff_seconds(int(fresh_job.attempt_count or 1))
                retry_at = now + timedelta(seconds=delay_s)
                db.query(ProcessingJob).filter(
                    ProcessingJob.id == job_id, ProcessingJob.worker_id == worker_id
                ).update(
                    {
                        ProcessingJob.status: JobStatus.RETRY_SCHEDULED.value,
                        ProcessingJob.worker_id: None,
                        ProcessingJob.lease_expires_at: None,
                        ProcessingJob.next_retry_at: retry_at,
                        ProcessingJob.error_code: error_code,
                        ProcessingJob.error_message: error_msg,
                    },
                    synchronize_session=False,
                )
                logger.warning(
                    "Job #%d scheduled for retry (attempt %d/%d, delay=%.1fs, code=%s).",
                    job_id,
                    fresh_job.attempt_count,
                    fresh_job.max_attempts,
                    delay_s,
                    error_code,
                )
            else:
                db.query(ProcessingJob).filter(
                    ProcessingJob.id == job_id, ProcessingJob.worker_id == worker_id
                ).update(
                    {
                        ProcessingJob.status: JobStatus.FAILED.value,
                        ProcessingJob.active_lock_key: None,
                        ProcessingJob.lease_expires_at: None,
                        ProcessingJob.completed_at: now,
                        ProcessingJob.error_code: error_code,
                        ProcessingJob.error_message: error_msg,
                    },
                    synchronize_session=False,
                )
                logger.error(
                    "Job #%d failed permanently at stage '%s' (code=%s): %s",
                    job_id,
                    failed_stage,
                    error_code,
                    error_msg,
                )

            db.commit()
            db.expire_all()
            return db.query(ProcessingJob).populate_existing().filter(ProcessingJob.id == job_id).first()


processing_pipeline = UnifiedProcessingPipeline()
