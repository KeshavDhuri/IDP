"""
Workflow Automation & Document Routing Endpoints.
Provides authenticated endpoints for workflow execution, retrieval, queue summaries,
status/queue transitions, and workflow audit history.
"""
import logging
from typing import Optional
from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.database.session import get_db
from app.models.user import User
from app.schemas.workflow import (
    QueueSummaryItem,
    WorkflowHistoryListResponse,
    WorkflowHistoryResponse,
    WorkflowListResponse,
    WorkflowQueuesSummaryResponse,
    WorkflowResponse,
    WorkflowUpdateRequest,
    WorkflowWithDocumentResponse,
)
from app.services.document_service import document_service
from app.services.job_service import job_service
from app.services.workflow_service import workflow_service

logger = logging.getLogger("idp.api.workflows")

document_workflow_router = APIRouter()
workflows_router = APIRouter()


@document_workflow_router.post(
    "/{document_id}/workflow/execute",
    response_model=WorkflowResponse,
    status_code=status.HTTP_200_OK,
    summary="Execute Document Workflow",
    description=(
        "Evaluates configurable routing rules against a document's extraction, "
        "classification, and review status. Enforces ownership, idempotency, "
        "and preservation of manual human decisions unless force=true."
    ),
)
def execute_document_workflow(
    document_id: int,
    force: bool = Query(False, description="Force re-routing even if workflow was manually reviewed"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> WorkflowResponse:
    """Executes or re-evaluates workflow routing for an owned document."""
    logger.info("Workflow execution requested for doc_id=%d by user_id=%d", document_id, current_user.id)
    document_service.get_document(db=db, document_id=document_id, user_id=current_user.id)
    job_service.ensure_no_active_job(db=db, document_id=document_id)
    workflow = workflow_service.execute_workflow(
        db=db,
        document_id=document_id,
        user_id=current_user.id,
        force=force,
    )
    return WorkflowResponse.model_validate(workflow)


@document_workflow_router.get(
    "/{document_id}/workflow",
    response_model=WorkflowResponse,
    status_code=status.HTTP_200_OK,
    summary="Get Document Workflow",
    description="Retrieves the active workflow state and queue assignment for an owned document.",
)
def get_document_workflow(
    document_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> WorkflowResponse:
    """Retrieves workflow details for an owned document."""
    workflow = workflow_service.get_workflow(
        db=db,
        document_id=document_id,
        user_id=current_user.id,
    )
    return WorkflowResponse.model_validate(workflow)


@document_workflow_router.patch(
    "/{document_id}/workflow",
    response_model=WorkflowResponse,
    status_code=status.HTTP_200_OK,
    summary="Update Document Workflow",
    description=(
        "Transitions workflow status (approved, rejected, completed, etc.) or updates "
        "queue assignment where permitted by the workflow state machine."
    ),
)
def update_document_workflow(
    document_id: int,
    payload: WorkflowUpdateRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> WorkflowResponse:
    """Updates workflow status or assigned queue for an owned document."""
    logger.info("Workflow update requested for doc_id=%d by user_id=%d", document_id, current_user.id)
    document_service.get_document(db=db, document_id=document_id, user_id=current_user.id)
    job_service.ensure_no_active_job(db=db, document_id=document_id)
    workflow = workflow_service.update_workflow(
        db=db,
        document_id=document_id,
        user_id=current_user.id,
        workflow_status=payload.workflow_status,
        assigned_queue=payload.assigned_queue,
        reason=payload.reason,
        rejection_reason=payload.rejection_reason,
    )
    return WorkflowResponse.model_validate(workflow)


@document_workflow_router.get(
    "/{document_id}/workflow/history",
    response_model=WorkflowHistoryListResponse,
    status_code=status.HTTP_200_OK,
    summary="Get Document Workflow History",
    description="Retrieves the audit trail of workflow state transitions and routing events.",
)
def get_document_workflow_history(
    document_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> WorkflowHistoryListResponse:
    """Retrieves workflow event history for an owned document."""
    workflow, history = workflow_service.get_workflow_history(
        db=db,
        document_id=document_id,
        user_id=current_user.id,
    )
    return WorkflowHistoryListResponse(
        document_id=document_id,
        workflow_id=workflow.id,
        total=len(history),
        history=[WorkflowHistoryResponse.model_validate(item) for item in history],
    )


@workflows_router.get(
    "",
    response_model=WorkflowListResponse,
    status_code=status.HTTP_200_OK,
    summary="List User Workflows",
    description="Lists workflow records belonging exclusively to the authenticated user.",
)
def list_user_workflows(
    workflow_status: Optional[str] = Query(None, description="Filter by workflow status"),
    assigned_queue: Optional[str] = Query(None, description="Filter by assigned queue"),
    skip: int = Query(0, ge=0, description="Pagination offset"),
    limit: int = Query(100, ge=1, le=200, description="Maximum items to return"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> WorkflowListResponse:
    """Lists workflows owned by the authenticated user."""
    workflows, total = workflow_service.list_workflows(
        db=db,
        user_id=current_user.id,
        workflow_status=workflow_status,
        assigned_queue=assigned_queue,
        skip=skip,
        limit=limit,
    )
    items = []
    for wf in workflows:
        doc = wf.document
        items.append(
            WorkflowWithDocumentResponse(
                id=wf.id,
                document_id=wf.document_id,
                user_id=wf.user_id,
                workflow_status=wf.workflow_status,
                assigned_queue=wf.assigned_queue,
                routing_reason=wf.routing_reason,
                rejection_reason=wf.rejection_reason,
                is_manually_reviewed=wf.is_manually_reviewed,
                reviewed_by=wf.reviewed_by,
                reviewed_at=wf.reviewed_at,
                workflow_metadata=wf.workflow_metadata or {},
                created_at=wf.created_at,
                updated_at=wf.updated_at,
                completed_at=wf.completed_at,
                filename=doc.filename if doc else f"Document #{wf.document_id}",
                document_status=doc.status if doc else "unknown",
                document_type=doc.document_type if doc else "unknown",
                classification_confidence=doc.classification_confidence if doc else None,
                classification_needs_review=doc.classification_needs_review if doc else None,
            )
        )
    return WorkflowListResponse(total=total, workflows=items)


@workflows_router.get(
    "/queues",
    response_model=WorkflowQueuesSummaryResponse,
    status_code=status.HTTP_200_OK,
    summary="Get Workflow Queue Summaries",
    description="Returns aggregated workflow status counts and routing queue distribution for the authenticated user.",
)
def get_workflow_queue_summaries(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> WorkflowQueuesSummaryResponse:
    """Retrieves queue summaries and counts for the authenticated user."""
    summary = workflow_service.get_queue_summaries(db=db, user_id=current_user.id)
    return WorkflowQueuesSummaryResponse(
        total_workflows=summary["total_workflows"],
        status_counts=summary["status_counts"],
        queues=[QueueSummaryItem(**q) for q in summary["queues"]],
    )

