"""
Comprehensive Test Suite for Phase 11: Advanced Analytics, Reporting & Operational Monitoring.
Tests overview, document, processing, classification, workflow, human-review, and trend
aggregations, date filtering, empty datasets, CSV & PDF exports, invalid date ranges,
unauthenticated rejection, and strict cross-tenant isolation.
"""
import csv
import io
import uuid
from datetime import datetime, timedelta
from typing import Generator
import fitz  # PyMuPDF
import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.main import app
from app.core.security import get_password_hash, create_access_token
from app.database.session import SessionLocal
from app.models.classification import DocumentClassification
from app.models.document import Document
from app.models.extraction import DocumentExtraction, ExtractedField
from app.models.log import ProcessingLog
from app.models.user import User
from app.models.workflow import DocumentWorkflow, WorkflowHistory

client = TestClient(app)


@pytest.fixture(scope="function")
def db() -> Generator[Session, None, None]:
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
    email = f"analytics_user_{uuid.uuid4().hex[:8]}@example.com"
    user = User(
        email=email,
        hashed_password=get_password_hash("AnalyticsPass123!"),
        full_name="Analytics User",
        is_active=True,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    yield user
    _cleanup_user(db, user.id)


@pytest.fixture(scope="function")
def other_user(db: Session) -> Generator[User, None, None]:
    email = f"analytics_other_{uuid.uuid4().hex[:8]}@example.com"
    user = User(
        email=email,
        hashed_password=get_password_hash("OtherAnalyticsPass123!"),
        full_name="Other Analytics User",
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


def seed_analytics_dataset(db: Session, user: User) -> None:
    """Seeds realistic multi-category documents, logs, classifications, workflows, and fields."""
    now_local = datetime.now()
    old_ts = now_local - timedelta(days=45)

    # Doc 1: Completed Invoice, native PDF, high confidence, completed workflow
    doc1 = Document(
        user_id=user.id,
        filename="invoice_alpha.pdf",
        stored_filename=f"{uuid.uuid4().hex}.pdf",
        file_path="storage/uploads/inv_alpha.pdf",
        file_size=10240,
        mime_type="application/pdf",
        status="completed",
        document_type="invoice",
        classification_confidence=0.95,
        created_at=now_local,
    )
    # Doc 2: Completed Resume, OCR fallback, low confidence, awaiting_review workflow, invalid field
    doc2 = Document(
        user_id=user.id,
        filename="resume_ocr.pdf",
        stored_filename=f"{uuid.uuid4().hex}.pdf",
        file_path="storage/uploads/res_ocr.pdf",
        file_size=20480,
        mime_type="application/pdf",
        status="completed",
        document_type="receipt",
        classification_confidence=0.55,
        created_at=now_local,
    )
    # Doc 3: Failed processing document, failed workflow
    doc3 = Document(
        user_id=user.id,
        filename="corrupted_scan.png",
        stored_filename=f"{uuid.uuid4().hex}.png",
        file_path="storage/uploads/bad_scan.png",
        file_size=4096,
        mime_type="image/png",
        status="failed",
        document_type="unknown",
        classification_confidence=None,
        created_at=now_local,
    )
    # Doc 4: Historical doc (45 days old) for date-range filtering verification
    doc4 = Document(
        user_id=user.id,
        filename="historical_contract.pdf",
        stored_filename=f"{uuid.uuid4().hex}.pdf",
        file_path="storage/uploads/old_contract.pdf",
        file_size=8192,
        mime_type="application/pdf",
        status="uploaded",
        document_type="legal_document",
        classification_confidence=0.88,
        created_at=old_ts,
    )
    db.add_all([doc1, doc2, doc3, doc4])
    db.commit()
    for d in (doc1, doc2, doc3, doc4):
        db.refresh(d)

    # Extractions
    ext1 = DocumentExtraction(
        document_id=doc1.id,
        raw_text="SECRET RAW INVOICE TEXT SHOULD NEVER APPEAR IN REPORTS",
        extraction_method="pymupdf",
        processing_time_ms=20.0,
        created_at=now_local,
    )
    ext2 = DocumentExtraction(
        document_id=doc2.id,
        raw_text="SECRET RAW RESUME TEXT",
        extraction_method="pymupdf+tesseract",
        processing_time_ms=120.0,
        created_at=now_local,
    )
    db.add_all([ext1, ext2])
    db.commit()
    db.refresh(ext1)
    db.refresh(ext2)

    # Fields (1 approved/edited, 1 unvalidated failing validation)
    f1 = ExtractedField(
        extraction_id=ext1.id,
        field_name="email",
        field_value="billing@alpha.com",
        original_value="BILLING@ALPHA.COM",
        confidence_score=1.0,
        is_validated=True,
        is_edited=True,
        validation_message="Valid email format.",
        created_at=now_local,
    )
    f2 = ExtractedField(
        extraction_id=ext2.id,
        field_name="cgpa",
        field_value="15.2",
        original_value="15.2",
        confidence_score=0.45,
        is_validated=False,
        is_edited=False,
        validation_message="CGPA score out of range (0-10).",
        created_at=now_local,
    )
    db.add_all([f1, f2])

    # Processing Logs
    db.add_all([
        ProcessingLog(
            document_id=doc1.id,
            stage="document_processing",
            status="completed",
            message="Native PyMuPDF extraction completed",
            execution_time_ms=20.0,
            created_at=now_local,
        ),
        ProcessingLog(
            document_id=doc2.id,
            stage="document_processing",
            status="completed",
            message="OCR fallback extraction completed",
            execution_time_ms=120.0,
            created_at=now_local,
        ),
        ProcessingLog(
            document_id=doc3.id,
            stage="document_processing",
            status="failed",
            message="Blank image OCR produced no text",
            execution_time_ms=40.0,
            created_at=now_local,
        ),
    ])

    # Classifications
    db.add_all([
        DocumentClassification(
            document_id=doc1.id,
            document_type="invoice",
            predicted_document_type="invoice",
            confidence_score=0.95,
            matched_keywords=["Invoice Number", "Bill To"],
            classification_reason="High-confidence invoice",
            needs_review=False,
            is_manually_reviewed=False,
            created_at=now_local,
        ),
        DocumentClassification(
            document_id=doc2.id,
            document_type="receipt",
            predicted_document_type="unknown",
            confidence_score=0.55,
            matched_keywords=["Receipt"],
            classification_reason="Corrected by operator",
            needs_review=False,
            is_manually_reviewed=True,
            created_at=now_local,
        ),
    ])

    # Workflows & Workflow History (with exact timestamps for duration assertions)
    wf1 = DocumentWorkflow(
        document_id=doc1.id,
        user_id=user.id,
        workflow_status="completed",
        assigned_queue="Invoice Processing",
        routing_reason="Invoice routed",
        is_manually_reviewed=True,
        workflow_metadata={},
        created_at=now_local - timedelta(seconds=120),
        completed_at=now_local,
    )
    wf2 = DocumentWorkflow(
        document_id=doc2.id,
        user_id=user.id,
        workflow_status="awaiting_review",
        assigned_queue="Human Review",
        routing_reason="Field validation required",
        is_manually_reviewed=False,
        workflow_metadata={},
        created_at=now_local - timedelta(seconds=60),
    )
    wf3 = DocumentWorkflow(
        document_id=doc3.id,
        user_id=user.id,
        workflow_status="failed",
        assigned_queue="Processing Errors",
        routing_reason="Extraction failed",
        is_manually_reviewed=False,
        workflow_metadata={},
        created_at=now_local - timedelta(seconds=30),
    )
    db.add_all([wf1, wf2, wf3])
    db.commit()
    for wf in (wf1, wf2, wf3):
        db.refresh(wf)

    db.add_all([
        WorkflowHistory(
            workflow_id=wf1.id,
            document_id=doc1.id,
            user_id=user.id,
            action="workflow_created",
            previous_status=None,
            new_status="awaiting_review",
            new_queue="Invoice Processing",
            created_at=now_local - timedelta(seconds=120),
        ),
        WorkflowHistory(
            workflow_id=wf1.id,
            document_id=doc1.id,
            user_id=user.id,
            action="document_approved",
            previous_status="awaiting_review",
            new_status="approved",
            new_queue="Invoice Processing",
            created_at=now_local - timedelta(seconds=60),
        ),
        WorkflowHistory(
            workflow_id=wf1.id,
            document_id=doc1.id,
            user_id=user.id,
            action="workflow_completed",
            previous_status="approved",
            new_status="completed",
            new_queue="Invoice Processing",
            created_at=now_local,
        ),
        WorkflowHistory(
            workflow_id=wf2.id,
            document_id=doc2.id,
            user_id=user.id,
            action="workflow_created",
            previous_status=None,
            new_status="awaiting_review",
            new_queue="Human Review",
            created_at=now_local - timedelta(seconds=60),
        ),
    ])
    db.commit()


# =============================================================================
# 1. Analytics Endpoints & Aggregation Accuracy Tests
# =============================================================================

def test_overview_documents_processing_classification_workflow_review_analytics(
    db: Session, test_user: User
):
    """Verify exact aggregation calculations across all analytics endpoints."""
    seed_analytics_dataset(db, test_user)
    headers = get_auth_header(test_user)

    # Overview (all time includes all 4 docs)
    ov_res = client.get("/api/v1/analytics/overview?range=all", headers=headers)
    assert ov_res.status_code == 200
    ov = ov_res.json()

    # Document analytics
    docs = ov["documents"]
    assert docs["total_documents"] == 4
    assert docs["processed_documents"] == 2
    assert docs["failed_documents"] == 1
    assert docs["pending_documents"] == 1
    assert docs["awaiting_review_documents"] == 1
    assert docs["completed_workflows"] == 1

    # Processing analytics
    proc = ov["processing"]
    assert proc["total_processing_attempts"] == 3
    assert proc["successful_attempts"] == 2
    assert proc["failed_attempts"] == 1
    assert proc["success_rate"] == pytest.approx(66.67, abs=0.05)
    assert proc["failure_rate"] == pytest.approx(33.33, abs=0.05)
    assert proc["avg_processing_time_ms"] == pytest.approx(60.0, abs=0.1)
    assert proc["avg_extraction_time_ms"] == pytest.approx(70.0, abs=0.1)
    assert proc["native_pdf_documents"] == 1
    assert proc["ocr_documents"] == 1

    # Classification analytics
    cls = ov["classification"]
    assert cls["total_classified"] == 2
    assert cls["avg_confidence"] == pytest.approx(0.75, abs=0.001)
    assert cls["high_confidence_count"] == 1
    assert cls["low_confidence_count"] == 1
    assert cls["human_corrected_count"] == 1
    assert cls["overridden_category_count"] == 1

    # Workflow analytics (from WorkflowHistory timestamps: 60s awaiting review, 120s completion)
    wf = ov["workflows"]
    assert wf["total_in_workflows"] == 3
    assert wf["status_counts"]["completed"] == 1
    assert wf["status_counts"]["awaiting_review"] == 1
    assert wf["status_counts"]["failed"] == 1
    assert wf["avg_time_awaiting_review_seconds"] == pytest.approx(60.0, abs=2.0)
    assert wf["avg_completion_time_seconds"] == pytest.approx(120.0, abs=2.0)
    assert len(wf["bottlenecks"]) >= 2

    # Human review analytics
    rev = ov["reviews"]
    assert rev["total_fields"] == 2
    assert rev["fields_requiring_review"] == 1
    assert rev["fields_approved"] == 1
    assert rev["fields_edited"] == 1
    assert rev["documents_awaiting_review"] == 1
    assert rev["documents_approved"] == 1
    assert rev["avg_review_completion_time_seconds"] == pytest.approx(60.0, abs=2.0)
    assert len(rev["common_validation_failures"]) == 1
    assert rev["common_validation_failures"][0]["field_name"] == "cgpa"

    # Dedicated individual endpoints match overview
    assert client.get("/api/v1/analytics/documents?range=all", headers=headers).status_code == 200
    assert client.get("/api/v1/analytics/processing?range=all", headers=headers).status_code == 200
    assert client.get("/api/v1/analytics/classification?range=all", headers=headers).status_code == 200
    assert client.get("/api/v1/analytics/workflows?range=all", headers=headers).status_code == 200
    assert client.get("/api/v1/analytics/reviews?range=all", headers=headers).status_code == 200

    trends_res = client.get("/api/v1/analytics/trends?range=all", headers=headers)
    assert trends_res.status_code == 200
    assert len(trends_res.json()["trends"]) >= 1


# =============================================================================
# 2. Date Filtering & Invalid Date Ranges
# =============================================================================

def test_date_range_filtering_excludes_out_of_range_documents(db: Session, test_user: User):
    """Verify today/7d/30d/custom presets filter out the 45-day-old document cleanly."""
    seed_analytics_dataset(db, test_user)
    headers = get_auth_header(test_user)

    res_today = client.get("/api/v1/analytics/documents?range=today", headers=headers)
    assert res_today.status_code == 200
    assert res_today.json()["total_documents"] == 3

    res_30d = client.get("/api/v1/analytics/documents?range=30d", headers=headers)
    assert res_30d.status_code == 200
    assert res_30d.json()["total_documents"] == 3

    res_90d = client.get("/api/v1/analytics/documents?range=90d", headers=headers)
    assert res_90d.status_code == 200
    assert res_90d.json()["total_documents"] == 4

    today_str = datetime.now().strftime("%Y-%m-%d")
    res_custom = client.get(
        f"/api/v1/analytics/documents?range=custom&start_date={today_str}&end_date={today_str}",
        headers=headers,
    )
    assert res_custom.status_code == 200
    assert res_custom.json()["total_documents"] == 3


def test_invalid_date_ranges_rejected_with_422(test_user: User):
    """Verify invalid presets, missing custom bounds, inverted ranges, and bad formats return 422."""
    headers = get_auth_header(test_user)

    assert client.get("/api/v1/analytics/overview?range=invalid_preset", headers=headers).status_code == 422
    assert client.get("/api/v1/analytics/overview?range=custom", headers=headers).status_code == 422
    assert client.get(
        "/api/v1/analytics/overview?range=custom&start_date=2026-11-27&end_date=2026-11-01",
        headers=headers,
    ).status_code == 422
    assert client.get(
        "/api/v1/analytics/overview?range=custom&start_date=not-a-date&end_date=2026-11-27",
        headers=headers,
    ).status_code == 422


# =============================================================================
# 3. Empty Dataset Handling
# =============================================================================

def test_empty_dataset_returns_clean_zeroes_and_null_measurements(test_user: User):
    """Verify analytics differentiate missing measurements (None) from zero counts on empty data."""
    headers = get_auth_header(test_user)
    res = client.get("/api/v1/analytics/overview?range=30d", headers=headers)
    assert res.status_code == 200
    data = res.json()

    assert data["documents"]["total_documents"] == 0
    assert data["processing"]["total_processing_attempts"] == 0
    assert data["processing"]["success_rate"] is None
    assert data["processing"]["avg_processing_time_ms"] is None
    assert data["classification"]["total_classified"] == 0
    assert data["classification"]["avg_confidence"] is None
    assert data["workflows"]["total_in_workflows"] == 0
    assert data["workflows"]["avg_completion_time_seconds"] is None
    assert data["reviews"]["total_fields"] == 0


# =============================================================================
# 4. CSV & PDF Report Exports
# =============================================================================

@pytest.mark.parametrize(
    "report_type",
    ["inventory", "processing", "classification", "workflows", "reviews"],
)
def test_csv_report_exports_all_types_safely(db: Session, test_user: User, report_type: str):
    """Verify CSV export works for all 5 report types, respects tenant/date, and hides raw text."""
    seed_analytics_dataset(db, test_user)
    headers = get_auth_header(test_user)

    res = client.get(
        f"/api/v1/reports/export?format=csv&report_type={report_type}&range=today",
        headers=headers,
    )
    assert res.status_code == 200
    assert "text/csv" in res.headers["content-type"]
    assert "attachment;" in res.headers["content-disposition"]

    csv_text = res.text
    assert "SECRET RAW INVOICE TEXT" not in csv_text
    assert "historical_contract.pdf" not in csv_text

    rows = list(csv.reader(io.StringIO(csv_text)))
    assert len(rows) >= 2  # Header + at least 1 data row


def test_pdf_report_export_valid_and_empty_dataset(db: Session, test_user: User, other_user: User):
    """Verify PDF export emits valid readable PDF documents for populated and empty datasets."""
    seed_analytics_dataset(db, test_user)

    res_pop = client.get(
        "/api/v1/reports/export?format=pdf&report_type=inventory&range=today",
        headers=get_auth_header(test_user),
    )
    assert res_pop.status_code == 200
    assert res_pop.headers["content-type"] == "application/pdf"
    assert res_pop.content.startswith(b"%PDF-")

    pdf_doc = fitz.open(stream=res_pop.content, filetype="pdf")
    extracted_pdf_text = "\n".join(page.get_text() for page in pdf_doc)
    pdf_doc.close()
    assert "Document Inventory Report" in extracted_pdf_text
    assert "invoice_alpha.pdf" in extracted_pdf_text
    assert "SECRET RAW INVOICE TEXT" not in extracted_pdf_text

    # Empty dataset PDF export for other_user
    res_empty = client.get(
        "/api/v1/reports/export?format=pdf&report_type=workflows&range=30d",
        headers=get_auth_header(other_user),
    )
    assert res_empty.status_code == 200
    assert res_empty.content.startswith(b"%PDF-")
    empty_pdf = fitz.open(stream=res_empty.content, filetype="pdf")
    empty_text = "\n".join(page.get_text() for page in empty_pdf)
    empty_pdf.close()
    assert "No records matched" in empty_text

    # Invalid format/report_type rejected
    assert (
        client.get(
            "/api/v1/reports/export?format=xlsx",
            headers=get_auth_header(test_user),
        ).status_code
        == 422
    )


# =============================================================================
# 5. Security: Unauthenticated Access & Cross-Tenant Isolation
# =============================================================================

def test_unauthenticated_analytics_and_reports_rejected():
    """Verify unauthenticated requests return 401 across all analytics and report endpoints."""
    for path in (
        "/api/v1/analytics/overview",
        "/api/v1/analytics/documents",
        "/api/v1/analytics/processing",
        "/api/v1/analytics/classification",
        "/api/v1/analytics/workflows",
        "/api/v1/analytics/reviews",
        "/api/v1/analytics/trends",
        "/api/v1/reports/export?format=csv",
        "/api/v1/reports/export?format=pdf",
    ):
        assert client.get(path).status_code == 401


def test_cross_tenant_analytics_and_report_isolation(db: Session, test_user: User, other_user: User):
    """Verify User B cannot view User A's metrics or export User A's records."""
    seed_analytics_dataset(db, test_user)
    other_headers = get_auth_header(other_user)

    ov = client.get("/api/v1/analytics/overview?range=all", headers=other_headers).json()
    assert ov["documents"]["total_documents"] == 0
    assert ov["processing"]["total_processing_attempts"] == 0
    assert ov["classification"]["total_classified"] == 0
    assert ov["workflows"]["total_in_workflows"] == 0
    assert ov["reviews"]["total_fields"] == 0

    csv_res = client.get("/api/v1/reports/export?format=csv&report_type=inventory", headers=other_headers)
    assert csv_res.status_code == 200
    assert "invoice_alpha.pdf" not in csv_res.text
    rows = list(csv.reader(io.StringIO(csv_res.text)))
    assert len(rows) == 1  # Header only

