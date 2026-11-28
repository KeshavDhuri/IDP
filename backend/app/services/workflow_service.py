"""
Workflow Automation & Document Routing Service.
Coordinates rule evaluation, idempotent workflow persistence, state transition
validation, queue summaries, human review integration, and audit logging.
"""
import time
import logging
from datetime import datetime, timezone
from typing import Any, Callable, Dict, List, Optional, Tuple
from sqlalchemy import func
from sqlalchemy.orm import Session, joinedload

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
from app.models.workflow import DocumentWorkflow, WorkflowHistory
from app.workflows import (
    ALLOWED_STATUS_TRANSITIONS,
    SUPPORTED_WORKFLOW_STATUSES,
    WorkflowContext,
    WorkflowStatus,
    workflow_engine,
)

logger = logging.getLogger("idp.services.workflow")
settings = get_settings()

PROTECTED_HUMAN_STATUSES = {
    WorkflowStatus.APPROVED.value,
    WorkflowStatus.REJECTED.value,
    WorkflowStatus.COMPLETED.value,
}


class WorkflowService:
    """
    Executes and manages document workflows with strict tenant isolation,
    idempotency, state transition validation, and audit logging.
    """

    def _get_owned_document(
        self,
        db: Session,
        document_id: int,
        user_id: int,
    ) -> Document:
        """Retrieves a document belonging to user_id or raises 404 ResourceNotFoundError."""
        document = (
            db.query(Document)
            .filter(Document.id == document_id, Document.user_id == user_id)
            .first()
        )
        if not document:
            logger.warning(
                "Workflow access rejected: doc_id=%d not found or unauthorized for user_id=%d",
                document_id,
                user_id,
            )
            raise ResourceNotFoundError(resource_name="Document", resource_id=document_id)
        return document

    def _build_context(
        self,
        db: Session,
        document: Document,
        existing_workflow: Optional[DocumentWorkflow] = None,
    ) -> WorkflowContext:
        """Builds a WorkflowContext snapshot from extraction, fields, and classification."""
        extraction = (
            db.query(DocumentExtraction)
            .filter(DocumentExtraction.document_id == document.id)
            .first()
        )
        has_extraction = bool(
            extraction is not None and extraction.raw_text and extraction.raw_text.strip()
        )

        total_fields_count = 0
        unvalidated_fields_count = 0
        if extraction is not None:
            fields = (
                db.query(ExtractedField)
                .filter(ExtractedField.extraction_id == extraction.id)
                .all()
            )
            total_fields_count = len(fields)
            for field in fields:
                low_conf = (
                    field.confidence_score is not None
                    and field.confidence_score < settings.DEFAULT_CONFIDENCE_THRESHOLD
                )
                if (not field.is_validated) or low_conf:
                    unvalidated_fields_count += 1

        classification = (
            db.query(DocumentClassification)
            .filter(DocumentClassification.document_id == document.id)
            .first()
        )
        has_classification = classification is not None

        return WorkflowContext(
            document_id=document.id,
            document_status=document.status,
            has_extraction=has_extraction,
            has_classification=has_classification,
            document_type=(
                classification.document_type
                if classification is not None
                else document.document_type
            ),
            confidence_score=(
                classification.confidence_score
                if classification is not None
                else document.classification_confidence
            ),
            classification_needs_review=(
                bool(classification.needs_review)
                if classification is not None
                else False
            ),
            is_classification_manually_reviewed=(
                bool(classification.is_manually_reviewed)
                if classification is not None
                else False
            ),
            total_fields_count=total_fields_count,
            unvalidated_fields_count=unvalidated_fields_count,
            current_workflow_status=(
                existing_workflow.workflow_status if existing_workflow is not None else None
            ),
            is_workflow_manually_reviewed=(
                bool(existing_workflow.is_manually_reviewed)
                if existing_workflow is not None
                else False
            ),
        )

    def execute_workflow(
        self,
        db: Session,
        document_id: int,
        user_id: int,
        force: bool = False,
        lease_check: Optional[Callable[[], None]] = None,
    ) -> DocumentWorkflow:
        """
        Evaluates workflow routing rules for a document and persists or updates
        its DocumentWorkflow idempotently. Preserves human review decisions
        unless force=True.
        """
        document = self._get_owned_document(db, document_id, user_id)
        existing = (
            db.query(DocumentWorkflow)
            .filter(DocumentWorkflow.document_id == document.id)
            .first()
        )

        # Preserve human review decisions on automatic/re-executed workflow runs
        if (
            existing is not None
            and (
                existing.is_manually_reviewed
                or existing.workflow_status in PROTECTED_HUMAN_STATUSES
            )
            and not force
        ):
            latest_history = (
                db.query(WorkflowHistory)
                .filter(WorkflowHistory.workflow_id == existing.id)
                .order_by(WorkflowHistory.id.desc())
                .first()
            )
            if not latest_history or latest_history.action != "manual_decision_preserved":
                db.add(
                    WorkflowHistory(
                        workflow_id=existing.id,
                        document_id=document.id,
                        user_id=user_id,
                        action="manual_decision_preserved",
                        previous_status=existing.workflow_status,
                        new_status=existing.workflow_status,
                        previous_queue=existing.assigned_queue,
                        new_queue=existing.assigned_queue,
                        reason=(
                            f"Preserved manual workflow decision ('{existing.workflow_status}' "
                            f"in '{existing.assigned_queue}') during workflow re-evaluation."
                        ),
                        event_metadata={"force": force},
                    )
                )

            db.add(
                ProcessingLog(
                    document_id=document.id,
                    stage="workflow_execution",
                    status="completed",
                    message=(
                        f"Preserved manual workflow state '{existing.workflow_status}' "
                        f"in queue '{existing.assigned_queue}'."
                    ),
                    execution_time_ms=0.0,
                )
            )
            db.commit()
            db.refresh(existing)
            return existing

        start_time = time.perf_counter()

        try:
            context = self._build_context(db, document, existing)
            decision = workflow_engine.evaluate(context)
            duration_ms = round((time.perf_counter() - start_time) * 1000, 2)

            if existing is None:
                workflow = DocumentWorkflow(
                    document_id=document.id,
                    user_id=user_id,
                    workflow_status=decision.workflow_status,
                    assigned_queue=decision.assigned_queue,
                    routing_reason=decision.routing_reason,
                    rejection_reason=None,
                    is_manually_reviewed=False,
                    reviewed_by=None,
                    reviewed_at=None,
                    workflow_metadata=decision.metadata,
                    completed_at=(
                        datetime.now(timezone.utc)
                        if decision.workflow_status == WorkflowStatus.COMPLETED.value
                        else None
                    ),
                )
                db.add(workflow)
                db.flush()

                db.add(
                    WorkflowHistory(
                        workflow_id=workflow.id,
                        document_id=document.id,
                        user_id=user_id,
                        action="workflow_created",
                        previous_status=None,
                        new_status=workflow.workflow_status,
                        previous_queue=None,
                        new_queue=workflow.assigned_queue,
                        reason=decision.routing_reason,
                        event_metadata=decision.metadata,
                    )
                )
                db.add(
                    WorkflowHistory(
                        workflow_id=workflow.id,
                        document_id=document.id,
                        user_id=user_id,
                        action="document_routed",
                        previous_status=None,
                        new_status=workflow.workflow_status,
                        previous_queue=None,
                        new_queue=workflow.assigned_queue,
                        reason=decision.routing_reason,
                        event_metadata={"rule_id": decision.matched_rule_id},
                    )
                )
            else:
                workflow = existing
                prev_status = workflow.workflow_status
                prev_queue = workflow.assigned_queue
                prev_reason = workflow.routing_reason

                workflow.workflow_status = decision.workflow_status
                workflow.assigned_queue = decision.assigned_queue
                workflow.routing_reason = decision.routing_reason
                workflow.workflow_metadata = decision.metadata
                if force:
                    workflow.is_manually_reviewed = False
                    workflow.reviewed_by = None
                    workflow.reviewed_at = None
                    workflow.rejection_reason = None
                    workflow.completed_at = (
                        datetime.now(timezone.utc)
                        if decision.workflow_status == WorkflowStatus.COMPLETED.value
                        else None
                    )

                # Idempotency: only record history when status, queue, or routing rationale changed
                if (
                    prev_status != workflow.workflow_status
                    or prev_queue != workflow.assigned_queue
                    or prev_reason != workflow.routing_reason
                ):
                    if prev_status != workflow.workflow_status and prev_queue != workflow.assigned_queue:
                        action = "document_routed"
                    elif prev_status != workflow.workflow_status:
                        action = "status_changed"
                    elif prev_queue != workflow.assigned_queue:
                        action = "queue_changed"
                    else:
                        action = "document_routed"

                    db.add(
                        WorkflowHistory(
                            workflow_id=workflow.id,
                            document_id=document.id,
                            user_id=user_id,
                            action=action,
                            previous_status=prev_status,
                            new_status=workflow.workflow_status,
                            previous_queue=prev_queue,
                            new_queue=workflow.assigned_queue,
                            reason=decision.routing_reason,
                            event_metadata=decision.metadata,
                        )
                    )

            log_status = (
                "failed"
                if decision.workflow_status == WorkflowStatus.FAILED.value
                else "warning"
                if decision.workflow_status == WorkflowStatus.AWAITING_REVIEW.value
                else "completed"
            )
            db.add(
                ProcessingLog(
                    document_id=document.id,
                    stage="workflow_execution",
                    status=log_status,
                    message=(
                        f"Workflow routed to '{workflow.assigned_queue}' "
                        f"with status '{workflow.workflow_status}' "
                        f"(rule='{decision.matched_rule_id}') in {duration_ms}ms"
                    ),
                    execution_time_ms=duration_ms,
                )
            )

            db.flush()
            try:
                from app.services.document_search_service import document_search_service
                document_search_service.sync_document_index(db, document.id, commit=False)
            except Exception:
                pass
            if lease_check is not None:
                lease_check()
            db.commit()
            db.refresh(workflow)
            logger.info(
                "Workflow executed for doc_id=%d: status='%s', queue='%s' (%sms)",
                document.id,
                workflow.workflow_status,
                workflow.assigned_queue,
                duration_ms,
            )
            return workflow

        except Exception as exc:
            db.rollback()
            if exc.__class__.__name__ == "StaleWorkerLeaseError":
                raise
            duration_ms = round((time.perf_counter() - start_time) * 1000, 2)
            error_message = exc.message if isinstance(exc, AppException) else str(exc)

            db.add(
                ProcessingLog(
                    document_id=document.id,
                    stage="workflow_execution",
                    status="failed",
                    message=f"Workflow execution failed: {error_message}",
                    execution_time_ms=duration_ms,
                )
            )
            db.commit()

            logger.error(
                "Workflow execution failed for doc_id=%d: %s",
                document.id,
                error_message,
                exc_info=True,
            )
            if isinstance(exc, AppException):
                raise exc
            raise DocumentProcessingException(
                message=f"Failed to execute workflow: {error_message}",
                stage="workflow_execution",
                details={"document_id": document_id},
            ) from exc

    def get_workflow(
        self,
        db: Session,
        document_id: int,
        user_id: int,
    ) -> DocumentWorkflow:
        """Retrieves the workflow for an owned document."""
        document = self._get_owned_document(db, document_id, user_id)
        workflow = (
            db.query(DocumentWorkflow)
            .filter(DocumentWorkflow.document_id == document.id)
            .first()
        )
        if not workflow:
            raise ResourceNotFoundError(
                resource_name="DocumentWorkflow",
                resource_id=document.id,
                details={
                    "document_status": document.status,
                    "message": "Workflow has not been executed yet. Call POST /workflow/execute first.",
                },
            )
        return workflow

    def list_workflows(
        self,
        db: Session,
        user_id: int,
        workflow_status: Optional[str] = None,
        assigned_queue: Optional[str] = None,
        skip: int = 0,
        limit: int = 100,
    ) -> Tuple[List[DocumentWorkflow], int]:
        """Lists workflows belonging strictly to user_id with optional filtering."""
        query = (
            db.query(DocumentWorkflow)
            .options(joinedload(DocumentWorkflow.document))
            .filter(DocumentWorkflow.user_id == user_id)
        )
        if workflow_status:
            query = query.filter(DocumentWorkflow.workflow_status == workflow_status)
        if assigned_queue:
            query = query.filter(DocumentWorkflow.assigned_queue == assigned_queue)

        total = query.count()
        workflows = (
            query.order_by(DocumentWorkflow.updated_at.desc(), DocumentWorkflow.id.desc())
            .offset(skip)
            .limit(limit)
            .all()
        )
        return workflows, total

    def get_queue_summaries(
        self,
        db: Session,
        user_id: int,
    ) -> Dict[str, Any]:
        """Aggregates workflow status counts and queue counts scoped to user_id."""
        total_workflows = (
            db.query(func.count(DocumentWorkflow.id))
            .filter(DocumentWorkflow.user_id == user_id)
            .scalar()
            or 0
        )

        status_rows = (
            db.query(DocumentWorkflow.workflow_status, func.count(DocumentWorkflow.id))
            .filter(DocumentWorkflow.user_id == user_id)
            .group_by(DocumentWorkflow.workflow_status)
            .all()
        )
        status_counts: Dict[str, int] = {status: 0 for status in SUPPORTED_WORKFLOW_STATUSES}
        for status_val, cnt in status_rows:
            status_counts[status_val] = int(cnt)

        queue_rows = (
            db.query(DocumentWorkflow.assigned_queue, func.count(DocumentWorkflow.id))
            .filter(DocumentWorkflow.user_id == user_id)
            .group_by(DocumentWorkflow.assigned_queue)
            .order_by(func.count(DocumentWorkflow.id).desc())
            .all()
        )
        queues = [{"queue_name": q_name, "count": int(cnt)} for q_name, cnt in queue_rows]

        return {
            "total_workflows": int(total_workflows),
            "status_counts": status_counts,
            "queues": queues,
        }

    def update_workflow(
        self,
        db: Session,
        document_id: int,
        user_id: int,
        workflow_status: Optional[str] = None,
        assigned_queue: Optional[str] = None,
        reason: Optional[str] = None,
        rejection_reason: Optional[str] = None,
    ) -> DocumentWorkflow:
        """
        Updates workflow status or assigned queue, enforcing the permitted
        state transition matrix and recording audit history.
        """
        document = self._get_owned_document(db, document_id, user_id)
        workflow = (
            db.query(DocumentWorkflow)
            .filter(DocumentWorkflow.document_id == document.id)
            .first()
        )
        if not workflow:
            raise ResourceNotFoundError(
                resource_name="DocumentWorkflow",
                resource_id=document.id,
                details={"message": "Workflow has not been initialized yet."},
            )

        prev_status = workflow.workflow_status
        prev_queue = workflow.assigned_queue
        target_status = (
            workflow_status.strip().lower() if workflow_status is not None else prev_status
        )
        target_queue = (
            assigned_queue.strip() if assigned_queue is not None else prev_queue
        )

        if target_status not in SUPPORTED_WORKFLOW_STATUSES:
            raise ValidationException(
                message=f"Unsupported workflow_status '{workflow_status}'.",
                details={"allowed_statuses": SUPPORTED_WORKFLOW_STATUSES},
            )

        if not workflow_engine.is_transition_allowed(prev_status, target_status):
            allowed = sorted(ALLOWED_STATUS_TRANSITIONS.get(prev_status, set()))
            raise ValidationException(
                message=(
                    f"Invalid workflow transition from '{prev_status}' to '{target_status}'."
                ),
                details={
                    "current_status": prev_status,
                    "requested_status": target_status,
                    "allowed_transitions": allowed,
                },
            )

        if not target_queue:
            raise ValidationException(message="assigned_queue cannot be empty.")

        now = datetime.now(timezone.utc)
        effective_reason = reason or rejection_reason

        workflow.workflow_status = target_status
        workflow.assigned_queue = target_queue

        if target_status in {
            WorkflowStatus.APPROVED.value,
            WorkflowStatus.REJECTED.value,
        }:
            workflow.is_manually_reviewed = True
            workflow.reviewed_by = user_id
            workflow.reviewed_at = now

        if target_status == WorkflowStatus.REJECTED.value:
            workflow.rejection_reason = (
                rejection_reason or reason or workflow.rejection_reason or "Rejected by reviewer."
            )
            effective_reason = workflow.rejection_reason
            workflow.completed_at = None
        elif target_status == WorkflowStatus.COMPLETED.value:
            workflow.completed_at = now
        elif target_status in {
            WorkflowStatus.PENDING.value,
            WorkflowStatus.PROCESSING.value,
            WorkflowStatus.AWAITING_REVIEW.value,
        }:
            workflow.completed_at = None

        if effective_reason:
            workflow.routing_reason = effective_reason

        # Determine descriptive audit action
        if prev_status != target_status:
            action_map = {
                WorkflowStatus.APPROVED.value: "document_approved",
                WorkflowStatus.REJECTED.value: "document_rejected",
                WorkflowStatus.COMPLETED.value: "workflow_completed",
                WorkflowStatus.FAILED.value: "workflow_failed",
            }
            action = action_map.get(target_status, "status_changed")
        elif prev_queue != target_queue:
            action = "queue_changed"
        else:
            action = "workflow_updated"

        audit_reason = (
            effective_reason
            or f"Workflow updated: status '{prev_status}' -> '{target_status}', queue '{prev_queue}' -> '{target_queue}'."
        )

        db.add(
            WorkflowHistory(
                workflow_id=workflow.id,
                document_id=document.id,
                user_id=user_id,
                action=action,
                previous_status=prev_status,
                new_status=target_status,
                previous_queue=prev_queue,
                new_queue=target_queue,
                reason=audit_reason,
                event_metadata={
                    "is_manually_reviewed": workflow.is_manually_reviewed,
                    "rejection_reason": workflow.rejection_reason,
                },
            )
        )

        log_stage = (
            "human_review"
            if target_status in {WorkflowStatus.APPROVED.value, WorkflowStatus.REJECTED.value}
            else "workflow_execution"
        )
        db.add(
            ProcessingLog(
                document_id=document.id,
                stage=log_stage,
                status="failed" if target_status == WorkflowStatus.FAILED.value else "completed",
                message=(
                    f"Workflow {action}: status '{prev_status}' -> '{target_status}', "
                    f"queue '{target_queue}'"
                    + (f" ({audit_reason})" if audit_reason else "")
                ),
                execution_time_ms=0.0,
            )
        )

        db.commit()
        db.refresh(workflow)
        try:
            from app.services.document_search_service import document_search_service
            document_search_service.sync_document_index(db, document.id, commit=True)
        except Exception:
            pass
        logger.info(
            "Workflow updated for doc_id=%d by user_id=%d: %s -> %s (queue='%s')",
            document.id,
            user_id,
            prev_status,
            target_status,
            target_queue,
        )
        return workflow

    def get_workflow_history(
        self,
        db: Session,
        document_id: int,
        user_id: int,
    ) -> Tuple[DocumentWorkflow, List[WorkflowHistory]]:
        """Returns the workflow and ordered audit history for an owned document."""
        workflow = self.get_workflow(db, document_id, user_id)
        history = (
            db.query(WorkflowHistory)
            .filter(WorkflowHistory.workflow_id == workflow.id)
            .order_by(WorkflowHistory.id.desc())
            .all()
        )
        return workflow, history

    def sync_on_field_review(
        self,
        db: Session,
        document_id: int,
        user_id: int,
    ) -> Optional[DocumentWorkflow]:
        """
        Integrates Phase 8 field edits/approvals with an existing workflow.
        When all extracted fields are validated and classification does not need review,
        an awaiting_review workflow advances cleanly to approved with an audit trail.
        """
        workflow = (
            db.query(DocumentWorkflow)
            .filter(DocumentWorkflow.document_id == document_id)
            .first()
        )
        if not workflow:
            return None

        document = db.query(Document).filter(Document.id == document_id).first()
        if not document:
            return None

        context = self._build_context(db, document, workflow)
        metadata = dict(workflow.workflow_metadata or {})
        metadata["unvalidated_fields_count"] = context.unvalidated_fields_count
        metadata["total_fields_count"] = context.total_fields_count
        workflow.workflow_metadata = metadata

        if (
            workflow.workflow_status == WorkflowStatus.AWAITING_REVIEW.value
            and context.unvalidated_fields_count == 0
            and not context.classification_needs_review
            and context.has_classification
            and context.document_type != "unknown"
        ):
            prev_status = workflow.workflow_status
            now = datetime.now(timezone.utc)
            reason = "All extracted fields and classification verified during human review."
            workflow.workflow_status = WorkflowStatus.APPROVED.value
            workflow.is_manually_reviewed = True
            workflow.reviewed_by = user_id
            workflow.reviewed_at = now
            workflow.routing_reason = reason

            db.add(
                WorkflowHistory(
                    workflow_id=workflow.id,
                    document_id=document.id,
                    user_id=user_id,
                    action="document_approved",
                    previous_status=prev_status,
                    new_status=WorkflowStatus.APPROVED.value,
                    previous_queue=workflow.assigned_queue,
                    new_queue=workflow.assigned_queue,
                    reason=reason,
                    event_metadata={"trigger": "phase8_field_review"},
                )
            )
            db.commit()
            db.refresh(workflow)
        else:
            db.commit()
            db.refresh(workflow)

        return workflow

    def sync_on_classification_review(
        self,
        db: Session,
        document_id: int,
        user_id: int,
    ) -> Optional[DocumentWorkflow]:
        """
        Integrates Phase 9 manual classification confirmation/override with an existing
        workflow that has not yet received a final human workflow decision.
        """
        workflow = (
            db.query(DocumentWorkflow)
            .filter(DocumentWorkflow.document_id == document_id)
            .first()
        )
        if not workflow:
            return None

        if workflow.is_manually_reviewed or workflow.workflow_status in PROTECTED_HUMAN_STATUSES:
            return workflow

        return self.execute_workflow(db=db, document_id=document_id, user_id=user_id, force=False)


# Singleton instance
workflow_service = WorkflowService()

