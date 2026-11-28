"""
Structured Information Extractor Service.
Orchestrates classification-aware specialized field extraction, provenance capture,
smart-merge re-extraction preserving human edits/approvals, workflow updates,
database persistence, and audit logging.
"""
import time
import logging
import threading
from typing import TYPE_CHECKING, Callable, List, Optional, Tuple
from sqlalchemy.orm import Session

if TYPE_CHECKING:
    from app.processors.layout_extractor import LayoutDocument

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
from app.models.workflow import DocumentWorkflow
from app.processors.ai import AIProviderError, BaseAIProvider
from app.processors.classification import SUPPORTED_DOCUMENT_CATEGORIES
from app.processors.extraction import (
    ExtractionMode,
    HybridExtractionOutcome,
    extraction_router,
    hybrid_orchestrator,
)
from app.processors.field_extractors import ExtractionResult, section_detector
from app.services.workflow_service import PROTECTED_HUMAN_STATUSES, workflow_service

logger = logging.getLogger("idp.services.structured_extractor")


class StructuredExtractorService:
    """
    Coordinates end-to-end document-type-specific and hybrid structured field extraction
    while preserving Phase 7/8 contracts, provenance, and tenant isolation.
    """

    def __init__(self) -> None:
        self._outcome_tls = threading.local()

    def get_last_outcome(self) -> Optional[HybridExtractionOutcome]:
        """Returns the HybridExtractionOutcome recorded on the current thread, if any."""
        return getattr(self._outcome_tls, "last_outcome", None)

    def resolve_document_category(
        self,
        db: Session,
        document: Document,
        override_category: Optional[str] = None,
    ) -> str:
        """Determines the active category from explicit override, classification record, or Document."""
        if override_category is not None:
            normalized = override_category.strip().lower()
            if normalized not in SUPPORTED_DOCUMENT_CATEGORIES:
                raise ValidationException(
                    message=f"Unsupported document category '{override_category}'.",
                    details={"allowed_categories": SUPPORTED_DOCUMENT_CATEGORIES},
                )
            return normalized

        classification = (
            db.query(DocumentClassification)
            .filter(DocumentClassification.document_id == document.id)
            .first()
        )
        if classification is not None and classification.document_type:
            return classification.document_type.lower()

        return (document.document_type or "unknown").lower()

    def extract_fields(
        self,
        db: Session,
        document_id: int,
        user_id: int,
        category: Optional[str] = None,
        mode: Optional[str] = None,
        provider_override: Optional[BaseAIProvider] = None,
        layout_doc_override: Optional["LayoutDocument"] = None,
        lease_check: Optional[Callable[[], None]] = None,
    ) -> Tuple[List[ExtractedField], float, DocumentExtraction]:
        """
        Executes specialized structured extraction pipeline for the target document.
        Preserves exact 3-tuple return signature `(fields, duration_ms, extraction)`
        and protects human-edited and reviewer-approved fields across re-extraction.
        """
        self._outcome_tls.last_outcome = None
        cfg = get_settings()

        # Validate explicit extraction mode early
        try:
            resolved_mode = hybrid_orchestrator.normalize_mode(mode, cfg=cfg)
        except ValueError as mode_err:
            raise ValidationException(
                message=str(mode_err),
                details={"allowed_modes": [m.value for m in ExtractionMode]},
            ) from mode_err

        # 1. Verify document ownership
        document = (
            db.query(Document)
            .filter(Document.id == document_id, Document.user_id == user_id)
            .first()
        )
        if not document:
            logger.warning("Extraction requested for missing/unauthorized doc_id=%d, user_id=%d", document_id, user_id)
            raise ResourceNotFoundError(resource_name="Document", resource_id=document_id)

        # 2. Verify raw text extraction exists
        extraction = (
            db.query(DocumentExtraction)
            .filter(DocumentExtraction.document_id == document.id)
            .first()
        )
        if not extraction or not extraction.raw_text or not extraction.raw_text.strip():
            logger.info("Raw extraction missing for doc_id=%d", document.id)
            raise ResourceNotFoundError(
                resource_name="DocumentExtraction",
                resource_id=document.id,
                details={
                    "document_status": document.status,
                    "message": "Raw text extraction not found. Please process the document first via POST /process.",
                },
            )

        target_category = self.resolve_document_category(db, document, override_category=category)
        active_extractor = extraction_router.get_extractor(target_category)
        start_time = time.perf_counter()

        try:
            raw_text = extraction.raw_text
            logger.info(
                "Beginning structured extraction for doc_id=%d (category='%s', mode='%s', length=%d chars)",
                document.id,
                target_category,
                resolved_mode,
                len(raw_text),
            )

            # Inspect existing protected fields BEFORE orchestrating merge
            existing_fields = (
                db.query(ExtractedField)
                .filter(ExtractedField.extraction_id == extraction.id)
                .all()
            )
            preserved_by_name = {
                f.field_name: f
                for f in existing_fields
                if f.is_edited or (f.is_validated and f.validation_message == "Approved by reviewer")
            }

            sections = section_detector.detect_sections(raw_text)
            layout_doc = (
                layout_doc_override
                if layout_doc_override is not None
                else self.extract_optional_layout(
                    document,
                    enabled=(resolved_mode != ExtractionMode.RULE_BASED.value),
                )
            )
            outcome = hybrid_orchestrator.orchestrate(
                category=target_category,
                raw_text=raw_text,
                sections=sections,
                layout_doc=layout_doc,
                mode=resolved_mode,
                provider=provider_override,
                protected_field_names=set(preserved_by_name.keys()),
                app_settings=cfg,
            )
            extracted_results: List[ExtractionResult] = outcome.results
            duration_ms = round((time.perf_counter() - start_time) * 1000, 2)

            # Smart Merge Storage: Preserve human-edited and reviewer-approved fields
            preserved_ids = [f.id for f in preserved_by_name.values()]
            delete_q = db.query(ExtractedField).filter(ExtractedField.extraction_id == extraction.id)
            if preserved_ids:
                delete_q = delete_q.filter(~ExtractedField.id.in_(preserved_ids))
            delete_q.delete(synchronize_session=False)

            created_fields: List[ExtractedField] = []
            seen_preserved = set()

            for res in extracted_results:
                if res.field_name in preserved_by_name:
                    field_entity = preserved_by_name[res.field_name]
                    created_fields.append(field_entity)
                    seen_preserved.add(res.field_name)
                else:
                    field_entity = ExtractedField(
                        extraction_id=extraction.id,
                        field_name=res.field_name,
                        field_type=res.field_type,
                        field_value=res.extracted_value,
                        structured_value=res.structured_value,
                        original_value=res.original_value,
                        confidence_score=res.confidence_score,
                        is_validated=res.is_validated,
                        is_edited=False,
                        validation_message=res.validation_message,
                        source_page=res.source_page,
                        source_snippet=res.source_snippet,
                        extraction_method=res.extraction_method,
                        is_sensitive=res.is_sensitive,
                    )
                    db.add(field_entity)
                    created_fields.append(field_entity)

            # Retain all preserved human-edited/approved fields intact
            for fname, preserved_field in preserved_by_name.items():
                if fname not in seen_preserved:
                    created_fields.append(preserved_field)

            # Record ProcessingLog audit trail (without exposing sensitive values or source text)
            exec_label = (
                outcome.mode_executed
                if resolved_mode != ExtractionMode.RULE_BASED.value
                else active_extractor.extraction_method
            )
            log = ProcessingLog(
                document_id=document.id,
                stage="structured_extraction",
                status="completed",
                message=(
                    f"Structured extraction ({exec_label}) completed for "
                    f"category '{target_category}': {len(created_fields)} fields extracted in {duration_ms}ms"
                    + (f" (warnings={len(outcome.warnings)})" if outcome.warnings else "")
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

            for field in created_fields:
                db.refresh(field)

            # Phase 10 Workflow integration: re-evaluate non-locked workflows after extraction
            existing_wf = (
                db.query(DocumentWorkflow)
                .filter(DocumentWorkflow.document_id == document.id)
                .first()
            )
            if (
                existing_wf is not None
                and not existing_wf.is_manually_reviewed
                and existing_wf.workflow_status not in PROTECTED_HUMAN_STATUSES
            ):
                workflow_service.execute_workflow(
                    db=db,
                    document_id=document.id,
                    user_id=user_id,
                    force=False,
                    lease_check=lease_check,
                )

            self._outcome_tls.last_outcome = outcome

            logger.info(
                "Structured extraction succeeded for doc_id=%d (%s, mode=%s): %d fields in %sms",
                document.id,
                target_category,
                outcome.mode_executed,
                len(created_fields),
                duration_ms,
            )
            return created_fields, duration_ms, extraction

        except AIProviderError as ai_exc:
            db.rollback()
            duration_ms = round((time.perf_counter() - start_time) * 1000, 2)
            db.add(
                ProcessingLog(
                    document_id=document.id,
                    stage="structured_extraction",
                    status="failed",
                    message=f"AI extraction failed ({ai_exc.error_code}): {ai_exc.message}",
                    execution_time_ms=duration_ms,
                )
            )
            db.commit()
            status_map = {
                "AI_DISABLED": 422,
                "AI_PROVIDER_UNAVAILABLE": 503,
                "AI_CONNECTION_ERROR": 503,
                "AI_TIMEOUT": 504,
                "AI_EXTERNAL_TRANSMISSION_BLOCKED": 403,
                "AI_PRIVACY_POLICY_BLOCKED": 403,
            }
            raise AppException(
                message=ai_exc.message,
                status_code=status_map.get(ai_exc.error_code, 502),
                error_code=ai_exc.error_code,
                details=ai_exc.details,
            ) from ai_exc

        except Exception as exc:
            db.rollback()
            if exc.__class__.__name__ == "StaleWorkerLeaseError":
                raise
            duration_ms = round((time.perf_counter() - start_time) * 1000, 2)
            error_message = exc.message if isinstance(exc, AppException) else str(exc)

            log = ProcessingLog(
                document_id=document.id,
                stage="structured_extraction",
                status="failed",
                message=f"Structured extraction failed: {error_message}",
                execution_time_ms=duration_ms,
            )
            db.add(log)

            # Mark unlocked workflow as failed if specialized extraction crashed
            existing_wf = (
                db.query(DocumentWorkflow)
                .filter(DocumentWorkflow.document_id == document.id)
                .first()
            )
            if (
                existing_wf is not None
                and not existing_wf.is_manually_reviewed
                and existing_wf.workflow_status not in PROTECTED_HUMAN_STATUSES
            ):
                existing_wf.workflow_status = "failed"
                existing_wf.assigned_queue = "Processing Errors"
                existing_wf.routing_reason = f"Specialized extraction failed: {error_message}"

            db.commit()

            logger.error("Structured extraction failed for doc_id=%d: %s", document.id, error_message, exc_info=True)
            if isinstance(exc, AppException):
                raise exc
            raise DocumentProcessingException(
                message=f"Failed to extract structured fields: {error_message}",
                stage="structured_extraction",
                details={"document_id": document_id},
            ) from exc

    def get_extracted_fields(
        self,
        db: Session,
        document_id: int,
        user_id: int,
        category: Optional[str] = None,
    ) -> Tuple[List[ExtractedField], DocumentExtraction]:
        """
        Retrieves stored structured fields for a document, enforcing strict user ownership.
        Optionally filters by document category.
        """
        document = (
            db.query(Document)
            .filter(Document.id == document_id, Document.user_id == user_id)
            .first()
        )
        if not document:
            logger.warning("Fields requested for missing/unauthorized doc_id=%d, user_id=%d", document_id, user_id)
            raise ResourceNotFoundError(resource_name="Document", resource_id=document_id)

        extraction = (
            db.query(DocumentExtraction)
            .filter(DocumentExtraction.document_id == document.id)
            .first()
        )
        if not extraction:
            logger.info("No extraction record found for doc_id=%d", document.id)
            raise ResourceNotFoundError(
                resource_name="DocumentExtraction",
                resource_id=document.id,
                details={"message": "Document has not been processed yet."},
            )

        if category is not None:
            normalized = category.strip().lower()
            if normalized not in SUPPORTED_DOCUMENT_CATEGORIES:
                raise ValidationException(
                    message=f"Unsupported document category '{category}'.",
                    details={"allowed_categories": SUPPORTED_DOCUMENT_CATEGORIES},
                )
            active_category = self.resolve_document_category(db, document)
            if normalized != active_category:
                return [], extraction

        fields = (
            db.query(ExtractedField)
            .filter(ExtractedField.extraction_id == extraction.id)
            .order_by(ExtractedField.id.asc())
            .all()
        )

        return fields, extraction

    def extract_optional_layout(
        self,
        document: Document,
        *,
        enabled: bool = False,
    ) -> Optional["LayoutDocument"]:
        """
        Optional on-demand layout extraction hook (Phase 13.4).
        Disabled by default and falls back safely to None when physical files
        are absent (e.g., synthetic test records) or unreadable.
        """
        if not enabled:
            return None

        from app.processors.layout_extractor import layout_extractor
        from app.services.document_processor import document_processor

        try:
            file_path = document_processor.resolve_file_path(document)
        except FileNotFoundError:
            return None

        return layout_extractor.extract_layout(
            file_path,
            mime_type=document.mime_type,
            safe=True,
        )


# Singleton instance
structured_extractor = StructuredExtractorService()
