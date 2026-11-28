"""
Processing Jobs API Endpoints (Phase 14).

Provides authenticated background job submission, status polling, stage history,
paginated listing, cooperative cancellation, and retry controls with strict
tenant isolation and concurrency protection.
"""
import logging
from typing import Optional
from fastapi import APIRouter, Body, Depends, Query, status
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core.rate_limit import rate_limit
from app.database.session import get_db
from app.models.document import Document
from app.models.user import User
from app.schemas.job import (
    ProcessingJobCreateRequest,
    ProcessingJobHistoryResponse,
    ProcessingJobListResponse,
    ProcessingJobResponse,
    ProcessingJobStageResponse,
    ProcessingJobWithDocumentResponse,
)
from app.services.job_service import SUPPORTED_JOB_STATUSES, job_service

logger = logging.getLogger("idp.api.jobs")

document_jobs_router = APIRouter()
jobs_router = APIRouter()


@document_jobs_router.post(
    "/{document_id}/jobs",
    response_model=ProcessingJobResponse,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Submit Automated Processing Job",
    dependencies=[Depends(rate_limit(scope="jobs_submit", setting_attr="RATE_LIMIT_WRITE_PER_MINUTE"))],
    description=(
        "Queues a durable background pipeline job for end-to-end document processing "
        "(validation, text extraction/OCR, layout, classification, hybrid/rule extraction, "
        "verification, validation, and workflow routing). Rejects duplicate active jobs (409)."
    ),
)
def submit_document_processing_job(
    document_id: int,
    payload: Optional[ProcessingJobCreateRequest] = Body(default=None),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ProcessingJobResponse:
    req = payload or ProcessingJobCreateRequest()
    job = job_service.create_job(
        db=db,
        document_id=document_id,
        user_id=current_user.id,
        extraction_mode=req.extraction_mode,
        force_reprocess=req.force_reprocess,
        category=req.category,
    )
    return ProcessingJobResponse.model_validate(job)


@document_jobs_router.get(
    "/{document_id}/jobs",
    response_model=ProcessingJobListResponse,
    status_code=status.HTTP_200_OK,
    summary="List Processing Jobs for Document",
    description="Returns chronological processing job history for an owned document.",
)
def get_document_processing_jobs(
    document_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ProcessingJobListResponse:
    jobs = job_service.list_document_jobs(
        db=db,
        document_id=document_id,
        user_id=current_user.id,
    )
    doc = db.query(Document).filter(Document.id == document_id, Document.user_id == current_user.id).first()
    counts = {s: 0 for s in SUPPORTED_JOB_STATUSES}
    items = []
    for j in jobs:
        counts[j.status] = counts.get(j.status, 0) + 1
        dto = ProcessingJobWithDocumentResponse.model_validate(j)
        if doc is not None:
            dto.filename = doc.filename
            dto.document_status = doc.status
            dto.document_type = doc.document_type
            dto.workflow_status = doc.workflow_status
            dto.assigned_queue = doc.assigned_queue
        items.append(dto)
    return ProcessingJobListResponse(total=len(items), status_counts=counts, jobs=items)


@jobs_router.get(
    "",
    response_model=ProcessingJobListResponse,
    status_code=status.HTTP_200_OK,
    summary="List User Processing Jobs",
    description="Lists processing jobs owned by the authenticated user with status filters and summary counts.",
)
def list_user_processing_jobs(
    status_filter: Optional[str] = Query(None, alias="status", description="Filter jobs by lifecycle status"),
    document_id: Optional[int] = Query(None, description="Optional document ID filter"),
    skip: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=200),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ProcessingJobListResponse:
    enriched, total, status_counts = job_service.list_user_jobs(
        db=db,
        user_id=current_user.id,
        status=status_filter,
        document_id=document_id,
        skip=skip,
        limit=limit,
    )
    items = []
    for entry in enriched:
        dto = ProcessingJobWithDocumentResponse.model_validate(entry["job"])
        dto.filename = entry["filename"]
        dto.document_status = entry["document_status"]
        dto.document_type = entry["document_type"]
        dto.workflow_status = entry["workflow_status"]
        dto.assigned_queue = entry["assigned_queue"]
        items.append(dto)
    return ProcessingJobListResponse(total=total, status_counts=status_counts, jobs=items)


@jobs_router.get(
    "/{job_id}",
    response_model=ProcessingJobWithDocumentResponse,
    status_code=status.HTTP_200_OK,
    summary="Get Processing Job Status",
    description="Retrieves live status, current stage, completed stages, and progress percentage for an owned job.",
)
def get_processing_job(
    job_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ProcessingJobWithDocumentResponse:
    job = job_service.get_job(db=db, job_id=job_id, user_id=current_user.id)
    doc = db.query(Document).filter(Document.id == job.document_id, Document.user_id == current_user.id).first()
    dto = ProcessingJobWithDocumentResponse.model_validate(job)
    if doc is not None:
        dto.filename = doc.filename
        dto.document_status = doc.status
        dto.document_type = doc.document_type
        dto.workflow_status = doc.workflow_status
        dto.assigned_queue = doc.assigned_queue
    return dto


@jobs_router.post(
    "/{job_id}/retry",
    response_model=ProcessingJobResponse,
    status_code=status.HTTP_200_OK,
    summary="Retry Failed or Cancelled Job",
    description="Re-queues an eligible failed or cancelled processing job belonging to the user.",
)
def retry_processing_job(
    job_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ProcessingJobResponse:
    job = job_service.retry_job(db=db, job_id=job_id, user_id=current_user.id)
    return ProcessingJobResponse.model_validate(job)


@jobs_router.post(
    "/{job_id}/cancel",
    response_model=ProcessingJobResponse,
    status_code=status.HTTP_200_OK,
    summary="Cancel Processing Job",
    description="Cancels queued jobs immediately or signals cooperative cancellation for running jobs.",
)
def cancel_processing_job(
    job_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ProcessingJobResponse:
    job = job_service.cancel_job(db=db, job_id=job_id, user_id=current_user.id)
    return ProcessingJobResponse.model_validate(job)


@jobs_router.get(
    "/{job_id}/history",
    response_model=ProcessingJobHistoryResponse,
    status_code=status.HTTP_200_OK,
    summary="Get Processing Job Stage History",
    description="Returns ordered stage-by-stage execution telemetry across attempts for an owned job.",
)
def get_processing_job_history(
    job_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ProcessingJobHistoryResponse:
    job = job_service.get_job(db=db, job_id=job_id, user_id=current_user.id)
    history = job_service.get_job_history(db=db, job_id=job_id, user_id=current_user.id)
    return ProcessingJobHistoryResponse(
        job_id=job.id,
        document_id=job.document_id,
        total=len(history),
        history=[ProcessingJobStageResponse.model_validate(s) for s in history],
    )
