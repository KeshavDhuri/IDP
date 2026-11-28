"""
Document Endpoints.
Provides authenticated multipart upload, document listing, document retrieval,
processing execution, raw text extraction retrieval, structured information extraction,
structured field retrieval, human-in-the-loop field review/editing, field approval,
and secure document file streaming.
"""
import logging
from typing import Literal, Optional
from fastapi import APIRouter, Depends, File, UploadFile, Query, Response, status
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.api.v1.endpoints.data_exports import build_export_http_response
from app.core.exceptions import ResourceNotFoundError
from app.core.rate_limit import rate_limit
from app.database.session import get_db
from app.models.user import User
from app.models.document import Document
from app.schemas.data_export import ExportOptionsSchema, ExportRequest
from app.schemas.document import (
    BulkDocumentActionRequest,
    BulkDocumentActionResponse,
    DocumentDeleteResponse,
    DocumentListResponse,
    DocumentRenameRequest,
    DocumentResponse,
    SearchMatchMetadata,
)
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
from app.services.document_search_service import document_search_service
from app.services.document_service import document_service
from app.services.document_processor import document_processor
from app.services.structured_extractor import structured_extractor
from app.services.review_service import review_service
from app.services.classification_service import classification_service
from app.services.data_export_service import data_export_service
from app.services.job_service import job_service

logger = logging.getLogger("idp.api.documents")
router = APIRouter()


def _build_document_dto(
    doc: Document,
    *,
    latest_job: Optional[object] = None,
    extraction_method: Optional[str] = None,
    fields_count: int = 0,
    fields_needing_review_count: int = 0,
    has_edited_fields: bool = False,
    search_match: Optional[SearchMatchMetadata] = None,
) -> DocumentResponse:
    dto = DocumentResponse.model_validate(doc)
    if latest_job is not None:
        dto.latest_job_id = getattr(latest_job, "id", None)
        dto.latest_job_status = getattr(latest_job, "status", None)
        dto.latest_job_progress = getattr(latest_job, "progress_percentage", None)
    dto.extraction_method = extraction_method
    dto.fields_count = fields_count
    dto.fields_needing_review_count = fields_needing_review_count
    dto.has_edited_fields = has_edited_fields
    dto.search_match = search_match
    return dto


@router.post(
    "/upload",
    response_model=DocumentResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Upload a Document",
    dependencies=[Depends(rate_limit(scope="documents_upload", setting_attr="RATE_LIMIT_WRITE_PER_MINUTE"))],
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
    summary="Search, Filter, Sort & List User Documents",
    dependencies=[Depends(rate_limit(scope="documents_search", setting_attr="RATE_LIMIT_SEARCH_PER_MINUTE"))],
    description=(
        "Returns a server-side searched, filtered, sorted, and paginated list of documents "
        "belonging exclusively to the authenticated user."
    ),
)
def list_documents(
    search: Optional[str] = Query(None, max_length=250, description="Search query (free text or qualified e.g. invoice_number:INV-1)"),
    search_scope: str = Query("all", description="Search scope: all, filename, text, fields"),
    document_type: Optional[str] = Query(None, description="Filter by document category"),
    status_filter: Optional[str] = Query(None, alias="status", description="Filter by document processing status"),
    file_format: Optional[str] = Query(None, description="Filter by file format: pdf, png, jpg, jpeg"),
    date_from: Optional[str] = Query(None, description="Upload start date (YYYY-MM-DD or ISO-8601)"),
    date_to: Optional[str] = Query(None, description="Upload end date (YYYY-MM-DD or ISO-8601)"),
    updated_from: Optional[str] = Query(None, description="Last updated start date (YYYY-MM-DD or ISO-8601)"),
    updated_to: Optional[str] = Query(None, description="Last updated end date (YYYY-MM-DD or ISO-8601)"),
    size_min: Optional[int] = Query(None, ge=0, description="Minimum file size in bytes"),
    size_max: Optional[int] = Query(None, ge=0, description="Maximum file size in bytes"),
    confidence_min: Optional[float] = Query(None, ge=0.0, le=1.0, description="Minimum classification confidence (0-1)"),
    confidence_max: Optional[float] = Query(None, ge=0.0, le=1.0, description="Maximum classification confidence (0-1)"),
    needs_review: Optional[bool] = Query(None, description="Filter by classification review requirement"),
    classification_reviewed: Optional[bool] = Query(None, description="Filter by manually reviewed classification"),
    unclassified: Optional[bool] = Query(None, description="Filter unclassified documents"),
    extraction_method: Optional[str] = Query(None, description="Filter by extraction method (e.g. pymupdf, tesseract, rule_based, ai, hybrid)"),
    has_extraction: Optional[bool] = Query(None, description="Filter documents with persisted raw text extraction"),
    has_fields_needing_review: Optional[bool] = Query(None, description="Filter documents having extracted fields needing review"),
    has_edited_fields: Optional[bool] = Query(None, description="Filter documents containing human-edited fields"),
    has_approved_fields: Optional[bool] = Query(None, description="Filter documents containing approved/validated fields"),
    workflow_status: Optional[str] = Query(None, description="Filter by Phase 10 workflow status"),
    assigned_queue: Optional[str] = Query(None, description="Filter by assigned workflow queue"),
    review_required_after_reprocess: Optional[bool] = Query(None, description="Filter documents flagged for review after reprocessing"),
    job_status: Optional[str] = Query(None, description="Filter by latest Phase 14 processing job status"),
    has_active_job: Optional[bool] = Query(None, description="Filter documents currently having an active processing job"),
    archived: str = Query("active", description="Archive view filter: active (default), archived, all"),
    sort_by: Optional[str] = Query(None, description="Sort field: created_at, updated_at, filename, file_size, document_type, classification_confidence, status, workflow_status, relevance"),
    sort_order: str = Query("desc", description="Sort order: asc or desc"),
    skip: int = Query(0, ge=0, description="Number of items to skip"),
    limit: int = Query(50, ge=1, le=100, description="Maximum number of items to return (max 100)"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> DocumentListResponse:
    """
    Searches, filters, sorts, and paginates documents owned by current authenticated user.
    """
    result = document_search_service.search_documents(
        db=db,
        user_id=current_user.id,
        search=search,
        search_scope=search_scope,
        document_type=document_type,
        status=status_filter,
        file_format=file_format,
        date_from=date_from,
        date_to=date_to,
        updated_from=updated_from,
        updated_to=updated_to,
        size_min=size_min,
        size_max=size_max,
        confidence_min=confidence_min,
        confidence_max=confidence_max,
        needs_review=needs_review,
        classification_reviewed=classification_reviewed,
        unclassified=unclassified,
        extraction_method=extraction_method,
        has_extraction=has_extraction,
        has_fields_needing_review=has_fields_needing_review,
        has_edited_fields=has_edited_fields,
        has_approved_fields=has_approved_fields,
        workflow_status=workflow_status,
        assigned_queue=assigned_queue,
        review_required_after_reprocess=review_required_after_reprocess,
        job_status=job_status,
        has_active_job=has_active_job,
        archived=archived,
        sort_by=sort_by,
        sort_order=sort_order,
        skip=skip,
        limit=limit,
    )
    items = []
    for doc in result["documents"]:
        fc, f_rev, f_ed = result["field_stats"].get(doc.id, (0, 0, False))
        items.append(
            _build_document_dto(
                doc,
                latest_job=result["latest_jobs"].get(doc.id),
                extraction_method=result["ext_methods"].get(doc.id),
                fields_count=fc,
                fields_needing_review_count=f_rev,
                has_edited_fields=f_ed,
                search_match=result["search_matches"].get(doc.id),
            )
        )
    return DocumentListResponse(
        total=result["total"],
        skip=result["skip"],
        limit=result["limit"],
        has_more=result["has_more"],
        documents=items,
    )


@router.post(
    "/bulk",
    response_model=BulkDocumentActionResponse,
    status_code=status.HTTP_200_OK,
    summary="Execute Bulk Document Action",
    dependencies=[Depends(rate_limit(scope="documents_bulk", setting_attr="RATE_LIMIT_WRITE_PER_MINUTE"))],
    description=(
        "Executes partial-success bulk actions ('process', 'retry', 'route', 'archive', "
        "'restore', 'delete') across deduplicated owned documents (max 50)."
    ),
)
def execute_bulk_document_action(
    payload: BulkDocumentActionRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> BulkDocumentActionResponse:
    return document_service.execute_bulk_action(
        db=db,
        user_id=current_user.id,
        request=payload,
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
    enrich = document_service.get_document_enrichment(db=db, document=document)
    return _build_document_dto(
        document,
        latest_job=enrich["latest_job"],
        extraction_method=enrich["extraction_method"],
        fields_count=enrich["fields_count"],
        fields_needing_review_count=enrich["fields_needing_review_count"],
        has_edited_fields=enrich["has_edited_fields"],
    )


@router.patch(
    "/{document_id}",
    response_model=DocumentResponse,
    status_code=status.HTTP_200_OK,
    summary="Rename Document Display Name",
    description=(
        "Updates user-facing document display_name while preserving original uploaded "
        "filename and disk storage path."
    ),
)
def rename_document(
    document_id: int,
    payload: DocumentRenameRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> DocumentResponse:
    document = document_service.rename_document(
        db=db,
        document_id=document_id,
        user_id=current_user.id,
        display_name=payload.display_name,
    )
    enrich = document_service.get_document_enrichment(db=db, document=document)
    return _build_document_dto(
        document,
        latest_job=enrich["latest_job"],
        extraction_method=enrich["extraction_method"],
        fields_count=enrich["fields_count"],
        fields_needing_review_count=enrich["fields_needing_review_count"],
        has_edited_fields=enrich["has_edited_fields"],
    )


@router.post(
    "/{document_id}/archive",
    response_model=DocumentResponse,
    status_code=status.HTTP_200_OK,
    summary="Archive Document",
    description=(
        "Moves an owned document into archived state (excluded from default active listing "
        "and active analytics). Rejects 409 if an active background job is running."
    ),
)
def archive_document(
    document_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> DocumentResponse:
    document = document_service.archive_document(
        db=db,
        document_id=document_id,
        user_id=current_user.id,
    )
    enrich = document_service.get_document_enrichment(db=db, document=document)
    return _build_document_dto(
        document,
        latest_job=enrich["latest_job"],
        extraction_method=enrich["extraction_method"],
        fields_count=enrich["fields_count"],
        fields_needing_review_count=enrich["fields_needing_review_count"],
        has_edited_fields=enrich["has_edited_fields"],
    )


@router.post(
    "/{document_id}/restore",
    response_model=DocumentResponse,
    status_code=status.HTTP_200_OK,
    summary="Restore Archived Document",
    description="Restores an archived document back into the active repository.",
)
def restore_document(
    document_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> DocumentResponse:
    document = document_service.restore_document(
        db=db,
        document_id=document_id,
        user_id=current_user.id,
    )
    enrich = document_service.get_document_enrichment(db=db, document=document)
    return _build_document_dto(
        document,
        latest_job=enrich["latest_job"],
        extraction_method=enrich["extraction_method"],
        fields_count=enrich["fields_count"],
        fields_needing_review_count=enrich["fields_needing_review_count"],
        has_edited_fields=enrich["has_edited_fields"],
    )


@router.delete(
    "/{document_id}",
    response_model=DocumentDeleteResponse,
    status_code=status.HTTP_200_OK,
    summary="Permanently Delete Document",
    description=(
        "Safely and permanently deletes an owned document, cascaded records, search index, "
        "and validated physical file. Rejects 409 if an active background job exists."
    ),
)
def delete_document(
    document_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> DocumentDeleteResponse:
    res = document_service.delete_document_permanently(
        db=db,
        document_id=document_id,
        user_id=current_user.id,
    )
    return DocumentDeleteResponse(**res)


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
        headers={"X-Content-Type-Options": "nosniff"},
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
    dependencies=[Depends(rate_limit(scope="documents_extract", setting_attr="RATE_LIMIT_WRITE_PER_MINUTE"))],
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
    document_service.get_document(db=db, document_id=document_id, user_id=current_user.id)
    job_service.ensure_no_active_job(db=db, document_id=document_id)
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
    document_service.get_document(db=db, document_id=document_id, user_id=current_user.id)
    job_service.ensure_no_active_job(db=db, document_id=document_id)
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
    document_service.get_document(db=db, document_id=document_id, user_id=current_user.id)
    job_service.ensure_no_active_job(db=db, document_id=document_id)
    classification = classification_service.review_classification(
        db=db,
        document_id=document_id,
        user_id=current_user.id,
        document_type=payload.document_type,
        classification_reason=payload.classification_reason,
    )
    return ClassificationResponse.model_validate(classification)


@router.get(
    "/{document_id}/export",
    status_code=status.HTTP_200_OK,
    summary="Export Single Document Structured Data",
    dependencies=[Depends(rate_limit(scope="exports_download", setting_attr="RATE_LIMIT_EXPORT_PER_MINUTE"))],
    description=(
        "Convenience endpoint exporting a single owned document's structured extracted fields "
        "in CSV, JSON, or Excel (.xlsx) format with masking, formula safety, and quality filters."
    ),
)
def export_single_document(
    document_id: int,
    format: Literal["csv", "json", "xlsx"] = Query("json", description="Output format: csv, json, or xlsx"),
    approved_only: bool = Query(False),
    completed_workflows_only: bool = Query(False),
    validated_fields_only: bool = Query(False),
    exclude_fields_needing_review: bool = Query(False),
    include_confidence: bool = Query(True),
    include_evidence: bool = Query(False),
    include_workflow: bool = Query(True),
    include_archived: bool = Query(False),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Response:
    req = ExportRequest(
        format=format,
        scope="single",
        document_id=document_id,
        options=ExportOptionsSchema(
            approved_only=approved_only,
            completed_workflows_only=completed_workflows_only,
            validated_fields_only=validated_fields_only,
            exclude_fields_needing_review=exclude_fields_needing_review,
            include_confidence=include_confidence,
            include_evidence=include_evidence,
            include_workflow=include_workflow,
            include_archived=include_archived,
        ),
    )
    res = data_export_service.execute_export(db=db, user_id=current_user.id, request=req)
    return build_export_http_response(res)
