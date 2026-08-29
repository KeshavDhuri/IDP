"""
Document Endpoints.
Provides authenticated multipart upload, document listing, document retrieval,
processing execution, raw text extraction retrieval, structured information extraction,
and structured field retrieval.
"""
import logging
from typing import Optional
from fastapi import APIRouter, Depends, File, UploadFile, Query, status
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.database.session import get_db
from app.models.user import User
from app.schemas.document import DocumentResponse, DocumentListResponse
from app.schemas.extraction import (
    ProcessDocumentResponse,
    ExtractionResponse,
    ExtractFieldsResponse,
    ExtractedFieldResponse,
    DocumentFieldsResponse,
)
from app.services.document_service import document_service
from app.services.document_processor import document_processor
from app.services.structured_extractor import structured_extractor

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
        "Converts raw document text produced during processing into normalized, "
        "validated structured key-value fields. Enforces strict user ownership and idempotency."
    ),
)
def extract_document_fields(
    document_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ExtractFieldsResponse:
    """
    Executes deterministic structured information extraction on stored raw text.
    """
    logger.info("Structured extraction requested for doc_id=%d by user_id=%d", document_id, current_user.id)
    fields, duration_ms, extraction = structured_extractor.extract_fields(
        db=db,
        document_id=document_id,
        user_id=current_user.id,
    )
    return ExtractFieldsResponse(
        document_id=document_id,
        extraction_id=extraction.id,
        status="completed",
        fields_extracted=len(fields),
        processing_time_ms=duration_ms,
        fields=[ExtractedFieldResponse.model_validate(f) for f in fields],
        message="Structured fields extracted successfully.",
    )


@router.get(
    "/{document_id}/fields",
    response_model=DocumentFieldsResponse,
    status_code=status.HTTP_200_OK,
    summary="Get Extracted Structured Fields",
    description=(
        "Retrieves structured key-value fields for a processed document. "
        "Enforces strict user ownership; returns 404 if document is not found, unauthorized, "
        "or not yet processed."
    ),
)
def get_document_fields(
    document_id: int,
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
    )
    return DocumentFieldsResponse(
        document_id=document_id,
        extraction_id=extraction.id,
        total_fields=len(fields),
        fields=[ExtractedFieldResponse.model_validate(f) for f in fields],
    )
