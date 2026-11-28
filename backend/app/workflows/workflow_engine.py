"""
Modular Workflow Routing Engine.
Evaluates prioritized, configurable routing rules against a document's WorkflowContext
to produce deterministic, explainable queue assignments and initial workflow statuses.
"""
from typing import Dict, List, Optional

from app.core.config import get_settings
from app.workflows.base import (
    ALLOWED_STATUS_TRANSITIONS,
    BaseWorkflowEngine,
    RoutingDecision,
    RoutingRule,
    WorkflowContext,
    WorkflowQueue,
    WorkflowStatus,
)
from app.workflows.rules import build_default_routing_rules

settings = get_settings()


class WorkflowEngine(BaseWorkflowEngine):
    """
    Rule-based workflow routing engine supporting runtime rule registration,
    enabling/disabling, priority ordering, and transition validation.
    """

    def __init__(
        self,
        rules: Optional[List[RoutingRule]] = None,
        confidence_threshold: Optional[float] = None,
    ):
        self._confidence_threshold = (
            confidence_threshold
            if confidence_threshold is not None
            else settings.DEFAULT_CONFIDENCE_THRESHOLD
        )
        initial_rules = (
            rules
            if rules is not None
            else build_default_routing_rules(confidence_threshold=self._confidence_threshold)
        )
        self._rules: Dict[str, RoutingRule] = {r.rule_id: r for r in initial_rules}

    def list_rules(self) -> List[RoutingRule]:
        """Returns all registered routing rules sorted by priority."""
        return sorted(self._rules.values(), key=lambda r: (r.priority, r.rule_id))

    def add_or_replace_rule(self, rule: RoutingRule) -> None:
        """Registers a new routing rule or updates an existing rule by rule_id."""
        self._rules[rule.rule_id] = rule

    def set_rule_enabled(self, rule_id: str, enabled: bool) -> bool:
        """Enables or disables a routing rule by ID. Returns True if found."""
        rule = self._rules.get(rule_id)
        if not rule:
            return False
        rule.enabled = enabled
        return True

    def is_transition_allowed(self, current_status: str, target_status: str) -> bool:
        """Validates whether a status transition is permitted by the workflow state machine."""
        if current_status == target_status:
            return True
        allowed = ALLOWED_STATUS_TRANSITIONS.get(current_status, set())
        return target_status in allowed

    def evaluate(self, context: WorkflowContext) -> RoutingDecision:
        """
        Evaluates enabled rules in priority order and returns the first matching decision.
        Falls back safely to Manual Review if no rule matches.
        """
        for rule in self.list_rules():
            if not rule.enabled:
                continue
            if rule.condition(context):
                return RoutingDecision(
                    workflow_status=rule.target_status,
                    assigned_queue=rule.target_queue,
                    routing_reason=rule.reason_builder(context),
                    matched_rule_id=rule.rule_id,
                    matched_rule_name=rule.name,
                    metadata={
                        "rule_id": rule.rule_id,
                        "rule_priority": rule.priority,
                        "document_type": context.document_type,
                        "confidence_score": context.confidence_score,
                        "has_extraction": context.has_extraction,
                        "has_classification": context.has_classification,
                        "classification_needs_review": context.classification_needs_review,
                        "unvalidated_fields_count": context.unvalidated_fields_count,
                        "total_fields_count": context.total_fields_count,
                    },
                )

        # Safe fallback if all matching rules were disabled
        return RoutingDecision(
            workflow_status=WorkflowStatus.AWAITING_REVIEW.value,
            assigned_queue=WorkflowQueue.MANUAL_REVIEW.value,
            routing_reason="No active routing rule matched; routed to Manual Review fallback.",
            matched_rule_id="fallback_manual_review",
            matched_rule_name="Fallback -> Manual Review",
            metadata={
                "rule_id": "fallback_manual_review",
                "document_type": context.document_type,
                "confidence_score": context.confidence_score,
            },
        )


# Singleton instance
workflow_engine = WorkflowEngine()

