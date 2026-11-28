"""
Document Endpoints.
Provides authenticated multipart upload, document listing, document retrieval,
processing execution, raw text extraction retrieval, structured information extraction,
structured field retrieval, human-in-the-loop field review/editing, field approval,
and secure document file streaming.
"""
import logging
from typing import Optional
from fastapi import APIRouter, Depends, File, UploadFile, Query, status
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core.exceptions import ResourceNotFoundError
from app.database.session import get_db
from app.models.user import User
from app.models.document import Document
from app.schemas.document import DocumentResponse, DocumentListResponse
from app.schemas.extraction import (
    ProcessDocumentResponse,
    ExtractionResponse,
    ExtractFieldsResponse,
    ExtractedFieldResponse,
    DocumentFieldsResponse,
)
from app.schemas.review import UpdateFieldRequest
from app.schemas.classification import (
    ClassificationResponse,
    ClassificationReviewRequest,
)
from app.services.document_service import document_service
from app.services.document_processor import document_processor
from app.services.structured_extractor import structured_extractor
from app.services.review_service import review_service
from app.services.classification_service import classification_service
from app.services.job_service import job_service

logger = logging.getLogger("idp.api.documents")
router = APIRouter()


@router.post(
    "/upload",
    response_model=DocumentResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Upload a Document",
    description=(
        "Upload a PDF, PNG, or JPEG document up to 25 MB. "
        "Validates MIME type, extension, and magic byte file signature. "
        "Associates the document with the authenticated user."
    ),
)
async def upload_document(
    file: UploadFile = File(..., description="Document file to upload (PDF, PNG, JPEG)"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> DocumentResponse:
    """
    Handles authenticated multipart file upload.
    """
    logger.info("Upload request received from user_id=%d, filename='%s'", current_user.id, file.filename)
    document = await document_service.upload_document(
        db=db,
        user=current_user,
        file=file,
    )
    return document


@router.get(
    "",
    response_model=DocumentListResponse,
    status_code=status.HTTP_200_OK,
    summary="List User Documents",
    description="Returns a paginated list of documents belonging exclusively to the authenticated user.",
)
def list_documents(
    skip: int = Query(0, ge=0, description="Number of items to skip"),
    limit: int = Query(50, ge=1, le=100, description="Maximum number of items to return"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> DocumentListResponse:
    """
    Lists documents owned by current authenticated user.
    """
    documents, total = document_service.list_documents(
        db=db,
        user_id=current_user.id,
        skip=skip,
        limit=limit,
    )
    return DocumentListResponse(
        total=total,
        documents=[DocumentResponse.model_validate(doc) for doc in documents],
    )


@router.get(
    "/{document_id}",
    response_model=DocumentResponse,
    status_code=status.HTTP_200_OK,
    summary="Get Document Details",
    description=(
        "Retrieves metadata for a single document. "
        "Enforces strict ownership: returns 404 if not found or if the document belongs to another user."
    ),
)
def get_document(
    document_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> DocumentResponse:
    """
    Gets document metadata by ID for the current authenticated user.
    """
    document = document_service.get_document(
        db=db,
        document_id=document_id,
        user_id=current_user.id,
    )
    return document


@router.get(
    "/{document_id}/file",
    status_code=status.HTTP_200_OK,
    summary="Stream Document Physical File",
    description=(
        "Securely streams the physical uploaded document file for browser preview. "
        "Enforces strict user ownership; returns 404 if document is not found or unauthorized."
    ),
)
def get_document_file(
    document_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> FileResponse:
    """
    Streams the stored binary document file for browser viewing.
    """
    document = (
        db.query(Document)
        .filter(Document.id == document_id, Document.user_id == current_user.id)
        .first()
    )
    if not document:
        logger.warning("File streaming requested for missing/unauthorized doc_id=%d by user_id=%d", document_id, current_user.id)
        raise ResourceNotFoundError(resource_name="Document", resource_id=document_id)

    file_path = document_processor.resolve_file_path(document)
    return FileResponse(
        path=file_path,
        media_type=document.mime_type,
        filename=document.filename,
    )


@router.post(
    "/{document_id}/process",
    response_model=ProcessDocumentResponse,
    status_code=status.HTTP_200_OK,
    summary="Process Document and Extract Text",
    description=(
        "Triggers text extraction pipeline on an uploaded document. "
        "Uses PyMuPDF for native PDF text extraction with automatic Tesseract OCR fallback "
        "for scanned PDFs and raster images (PNG, JPEG). Enforces user ownership."
    ),
)
def process_document(
    document_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ProcessDocumentResponse:
    """
    Executes raw text extraction on a document belonging to the authenticated user.
    """
    logger.info("Processing request for doc_id=%d from user_id=%d", document_id, current_user.id)
    document_service.get_document(db=db, document_id=document_id, user_id=current_user.id)
    job_service.ensure_no_active_job(db=db, document_id=document_id)
    result = document_processor.process_document(
        db=db,
        document_id=document_id,
        user_id=current_user.id,
    )
    return result


@router.get(
    "/{document_id}/extraction",
    response_model=ExtractionResponse,
    status_code=status.HTTP_200_OK,
    summary="Get Extracted Text",
    description=(
        "Retrieves the raw extracted text and extraction metadata for a processed document. "
        "Enforces strict user ownership; returns 404 if document is not found, unauthorized, "
        "or not yet processed."
    ),
)
def get_document_extraction(
    document_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ExtractionResponse:
    """
    Retrieves full raw text extraction for the authenticated owner's document.
    """
    logger.info("Extraction retrieval for doc_id=%d from user_id=%d", document_id, current_user.id)
    extraction = document_processor.get_extraction(
        db=db,
        document_id=document_id,
        user_id=current_user.id,
    )
    return extraction


@router.post(
    "/{document_id}/extract",
    response_model=ExtractFieldsResponse,
    status_code=status.HTTP_200_OK,
    summary="Extract Structured Information",
    description=(
        "Routes extraction to the specialized document-type extractor based on Phase 9 "
        "classification (or optional category override) to produce normalized, validated, "
        "provenance-rich structured fields. Enforces strict user ownership and idempotency."
    ),
)
def extract_document_fields(
    document_id: int,
    category: Optional[str] = Query(
        None,
        description="Optional document category override for specialized extraction",
    ),
    mode: Optional[str] = Query(
        None,
        description="Optional extraction mode: hybrid, rule_based, or ai",
    ),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ExtractFieldsResponse:
    """
    Executes document-type-specific or hybrid structured information extraction.
    """
    logger.info(
        "Structured extraction requested for doc_id=%d by user_id=%d (mode=%s)",
        document_id,
        current_user.id,
        mode,
    )
    document_service.get_document(db=db, document_id=document_id, user_id=current_user.id)
    job_service.ensure_no_active_job(db=db, document_id=document_id)
    if mode is not None:
        fields, duration_ms, extraction = structured_extractor.extract_fields(
            db=db,
            document_id=document_id,
            user_id=current_user.id,
            category=category,
            mode=mode,
        )
    else:
        fields, duration_ms, extraction = structured_extractor.extract_fields(
            db=db,
            document_id=document_id,
            user_id=current_user.id,
            category=category,
        )
    outcome = structured_extractor.get_last_outcome()
    doc = db.query(Document).filter(Document.id == document_id).first()
    active_category = structured_extractor.resolve_document_category(
        db, doc, override_category=category
    ) if doc else (category or "unknown")
    extraction_method = (
        fields[0].extraction_method if fields else f"rule_based_{active_category}"
    )
    return ExtractFieldsResponse(
        document_id=document_id,
        extraction_id=extraction.id,
        document_type=active_category,
        extraction_method=extraction_method,
        status="completed",
        fields_extracted=len(fields),
        processing_time_ms=duration_ms,
        fields=[ExtractedFieldResponse.model_validate(f) for f in fields],
        message=outcome.summary_message if outcome and outcome.summary_message else "Structured fields extracted successfully.",
        requested_mode=outcome.mode_requested if outcome else mode,
        executed_mode=outcome.mode_executed if outcome else "rule_based",
        ai_invoked=outcome.ai_invoked if outcome else False,
        warnings=outcome.warnings if outcome else [],
    )


@router.get(
    "/{document_id}/fields",
    response_model=DocumentFieldsResponse,
    status_code=status.HTTP_200_OK,
    summary="Get Extracted Structured Fields",
    description=(
        "Retrieves structured key-value and nested fields for a processed document, "
        "optionally filtered by document category. Enforces strict user ownership."
    ),
)
def get_document_fields(
    document_id: int,
    category: Optional[str] = Query(
        None,
        description="Optional document category filter",
    ),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> DocumentFieldsResponse:
    """
    Retrieves stored structured fields for the authenticated owner's document.
    """
    logger.info("Field retrieval requested for doc_id=%d by user_id=%d", document_id, current_user.id)
    fields, extraction = structured_extractor.get_extracted_fields(
        db=db,
        document_id=document_id,
        user_id=current_user.id,
        category=category,
    )
    doc = db.query(Document).filter(Document.id == document_id).first()
    active_category = structured_extractor.resolve_document_category(db, doc) if doc else "unknown"
    return DocumentFieldsResponse(
        document_id=document_id,
        extraction_id=extraction.id,
        document_type=active_category,
        total_fields=len(fields),
        fields=[ExtractedFieldResponse.model_validate(f) for f in fields],
    )


@router.patch(
    "/{document_id}/fields/{field_id}",
    response_model=ExtractedFieldResponse,
    status_code=status.HTTP_200_OK,
    summary="Update/Edit Extracted Field",
    description=(
        "Updates a structured field value, validates it against domain rules, "
        "marks it as edited, preserves the original extracted value, and logs an audit record."
    ),
)
def update_document_field(
    document_id: int,
    field_id: int,
    payload: UpdateFieldRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ExtractedFieldResponse:
    """
    Updates an individual extracted field during human-in-the-loop review.
    """
    logger.info("Field %d update on doc_id=%d by user_id=%d", field_id, document_id, current_user.id)
    updated_field = review_service.update_field(
        db=db,
        document_id=document_id,
        field_id=field_id,
        user_id=current_user.id,
        new_value=payload.field_value,
        structured_value=payload.structured_value,
    )
    return ExtractedFieldResponse.model_validate(updated_field)


@router.post(
    "/{document_id}/fields/{field_id}/approve",
    response_model=ExtractedFieldResponse,
    status_code=status.HTTP_200_OK,
    summary="Approve/Validate Extracted Field",
    description=(
        "Marks an extracted field as verified and approved by reviewer, "
        "clearing review requirement flags and logging audit history."
    ),
)
def approve_document_field(
    document_id: int,
    field_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ExtractedFieldResponse:
    """
    Approves an individual extracted field without altering its value.
    """
    logger.info("Field %d approval on doc_id=%d by user_id=%d", field_id, document_id, current_user.id)
    approved_field = review_service.approve_field(
        db=db,
        document_id=document_id,
        field_id=field_id,
        user_id=current_user.id,
    )
    return ExtractedFieldResponse.model_validate(approved_field)


@router.post(
    "/{document_id}/classify",
    response_model=ClassificationResponse,
    status_code=status.HTTP_200_OK,
    summary="Classify Document",
    description=(
        "Executes explainable document classification using extracted raw text and available "
        "structured fields. Persists classification result, logs audit trail, enforces ownership, "
        "and preserves manually reviewed classifications unless force=true."
    ),
)
def classify_document(
    document_id: int,
    force: bool = Query(False, description="Overwrite manually reviewed classification if true"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ClassificationResponse:
    """
    Triggers intelligent classification on a processed document belonging to the authenticated user.
    """
    logger.info("Classification requested for doc_id=%d by user_id=%d (force=%s)", document_id, current_user.id, force)
    document_service.get_document(db=db, document_id=document_id, user_id=current_user.id)
    job_service.ensure_no_active_job(db=db, document_id=document_id)
    classification = classification_service.classify_document(
        db=db,
        document_id=document_id,
        user_id=current_user.id,
        force=force,
    )
    return ClassificationResponse.model_validate(classification)


@router.get(
    "/{document_id}/classification",
    response_model=ClassificationResponse,
    status_code=status.HTTP_200_OK,
    summary="Get Document Classification",
    description=(
        "Retrieves the latest explainable classification result for a document. "
        "Enforces strict user ownership; returns 404 if document is not found, unauthorized, "
        "or not yet classified."
    ),
)
def get_document_classification(
    document_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ClassificationResponse:
    """
    Retrieves the latest stored classification result for the authenticated owner's document.
    """
    logger.info("Classification retrieval requested for doc_id=%d by user_id=%d", document_id, current_user.id)
    classification = classification_service.get_classification(
        db=db,
        document_id=document_id,
        user_id=current_user.id,
    )
    return ClassificationResponse.model_validate(classification)


@router.patch(
    "/{document_id}/classification",
    response_model=ClassificationResponse,
    status_code=status.HTTP_200_OK,
    summary="Review or Override Document Classification",
    description=(
        "Allows a human reviewer to confirm or override the predicted document category, "
        "clearing review warnings while keeping machine predictions separate and protected "
        "against automatic reclassification."
    ),
)
def review_document_classification(
    document_id: int,
    payload: ClassificationReviewRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ClassificationResponse:
    """
    Confirms or overrides the document's classification during human-in-the-loop review.
    """
    logger.info("Classification review submitted for doc_id=%d by user_id=%d", document_id, current_user.id)
    classification = classification_service.review_classification(
        db=db,
        document_id=document_id,
        user_id=current_user.id,
        document_type=payload.document_type,
        classification_reason=payload.classification_reason,
    )
    return ClassificationResponse.model_validate(classification)
