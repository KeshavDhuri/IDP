"""
Structured Information Extractor Service.
Orchestrates section detection, modular field extraction pipelines, normalization,
validation, confidence scoring, database persistence, and audit logging.
"""
import time
import logging
from typing import List, Tuple
from sqlalchemy.orm import Session

from app.core.exceptions import (
    ResourceNotFoundError,
    DocumentProcessingException,
    AppException,
)
from app.models.document import Document
from app.models.extraction import DocumentExtraction, ExtractedField
from app.models.log import ProcessingLog
from app.processors.field_extractors import (
    ExtractionResult,
    section_detector,
    contact_extractor,
    education_extractor,
    skills_extractor,
    general_extractor,
)

logger = logging.getLogger("idp.services.structured_extractor")


class StructuredExtractorService:
    """
    Coordinates end-to-end structured field extraction on raw document text.
    Maintains database transaction integrity and audit trails.
    """

    def extract_fields(
        self,
        db: Session,
        document_id: int,
        user_id: int,
    ) -> Tuple[List[ExtractedField], float, DocumentExtraction]:
        """
        Executes structured extraction pipeline for the target document.
        Idempotent: Replaces any previously extracted fields for this extraction.
        """
        # 1. Verify document ownership
        document = (
            db.query(Document)
            .filter(Document.id == document_id, Document.user_id == user_id)
            .first()
        )
        if not document:
            logger.warning("Extraction requested for missing/unauthorized doc_id=%d, user_id=%d", document_id, user_id)
            raise ResourceNotFoundError(resource_name="Document", resource_id=document_id)

        # 2. Verify successful Phase 6 raw text extraction exists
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

        start_time = time.perf_counter()

        try:
            raw_text = extraction.raw_text
            logger.info("Beginning structured extraction for doc_id=%d (length=%d chars)", document.id, len(raw_text))

            # 3. Detect and segment sections
            sections = section_detector.detect_sections(raw_text)

            # 4. Run modular field extractors
            extracted_results: List[ExtractionResult] = []

            # Contact fields (full_name, email, phone, location, linkedin_url, github_url)
            contact_results = contact_extractor.extract_all(raw_text, sections)
            extracted_results.extend(contact_results)

            # Education fields (degree, institution, specialization, cgpa, percentage, graduation_year)
            edu_results = education_extractor.extract_all(raw_text, sections)
            extracted_results.extend(edu_results)

            # Skills fields (skills)
            skills_res = skills_extractor.extract_skills(raw_text, sections)
            if skills_res:
                extracted_results.append(skills_res)

            # General fields (dates)
            dates_res = general_extractor.extract_dates(raw_text)
            if dates_res:
                extracted_results.append(dates_res)

            # Calculate duration
            duration_ms = round((time.perf_counter() - start_time) * 1000, 2)

            # 5. Atomic Idempotent Storage: Delete previous fields and insert newly extracted fields
            db.query(ExtractedField).filter(ExtractedField.extraction_id == extraction.id).delete(synchronize_session=False)

            created_fields: List[ExtractedField] = []
            for res in extracted_results:
                field_entity = ExtractedField(
                    extraction_id=extraction.id,
                    field_name=res.field_name,
                    field_value=res.extracted_value,
                    original_value=res.original_value,
                    confidence_score=res.confidence_score,
                    is_validated=res.is_validated,
                    is_edited=False,
                    validation_message=res.validation_message,
                )
                db.add(field_entity)
                created_fields.append(field_entity)

            # 6. Record ProcessingLog audit trail
            log = ProcessingLog(
                document_id=document.id,
                stage="structured_extraction",
                status="completed",
                message=f"Structured extraction completed: {len(created_fields)} fields extracted in {duration_ms}ms",
                execution_time_ms=duration_ms,
            )
            db.add(log)

            db.commit()

            # Refresh newly persisted field models to get generated IDs and timestamps
            for field in created_fields:
                db.refresh(field)

            logger.info("Structured extraction succeeded for doc_id=%d: %d fields in %sms", document.id, len(created_fields), duration_ms)
            return created_fields, duration_ms, extraction

        except Exception as exc:
            db.rollback()
            duration_ms = round((time.perf_counter() - start_time) * 1000, 2)
            error_message = exc.message if isinstance(exc, AppException) else str(exc)

            # Record failure log
            log = ProcessingLog(
                document_id=document.id,
                stage="structured_extraction",
                status="failed",
                message=f"Structured extraction failed: {error_message}",
                execution_time_ms=duration_ms,
            )
            db.add(log)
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
    ) -> Tuple[List[ExtractedField], DocumentExtraction]:
        """
        Retrieves stored structured fields for a document, enforcing strict user ownership.
        """
        # 1. Verify document ownership
        document = (
            db.query(Document)
            .filter(Document.id == document_id, Document.user_id == user_id)
            .first()
        )
        if not document:
            logger.warning("Fields requested for missing/unauthorized doc_id=%d, user_id=%d", document_id, user_id)
            raise ResourceNotFoundError(resource_name="Document", resource_id=document_id)

        # 2. Check extraction record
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

        # 3. Retrieve fields
        fields = (
            db.query(ExtractedField)
            .filter(ExtractedField.extraction_id == extraction.id)
            .order_by(ExtractedField.id.asc())
            .all()
        )

        return fields, extraction


# Singleton instance
structured_extractor = StructuredExtractorService()
