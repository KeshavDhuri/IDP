"""
Comprehensive Test Suite for Phase 9: Intelligent Document Classification & Routing.
Tests deterministic rule-based classification across supported document categories,
evidence-based confidence scoring, low-confidence review flagging, missing extraction handling,
JWT authentication and cross-user isolation, idempotent persistence, reclassification,
audit logging, and manual review preservation.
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
from app.processors.classification import DocumentCategory, document_classifier
from app.services.classification_service import classification_service

settings = get_settings()
client = TestClient(app)

SAMPLE_RESUME_TEXT = """
ALEX MERCER
Email: alex.mercer@example.com | Phone: +1 555-234-5678
LinkedIn: https://www.linkedin.com/in/alexmercer
GitHub: https://github.com/alexmercer

OBJECTIVE
Senior backend software engineer specializing in distributed Python microservices.

EDUCATION
Bachelor of Technology in Computer Science
University of Technology
CGPA: 8.9 / 10

EXPERIENCE
Software Engineer at CloudScale Inc (2022 - 2025)
- Designed FastAPI services and automated document pipelines.

PROJECTS
Intelligent Document Processing Engine

SKILLS
Python, FastAPI, SQLAlchemy, Docker, MySQL, React

CERTIFICATIONS
AWS Certified Solutions Architect
"""

SAMPLE_INVOICE_TEXT = """
TAX INVOICE
Invoice Number: INV-2026-0492
Invoice Date: 2026-10-15
Due Date: 2026-11-14
Purchase Order: PO-88210

Bill To:
Acme Global Enterprises
100 Market Street, San Francisco, CA

Description          Qty    Unit Price    Amount
Cloud Hosting Plan    2     $250.00       $500.00

Subtotal: $500.00
Tax (10%): $50.00
Total Amount Due: $550.00
Payment Terms: Net 30
"""

SAMPLE_RECEIPT_TEXT = """
OFFICIAL SALES RECEIPT
Merchant: FreshMart Superstore #42
Receipt Number: RCP-9910482
Transaction ID: TXN-77482910
Cashier: Jordan | Register #04
Date: 2026-10-20 14:32

Items Purchased:
Organic Coffee Beans        $14.50
Almond Milk                 $4.25

Subtotal: $18.75
Tax: $1.50
Amount Paid: $20.25
Payment Method: Visa Card ending 4421
Change Due: $0.00
Thank you for your purchase!
"""

SAMPLE_BANK_STATEMENT_TEXT = """
FIRST NATIONAL BANK
STATEMENT OF ACCOUNT
Account Number: ****6789
Statement Period: 2026-09-01 to 2026-09-30
IFSC: FNBK0001234 | Checking Account

Opening Balance: $4,250.00
Closing Balance: $5,120.75

Transaction History
Date         Description                  Debit       Credit      Balance
2026-09-05   Payroll Direct Deposit                   $2,500.00   $6,750.00
2026-09-12   Utility Wire Transfer        $180.25                 $6,569.75
2026-09-18   ATM Withdrawal               $200.00                 $6,369.75
"""

SAMPLE_ACADEMIC_CERTIFICATE_TEXT = """
STANFORD INSTITUTE OF TECHNOLOGY
PROVISIONAL DEGREE CERTIFICATE
This is to certify that Priya Sharma (Roll Number: 2022CS104, Registration No: REG-88412)
has been awarded the Degree of Bachelor of Science in Computer Science
having passed the University Examination held in May 2026 in First Class with Distinction.
CGPA: 9.15

Controller of Examinations
Registrar
"""

SAMPLE_IDENTITY_DOC_TEXT = """
REPUBLIC OF EXAMPLE
PASSPORT
Passport No: P9283741
Nationality: EXAMPLE CITIZEN
Date of Birth: 14/05/1996
Place of Birth: Springfield
Date of Issue: 01/03/2021
Date of Expiry: 28/02/2031
Sex: M
P<EXA<<MERCER<<ALEX<<<<<<<<<<<<<<<<<<<<<<<<<<
"""

SAMPLE_LEGAL_DOC_TEXT = """
NON-DISCLOSURE AGREEMENT
This Agreement is entered into as of October 1, 2026, by and between Alpha Corp
(Party of the First Part) and Beta Labs LLC (Party of the Second Part).
WHEREAS, the parties wish to explore a potential business relationship;
NOW, THEREFORE, pursuant to the terms and conditions hereinafter set forth,
the Receiving Party agrees to protect all Confidential Information and indemnify
the Disclosing Party against any breach of contract.
Governing Law: State of Delaware. Jurisdiction and Arbitration apply.
IN WITNESS WHEREOF, executed by the undersigned.
"""

SAMPLE_LOW_CONFIDENCE_TEXT = """
Internal Memo - Receipt Reference
Receipt #4412 noted for office supplies.
Please follow up next week.
"""

SAMPLE_UNKNOWN_TEXT = """
The quick brown fox jumps over the lazy dog near the riverside cabin.
We discussed picnic logistics, hiking trail maps, and camping supplies for Saturday.
"""


@pytest.fixture(scope="function")
def db() -> Generator[Session, None, None]:
    """Provides an isolated database session for testing."""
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
    """Creates a primary authenticated test user."""
    email = f"classify_user_{uuid.uuid4().hex[:8]}@example.com"
    user = User(
        email=email,
        hashed_password=get_password_hash("ClassifyPassword123!"),
        full_name="Classify Test User",
        is_active=True,
    )
    db.add(user)
    db.commit()
    db.refresh(user)

    yield user
    _cleanup_user(db, user.id)


@pytest.fixture(scope="function")
def other_user(db: Session) -> Generator[User, None, None]:
    """Creates a secondary authenticated test user for cross-tenant isolation tests."""
    email = f"other_classify_{uuid.uuid4().hex[:8]}@example.com"
    user = User(
        email=email,
        hashed_password=get_password_hash("OtherClassifyPassword123!"),
        full_name="Other Classify User",
        is_active=True,
    )
    db.add(user)
    db.commit()
    db.refresh(user)

    yield user
    _cleanup_user(db, user.id)


def get_auth_header(user: User) -> dict:
    """Generates a valid JWT Authorization header."""
    token = create_access_token(subject=str(user.id))
    return {"Authorization": f"Bearer {token}"}


def create_processed_document(
    db: Session,
    user: User,
    raw_text: Optional[str],
    filename: str = "sample.pdf",
) -> Document:
    """Helper to create a document record with optional extraction text."""
    doc = Document(
        user_id=user.id,
        filename=filename,
        stored_filename=f"{uuid.uuid4().hex}.pdf",
        file_path="storage/uploads/mock_classify.pdf",
        file_size=2048,
        mime_type="application/pdf",
        status="completed" if raw_text else "uploaded",
        document_type="unknown",
    )
    db.add(doc)
    db.commit()
    db.refresh(doc)

    if raw_text is not None:
        extraction = DocumentExtraction(
            document_id=doc.id,
            raw_text=raw_text,
            extraction_method="pymupdf",
            processing_time_ms=15.0,
        )
        db.add(extraction)
        db.commit()

    return doc


# =============================================================================
# 1-6. Category Classification Tests (Resume, Invoice, Receipt, Bank, Academic, Unknown + ID/Legal)
# =============================================================================

def test_1_resume_classification(db: Session, test_user: User):
    """1. Verify Resume / CV classification with explainable evidence."""
    doc = create_processed_document(db, test_user, SAMPLE_RESUME_TEXT, "alex_resume.pdf")
    headers = get_auth_header(test_user)

    response = client.post(f"/api/v1/documents/{doc.id}/classify", headers=headers)
    assert response.status_code == 200
    data = response.json()

    assert data["document_type"] == DocumentCategory.RESUME.value
    assert data["confidence_score"] >= 0.80
    assert data["needs_review"] is False
    assert len(data["matched_keywords"]) >= 5
    assert "Resume" in data["classification_reason"]


def test_2_invoice_classification(db: Session, test_user: User):
    """2. Verify Invoice classification."""
    doc = create_processed_document(db, test_user, SAMPLE_INVOICE_TEXT, "inv_0492.pdf")
    headers = get_auth_header(test_user)

    response = client.post(f"/api/v1/documents/{doc.id}/classify", headers=headers)
    assert response.status_code == 200
    data = response.json()

    assert data["document_type"] == DocumentCategory.INVOICE.value
    assert data["confidence_score"] >= 0.80
    assert data["needs_review"] is False
    assert any("Invoice" in kw or "Bill To" in kw for kw in data["matched_keywords"])


def test_3_receipt_classification(db: Session, test_user: User):
    """3. Verify Receipt classification (distinct from Invoice)."""
    doc = create_processed_document(db, test_user, SAMPLE_RECEIPT_TEXT, "receipt_42.pdf")
    headers = get_auth_header(test_user)

    response = client.post(f"/api/v1/documents/{doc.id}/classify", headers=headers)
    assert response.status_code == 200
    data = response.json()

    assert data["document_type"] == DocumentCategory.RECEIPT.value
    assert data["confidence_score"] >= 0.80
    assert data["needs_review"] is False
    assert any("Receipt" in kw or "Payment Method" in kw for kw in data["matched_keywords"])


def test_4_bank_statement_classification(db: Session, test_user: User):
    """4. Verify Bank Statement classification."""
    doc = create_processed_document(db, test_user, SAMPLE_BANK_STATEMENT_TEXT, "statement_sep.pdf")
    headers = get_auth_header(test_user)

    response = client.post(f"/api/v1/documents/{doc.id}/classify", headers=headers)
    assert response.status_code == 200
    data = response.json()

    assert data["document_type"] == DocumentCategory.BANK_STATEMENT.value
    assert data["confidence_score"] >= 0.80
    assert data["needs_review"] is False
    assert any("Balance" in kw or "Transaction History" in kw for kw in data["matched_keywords"])


def test_5_academic_certificate_classification(db: Session, test_user: User):
    """5. Verify Academic Certificate classification."""
    doc = create_processed_document(db, test_user, SAMPLE_ACADEMIC_CERTIFICATE_TEXT, "degree_cert.pdf")
    headers = get_auth_header(test_user)

    response = client.post(f"/api/v1/documents/{doc.id}/classify", headers=headers)
    assert response.status_code == 200
    data = response.json()

    assert data["document_type"] == DocumentCategory.ACADEMIC_CERTIFICATE.value
    assert data["confidence_score"] >= 0.80
    assert data["needs_review"] is False
    assert len(data["matched_keywords"]) >= 4


def test_identity_and_legal_document_classification():
    """Verify Identity Document and Legal Document categories are supported accurately."""
    id_result = document_classifier.classify(SAMPLE_IDENTITY_DOC_TEXT)
    assert id_result.document_type == DocumentCategory.IDENTITY_DOCUMENT.value
    assert id_result.confidence_score >= 0.80
    assert id_result.needs_review is False

    legal_result = document_classifier.classify(SAMPLE_LEGAL_DOC_TEXT)
    assert legal_result.document_type == DocumentCategory.LEGAL_DOCUMENT.value
    assert legal_result.confidence_score >= 0.80
    assert legal_result.needs_review is False


def test_6_unknown_document_classification(db: Session, test_user: User):
    """6. Verify unrecognized documents fall back safely to unknown with review flag."""
    doc = create_processed_document(db, test_user, SAMPLE_UNKNOWN_TEXT, "notes.pdf")
    headers = get_auth_header(test_user)

    response = client.post(f"/api/v1/documents/{doc.id}/classify", headers=headers)
    assert response.status_code == 200
    data = response.json()

    assert data["document_type"] == DocumentCategory.UNKNOWN.value
    assert data["confidence_score"] < settings.DEFAULT_CONFIDENCE_THRESHOLD
    assert data["needs_review"] is True
    assert data["matched_keywords"] == []
    assert "Unknown" in data["classification_reason"]


# =============================================================================
# 7-8. Confidence Score Calculation & Low-Confidence Review Flag
# =============================================================================

def test_7_confidence_score_calculation_reflects_evidence():
    """7. Verify confidence increases monotonically with actual matching evidence."""
    weak_invoice = "Invoice Number: INV-101\nSubtotal: $10.00"
    strong_invoice = SAMPLE_INVOICE_TEXT

    weak_res = document_classifier.classify(weak_invoice)
    strong_res = document_classifier.classify(strong_invoice)

    assert weak_res.document_type == DocumentCategory.INVOICE.value
    assert strong_res.document_type == DocumentCategory.INVOICE.value
    assert 0.0 < weak_res.confidence_score < strong_res.confidence_score <= 0.99
    assert len(strong_res.matched_keywords) > len(weak_res.matched_keywords)


def test_8_low_confidence_sets_needs_review_flag(db: Session, test_user: User):
    """8. Verify documents below confidence threshold set needs_review=True."""
    doc = create_processed_document(db, test_user, SAMPLE_LOW_CONFIDENCE_TEXT, "partial_receipt.pdf")
    headers = get_auth_header(test_user)

    response = client.post(f"/api/v1/documents/{doc.id}/classify", headers=headers)
    assert response.status_code == 200
    data = response.json()

    assert data["confidence_score"] < settings.DEFAULT_CONFIDENCE_THRESHOLD
    assert data["needs_review"] is True
    assert "review" in data["classification_reason"].lower()


# =============================================================================
# 9. Missing Extraction Handling
# =============================================================================

def test_9_missing_extraction_handled_safely(db: Session, test_user: User):
    """9. Verify classifying a document without raw text extraction returns clean 404 and logs event."""
    doc = create_processed_document(db, test_user, raw_text=None, filename="unprocessed.pdf")
    headers = get_auth_header(test_user)

    response = client.post(f"/api/v1/documents/{doc.id}/classify", headers=headers)
    assert response.status_code == 404
    body = response.json()
    assert body["success"] is False
    assert body["error"]["code"] == "RESOURCE_NOT_FOUND"

    # Also verify GET /classification returns 404 when not classified
    get_res = client.get(f"/api/v1/documents/{doc.id}/classification", headers=headers)
    assert get_res.status_code == 404

    db.rollback()
    log = (
        db.query(ProcessingLog)
        .filter(
            ProcessingLog.document_id == doc.id,
            ProcessingLog.stage == "document_classification",
        )
        .first()
    )
    assert log is not None
    assert log.status == "failed"


# =============================================================================
# 10-11. Security: Unauthenticated & Cross-User Rejection
# =============================================================================

def test_10_unauthenticated_classification_rejected(db: Session, test_user: User):
    """10. Verify unauthenticated classification endpoints return 401 Unauthorized."""
    doc = create_processed_document(db, test_user, SAMPLE_INVOICE_TEXT, "inv.pdf")

    res_post = client.post(f"/api/v1/documents/{doc.id}/classify")
    assert res_post.status_code == 401

    res_get = client.get(f"/api/v1/documents/{doc.id}/classification")
    assert res_get.status_code == 401

    res_patch = client.patch(
        f"/api/v1/documents/{doc.id}/classification",
        json={"document_type": "invoice"},
    )
    assert res_patch.status_code == 401


def test_11_cross_user_document_access_rejected(db: Session, test_user: User, other_user: User):
    """11. Verify User B cannot classify, read, or review User A's document (returns 404)."""
    doc = create_processed_document(db, test_user, SAMPLE_INVOICE_TEXT, "private_inv.pdf")
    owner_headers = get_auth_header(test_user)
    other_headers = get_auth_header(other_user)

    # Owner classifies first
    assert client.post(f"/api/v1/documents/{doc.id}/classify", headers=owner_headers).status_code == 200

    # Other user attempts POST /classify
    res_post = client.post(f"/api/v1/documents/{doc.id}/classify", headers=other_headers)
    assert res_post.status_code == 404

    # Other user attempts GET /classification
    res_get = client.get(f"/api/v1/documents/{doc.id}/classification", headers=other_headers)
    assert res_get.status_code == 404

    # Other user attempts PATCH /classification
    res_patch = client.patch(
        f"/api/v1/documents/{doc.id}/classification",
        headers=other_headers,
        json={"document_type": "receipt"},
    )
    assert res_patch.status_code == 404


# =============================================================================
# 12-14. Persistence, Reclassification Idempotency, & Audit Logging
# =============================================================================

def test_12_classification_persistence_and_retrieval(db: Session, test_user: User):
    """12. Verify classification persists in document_classifications and syncs documents table."""
    doc = create_processed_document(db, test_user, SAMPLE_RESUME_TEXT, "resume.pdf")
    headers = get_auth_header(test_user)

    post_res = client.post(f"/api/v1/documents/{doc.id}/classify", headers=headers)
    assert post_res.status_code == 200
    posted = post_res.json()

    get_res = client.get(f"/api/v1/documents/{doc.id}/classification", headers=headers)
    assert get_res.status_code == 200
    fetched = get_res.json()

    assert fetched["id"] == posted["id"]
    assert fetched["document_id"] == doc.id
    assert fetched["document_type"] == "resume"
    assert fetched["confidence_score"] == posted["confidence_score"]
    assert fetched["matched_keywords"] == posted["matched_keywords"]

    # Verify Document metadata endpoint reflects classification
    doc_res = client.get(f"/api/v1/documents/{doc.id}", headers=headers)
    assert doc_res.status_code == 200
    doc_data = doc_res.json()
    assert doc_data["document_type"] == "resume"
    assert doc_data["classification_confidence"] == posted["confidence_score"]
    assert doc_data["classification_needs_review"] is False


def test_13_reclassification_idempotent_and_updates_on_new_text(db: Session, test_user: User):
    """13. Verify repeated classification updates in-place without duplicating DB rows."""
    doc = create_processed_document(db, test_user, SAMPLE_INVOICE_TEXT, "doc.pdf")
    headers = get_auth_header(test_user)

    res1 = client.post(f"/api/v1/documents/{doc.id}/classify", headers=headers)
    assert res1.status_code == 200
    assert res1.json()["document_type"] == "invoice"

    # Update extraction text to bank statement and reclassify
    db.rollback()
    extraction = db.query(DocumentExtraction).filter(DocumentExtraction.document_id == doc.id).first()
    extraction.raw_text = SAMPLE_BANK_STATEMENT_TEXT
    db.commit()

    res2 = client.post(f"/api/v1/documents/{doc.id}/classify", headers=headers)
    assert res2.status_code == 200
    data2 = res2.json()
    assert data2["id"] == res1.json()["id"]
    assert data2["document_type"] == "bank_statement"

    db.rollback()
    row_count = (
        db.query(DocumentClassification)
        .filter(DocumentClassification.document_id == doc.id)
        .count()
    )
    assert row_count == 1


def test_14_audit_logging_in_processing_logs(db: Session, test_user: User):
    """14. Verify classification writes audit entries in processing_logs."""
    doc = create_processed_document(db, test_user, SAMPLE_RECEIPT_TEXT, "receipt.pdf")
    headers = get_auth_header(test_user)

    response = client.post(f"/api/v1/documents/{doc.id}/classify", headers=headers)
    assert response.status_code == 200

    db.rollback()
    logs = (
        db.query(ProcessingLog)
        .filter(
            ProcessingLog.document_id == doc.id,
            ProcessingLog.stage == "document_classification",
        )
        .all()
    )
    assert len(logs) == 1
    assert logs[0].status == "completed"
    assert "receipt" in logs[0].message.lower()
    assert logs[0].execution_time_ms is not None


# =============================================================================
# 15. Manual Review Preservation
# =============================================================================

def test_15_manual_review_preservation_across_reclassification(db: Session, test_user: User):
    """15. Verify manually reviewed classifications are not overwritten during automatic reclassification."""
    doc = create_processed_document(db, test_user, SAMPLE_LOW_CONFIDENCE_TEXT, "ambiguous.pdf")
    headers = get_auth_header(test_user)

    # 1. Machine classification produces low-confidence result flagged for review
    cls_res = client.post(f"/api/v1/documents/{doc.id}/classify", headers=headers)
    assert cls_res.status_code == 200
    cls_data = cls_res.json()
    assert cls_data["needs_review"] is True
    assert cls_data["is_manually_reviewed"] is False
    original_machine_type = cls_data["document_type"]
    original_machine_confidence = cls_data["confidence_score"]

    # 2. Human reviewer overrides category to 'invoice' and verifies it
    review_res = client.patch(
        f"/api/v1/documents/{doc.id}/classification",
        headers=headers,
        json={
            "document_type": "invoice",
            "classification_reason": "Verified manually as vendor invoice.",
        },
    )
    assert review_res.status_code == 200
    reviewed = review_res.json()
    assert reviewed["document_type"] == "invoice"
    assert reviewed["predicted_document_type"] == original_machine_type
    assert reviewed["confidence_score"] == original_machine_confidence
    assert reviewed["needs_review"] is False
    assert reviewed["is_manually_reviewed"] is True
    assert reviewed["reviewed_at"] is not None

    # 3. Automatic reclassification (even if extraction text changes) must NOT overwrite manual review
    db.rollback()
    extraction = db.query(DocumentExtraction).filter(DocumentExtraction.document_id == doc.id).first()
    extraction.raw_text = SAMPLE_BANK_STATEMENT_TEXT
    db.commit()

    reclassify_res = client.post(f"/api/v1/documents/{doc.id}/classify", headers=headers)
    assert reclassify_res.status_code == 200
    preserved = reclassify_res.json()
    assert preserved["document_type"] == "invoice"
    assert preserved["is_manually_reviewed"] is True
    assert preserved["needs_review"] is False

    # Verify via service call too
    service_preserved = classification_service.classify_document(db, doc.id, test_user.id)
    assert service_preserved.document_type == "invoice"
    assert service_preserved.is_manually_reviewed is True

