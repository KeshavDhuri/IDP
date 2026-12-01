"""
Document Processor Service.
Orchestrates text extraction pipelines (PyMuPDF native and Tesseract OCR fallback),
manages document status lifecycle, execution timing, processing audit logs, and persistence.
"""
import time
import logging
from pathlib import Path
from typing import Callable, Optional
from sqlalchemy.orm import Session

from app.core.config import get_settings, BACKEND_ROOT
from app.core.exceptions import ResourceNotFoundError, DocumentProcessingException, AppException
from app.models.document import Document
from app.models.extraction import DocumentExtraction
from app.models.log import ProcessingLog
from app.processors.pdf_extractor import pdf_extractor
from app.processors.ocr_extractor import ocr_extractor
from app.schemas.extraction import ProcessDocumentResponse
from app.services.storage import storage_service

logger = logging.getLogger("idp.services.processor")
settings = get_settings()


class DocumentProcessorService:
    """
    Coordinates extraction operations, timing, audit logs, and state transitions.
    """

    def resolve_file_path(self, document: Document) -> Path:
        """
        Locates the physical file on disk using current storage directory
        or saved relative storage path, rejecting directory traversal and
        symlinks escaping managed storage roots.
        """
        # 1. Validated path inside current active storage directory
        candidate = storage_service.resolve_safe_document_path(
            document.stored_filename,
            document.file_path,
        )
        if candidate.exists() and candidate.is_file():
            return candidate

        # 2. Secondary fallback strictly inside BACKEND_ROOT (non-symlink containment check)
        if document.file_path and ".." not in str(document.file_path):
            backend_root = BACKEND_ROOT.resolve(strict=False)
            candidate_rel = BACKEND_ROOT / document.file_path
            if candidate_rel.is_symlink():
                target = candidate_rel.resolve(strict=False)
                target.relative_to(backend_root)
            resolved_rel = candidate_rel.resolve(strict=False)
            try:
                resolved_rel.relative_to(backend_root)
                if resolved_rel.exists() and resolved_rel.is_file():
                    return candidate_rel
            except ValueError:
                pass

        raise FileNotFoundError(
            f"Physical file for document {document.id} not found on disk. "
            f"Expected inside managed storage."
        )

    def process_document(
        self,
        db: Session,
        document_id: int,
        user_id: int,
        lease_check: Optional[Callable[[], None]] = None,
    ) -> ProcessDocumentResponse:
        """
        Executes raw text extraction on the target document.
        Handles state transitions: uploaded -> processing -> completed / failed.
        """
        # 1. Verify document ownership
        document = (
            db.query(Document)
            .filter(Document.id == document_id, Document.user_id == user_id)
            .first()
        )
        if not document:
            logger.warning("Document not found or unauthorized: doc_id=%d, user_id=%d", document_id, user_id)
            raise ResourceNotFoundError(resource_name="Document", resource_id=document_id)

        # 2. Verify file existence on disk
        try:
            file_path = self.resolve_file_path(document)
        except FileNotFoundError as fnf_err:
            document.status = "failed"
            log = ProcessingLog(
                document_id=document.id,
                stage="document_processing",
                status="failed",
                message=str(fnf_err),
                execution_time_ms=0.0,
            )
            db.add(log)
            db.commit()
            raise DocumentProcessingException(
                message=f"Document file missing from disk: {document.filename}",
                stage="file_lookup",
                details={"document_id": document_id},
            ) from fnf_err

        # 3. Update status to 'processing' (fenced if called from worker job)
        document.status = "processing"
        if lease_check is not None:
            lease_check()
        db.commit()

        start_time = time.perf_counter()
        raw_text = ""
        extraction_method = "unknown"
        page_count: Optional[int] = None

        try:
            logger.info("Starting processing pipeline for doc_id=%d, file='%s'", document.id, file_path.name)
            is_pdf = document.mime_type == "application/pdf" or file_path.suffix.lower() == ".pdf"

            if is_pdf:
                # Stage: Native PDF extraction with PyMuPDF
                native_text, pages, is_meaningful = pdf_extractor.extract_native_text(file_path)
                page_count = pages

                if is_meaningful:
                    raw_text = native_text
                    extraction_method = "pymupdf"
                    logger.info("Native PyMuPDF extraction successful: doc_id=%d, pages=%d", document.id, pages)
                else:
                    # Fallback to OCR for scanned / image-only PDFs
                    cfg = get_settings()
                    logger.info("Native text insufficient (<%d chars). Attempting OCR fallback: doc_id=%d", cfg.MIN_NATIVE_TEXT_LENGTH, document.id)
                    if not ocr_extractor.is_available():
                        raise DocumentProcessingException(
                            message="Scanned PDF requires OCR, but Tesseract OCR is not installed or configured on the system.",
                            stage="ocr",
                            details={"document_id": document.id},
                        )

                    images = pdf_extractor.render_pdf_pages_to_images(file_path)
                    try:
                        ocr_text, _ = ocr_extractor.extract_text_from_images(images)
                    finally:
                        for img in images:
                            try:
                                img.close()
                            except Exception:
                                pass
                    raw_text = ocr_text
                    extraction_method = "pymupdf+tesseract"

            else:
                # Stage: Raster image OCR (PNG, JPEG)
                if not ocr_extractor.is_available():
                    raise DocumentProcessingException(
                        message="Image processing requires OCR, but Tesseract OCR is not installed or configured on the system.",
                        stage="ocr",
                        details={"document_id": document.id},
                    )

                raw_text = ocr_extractor.extract_text_from_image(file_path)
                page_count = 1
                extraction_method = "tesseract"

            # Check if extracted text is valid and non-empty
            if not raw_text or not raw_text.strip():
                raise DocumentProcessingException(
                    message="Document processing produced no readable text.",
                    stage="text_extraction",
                    details={"document_id": document.id, "method": extraction_method},
                )

            # Execution timing
            duration_ms = round((time.perf_counter() - start_time) * 1000, 2)

            # 4. Upsert DocumentExtraction record (Reprocessing-safe)
            extraction = (
                db.query(DocumentExtraction)
                .filter(DocumentExtraction.document_id == document.id)
                .first()
            )
            if extraction:
                extraction.raw_text = raw_text
                extraction.extraction_method = extraction_method
                extraction.processing_time_ms = duration_ms
            else:
                extraction = DocumentExtraction(
                    document_id=document.id,
                    raw_text=raw_text,
                    extraction_method=extraction_method,
                    processing_time_ms=duration_ms,
                )
                db.add(extraction)

            # 5. Record successful processing log
            log = ProcessingLog(
                document_id=document.id,
                stage="document_processing",
                status="completed",
                message=f"Text extracted ({len(raw_text)} chars, method={extraction_method}) in {duration_ms}ms",
                execution_time_ms=duration_ms,
            )
            db.add(log)

            # 6. Mark document status as completed & stage search index inside the same fenced transaction
            document.status = "completed"
            db.flush()
            try:
                from app.services.document_search_service import document_search_service
                document_search_service.sync_document_index(db, document.id, commit=False)
            except Exception:
                pass
            if lease_check is not None:
                lease_check()
            db.commit()

            logger.info("Processing completed successfully for doc_id=%d (%sms)", document.id, duration_ms)

            return ProcessDocumentResponse(
                document_id=document.id,
                status="completed",
                extraction_method=extraction_method,
                processing_time_ms=duration_ms,
                raw_text_length=len(raw_text),
                page_count=page_count,
                message="Document text extracted successfully.",
            )

        except Exception as exc:
            db.rollback()
            if exc.__class__.__name__ == "StaleWorkerLeaseError":
                raise
            duration_ms = round((time.perf_counter() - start_time) * 1000, 2)

            # Mark document status as failed and persist error log
            document.status = "failed"
            error_message = exc.message if isinstance(exc, AppException) else str(exc)
            log = ProcessingLog(
                document_id=document.id,
                stage="document_processing",
                status="failed",
                message=f"Extraction failed: {error_message}",
                execution_time_ms=duration_ms,
            )
            db.add(log)
            db.commit()

            logger.error("Processing failed for doc_id=%d: %s", document.id, error_message, exc_info=True)
            if isinstance(exc, AppException):
                raise exc
            raise DocumentProcessingException(
                message=f"Failed to process document: {error_message}",
                stage="document_processing",
                details={"document_id": document_id},
            ) from exc

    def get_extraction(
        self,
        db: Session,
        document_id: int,
        user_id: int,
    ) -> DocumentExtraction:
        """
        Retrieves the raw extraction result for a document, enforcing user ownership.
        """
        document = (
            db.query(Document)
            .filter(Document.id == document_id, Document.user_id == user_id)
            .first()
        )
        if not document:
            logger.warning("Extraction request for non-existent or unauthorized doc_id=%d, user_id=%d", document_id, user_id)
            raise ResourceNotFoundError(resource_name="Document", resource_id=document_id)

        extraction = (
            db.query(DocumentExtraction)
            .filter(DocumentExtraction.document_id == document_id)
            .first()
        )
        if not extraction:
            logger.info("No extraction found yet for doc_id=%d (status=%s)", document_id, document.status)
            raise ResourceNotFoundError(
                resource_name="DocumentExtraction",
                resource_id=document_id,
                details={"document_status": document.status, "message": "Document has not been processed yet or processing failed."},
            )

        return extraction


# Singleton instance
document_processor = DocumentProcessorService()
