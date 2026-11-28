"""
Workflow Automation & Document Routing Engine Package.
"""
from app.workflows.base import (
    ALLOWED_STATUS_TRANSITIONS,
    BaseWorkflowEngine,
    RoutingDecision,
    RoutingRule,
    SUPPORTED_WORKFLOW_QUEUES,
    SUPPORTED_WORKFLOW_STATUSES,
    WorkflowContext,
    WorkflowQueue,
    WorkflowStatus,
)
from app.workflows.rules import build_default_routing_rules
from app.workflows.workflow_engine import WorkflowEngine, workflow_engine

__all__ = [
    "ALLOWED_STATUS_TRANSITIONS",
    "BaseWorkflowEngine",
    "RoutingDecision",
    "RoutingRule",
    "SUPPORTED_WORKFLOW_QUEUES",
    "SUPPORTED_WORKFLOW_STATUSES",
    "WorkflowContext",
    "WorkflowQueue",
    "WorkflowStatus",
    "build_default_routing_rules",
    "WorkflowEngine",
    "workflow_engine",
]

