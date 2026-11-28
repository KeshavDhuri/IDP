"""
Base Workflow Interfaces, Lifecycle States, Queues, and Routing Contracts.
Defines extensible abstractions so rule-based routing can coexist with or
be extended by AI-driven routing strategies in future phases.
"""
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Callable, Dict, List, Optional, Set


class WorkflowStatus(str, Enum):
    """Canonical workflow lifecycle states."""
    PENDING = "pending"
    PROCESSING = "processing"
    AWAITING_REVIEW = "awaiting_review"
    APPROVED = "approved"
    REJECTED = "rejected"
    COMPLETED = "completed"
    FAILED = "failed"


SUPPORTED_WORKFLOW_STATUSES: List[str] = [s.value for s in WorkflowStatus]


class WorkflowQueue(str, Enum):
    """Canonical default routing queues."""
    RESUME_PROCESSING = "Resume Processing"
    INVOICE_PROCESSING = "Invoice Processing"
    RECEIPT_PROCESSING = "Receipt Processing"
    FINANCIAL_DOCUMENT_REVIEW = "Financial Document Review"
    IDENTITY_VERIFICATION = "Identity Verification"
    ACADEMIC_VERIFICATION = "Academic Verification"
    LEGAL_REVIEW = "Legal Review"
    MANUAL_REVIEW = "Manual Review"
    HUMAN_REVIEW = "Human Review"
    PROCESSING_ERRORS = "Processing Errors"


SUPPORTED_WORKFLOW_QUEUES: List[str] = [q.value for q in WorkflowQueue]

# Strict workflow state transition matrix.
# Prevents invalid transitions such as rejected -> completed or awaiting_review -> completed.
ALLOWED_STATUS_TRANSITIONS: Dict[str, Set[str]] = {
    WorkflowStatus.PENDING.value: {
        WorkflowStatus.PROCESSING.value,
        WorkflowStatus.AWAITING_REVIEW.value,
        WorkflowStatus.FAILED.value,
    },
    WorkflowStatus.PROCESSING.value: {
        WorkflowStatus.AWAITING_REVIEW.value,
        WorkflowStatus.APPROVED.value,
        WorkflowStatus.REJECTED.value,
        WorkflowStatus.COMPLETED.value,
        WorkflowStatus.FAILED.value,
    },
    WorkflowStatus.AWAITING_REVIEW.value: {
        WorkflowStatus.APPROVED.value,
        WorkflowStatus.REJECTED.value,
        WorkflowStatus.PROCESSING.value,
        WorkflowStatus.FAILED.value,
    },
    WorkflowStatus.APPROVED.value: {
        WorkflowStatus.COMPLETED.value,
        WorkflowStatus.AWAITING_REVIEW.value,
        WorkflowStatus.REJECTED.value,
    },
    WorkflowStatus.REJECTED.value: {
        WorkflowStatus.PENDING.value,
        WorkflowStatus.AWAITING_REVIEW.value,
    },
    WorkflowStatus.COMPLETED.value: set(),
    WorkflowStatus.FAILED.value: {
        WorkflowStatus.PENDING.value,
        WorkflowStatus.PROCESSING.value,
        WorkflowStatus.AWAITING_REVIEW.value,
    },
}


@dataclass(frozen=True)
class WorkflowContext:
    """
    Immutable snapshot of document, extraction, classification, and review signals
    evaluated by the workflow routing engine.
    """
    document_id: int
    document_status: str
    has_extraction: bool
    has_classification: bool
    document_type: str = "unknown"
    confidence_score: Optional[float] = None
    classification_needs_review: bool = False
    is_classification_manually_reviewed: bool = False
    total_fields_count: int = 0
    unvalidated_fields_count: int = 0
    current_workflow_status: Optional[str] = None
    is_workflow_manually_reviewed: bool = False


@dataclass
class RoutingRule:
    """
    Configurable routing rule evaluated in ascending priority order.
    Supports dynamic enable/disable and extension without changing engine code.
    """
    rule_id: str
    name: str
    priority: int
    target_queue: str
    target_status: str
    condition: Callable[[WorkflowContext], bool]
    reason_builder: Callable[[WorkflowContext], str]
    description: str = ""
    enabled: bool = True


@dataclass
class RoutingDecision:
    """Explainable workflow routing decision produced by a workflow engine."""
    workflow_status: str
    assigned_queue: str
    routing_reason: str
    matched_rule_id: str
    matched_rule_name: str
    metadata: Dict[str, Any] = field(default_factory=dict)


class BaseWorkflowEngine(ABC):
    """Abstract contract for document workflow routing engines."""

    @abstractmethod
    def evaluate(self, context: WorkflowContext) -> RoutingDecision:
        """Evaluates routing rules against context and returns a RoutingDecision."""
        raise NotImplementedError

