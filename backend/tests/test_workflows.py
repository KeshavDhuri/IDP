"""
Comprehensive Test Suite for Phase 10: Workflow Automation & Document Routing.
Tests category routing, low-confidence and unknown routing, missing extraction/classification
handling, idempotency, state transition validation, queue summaries, Phase 8/9 human review
integration, manual decision preservation, audit logging, and tenant isolation.
"""
import uuid
from typing import Generator, Optional
import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.main import app
from app.core.config import get_settings
from app.core.security import get_password_hash, create_access_token
from app.database.session import SessionLocal
from app.models.classification import DocumentClassification
from app.models.document import Document
from app.models.extraction import DocumentExtraction, ExtractedField
from app.models.log import ProcessingLog
from app.models.user import User
from app.models.workflow import DocumentWorkflow, WorkflowHistory
from app.processors.classification import DocumentCategory
from app.services.classification_service import classification_service
from app.workflows import (
    WorkflowContext,
    WorkflowEngine,
    WorkflowQueue,
    WorkflowStatus,
)

settings = get_settings()
client = TestClient(app)


@pytest.fixture(scope="function")
def db() -> Generator[Session, None, None]:
    """Provides an isolated database session."""
    session: Session = SessionLocal()
    try:
        yield session
    finally:
        session.rollback()
        session.close()


def _cleanup_user(db: Session, user_id: int) -> None:
    db.rollback()
    doc_ids = [d.id for d in db.query(Document.id).filter(Document.user_id == user_id).all()]
    if doc_ids:
        db.query(WorkflowHistory).filter(
            WorkflowHistory.document_id.in_(doc_ids)
        ).delete(synchronize_session=False)
        db.query(DocumentWorkflow).filter(
            DocumentWorkflow.document_id.in_(doc_ids)
        ).delete(synchronize_session=False)
        db.query(DocumentClassification).filter(
            DocumentClassification.document_id.in_(doc_ids)
        ).delete(synchronize_session=False)
        db.query(ProcessingLog).filter(
            ProcessingLog.document_id.in_(doc_ids)
        ).delete(synchronize_session=False)
        db.query(ExtractedField).filter(
            ExtractedField.extraction_id.in_(
                db.query(DocumentExtraction.id).filter(DocumentExtraction.document_id.in_(doc_ids))
            )
        ).delete(synchronize_session=False)
        db.query(DocumentExtraction).filter(
            DocumentExtraction.document_id.in_(doc_ids)
        ).delete(synchronize_session=False)
        db.query(Document).filter(Document.user_id == user_id).delete(synchronize_session=False)
    db.query(User).filter(User.id == user_id).delete(synchronize_session=False)
    db.commit()


@pytest.fixture(scope="function")
def test_user(db: Session) -> Generator[User, None, None]:
    """Primary authenticated test user."""
    email = f"wf_user_{uuid.uuid4().hex[:8]}@example.com"
    user = User(
        email=email,
        hashed_password=get_password_hash("WorkflowPassword123!"),
        full_name="Workflow Test User",
        is_active=True,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    yield user
    _cleanup_user(db, user.id)


@pytest.fixture(scope="function")
def other_user(db: Session) -> Generator[User, None, None]:
    """Secondary authenticated test user for cross-tenant isolation tests."""
    email = f"wf_other_{uuid.uuid4().hex[:8]}@example.com"
    user = User(
        email=email,
        hashed_password=get_password_hash("OtherWorkflowPass123!"),
        full_name="Other Workflow User",
        is_active=True,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    yield user
    _cleanup_user(db, user.id)


def get_auth_header(user: User) -> dict:
    token = create_access_token(subject=str(user.id))
    return {"Authorization": f"Bearer {token}"}


def create_doc_with_state(
    db: Session,
    user: User,
    *,
    doc_status: str = "completed",
    raw_text: Optional[str] = "Sample extracted document text",
    doc_type: Optional[str] = None,
    confidence: Optional[float] = None,
    cls_needs_review: bool = False,
    cls_manually_reviewed: bool = False,
    unvalidated_field: bool = False,
    filename: str = "doc.pdf",
) -> Document:
    """Helper to create a document with configurable extraction, fields, and classification."""
    doc = Document(
        user_id=user.id,
        filename=filename,
        stored_filename=f"{uuid.uuid4().hex}.pdf",
        file_path="storage/uploads/mock_workflow.pdf",
        file_size=4096,
        mime_type="application/pdf",
        status=doc_status,
        document_type=doc_type or "unknown",
        classification_confidence=confidence,
    )
    db.add(doc)
    db.commit()
    db.refresh(doc)

    if raw_text is not None:
        ext = DocumentExtraction(
            document_id=doc.id,
            raw_text=raw_text,
            extraction_method="pymupdf",
            processing_time_ms=10.0,
        )
        db.add(ext)
        db.commit()
        db.refresh(ext)

        if unvalidated_field:
            field = ExtractedField(
                extraction_id=ext.id,
                field_name="email",
                field_value="bad-email",
                original_value="bad-email",
                confidence_score=0.45,
                is_validated=False,
                is_edited=False,
                validation_message="Invalid email format.",
            )
            db.add(field)
            db.commit()

    if doc_type is not None and confidence is not None:
        cls_row = DocumentClassification(
            document_id=doc.id,
            document_type=doc_type,
            predicted_document_type=doc_type,
            confidence_score=confidence,
            matched_keywords=["MockSignal"],
            classification_reason="Test fixture classification",
            needs_review=cls_needs_review,
            is_manually_reviewed=cls_manually_reviewed,
        )
        db.add(cls_row)
        db.commit()

    return doc


# =============================================================================
# 1. Category Routing Tests (All 8 Supported Categories + Rule Extensibility)
# =============================================================================

@pytest.mark.parametrize(
    "category,expected_queue,expected_status",
    [
        (DocumentCategory.RESUME.value, WorkflowQueue.RESUME_PROCESSING.value, WorkflowStatus.PROCESSING.value),
        (DocumentCategory.INVOICE.value, WorkflowQueue.INVOICE_PROCESSING.value, WorkflowStatus.PROCESSING.value),
        (DocumentCategory.RECEIPT.value, WorkflowQueue.RECEIPT_PROCESSING.value, WorkflowStatus.PROCESSING.value),
        (DocumentCategory.BANK_STATEMENT.value, WorkflowQueue.FINANCIAL_DOCUMENT_REVIEW.value, WorkflowStatus.AWAITING_REVIEW.value),
        (DocumentCategory.IDENTITY_DOCUMENT.value, WorkflowQueue.IDENTITY_VERIFICATION.value, WorkflowStatus.AWAITING_REVIEW.value),
        (DocumentCategory.ACADEMIC_CERTIFICATE.value, WorkflowQueue.ACADEMIC_VERIFICATION.value, WorkflowStatus.AWAITING_REVIEW.value),
        (DocumentCategory.LEGAL_DOCUMENT.value, WorkflowQueue.LEGAL_REVIEW.value, WorkflowStatus.AWAITING_REVIEW.value),
    ],
)
def test_routing_for_all_classified_categories(
    db: Session,
    test_user: User,
    category: str,
    expected_queue: str,
    expected_status: str,
):
    """Verify every supported classified document category routes to its expected queue and status."""
    doc = create_doc_with_state(
        db,
        test_user,
        doc_type=category,
        confidence=0.92,
        cls_needs_review=False,
    )
    headers = get_auth_header(test_user)

    res = client.post(f"/api/v1/documents/{doc.id}/workflow/execute", headers=headers)
    assert res.status_code == 200
    data = res.json()

    assert data["document_id"] == doc.id
    assert data["assigned_queue"] == expected_queue
    assert data["workflow_status"] == expected_status
    assert data["is_manually_reviewed"] is False
    # Machine classification must never automatically approve a document
    assert data["workflow_status"] != WorkflowStatus.APPROVED.value


def test_configurable_rules_can_be_disabled_and_enabled():
    """Verify workflow engine allows enabling/disabling rules without hardcoding."""
    engine = WorkflowEngine()
    ctx = WorkflowContext(
        document_id=1,
        document_status="completed",
        has_extraction=True,
        has_classification=True,
        document_type=DocumentCategory.RESUME.value,
        confidence_score=0.95,
    )
    assert engine.evaluate(ctx).assigned_queue == WorkflowQueue.RESUME_PROCESSING.value
    assert engine.set_rule_enabled("route_resume", False) is True
    assert engine.evaluate(ctx).assigned_queue == WorkflowQueue.MANUAL_REVIEW.value
    assert engine.set_rule_enabled("route_resume", True) is True


# =============================================================================
# 2. Low-Confidence, Unknown, & Missing Extraction / Classification Handling
# =============================================================================

def test_low_confidence_classification_routes_to_manual_review(db: Session, test_user: User):
    """Verify confidence < 0.70 routes to Manual Review with awaiting_review status."""
    doc = create_doc_with_state(
        db,
        test_user,
        doc_type="invoice",
        confidence=0.52,
        cls_needs_review=True,
    )
    headers = get_auth_header(test_user)

    res = client.post(f"/api/v1/documents/{doc.id}/workflow/execute", headers=headers)
    assert res.status_code == 200
    data = res.json()

    assert data["assigned_queue"] == WorkflowQueue.MANUAL_REVIEW.value
    assert data["workflow_status"] == WorkflowStatus.AWAITING_REVIEW.value
    assert "below" in data["routing_reason"].lower()


def test_unknown_classification_routes_to_manual_review(db: Session, test_user: User):
    """Verify unknown classification routes to Manual Review."""
    doc = create_doc_with_state(
        db,
        test_user,
        doc_type="unknown",
        confidence=0.10,
        cls_needs_review=True,
    )
    headers = get_auth_header(test_user)

    res = client.post(f"/api/v1/documents/{doc.id}/workflow/execute", headers=headers)
    assert res.status_code == 200
    data = res.json()

    assert data["assigned_queue"] == WorkflowQueue.MANUAL_REVIEW.value
    assert data["workflow_status"] == WorkflowStatus.AWAITING_REVIEW.value


def test_missing_classification_handled_safely(db: Session, test_user: User):
    """Verify extracted document without classification routes safely to Manual Review."""
    doc = create_doc_with_state(
        db,
        test_user,
        doc_status="completed",
        raw_text="Some text without classification record",
        doc_type=None,
        confidence=None,
    )
    headers = get_auth_header(test_user)

    res = client.post(f"/api/v1/documents/{doc.id}/workflow/execute", headers=headers)
    assert res.status_code == 200
    data = res.json()

    assert data["assigned_queue"] == WorkflowQueue.MANUAL_REVIEW.value
    assert data["workflow_status"] == WorkflowStatus.AWAITING_REVIEW.value
    assert "no classification" in data["routing_reason"].lower()


def test_missing_extraction_and_failed_extraction_handling(db: Session, test_user: User):
    """Verify missing extraction sets pending and failed extraction routes to Processing Errors."""
    pending_doc = create_doc_with_state(db, test_user, doc_status="uploaded", raw_text=None)
    failed_doc = create_doc_with_state(db, test_user, doc_status="failed", raw_text=None)
    headers = get_auth_header(test_user)

    res_pending = client.post(f"/api/v1/documents/{pending_doc.id}/workflow/execute", headers=headers)
    assert res_pending.status_code == 200
    assert res_pending.json()["workflow_status"] == WorkflowStatus.PENDING.value

    res_failed = client.post(f"/api/v1/documents/{failed_doc.id}/workflow/execute", headers=headers)
    assert res_failed.status_code == 200
    assert res_failed.json()["workflow_status"] == WorkflowStatus.FAILED.value
    assert res_failed.json()["assigned_queue"] == WorkflowQueue.PROCESSING_ERRORS.value


# =============================================================================
# 3. Persistence, Idempotency, Listing, & Queue Summaries
# =============================================================================

def test_workflow_persistence_idempotency_and_queues(db: Session, test_user: User):
    """Verify workflow persistence, idempotent re-execution, listing, and queue summaries."""
    doc = create_doc_with_state(db, test_user, doc_type="invoice", confidence=0.90)
    headers = get_auth_header(test_user)

    res1 = client.post(f"/api/v1/documents/{doc.id}/workflow/execute", headers=headers)
    assert res1.status_code == 200
    wf1 = res1.json()

    hist1 = client.get(f"/api/v1/documents/{doc.id}/workflow/history", headers=headers).json()
    initial_history_count = hist1["total"]
    assert initial_history_count == 2  # workflow_created + document_routed

    # Execute again with identical state -> must be idempotent
    res2 = client.post(f"/api/v1/documents/{doc.id}/workflow/execute", headers=headers)
    assert res2.status_code == 200
    wf2 = res2.json()
    assert wf2["id"] == wf1["id"]

    hist2 = client.get(f"/api/v1/documents/{doc.id}/workflow/history", headers=headers).json()
    assert hist2["total"] == initial_history_count

    db.rollback()
    assert db.query(DocumentWorkflow).filter(DocumentWorkflow.document_id == doc.id).count() == 1

    # Retrieve via GET /documents/{id}/workflow
    get_res = client.get(f"/api/v1/documents/{doc.id}/workflow", headers=headers)
    assert get_res.status_code == 200
    assert get_res.json()["assigned_queue"] == WorkflowQueue.INVOICE_PROCESSING.value

    # List via GET /workflows and GET /workflows/queues
    list_res = client.get("/api/v1/workflows", headers=headers)
    assert list_res.status_code == 200
    assert list_res.json()["total"] == 1
    assert list_res.json()["workflows"][0]["document_id"] == doc.id

    queues_res = client.get("/api/v1/workflows/queues", headers=headers)
    assert queues_res.status_code == 200
    q_data = queues_res.json()
    assert q_data["total_workflows"] == 1
    assert q_data["status_counts"]["processing"] == 1
    assert q_data["queues"][0]["queue_name"] == WorkflowQueue.INVOICE_PROCESSING.value
    assert q_data["queues"][0]["count"] == 1


# =============================================================================
# 4. State Transitions, Queue Assignment, & Audit Logging
# =============================================================================

def test_valid_and_invalid_status_transitions_and_queue_assignment(db: Session, test_user: User):
    """Verify valid transitions (approve->complete, reject), invalid transitions (422), and queue moves."""
    doc = create_doc_with_state(db, test_user, doc_type="bank_statement", confidence=0.91)
    headers = get_auth_header(test_user)

    # Initial routing -> awaiting_review in Financial Document Review
    exec_res = client.post(f"/api/v1/documents/{doc.id}/workflow/execute", headers=headers)
    assert exec_res.status_code == 200
    assert exec_res.json()["workflow_status"] == WorkflowStatus.AWAITING_REVIEW.value

    # Invalid: awaiting_review -> completed directly (must be approved first)
    invalid_skip = client.patch(
        f"/api/v1/documents/{doc.id}/workflow",
        headers=headers,
        json={"workflow_status": "completed"},
    )
    assert invalid_skip.status_code == 422

    # Valid: queue reassignment
    queue_res = client.patch(
        f"/api/v1/documents/{doc.id}/workflow",
        headers=headers,
        json={"assigned_queue": "Human Review", "reason": "Escalated to senior reviewer"},
    )
    assert queue_res.status_code == 200
    assert queue_res.json()["assigned_queue"] == "Human Review"

    # Valid: awaiting_review -> approved -> completed
    approve_res = client.patch(
        f"/api/v1/documents/{doc.id}/workflow",
        headers=headers,
        json={"workflow_status": "approved", "reason": "Statements reconciled"},
    )
    assert approve_res.status_code == 200
    assert approve_res.json()["workflow_status"] == "approved"
    assert approve_res.json()["is_manually_reviewed"] is True

    complete_res = client.patch(
        f"/api/v1/documents/{doc.id}/workflow",
        headers=headers,
        json={"workflow_status": "completed", "reason": "Archived in ERP"},
    )
    assert complete_res.status_code == 200
    assert complete_res.json()["workflow_status"] == "completed"
    assert complete_res.json()["completed_at"] is not None

    # Invalid: completed -> rejected
    invalid_after_complete = client.patch(
        f"/api/v1/documents/{doc.id}/workflow",
        headers=headers,
        json={"workflow_status": "rejected", "rejection_reason": "Too late"},
    )
    assert invalid_after_complete.status_code == 422

    # Check history & ProcessingLog
    hist_res = client.get(f"/api/v1/documents/{doc.id}/workflow/history", headers=headers)
    assert hist_res.status_code == 200
    actions = [e["action"] for e in hist_res.json()["history"]]
    assert "workflow_created" in actions
    assert "queue_changed" in actions
    assert "document_approved" in actions
    assert "workflow_completed" in actions

    db.rollback()
    wf_logs = (
        db.query(ProcessingLog)
        .filter(
            ProcessingLog.document_id == doc.id,
            ProcessingLog.stage.in_(["workflow_execution", "human_review"]),
        )
        .all()
    )
    assert len(wf_logs) >= 4


def test_human_rejection_retains_reason_and_blocks_direct_completion(db: Session, test_user: User):
    """Verify rejection retains rejection_reason and prevents rejected -> completed."""
    doc = create_doc_with_state(db, test_user, doc_type="identity_document", confidence=0.88)
    headers = get_auth_header(test_user)

    client.post(f"/api/v1/documents/{doc.id}/workflow/execute", headers=headers)

    reject_res = client.patch(
        f"/api/v1/documents/{doc.id}/workflow",
        headers=headers,
        json={
            "workflow_status": "rejected",
            "rejection_reason": "ID photograph is illegible",
        },
    )
    assert reject_res.status_code == 200
    rejected = reject_res.json()
    assert rejected["workflow_status"] == "rejected"
    assert rejected["rejection_reason"] == "ID photograph is illegible"
    assert rejected["is_manually_reviewed"] is True

    # Invalid: rejected -> completed directly
    invalid_res = client.patch(
        f"/api/v1/documents/{doc.id}/workflow",
        headers=headers,
        json={"workflow_status": "completed"},
    )
    assert invalid_res.status_code == 422


# =============================================================================
# 5. Human Review Integration & Preservation Across Re-execution / Reclassification
# =============================================================================

def test_phase8_field_approval_advances_human_review_workflow(db: Session, test_user: User):
    """Verify unvalidated fields route to Human Review and Phase 8 approval advances workflow."""
    doc = create_doc_with_state(
        db,
        test_user,
        doc_type="resume",
        confidence=0.95,
        unvalidated_field=True,
    )
    headers = get_auth_header(test_user)

    exec_res = client.post(f"/api/v1/documents/{doc.id}/workflow/execute", headers=headers)
    assert exec_res.status_code == 200
    assert exec_res.json()["assigned_queue"] == WorkflowQueue.HUMAN_REVIEW.value
    assert exec_res.json()["workflow_status"] == WorkflowStatus.AWAITING_REVIEW.value

    # Approve the unvalidated field via Phase 8 endpoint
    fields = client.get(f"/api/v1/documents/{doc.id}/fields", headers=headers).json()["fields"]
    field_id = fields[0]["id"]
    app_res = client.post(f"/api/v1/documents/{doc.id}/fields/{field_id}/approve", headers=headers)
    assert app_res.status_code == 200

    # Workflow should now be approved automatically via Phase 8 hook
    wf_res = client.get(f"/api/v1/documents/{doc.id}/workflow", headers=headers)
    assert wf_res.status_code == 200
    assert wf_res.json()["workflow_status"] == WorkflowStatus.APPROVED.value
    assert wf_res.json()["is_manually_reviewed"] is True


def test_manual_decision_and_classification_preserved_on_reexecution(db: Session, test_user: User):
    """Verify automatic workflow re-execution and reclassification preserve human decisions."""
    doc = create_doc_with_state(
        db,
        test_user,
        raw_text="INVOICE #100\nBill To: Acme\nSubtotal: $100\nTax: $10\nTotal Amount: $110\nInvoice Date: 2026-10-01",
        doc_type="unknown",
        confidence=0.30,
        cls_needs_review=True,
    )
    headers = get_auth_header(test_user)

    # 1. Execute workflow -> lands in Manual Review
    wf1 = client.post(f"/api/v1/documents/{doc.id}/workflow/execute", headers=headers).json()
    assert wf1["assigned_queue"] == WorkflowQueue.MANUAL_REVIEW.value

    # 2. Manually review classification to 'receipt' -> workflow syncs to Receipt Processing
    cls_review = client.patch(
        f"/api/v1/documents/{doc.id}/classification",
        headers=headers,
        json={"document_type": "receipt", "classification_reason": "Confirmed by operator"},
    )
    assert cls_review.status_code == 200

    wf_after_cls = client.get(f"/api/v1/documents/{doc.id}/workflow", headers=headers).json()
    assert wf_after_cls["assigned_queue"] == WorkflowQueue.RECEIPT_PROCESSING.value

    # 3. Approve workflow manually
    approve_res = client.patch(
        f"/api/v1/documents/{doc.id}/workflow",
        headers=headers,
        json={"workflow_status": "approved", "reason": "Manually approved"},
    )
    assert approve_res.status_code == 200

    # 4. Re-run classification & workflow execution -> both manual decisions must be preserved
    re_cls = classification_service.classify_document(db, doc.id, test_user.id, force=False)
    assert re_cls.document_type == "receipt"
    assert re_cls.is_manually_reviewed is True

    re_wf = client.post(f"/api/v1/documents/{doc.id}/workflow/execute", headers=headers).json()
    assert re_wf["workflow_status"] == WorkflowStatus.APPROVED.value
    assert re_wf["assigned_queue"] == WorkflowQueue.RECEIPT_PROCESSING.value
    assert re_wf["is_manually_reviewed"] is True


# =============================================================================
# 6. Security: Unauthenticated & Cross-Tenant Isolation
# =============================================================================

def test_unauthenticated_workflow_endpoints_rejected(db: Session, test_user: User):
    """Verify unauthenticated requests to all workflow endpoints return 401."""
    doc = create_doc_with_state(db, test_user, doc_type="invoice", confidence=0.90)

    assert client.post(f"/api/v1/documents/{doc.id}/workflow/execute").status_code == 401
    assert client.get(f"/api/v1/documents/{doc.id}/workflow").status_code == 401
    assert client.patch(f"/api/v1/documents/{doc.id}/workflow", json={"workflow_status": "approved"}).status_code == 401
    assert client.get(f"/api/v1/documents/{doc.id}/workflow/history").status_code == 401
    assert client.get("/api/v1/workflows").status_code == 401
    assert client.get("/api/v1/workflows/queues").status_code == 401


def test_cross_tenant_workflow_isolation(db: Session, test_user: User, other_user: User):
    """Verify User B cannot execute, view, update, or list User A's workflows."""
    doc = create_doc_with_state(db, test_user, doc_type="invoice", confidence=0.90)
    owner_headers = get_auth_header(test_user)
    other_headers = get_auth_header(other_user)

    assert client.post(f"/api/v1/documents/{doc.id}/workflow/execute", headers=owner_headers).status_code == 200

    assert client.post(f"/api/v1/documents/{doc.id}/workflow/execute", headers=other_headers).status_code == 404
    assert client.get(f"/api/v1/documents/{doc.id}/workflow", headers=other_headers).status_code == 404
    assert client.patch(
        f"/api/v1/documents/{doc.id}/workflow",
        headers=other_headers,
        json={"workflow_status": "approved"},
    ).status_code == 404
    assert client.get(f"/api/v1/documents/{doc.id}/workflow/history", headers=other_headers).status_code == 404

    other_list = client.get("/api/v1/workflows", headers=other_headers).json()
    assert other_list["total"] == 0
    other_queues = client.get("/api/v1/workflows/queues", headers=other_headers).json()
    assert other_queues["total_workflows"] == 0

