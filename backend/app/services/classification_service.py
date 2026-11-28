"""
Document Classification Service.
Orchestrates tenant-isolated document lookup, extraction & structured field retrieval,
explainable rule-based classification, idempotent persistence, manual review preservation,
and processing audit logging.
"""
import time
import logging
from datetime import datetime, timezone
from typing import Callable, Dict, Optional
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
from app.models.log import ProcessingLog
from app.processors.classification import (
    SUPPORTED_DOCUMENT_CATEGORIES,
    document_classifier,
)
from app.services.workflow_service import workflow_service

logger = logging.getLogger("idp.services.classification")
settings = get_settings()


class ClassificationService:
    """
    Coordinates explainable document classification, persistence, human review
    oversight, and processing audit logs.
    """

    def _get_owned_document(
        self,
        db: Session,
        document_id: int,
        user_id: int,
    ) -> Document:
        """Retrieves a document enforcing strict user ownership (returns 404 otherwise)."""
        document = (
            db.query(Document)
            .filter(Document.id == document_id, Document.user_id == user_id)
            .first()
        )
        if not document:
            logger.warning(
                "Classification access rejected: doc_id=%d not found or unauthorized for user_id=%d",
                document_id,
                user_id,
            )
            raise ResourceNotFoundError(resource_name="Document", resource_id=document_id)
        return document

    def classify_document(
        self,
        db: Session,
        document_id: int,
        user_id: int,
        force: bool = False,
        lease_check: Optional[Callable[[], None]] = None,
    ) -> DocumentClassification:
        """
        Classifies a processed document using its extracted raw text and optional
        structured fields. Enforces idempotent persistence and preserves manually
        reviewed classifications unless force=True.
        """
        # 1. Retrieve document belonging to authenticated user
        document = self._get_owned_document(db, document_id, user_id)

        # 2. Check existing classification for manual review preservation
        existing = (
            db.query(DocumentClassification)
            .filter(DocumentClassification.document_id == document.id)
            .first()
        )
        if existing and existing.is_manually_reviewed and not force:
            logger.info(
                "Preserving manually reviewed classification '%s' for doc_id=%d",
                existing.document_type,
                document.id,
            )
            # Keep Document table synchronized with manually reviewed classification
            if document.document_type != existing.document_type:
                document.document_type = existing.document_type
            log = ProcessingLog(
                document_id=document.id,
                stage="document_classification",
                status="completed",
                message=(
                    f"Preserved manually reviewed classification '{existing.document_type}' "
                    f"(automatic reclassification skipped)"
                ),
                execution_time_ms=0.0,
            )
            db.add(log)
            db.commit()
            db.refresh(existing)
            return existing

        # 3. Retrieve extracted raw text safely
        extraction = (
            db.query(DocumentExtraction)
            .filter(DocumentExtraction.document_id == document.id)
            .first()
        )
        if not extraction or not extraction.raw_text or not extraction.raw_text.strip():
            logger.info("Classification blocked: raw text extraction missing for doc_id=%d", document.id)
            log = ProcessingLog(
                document_id=document.id,
                stage="document_classification",
                status="failed",
                message="Classification skipped: raw text extraction not found.",
                execution_time_ms=0.0,
            )
            db.add(log)
            db.commit()
            raise ResourceNotFoundError(
                resource_name="DocumentExtraction",
                resource_id=document.id,
                details={
                    "document_status": document.status,
                    "message": "Raw text extraction not found. Please process the document first via POST /process.",
                },
            )

        start_time = time.perf_counter()

        try:
            # 4. Retrieve structured fields when available (optional enrichment)
            fields = (
                db.query(ExtractedField)
                .filter(ExtractedField.extraction_id == extraction.id)
                .all()
            )
            structured_fields: Dict[str, str] = {
                f.field_name: f.field_value
                for f in fields
                if f.field_name and f.field_value
            }

            # 5. Execute classification engine
            result = document_classifier.classify(
                raw_text=extraction.raw_text,
                structured_fields=structured_fields,
                confidence_threshold=settings.DEFAULT_CONFIDENCE_THRESHOLD,
            )
            duration_ms = round((time.perf_counter() - start_time) * 1000, 2)

            # 6. Idempotent upsert of DocumentClassification record
            if existing:
                classification = existing
                classification.document_type = result.document_type
                classification.predicted_document_type = result.document_type
                classification.confidence_score = result.confidence_score
                classification.matched_keywords = list(result.matched_keywords)
                classification.classification_reason = result.classification_reason
                classification.needs_review = result.needs_review
                classification.is_manually_reviewed = False
                classification.reviewed_at = None
                classification.processing_time_ms = duration_ms
            else:
                classification = DocumentClassification(
                    document_id=document.id,
                    document_type=result.document_type,
                    predicted_document_type=result.document_type,
                    confidence_score=result.confidence_score,
                    matched_keywords=list(result.matched_keywords),
                    classification_reason=result.classification_reason,
                    needs_review=result.needs_review,
                    is_manually_reviewed=False,
                    reviewed_at=None,
                    processing_time_ms=duration_ms,
                )
                db.add(classification)

            # Sync summary columns on Document for repository table & backward compatibility
            document.document_type = result.document_type
            document.classification_confidence = result.confidence_score

            # 7. Record processing audit log
            log_status = "warning" if result.needs_review else "completed"
            log = ProcessingLog(
                document_id=document.id,
                stage="document_classification",
                status=log_status,
                message=(
                    f"Classified as '{result.document_type}' "
                    f"(confidence={result.confidence_score:.2f}, "
                    f"needs_review={result.needs_review}, "
                    f"matches={len(result.matched_keywords)}) in {duration_ms}ms"
                ),
                execution_time_ms=duration_ms,
            )
            db.add(log)
            db.flush()
            try:
                from app.services.document_search_service import document_search_service
                document_search_service.sync_document_index(db, document.id, commit=False)
            except Exception:
                pass

            if lease_check is not None:
                lease_check()
            db.commit()
            db.refresh(classification)

            logger.info(
                "Classification completed for doc_id=%d: type='%s', confidence=%.4f, needs_review=%s (%sms)",
                document.id,
                classification.document_type,
                classification.confidence_score,
                classification.needs_review,
                duration_ms,
            )
            return classification

        except Exception as exc:
            db.rollback()
            if exc.__class__.__name__ == "StaleWorkerLeaseError":
                raise
            duration_ms = round((time.perf_counter() - start_time) * 1000, 2)
            error_message = exc.message if isinstance(exc, AppException) else str(exc)

            log = ProcessingLog(
                document_id=document.id,
                stage="document_classification",
                status="failed",
                message=f"Classification failed: {error_message}",
                execution_time_ms=duration_ms,
            )
            db.add(log)
            db.commit()

            logger.error("Classification failed for doc_id=%d: %s", document.id, error_message, exc_info=True)
            if isinstance(exc, AppException):
                raise exc
            raise DocumentProcessingException(
                message=f"Failed to classify document: {error_message}",
                stage="document_classification",
                details={"document_id": document_id},
            ) from exc

    def get_classification(
        self,
        db: Session,
        document_id: int,
        user_id: int,
    ) -> DocumentClassification:
        """
        Retrieves the latest classification result for a document belonging to the user.
        """
        document = self._get_owned_document(db, document_id, user_id)

        classification = (
            db.query(DocumentClassification)
            .filter(DocumentClassification.document_id == document.id)
            .first()
        )
        if not classification:
            logger.info("No classification found yet for doc_id=%d (status=%s)", document.id, document.status)
            raise ResourceNotFoundError(
                resource_name="DocumentClassification",
                resource_id=document.id,
                details={
                    "document_status": document.status,
                    "message": "Document has not been classified yet. Trigger POST /classify first.",
                },
            )
        return classification

    def review_classification(
        self,
        db: Session,
        document_id: int,
        user_id: int,
        document_type: Optional[str] = None,
        classification_reason: Optional[str] = None,
    ) -> DocumentClassification:
        """
        Allows a human reviewer to confirm or override the predicted document classification.
        Keeps machine prediction separate from human approval and prevents future
        automatic reclassification from overwriting manual decisions.
        """
        document = self._get_owned_document(db, document_id, user_id)

        normalized_type: Optional[str] = None
        if document_type is not None:
            normalized_type = document_type.strip().lower()
            if normalized_type not in SUPPORTED_DOCUMENT_CATEGORIES:
                raise ValidationException(
                    message=f"Unsupported document_type '{document_type}'.",
                    details={"allowed_categories": SUPPORTED_DOCUMENT_CATEGORIES},
                )

        classification = (
            db.query(DocumentClassification)
            .filter(DocumentClassification.document_id == document.id)
            .first()
        )

        if not classification:
            if not normalized_type:
                raise ResourceNotFoundError(
                    resource_name="DocumentClassification",
                    resource_id=document.id,
                    details={"message": "Document has not been classified yet."},
                )
            classification = DocumentClassification(
                document_id=document.id,
                document_type=normalized_type,
                predicted_document_type=document.document_type,
                confidence_score=document.classification_confidence or 0.0,
                matched_keywords=[],
                classification_reason=classification_reason or f"Manually classified as '{normalized_type}' by reviewer.",
                needs_review=False,
                is_manually_reviewed=True,
                reviewed_at=datetime.now(timezone.utc),
                processing_time_ms=0.0,
            )
            db.add(classification)
        else:
            if classification.predicted_document_type is None:
                classification.predicted_document_type = classification.document_type
            if normalized_type:
                classification.document_type = normalized_type
            if classification_reason:
                classification.classification_reason = classification_reason
            classification.needs_review = False
            classification.is_manually_reviewed = True
            classification.reviewed_at = datetime.now(timezone.utc)

        document.document_type = classification.document_type
        # Keep document.classification_confidence aligned with machine confidence (separate from manual approval)
        if document.classification_confidence is None:
            document.classification_confidence = classification.confidence_score

        log = ProcessingLog(
            document_id=document.id,
            stage="human_review",
            status="completed",
            message=(
                f"Document classification manually verified as '{classification.document_type}' "
                f"(machine_prediction='{classification.predicted_document_type}')"
            ),
            execution_time_ms=0.0,
        )
        db.add(log)

        db.commit()
        db.refresh(classification)

        workflow_service.sync_on_classification_review(db=db, document_id=document.id, user_id=user_id)
        try:
            from app.services.document_search_service import document_search_service
            document_search_service.sync_document_index(db, document.id, commit=True)
        except Exception:
            pass

        logger.info(
            "Classification manually reviewed for doc_id=%d by user_id=%d -> '%s'",
            document.id,
            user_id,
            classification.document_type,
        )
        return classification


# Singleton instance
classification_service = ClassificationService()

