"""
Configurable Default Workflow Routing Rules.
Defines prioritized routing rules mapping extraction state, classification category,
confidence scores, and human-review requirements to queues and workflow statuses.
"""
from typing import List

from app.processors.classification import DocumentCategory
from app.workflows.base import RoutingRule, WorkflowContext, WorkflowQueue, WorkflowStatus


def build_default_routing_rules(confidence_threshold: float = 0.70) -> List[RoutingRule]:
    """
    Constructs the default ordered list of configurable workflow routing rules.
    Lower priority integers evaluate first.
    """
    return [
        # 1. Extraction / Processing Failure
        RoutingRule(
            rule_id="extraction_failed",
            name="Extraction Failed -> Processing Errors",
            priority=10,
            target_queue=WorkflowQueue.PROCESSING_ERRORS.value,
            target_status=WorkflowStatus.FAILED.value,
            description="Routes documents whose OCR or text extraction stage failed to Processing Errors.",
            condition=lambda ctx: ctx.document_status == "failed",
            reason_builder=lambda ctx: (
                "Document processing or text extraction failed; routed to Processing Errors queue."
            ),
        ),
        # 2. Extraction Currently Running without Extraction Record
        RoutingRule(
            rule_id="extraction_in_progress",
            name="Processing In Progress",
            priority=15,
            target_queue=WorkflowQueue.MANUAL_REVIEW.value,
            target_status=WorkflowStatus.PROCESSING.value,
            description="Marks documents actively undergoing text extraction as processing.",
            condition=lambda ctx: not ctx.has_extraction and ctx.document_status == "processing",
            reason_builder=lambda ctx: (
                "Document text extraction is currently in progress; awaiting extraction completion."
            ),
        ),
        # 3. Missing Extraction (Uploaded / Not Processed Yet)
        RoutingRule(
            rule_id="missing_extraction",
            name="Missing Extraction -> Pending",
            priority=20,
            target_queue=WorkflowQueue.MANUAL_REVIEW.value,
            target_status=WorkflowStatus.PENDING.value,
            description="Holds documents without extracted raw text in pending state.",
            condition=lambda ctx: not ctx.has_extraction,
            reason_builder=lambda ctx: (
                "Raw text extraction is not available yet; workflow is pending OCR/text extraction."
            ),
        ),
        # 4. Missing Classification
        RoutingRule(
            rule_id="missing_classification",
            name="Missing Classification -> Manual Review",
            priority=30,
            target_queue=WorkflowQueue.MANUAL_REVIEW.value,
            target_status=WorkflowStatus.AWAITING_REVIEW.value,
            description="Routes extracted documents lacking a classification record to Manual Review.",
            condition=lambda ctx: ctx.has_extraction and not ctx.has_classification,
            reason_builder=lambda ctx: (
                "Document has extracted text but no classification result; routed to Manual Review."
            ),
        ),
        # 5. Unknown Classification
        RoutingRule(
            rule_id="unknown_classification",
            name="Unknown Classification -> Manual Review",
            priority=40,
            target_queue=WorkflowQueue.MANUAL_REVIEW.value,
            target_status=WorkflowStatus.AWAITING_REVIEW.value,
            description="Routes documents classified as Other / Unknown to Manual Review.",
            condition=lambda ctx: (
                ctx.document_type == DocumentCategory.UNKNOWN.value
                and not ctx.is_classification_manually_reviewed
            ),
            reason_builder=lambda ctx: (
                "Document classification is Other / Unknown; routed to Manual Review for human categorization."
            ),
        ),
        # 6. Low-Confidence Classification
        RoutingRule(
            rule_id="low_confidence_classification",
            name="Low Classification Confidence -> Manual Review",
            priority=50,
            target_queue=WorkflowQueue.MANUAL_REVIEW.value,
            target_status=WorkflowStatus.AWAITING_REVIEW.value,
            description="Routes documents with classification confidence below threshold to Manual Review.",
            condition=lambda ctx: (
                ctx.confidence_score is not None
                and ctx.confidence_score < confidence_threshold
                and not ctx.is_classification_manually_reviewed
            ),
            reason_builder=lambda ctx: (
                f"Classification confidence ({ctx.confidence_score:.0%}) is below "
                f"the {confidence_threshold:.0%} threshold; routed to Manual Review."
            ),
        ),
        # 7. Human Review Required (Classification flag or unvalidated extracted fields)
        RoutingRule(
            rule_id="human_review_required",
            name="Human Review Required -> Human Review",
            priority=60,
            target_queue=WorkflowQueue.HUMAN_REVIEW.value,
            target_status=WorkflowStatus.AWAITING_REVIEW.value,
            description="Routes documents with flagged classification or unvalidated structured fields to Human Review.",
            condition=lambda ctx: (
                ctx.classification_needs_review or ctx.unvalidated_fields_count > 0
            ),
            reason_builder=lambda ctx: (
                f"Human review required ({ctx.unvalidated_fields_count} unvalidated field(s)"
                f"{', classification review flagged' if ctx.classification_needs_review else ''}); "
                f"routed to Human Review."
            ),
        ),
        # 8. Category-Specific Automated Routing Rules
        RoutingRule(
            rule_id="route_resume",
            name="Resume -> Resume Processing",
            priority=70,
            target_queue=WorkflowQueue.RESUME_PROCESSING.value,
            target_status=WorkflowStatus.PROCESSING.value,
            description="Routes verified resumes/CVs to Resume Processing.",
            condition=lambda ctx: ctx.document_type == DocumentCategory.RESUME.value,
            reason_builder=lambda ctx: (
                f"Classified as Resume / CV (confidence={_fmt_conf(ctx.confidence_score)}); "
                f"routed to Resume Processing."
            ),
        ),
        RoutingRule(
            rule_id="route_invoice",
            name="Invoice -> Invoice Processing",
            priority=71,
            target_queue=WorkflowQueue.INVOICE_PROCESSING.value,
            target_status=WorkflowStatus.PROCESSING.value,
            description="Routes verified invoices to Invoice Processing.",
            condition=lambda ctx: ctx.document_type == DocumentCategory.INVOICE.value,
            reason_builder=lambda ctx: (
                f"Classified as Invoice (confidence={_fmt_conf(ctx.confidence_score)}); "
                f"routed to Invoice Processing."
            ),
        ),
        RoutingRule(
            rule_id="route_receipt",
            name="Receipt -> Receipt Processing",
            priority=72,
            target_queue=WorkflowQueue.RECEIPT_PROCESSING.value,
            target_status=WorkflowStatus.PROCESSING.value,
            description="Routes verified receipts to Receipt Processing.",
            condition=lambda ctx: ctx.document_type == DocumentCategory.RECEIPT.value,
            reason_builder=lambda ctx: (
                f"Classified as Receipt (confidence={_fmt_conf(ctx.confidence_score)}); "
                f"routed to Receipt Processing."
            ),
        ),
        RoutingRule(
            rule_id="route_bank_statement",
            name="Bank Statement -> Financial Document Review",
            priority=73,
            target_queue=WorkflowQueue.FINANCIAL_DOCUMENT_REVIEW.value,
            target_status=WorkflowStatus.AWAITING_REVIEW.value,
            description="Routes bank statements to Financial Document Review.",
            condition=lambda ctx: ctx.document_type == DocumentCategory.BANK_STATEMENT.value,
            reason_builder=lambda ctx: (
                f"Classified as Bank Statement (confidence={_fmt_conf(ctx.confidence_score)}); "
                f"routed to Financial Document Review."
            ),
        ),
        RoutingRule(
            rule_id="route_identity_document",
            name="Identity Document -> Identity Verification",
            priority=74,
            target_queue=WorkflowQueue.IDENTITY_VERIFICATION.value,
            target_status=WorkflowStatus.AWAITING_REVIEW.value,
            description="Routes identity documents to Identity Verification.",
            condition=lambda ctx: ctx.document_type == DocumentCategory.IDENTITY_DOCUMENT.value,
            reason_builder=lambda ctx: (
                f"Classified as Identity Document (confidence={_fmt_conf(ctx.confidence_score)}); "
                f"routed to Identity Verification."
            ),
        ),
        RoutingRule(
            rule_id="route_academic_certificate",
            name="Academic Certificate -> Academic Verification",
            priority=75,
            target_queue=WorkflowQueue.ACADEMIC_VERIFICATION.value,
            target_status=WorkflowStatus.AWAITING_REVIEW.value,
            description="Routes academic certificates to Academic Verification.",
            condition=lambda ctx: ctx.document_type == DocumentCategory.ACADEMIC_CERTIFICATE.value,
            reason_builder=lambda ctx: (
                f"Classified as Academic Certificate (confidence={_fmt_conf(ctx.confidence_score)}); "
                f"routed to Academic Verification."
            ),
        ),
        RoutingRule(
            rule_id="route_legal_document",
            name="Legal Document -> Legal Review",
            priority=76,
            target_queue=WorkflowQueue.LEGAL_REVIEW.value,
            target_status=WorkflowStatus.AWAITING_REVIEW.value,
            description="Routes legal documents to Legal Review.",
            condition=lambda ctx: ctx.document_type == DocumentCategory.LEGAL_DOCUMENT.value,
            reason_builder=lambda ctx: (
                f"Classified as Legal Document (confidence={_fmt_conf(ctx.confidence_score)}); "
                f"routed to Legal Review."
            ),
        ),
    ]


def _fmt_conf(score: float | None) -> str:
    return f"{score:.0%}" if score is not None else "N/A"

