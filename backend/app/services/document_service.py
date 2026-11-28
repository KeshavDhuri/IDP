"""
Document Service (Extended for Phase 15 Management, Safe Deletion, Archive & Bulk Actions).
Handles document upload, transactional consistency, user ownership enforcement,
display-name renaming, archiving/restoring, recoverable safe deletion, and bulk actions.
"""
from __future__ import annotations

import logging
import re
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple
from fastapi import UploadFile
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.exceptions import (
    AppException,
    ConflictException,
    ResourceNotFoundError,
    ValidationException,
)
from app.models.document import Document
from app.models.job import ProcessingJob
from app.models.log import ProcessingLog
from app.models.search import StorageCleanupTask
from app.models.user import User
from app.schemas.document import (
    BulkDocumentActionRequest,
    BulkDocumentActionResponse,
    BulkDocumentItemResult,
)
from app.services.document_search_service import document_search_service
from app.services.job_service import ACTIVE_JOB_STATUSES, job_service, utcnow_naive
from app.services.storage import storage_service

logger = logging.getLogger("idp.services.document")
settings = get_settings()

MAX_BULK_DOCUMENTS = 50


class DocumentService:
    """
    Service for managing document lifecycle, persistence, safe deletion,
    archive workflows, bulk operations, and tenant isolation.
    """

    async def upload_document(
        self,
        db: Session,
        user: User,
        file: UploadFile,
    ) -> Document:
        """
        Validates, stores file on disk, and records document entity in MySQL.
        Maintains transactional consistency by rolling back disk writes if DB insert fails.
        """
        logger.info(
            "Starting document upload for user_id=%d, original_filename='%s'",
            user.id,
            file.filename,
        )

        # 1. Stream, validate, and save file to disk
        (
            sanitized_filename,
            stored_filename,
            relative_path,
            file_size,
            canonical_mime,
        ) = await storage_service.save_upload_file(file)

        # 2. Persist to MySQL database with rollback safety
        try:
            document = Document(
                user_id=user.id,
                filename=sanitized_filename,
                display_name=None,
                stored_filename=stored_filename,
                file_path=relative_path,
                file_size=file_size,
                mime_type=canonical_mime,
                status="uploaded",
                document_type="unknown",
                classification_confidence=None,
                is_archived=False,
                archived_at=None,
            )
            db.add(document)
            db.commit()
            db.refresh(document)

            # Synchronize derived privacy-safe search index
            try:
                document_search_service.sync_document_index(db, document.id, commit=True)
            except Exception as idx_exc:
                logger.warning("Search index sync skipped on upload doc_id=%d: %s", document.id, idx_exc)

            logger.info(
                "Document record created successfully: doc_id=%d, user_id=%d, stored_filename='%s'",
                document.id,
                user.id,
                stored_filename,
            )
            return document

        except Exception as exc:
            db.rollback()
            # Clean up the file written to disk so no orphan file remains
            stored_path = storage_service.storage_dir / stored_filename
            storage_service.delete_stored_file(stored_path)
            logger.error(
                "Database error while saving document for user_id=%d. Cleaned up file '%s': %s",
                user.id,
                stored_filename,
                exc,
                exc_info=True,
            )
            raise AppException(
                message="Failed to persist document metadata to database.",
                status_code=500,
                error_code="DATABASE_ERROR",
                details={"filename": sanitized_filename},
            ) from exc

    def list_documents(
        self,
        db: Session,
        user_id: int,
        skip: int = 0,
        limit: int = 100,
    ) -> Tuple[List[Document], int]:
        """
        Backward-compatible simple listing returning active documents for `user_id`.
        """
        query = db.query(Document).filter(
            Document.user_id == user_id,
            Document.is_archived.is_(False),
        )
        total = query.count()
        documents = (
            query.order_by(Document.created_at.desc(), Document.id.desc())
            .offset(skip)
            .limit(limit)
            .all()
        )
        return documents, total

    def get_document(
        self,
        db: Session,
        document_id: int,
        user_id: int,
    ) -> Document:
        """
        Retrieves a single document by ID, strictly enforcing user ownership.
        Returns 404 if the document does not exist or belongs to another user.
        """
        document = (
            db.query(Document)
            .filter(Document.id == document_id, Document.user_id == user_id)
            .first()
        )
        if not document:
            logger.warning(
                "Document lookup failed or unauthorized: doc_id=%d, user_id=%d",
                document_id,
                user_id,
            )
            raise ResourceNotFoundError(
                resource_name="Document",
                resource_id=document_id,
            )
        return document

    def get_document_enrichment(
        self,
        db: Session,
        document: Document,
    ) -> Dict[str, Any]:
        """Loads Phase 15 summary metadata (`latest_job`, `extraction_method`, `field_stats`) for a single doc."""
        from sqlalchemy import and_, case, func, or_
        from app.models.extraction import DocumentExtraction, ExtractedField

        latest_job = (
            db.query(ProcessingJob)
            .filter(ProcessingJob.document_id == document.id)
            .order_by(ProcessingJob.id.desc())
            .first()
        )
        latest_ext = (
            db.query(DocumentExtraction)
            .filter(DocumentExtraction.document_id == document.id)
            .order_by(DocumentExtraction.id.desc())
            .first()
        )
        f_count = 0
        f_review = 0
        f_edited = False
        if latest_ext is not None:
            threshold = float(settings.DEFAULT_CONFIDENCE_THRESHOLD)
            row = (
                db.query(
                    func.count(ExtractedField.id),
                    func.coalesce(
                        func.sum(
                            case(
                                (
                                    or_(
                                        ExtractedField.is_validated.is_(False),
                                        and_(
                                            ExtractedField.confidence_score.isnot(None),
                                            ExtractedField.confidence_score < threshold,
                                        ),
                                    ),
                                    1,
                                ),
                                else_=0,
                            )
                        ),
                        0,
                    ),
                    func.coalesce(func.sum(case((ExtractedField.is_edited.is_(True), 1), else_=0)), 0),
                )
                .filter(ExtractedField.extraction_id == latest_ext.id)
                .first()
            )
            if row:
                f_count = int(row[0] or 0)
                f_review = int(row[1] or 0)
                f_edited = bool(row[2] and int(row[2]) > 0)

        return {
            "latest_job": latest_job,
            "extraction_method": latest_ext.extraction_method if latest_ext else None,
            "fields_count": f_count,
            "fields_needing_review_count": f_review,
            "has_edited_fields": f_edited,
        }

    @staticmethod
    def _sanitize_display_name(raw_name: str) -> str:
        """Normalizes a user-supplied display name while preventing path-separator/control attacks."""
        cleaned = re.sub(r"[\x00-\x1f\x7f]+", "", (raw_name or "")).strip()
        cleaned = cleaned.replace("/", " ").replace("\\", " ")
        cleaned = re.sub(r"^[.\s]+", "", cleaned)
        cleaned = re.sub(r"\s+", " ", cleaned).strip()
        if not cleaned:
            raise ValidationException(
                message="Display name cannot be empty after sanitization.",
                details={"field": "display_name"},
            )
        if len(cleaned) > 255:
            raise ValidationException(
                message="Display name cannot exceed 255 characters.",
                details={"max_length": 255},
            )
        return cleaned

    def rename_document(
        self,
        db: Session,
        document_id: int,
        user_id: int,
        display_name: str,
    ) -> Document:
        """
        Updates the user-facing `display_name` while preserving the original uploaded
        `filename`, `stored_filename`, and physical storage path for provenance.
        """
        document = self.get_document(db, document_id, user_id)
        clean_name = self._sanitize_display_name(display_name)
        previous_name = document.display_name or document.filename

        document.display_name = clean_name
        db.add(
            ProcessingLog(
                document_id=document.id,
                stage="document_management",
                status="completed",
                message=f"Document renamed from '{previous_name}' to '{clean_name}'.",
                execution_time_ms=0.0,
            )
        )
        db.commit()
        db.refresh(document)
        document_search_service.sync_document_index(db, document.id, commit=True)
        return document

    def archive_document(
        self,
        db: Session,
        document_id: int,
        user_id: int,
    ) -> Document:
        """
        Archives an owned document, excluding it from the default active repository
        and active operational analytics while preserving all records cleanly for restore.
        Rejects archiving while a background processing job is active.
        """
        document = (
            db.query(Document)
            .filter(Document.id == document_id, Document.user_id == user_id)
            .with_for_update()
            .first()
        )
        if not document:
            raise ResourceNotFoundError(resource_name="Document", resource_id=document_id)

        job_service.ensure_no_active_job(db, document.id)

        if not document.is_archived:
            document.is_archived = True
            document.archived_at = utcnow_naive()
            db.add(
                ProcessingLog(
                    document_id=document.id,
                    stage="document_management",
                    status="completed",
                    message="Document archived by user.",
                    execution_time_ms=0.0,
                )
            )
            db.commit()
            db.refresh(document)
        else:
            db.rollback()
            document = self.get_document(db, document_id, user_id)

        return document

    def restore_document(
        self,
        db: Session,
        document_id: int,
        user_id: int,
    ) -> Document:
        """Restores an archived document back into the active repository."""
        document = self.get_document(db, document_id, user_id)
        if document.is_archived:
            document.is_archived = False
            document.archived_at = None
            db.add(
                ProcessingLog(
                    document_id=document.id,
                    stage="document_management",
                    status="completed",
                    message="Document restored from archive by user.",
                    execution_time_ms=0.0,
                )
            )
            db.commit()
            db.refresh(document)
            document_search_service.sync_document_index(db, document.id, commit=True)
        return document

    def delete_document_permanently(
        self,
        db: Session,
        document_id: int,
        user_id: int,
    ) -> Dict[str, Any]:
        """
        Safely and permanently deletes an owned document:
        1. Locks the Document row `FOR UPDATE` (closing races with concurrent job creation).
        2. Verifies no active processing job exists (`409 Conflict` otherwise).
        3. Validates physical path containment inside `storage_dir` before touching state.
        4. Records a durable `StorageCleanupTask` (`status='pending'`) and deletes the
           Document ORM record (cascading extractions, fields, classifications, workflows,
           workflow history, processing logs, jobs, job stages, and search index) in one commit.
        5. Outside the DB transaction, unlinks the physical file cleanly and updates
           `StorageCleanupTask` to `'completed'`, `'file_missing'`, or leaves `'pending'`
           with `last_error` for automatic recovery on transient OS failures.
        """
        document = (
            db.query(Document)
            .filter(Document.id == document_id, Document.user_id == user_id)
            .with_for_update()
            .first()
        )
        if not document:
            db.rollback()
            raise ResourceNotFoundError(resource_name="Document", resource_id=document_id)

        active_job = (
            db.query(ProcessingJob)
            .filter(
                ProcessingJob.document_id == document.id,
                ProcessingJob.status.in_(ACTIVE_JOB_STATUSES),
            )
            .with_for_update()
            .first()
        )
        if active_job is not None:
            db.rollback()
            raise ConflictException(
                message=(
                    f"Cannot delete document #{document.id} while processing job "
                    f"#{active_job.id} is active ('{active_job.status}')."
                ),
                error_code="ACTIVE_PROCESSING_JOB_CONFLICT",
                details={
                    "document_id": document.id,
                    "active_job_id": active_job.id,
                    "job_status": active_job.status,
                },
            )

        stored_filename = document.stored_filename
        relative_path = document.file_path
        doc_id_val = document.id

        # Validate path safety strictly BEFORE committing DB deletion
        storage_service.resolve_safe_document_path(stored_filename, relative_path)

        cleanup_task = StorageCleanupTask(
            document_id_ref=doc_id_val,
            user_id_ref=user_id,
            stored_filename=stored_filename,
            file_path=relative_path,
            status="pending",
            attempt_count=0,
        )
        db.add(cleanup_task)
        document_search_service.remove_document_index(db, doc_id_val)
        db.delete(document)
        db.commit()
        db.refresh(cleanup_task)

        # Filesystem unlink occurs strictly post-commit using durable compensating record
        file_deleted, cleanup_status, last_error = storage_service.safe_delete_document_file(
            stored_filename, relative_path
        )
        cleanup_task.attempt_count = 1
        cleanup_task.status = cleanup_status
        cleanup_task.last_error = last_error
        if cleanup_status in {"completed", "file_missing"}:
            cleanup_task.resolved_at = utcnow_naive()
        db.commit()

        msg = (
            f"Document #{doc_id_val} permanently deleted."
            if file_deleted
            else (
                f"Document #{doc_id_val} metadata deleted (physical file already absent)."
                if cleanup_status == "file_missing"
                else f"Document #{doc_id_val} metadata deleted; storage file removal queued for retry."
            )
        )
        return {
            "document_id": doc_id_val,
            "deleted": True,
            "file_deleted": file_deleted,
            "cleanup_status": cleanup_status,
            "message": msg,
        }

    def recover_pending_cleanups(self, db: Session, *, limit: int = 50) -> int:
        """
        Retries deferred filesystem deletions recorded in `storage_cleanup_tasks`
        with bounded attempt counts and row-level locking across concurrent workers.
        """
        cfg = get_settings()
        max_attempts = int(cfg.MAX_STORAGE_CLEANUP_ATTEMPTS)

        # Mark exhausted tasks as failed so transient OS blockers cannot loop forever
        exhausted = (
            db.query(StorageCleanupTask)
            .filter(
                StorageCleanupTask.status == "pending",
                StorageCleanupTask.attempt_count >= max_attempts,
            )
            .all()
        )
        for ex in exhausted:
            ex.status = "failed"
            if not ex.last_error:
                ex.last_error = f"Exceeded maximum cleanup retry attempts ({max_attempts})."

        tasks = (
            db.query(StorageCleanupTask)
            .filter(
                StorageCleanupTask.status == "pending",
                StorageCleanupTask.attempt_count < max_attempts,
            )
            .order_by(StorageCleanupTask.id.asc())
            .with_for_update(skip_locked=True)
            .limit(limit)
            .all()
        )
        if not tasks:
            if exhausted:
                db.commit()
            return 0

        resolved_count = 0
        for task in tasks:
            try:
                file_deleted, cleanup_status, last_error = storage_service.safe_delete_document_file(
                    task.stored_filename, task.file_path
                )
            except Exception as sec_exc:
                task.attempt_count += 1
                task.status = "failed"
                task.last_error = str(sec_exc)[:450]
                continue

            task.attempt_count += 1
            if cleanup_status == "pending" and task.attempt_count >= max_attempts:
                task.status = "failed"
                task.last_error = (last_error or f"Exhausted {max_attempts} cleanup attempts.")[:450]
            else:
                task.status = cleanup_status
                task.last_error = last_error
                if cleanup_status in {"completed", "file_missing"}:
                    task.resolved_at = utcnow_naive()
                    resolved_count += 1

        db.commit()
        return resolved_count

    def execute_bulk_action(
        self,
        db: Session,
        user_id: int,
        request: BulkDocumentActionRequest,
    ) -> BulkDocumentActionResponse:
        """
        Executes a validated bulk operation across deduplicated document IDs with strict
        ownership enforcement, partial-success semantics, and zero tenant disclosure.
        """
        from app.services.workflow_service import workflow_service

        dedup_ids: List[int] = []
        seen = set()
        for raw_id in request.document_ids:
            if raw_id not in seen:
                seen.add(raw_id)
                dedup_ids.append(raw_id)

        if len(dedup_ids) > MAX_BULK_DOCUMENTS:
            raise ValidationException(
                message=f"Bulk operation limited to at most {MAX_BULK_DOCUMENTS} unique documents per request.",
                details={"max_bulk_documents": MAX_BULK_DOCUMENTS, "received": len(dedup_ids)},
            )

        if request.action == "delete" and not request.confirm_delete:
            raise ValidationException(
                message="Explicit confirm_delete=true is required for bulk document deletion.",
                details={"action": "delete"},
            )

        validated_mode: Optional[str] = None
        if request.action == "process":
            validated_mode = job_service.resolve_and_validate_mode(request.extraction_mode)

        results: List[BulkDocumentItemResult] = []
        succeeded = 0
        failed = 0

        for doc_id in dedup_ids:
            try:
                if request.action == "process":
                    job = job_service.create_job(
                        db=db,
                        document_id=doc_id,
                        user_id=user_id,
                        extraction_mode=validated_mode,
                        force_reprocess=request.force_reprocess,
                    )
                    results.append(
                        BulkDocumentItemResult(
                            document_id=doc_id,
                            status="succeeded",
                            message=f"Queued background job #{job.id} ({job.requested_extraction_mode}).",
                            job_id=job.id,
                        )
                    )
                    succeeded += 1

                elif request.action == "retry":
                    doc = self.get_document(db, doc_id, user_id)
                    if doc.is_archived:
                        raise ConflictException(
                            message=f"Cannot retry job on archived document #{doc.id}. Restore it first.",
                            error_code="DOCUMENT_ARCHIVED",
                        )
                    latest_job = (
                        db.query(ProcessingJob)
                        .filter(ProcessingJob.document_id == doc.id, ProcessingJob.user_id == user_id)
                        .order_by(ProcessingJob.id.desc())
                        .first()
                    )
                    if latest_job is None:
                        raise ConflictException(
                            message=f"No processing job found to retry for document #{doc.id}.",
                            error_code="NO_JOB_FOUND",
                        )
                    retried = job_service.retry_job(db=db, job_id=latest_job.id, user_id=user_id)
                    results.append(
                        BulkDocumentItemResult(
                            document_id=doc_id,
                            status="succeeded",
                            message=f"Re-queued job #{retried.id}.",
                            job_id=retried.id,
                        )
                    )
                    succeeded += 1

                elif request.action == "route":
                    doc = self.get_document(db, doc_id, user_id)
                    if doc.is_archived:
                        raise ConflictException(
                            message=f"Cannot re-route archived document #{doc.id}.",
                            error_code="DOCUMENT_ARCHIVED",
                        )
                    job_service.ensure_no_active_job(db, doc.id)
                    wf = workflow_service.execute_workflow(db=db, document_id=doc.id, user_id=user_id, force=False)
                    results.append(
                        BulkDocumentItemResult(
                            document_id=doc_id,
                            status="succeeded",
                            message=f"Routed to '{wf.assigned_queue}' ({wf.workflow_status}).",
                        )
                    )
                    succeeded += 1

                elif request.action == "archive":
                    self.archive_document(db, doc_id, user_id)
                    results.append(
                        BulkDocumentItemResult(
                            document_id=doc_id,
                            status="succeeded",
                            message="Document archived.",
                        )
                    )
                    succeeded += 1

                elif request.action == "restore":
                    self.restore_document(db, doc_id, user_id)
                    results.append(
                        BulkDocumentItemResult(
                            document_id=doc_id,
                            status="succeeded",
                            message="Document restored.",
                        )
                    )
                    succeeded += 1

                elif request.action == "delete":
                    del_res = self.delete_document_permanently(db, doc_id, user_id)
                    results.append(
                        BulkDocumentItemResult(
                            document_id=doc_id,
                            status="succeeded",
                            message=del_res["message"],
                        )
                    )
                    succeeded += 1

            except AppException as app_exc:
                db.rollback()
                # Never leak existence of cross-tenant documents
                safe_msg = (
                    "Document not found."
                    if app_exc.error_code == "RESOURCE_NOT_FOUND"
                    else app_exc.message
                )
                results.append(
                    BulkDocumentItemResult(
                        document_id=doc_id,
                        status="failed",
                        code=app_exc.error_code,
                        message=safe_msg,
                    )
                )
                failed += 1

        return BulkDocumentActionResponse(
            action=request.action,
            requested_count=len(request.document_ids),
            deduplicated_count=len(dedup_ids),
            succeeded_count=succeeded,
            failed_count=failed,
            results=results,
        )


# Singleton instance
document_service = DocumentService()
