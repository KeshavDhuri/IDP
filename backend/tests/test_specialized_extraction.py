"""
Comprehensive Test Suite for Phase 12: Document-Type-Specific Intelligent Data Extraction.
Tests specialized extraction across all 8 document categories, repeated/nested tables,
provenance (source_page / snippet / extraction_method), validation rules, sensitive
identifier masking, missing classification/text handling, idempotent re-extraction,
Phase 8 human edit/approval preservation, Phase 10 workflow integration, and tenant isolation.
"""
import uuid
from typing import Generator, Optional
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
from app.processors.extraction import extraction_router

client = TestClient(app)

SYNTHETIC_RESUME = """--- Page 1 ---
MAYA LIN
Email: maya.lin@example.com | Phone: +1 555-345-6789
Location: Seattle, WA, USA
LinkedIn: https://www.linkedin.com/in/mayalin
GitHub: https://github.com/mayalin

PROFESSIONAL SUMMARY
Distributed systems engineer building document processing platforms.

EDUCATION
Master of Science in Computer Science
University of Washington
CGPA: 3.9 / 4.0
Graduation: 2022

SKILLS
Python, FastAPI, Docker, MySQL, React

--- Page 2 ---
WORK EXPERIENCE
Senior Engineer at Horizon Cloud (Jan 2023 - Present)
- Built automated OCR pipelines.
Software Intern at Apex Systems (May 2021 - Aug 2021)
- Implemented REST APIs.

PROJECTS
Automated Ledger Parser

CERTIFICATIONS
AWS Solutions Architect

LANGUAGES
English, Mandarin
"""

SYNTHETIC_INVOICE = """--- Page 1 ---
TAX INVOICE
Invoice Number: INV-2026-771
Invoice Date: 2026-10-01
Due Date: 2026-10-31
Payment Terms: Net 30

Vendor: Northstar Cloud Services
742 Evergreen Terrace, Austin, TX
Vendor Tax ID: US-9948210

Bill To:
Apex Logistics Corp
500 Harbor Blvd, Miami, FL
Customer Tax ID: US-1122334

Description                Qty   Unit Price   Line Total
API Processing Tier         2     $250.00      $500.00
OCR Storage Add-on          1     $100.00      $100.00

Subtotal: $600.00
Tax (10%): $60.00
Discount: $20.00
Total Amount Due: $640.00
"""

SYNTHETIC_INVOICE_MISMATCH = """
Invoice Number: INV-BAD-01
Invoice Date: 2026-10-15
Due Date: 2026-10-01
Subtotal: $500.00
Tax: $50.00
Total Amount Due: $999.00
"""

SYNTHETIC_RECEIPT = """
OFFICIAL SALES RECEIPT
Merchant: GreenLeaf Market
Merchant Address: 120 Oak Ave, Portland, OR
Receipt Number: RCP-55019
Date: 2026-10-18 14:25
Payment Method: Visa ending 8821

Espresso Roast            $12.00
Oat Milk                   $4.50

Tax: $1.32
Discount: $1.00
Amount Paid: $16.82
"""

SYNTHETIC_IDENTITY = """
REPUBLIC OF SAMPLE
PASSPORT
Document Number: P99887766
Full Name: Jordan Taylor
Date of Birth: 1994-06-15
Issue Date: 2022-03-01
Expiry Date: 2032-02-28
Issuing Authority: Sample Passport Agency
Nationality: Sample Citizen
"""

SYNTHETIC_ACADEMIC = """
PACIFIC INSTITUTE OF TECHNOLOGY
PROVISIONAL DEGREE CERTIFICATE
This is to certify that Elena Rostova (Registration No: REG-2026-881)
Academic Year: 2022-2026
Bachelor of Technology in Computer Science
Graduation: 2026

Data Structures          A+      4.0
Operating Systems        A       4.0

CGPA: 9.12 / 10
Percentage: 89.5%
Controller of Examinations
"""

SYNTHETIC_BANK_STATEMENT = """
CITADEL NATIONAL BANK
STATEMENT OF ACCOUNT
Account Holder: Jordan Taylor
Account Number: 123456789012
Statement Period: 2026-09-01 to 2026-09-30
Currency: USD

Opening Balance: $1,000.00
2026-09-05   Payroll Deposit         REF-1001   Credit   $2,000.00   $3,000.00
2026-09-12   Office Rent             REF-1002   Debit    $850.00     $2,150.00
2026-09-20   Cloud Utility           REF-1003   Debit    $150.00     $2,000.00

Total Credits: $2,000.00
Total Debits: $1,000.00
Closing Balance: $2,000.00
"""

SYNTHETIC_BANK_MISMATCH = """
APEX BANK
Account Number: 9876543210
Opening Balance: $1,000.00
Total Credits: $500.00
Total Debits: $100.00
Closing Balance: $9,999.00
"""

SYNTHETIC_LEGAL = """
NON-DISCLOSURE AGREEMENT
This Agreement is entered into by and between Horizon Corp and Vertex Labs LLC.
Effective Date: 2026-01-15
Execution Date: 2026-01-10
Expiry Date: 2028-01-15
Contract Value: $50,000.00
Governing Law: State of Delaware

1. Confidentiality Obligations
2. Term and Termination

Signed by: Alice Morgan
Signed by: Robert Chen
"""

SYNTHETIC_UNKNOWN = """
Random meeting agenda for Friday afternoon.
Contact organizer at team.lead@example.com on 2026-11-10.
"""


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
        db.query(WorkflowHistory).filter(WorkflowHistory.document_id.in_(doc_ids)).delete(synchronize_session=False)
        db.query(DocumentWorkflow).filter(DocumentWorkflow.document_id.in_(doc_ids)).delete(synchronize_session=False)
        db.query(DocumentClassification).filter(DocumentClassification.document_id.in_(doc_ids)).delete(synchronize_session=False)
        db.query(ProcessingLog).filter(ProcessingLog.document_id.in_(doc_ids)).delete(synchronize_session=False)
        db.query(ExtractedField).filter(
            ExtractedField.extraction_id.in_(
                db.query(DocumentExtraction.id).filter(DocumentExtraction.document_id.in_(doc_ids))
            )
        ).delete(synchronize_session=False)
        db.query(DocumentExtraction).filter(DocumentExtraction.document_id.in_(doc_ids)).delete(synchronize_session=False)
        db.query(Document).filter(Document.user_id == user_id).delete(synchronize_session=False)
    db.query(User).filter(User.id == user_id).delete(synchronize_session=False)
    db.commit()


@pytest.fixture(scope="function")
def test_user(db: Session) -> Generator[User, None, None]:
    email = f"spec_ext_user_{uuid.uuid4().hex[:8]}@example.com"
    user = User(
        email=email,
        hashed_password=get_password_hash("SpecExtract123!"),
        full_name="Specialized Extractor User",
        is_active=True,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    yield user
    _cleanup_user(db, user.id)


@pytest.fixture(scope="function")
def other_user(db: Session) -> Generator[User, None, None]:
    email = f"spec_ext_other_{uuid.uuid4().hex[:8]}@example.com"
    user = User(
        email=email,
        hashed_password=get_password_hash("OtherSpecExtract123!"),
        full_name="Other Spec User",
        is_active=True,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    yield user
    _cleanup_user(db, user.id)


def get_auth_header(user: User) -> dict:
    return {"Authorization": f"Bearer {create_access_token(subject=str(user.id))}"}


def create_doc(
    db: Session,
    user: User,
    raw_text: Optional[str],
    doc_type: Optional[str] = None,
    with_classification: bool = True,
) -> Document:
    doc = Document(
        user_id=user.id,
        filename=f"{doc_type or 'unclassified'}.pdf",
        stored_filename=f"{uuid.uuid4().hex}.pdf",
        file_path="storage/uploads/mock_spec.pdf",
        file_size=2048,
        mime_type="application/pdf",
        status="completed" if raw_text is not None else "uploaded",
        document_type=doc_type or "unknown",
        classification_confidence=0.92 if with_classification and doc_type else None,
    )
    db.add(doc)
    db.commit()
    db.refresh(doc)

    if raw_text is not None:
        db.add(
            DocumentExtraction(
                document_id=doc.id,
                raw_text=raw_text,
                extraction_method="pymupdf",
                processing_time_ms=12.0,
            )
        )
        db.commit()

    if with_classification and doc_type is not None:
        db.add(
            DocumentClassification(
                document_id=doc.id,
                document_type=doc_type,
                predicted_document_type=doc_type,
                confidence_score=0.92,
                matched_keywords=["Signal"],
                classification_reason="Test classification",
                needs_review=False,
            )
        )
        db.commit()

    return doc


def _field_map(fields_list: list) -> dict:
    return {f["field_name"]: f for f in fields_list}


# =============================================================================
# 1. All 8 Document Categories & Nested/Table Extraction
# =============================================================================

def test_resume_specialized_extraction_with_page_provenance(db: Session, test_user: User):
    doc = create_doc(db, test_user, SYNTHETIC_RESUME, "resume")
    res = client.post(f"/api/v1/documents/{doc.id}/extract", headers=get_auth_header(test_user))
    assert res.status_code == 200
    data = res.json()
    assert data["document_type"] == "resume"
    assert data["extraction_method"] == "rule_based_resume"

    fmap = _field_map(data["fields"])
    assert fmap["full_name"]["field_value"] == "Maya Lin"
    assert fmap["email"]["field_value"] == "maya.lin@example.com"
    assert fmap["professional_summary"]["source_page"] == 1
    assert fmap["work_experience"]["field_type"] == "table"
    assert len(fmap["work_experience"]["structured_value"]) == 2
    assert fmap["work_experience"]["structured_value"][0]["employer"] == "Horizon Cloud"
    assert fmap["work_experience"]["source_page"] == 2
    assert fmap["certifications"]["structured_value"] == ["AWS Solutions Architect"]
    assert fmap["languages"]["structured_value"] == ["English", "Mandarin"]


def test_invoice_extraction_line_items_and_reconciliation(db: Session, test_user: User):
    doc = create_doc(db, test_user, SYNTHETIC_INVOICE, "invoice")
    res = client.post(f"/api/v1/documents/{doc.id}/extract", headers=get_auth_header(test_user))
    assert res.status_code == 200
    fmap = _field_map(res.json()["fields"])

    assert fmap["invoice_number"]["field_value"] == "INV-2026-771"
    assert fmap["invoice_date"]["field_value"] == "2026-10-01"
    assert fmap["due_date"]["field_value"] == "2026-10-31"
    assert fmap["vendor_name"]["field_value"] == "Northstar Cloud Services"
    assert fmap["customer_name"]["field_value"] == "Apex Logistics Corp"
    assert fmap["currency"]["field_value"] == "USD"
    assert fmap["subtotal"]["field_value"] == "600.00"
    assert fmap["tax_amount"]["field_value"] == "60.00"
    assert fmap["discount"]["field_value"] == "20.00"
    assert fmap["total_amount"]["field_value"] == "640.00"
    assert fmap["total_amount"]["is_validated"] is True
    assert fmap["line_items"]["field_type"] == "table"
    assert len(fmap["line_items"]["structured_value"]) == 2
    assert fmap["line_items"]["structured_value"][0]["description"] == "API Processing Tier"


def test_invoice_malformed_dates_and_total_mismatch_flagged(db: Session, test_user: User):
    doc = create_doc(db, test_user, SYNTHETIC_INVOICE_MISMATCH, "invoice")
    res = client.post(f"/api/v1/documents/{doc.id}/extract", headers=get_auth_header(test_user))
    assert res.status_code == 200
    fmap = _field_map(res.json()["fields"])

    assert fmap["due_date"]["is_validated"] is False
    assert fmap["due_date"]["needs_review"] is True
    assert fmap["total_amount"]["is_validated"] is False
    assert fmap["total_amount"]["needs_review"] is True
    assert "reconcile" in fmap["total_amount"]["validation_message"].lower()


def test_receipt_extraction_and_item_reconciliation(db: Session, test_user: User):
    doc = create_doc(db, test_user, SYNTHETIC_RECEIPT, "receipt")
    res = client.post(f"/api/v1/documents/{doc.id}/extract", headers=get_auth_header(test_user))
    assert res.status_code == 200
    fmap = _field_map(res.json()["fields"])

    assert fmap["merchant_name"]["field_value"] == "GreenLeaf Market"
    assert fmap["receipt_number"]["field_value"] == "RCP-55019"
    assert fmap["transaction_date"]["field_value"] == "2026-10-18"
    assert fmap["transaction_time"]["field_value"] == "14:25"
    assert fmap["payment_method"]["field_value"] == "Visa ending 8821"
    assert fmap["purchased_items"]["field_type"] == "table"
    assert len(fmap["purchased_items"]["structured_value"]) == 2
    assert fmap["total_amount"]["field_value"] == "16.82"
    assert fmap["total_amount"]["is_validated"] is True
    # No --- Page N --- marker in SYNTHETIC_RECEIPT -> source_page must be None (never guessed)
    assert fmap["receipt_number"]["source_page"] is None


def test_identity_extraction_masks_sensitive_document_number(db: Session, test_user: User):
    doc = create_doc(db, test_user, SYNTHETIC_IDENTITY, "identity_document")
    res = client.post(f"/api/v1/documents/{doc.id}/extract", headers=get_auth_header(test_user))
    assert res.status_code == 200
    fmap = _field_map(res.json()["fields"])

    assert fmap["identity_document_type"]["field_value"] == "Passport"
    assert fmap["document_number"]["is_sensitive"] is True
    assert fmap["document_number"]["field_value"].endswith("7766")
    assert "P99887766" not in fmap["document_number"]["field_value"]
    assert "P99887766" not in (fmap["document_number"]["source_snippet"] or "")
    assert fmap["date_of_birth"]["field_value"] == "1994-06-15"
    assert fmap["expiry_date"]["field_value"] == "2032-02-28"
    assert fmap["expiry_date"]["is_validated"] is True


def test_academic_certificate_extraction_and_grades_table(db: Session, test_user: User):
    doc = create_doc(db, test_user, SYNTHETIC_ACADEMIC, "academic_certificate")
    res = client.post(f"/api/v1/documents/{doc.id}/extract", headers=get_auth_header(test_user))
    assert res.status_code == 200
    fmap = _field_map(res.json()["fields"])

    assert fmap["student_name"]["field_value"] == "Elena Rostova"
    assert "pacific institute" in fmap["institution"]["field_value"].lower()
    assert fmap["qualification"]["field_value"] == "B.Tech"
    assert fmap["academic_year"]["field_value"] == "2022-2026"
    assert fmap["graduation_year"]["field_value"] == "2026"
    assert fmap["cgpa"]["field_value"] == "9.12"
    assert fmap["percentage"]["field_value"] == "89.5"
    assert fmap["grades"]["field_type"] == "table"
    assert len(fmap["grades"]["structured_value"]) == 2
    assert fmap["grades"]["structured_value"][0]["subject"] == "Data Structures"


def test_bank_statement_extraction_masking_and_reconciliation(db: Session, test_user: User):
    doc = create_doc(db, test_user, SYNTHETIC_BANK_STATEMENT, "bank_statement")
    res = client.post(f"/api/v1/documents/{doc.id}/extract", headers=get_auth_header(test_user))
    assert res.status_code == 200
    fmap = _field_map(res.json()["fields"])

    assert fmap["account_number"]["is_sensitive"] is True
    assert fmap["account_number"]["field_value"].endswith("9012")
    assert "123456789012" not in fmap["account_number"]["field_value"]
    assert fmap["opening_balance"]["field_value"] == "1000.00"
    assert fmap["closing_balance"]["field_value"] == "2000.00"
    assert fmap["closing_balance"]["is_validated"] is True
    assert fmap["transactions"]["field_type"] == "table"
    txns = fmap["transactions"]["structured_value"]
    assert len(txns) == 3
    assert txns[0]["transaction_date"] == "2026-09-05"
    assert txns[0]["credit_amount"] == 2000.0
    assert txns[1]["debit_amount"] == 850.0


def test_bank_statement_balance_mismatch_flagged(db: Session, test_user: User):
    doc = create_doc(db, test_user, SYNTHETIC_BANK_MISMATCH, "bank_statement")
    res = client.post(f"/api/v1/documents/{doc.id}/extract", headers=get_auth_header(test_user))
    assert res.status_code == 200
    fmap = _field_map(res.json()["fields"])

    assert fmap["closing_balance"]["is_validated"] is False
    assert fmap["closing_balance"]["needs_review"] is True


def test_legal_document_extraction_and_clause_ordering(db: Session, test_user: User):
    doc = create_doc(db, test_user, SYNTHETIC_LEGAL, "legal_document")
    res = client.post(f"/api/v1/documents/{doc.id}/extract", headers=get_auth_header(test_user))
    assert res.status_code == 200
    fmap = _field_map(res.json()["fields"])

    assert fmap["legal_document_type"]["field_value"] == "Non-Disclosure Agreement"
    assert fmap["parties_involved"]["structured_value"] == ["Horizon Corp", "Vertex Labs LLC"]
    assert fmap["effective_date"]["field_value"] == "2026-01-15"
    assert fmap["execution_date"]["field_value"] == "2026-01-10"
    assert fmap["expiry_date"]["field_value"] == "2028-01-15"
    assert fmap["contract_value"]["field_value"] == "50000.00"
    assert fmap["jurisdiction"]["field_value"] == "State of Delaware"
    assert fmap["clause_headings"]["structured_value"] == [
        "Confidentiality Obligations",
        "Term and Termination",
    ]
    assert fmap["signatories"]["structured_value"] == ["Alice Morgan", "Robert Chen"]


def test_unknown_and_missing_classification_safe_fallback(db: Session, test_user: User):
    doc_unknown = create_doc(db, test_user, SYNTHETIC_UNKNOWN, "unknown")
    doc_unclassified = create_doc(db, test_user, SYNTHETIC_UNKNOWN, doc_type=None, with_classification=False)
    headers = get_auth_header(test_user)

    res1 = client.post(f"/api/v1/documents/{doc_unknown.id}/extract", headers=headers)
    assert res1.status_code == 200
    assert res1.json()["extraction_method"] == "rule_based_general"
    fmap1 = _field_map(res1.json()["fields"])
    assert fmap1["email"]["field_value"] == "team.lead@example.com"

    res2 = client.post(f"/api/v1/documents/{doc_unclassified.id}/extract", headers=headers)
    assert res2.status_code == 200
    assert res2.json()["document_type"] == "unknown"
    assert res2.json()["extraction_method"] == "rule_based_general"


# =============================================================================
# 2. Missing Fields, Missing Raw Text, Idempotency, & Category Retrieval
# =============================================================================

def test_missing_fields_not_fabricated_and_missing_text_returns_404(db: Session, test_user: User):
    sparse_invoice = create_doc(db, test_user, "Invoice Note: please see attached.", "invoice")
    no_text_doc = create_doc(db, test_user, raw_text=None, doc_type="invoice")
    headers = get_auth_header(test_user)

    res_sparse = client.post(f"/api/v1/documents/{sparse_invoice.id}/extract", headers=headers)
    assert res_sparse.status_code == 200
    fmap = _field_map(res_sparse.json()["fields"])
    assert "invoice_number" not in fmap
    assert "total_amount" not in fmap

    res_missing = client.post(f"/api/v1/documents/{no_text_doc.id}/extract", headers=headers)
    assert res_missing.status_code == 404


def test_reprocessing_idempotency_and_preserves_edits_and_approvals(db: Session, test_user: User):
    doc = create_doc(db, test_user, SYNTHETIC_INVOICE, "invoice")
    headers = get_auth_header(test_user)

    r1 = client.post(f"/api/v1/documents/{doc.id}/extract", headers=headers)
    assert r1.status_code == 200
    fmap1 = _field_map(r1.json()["fields"])
    inv_field_id = fmap1["invoice_number"]["id"]
    items_field_id = fmap1["line_items"]["id"]

    # Edit structured line_items via Phase 8 PATCH endpoint
    edited_items = [{"description": "Custom Tier", "quantity": 1, "unit_price": 600.0, "line_total": 600.0}]
    patch_res = client.patch(
        f"/api/v1/documents/{doc.id}/fields/{items_field_id}",
        headers=headers,
        json={"structured_value": edited_items},
    )
    assert patch_res.status_code == 200
    assert patch_res.json()["is_edited"] is True

    # Approve invoice_number explicitly
    app_res = client.post(f"/api/v1/documents/{doc.id}/fields/{inv_field_id}/approve", headers=headers)
    assert app_res.status_code == 200

    # Re-extract -> must remain idempotent and preserve both edit and approval
    r2 = client.post(f"/api/v1/documents/{doc.id}/extract", headers=headers)
    assert r2.status_code == 200
    fmap2 = _field_map(r2.json()["fields"])
    assert fmap2["line_items"]["is_edited"] is True
    assert fmap2["line_items"]["structured_value"] == edited_items
    assert fmap2["invoice_number"]["is_validated"] is True
    assert fmap2["invoice_number"]["validation_message"] == "Approved by reviewer"

    # Category-filtered retrieval
    get_match = client.get(f"/api/v1/documents/{doc.id}/fields?category=invoice", headers=headers)
    assert get_match.status_code == 200
    assert get_match.json()["total_fields"] == len(r2.json()["fields"])

    get_other = client.get(f"/api/v1/documents/{doc.id}/fields?category=receipt", headers=headers)
    assert get_other.status_code == 200
    assert get_other.json()["total_fields"] == 0


# =============================================================================
# 3. Workflow Integration & Tenant Isolation
# =============================================================================

def test_specialized_extraction_updates_workflow_on_validation_failures(db: Session, test_user: User):
    doc = create_doc(db, test_user, SYNTHETIC_INVOICE_MISMATCH, "invoice")
    headers = get_auth_header(test_user)

    # Create initial workflow before extraction
    wf1 = client.post(f"/api/v1/documents/{doc.id}/workflow/execute", headers=headers).json()
    assert wf1["assigned_queue"] == "Invoice Processing"

    # Run specialized extraction -> detects mismatch -> workflow re-routes to Human Review
    ext_res = client.post(f"/api/v1/documents/{doc.id}/extract", headers=headers)
    assert ext_res.status_code == 200

    wf2 = client.get(f"/api/v1/documents/{doc.id}/workflow", headers=headers).json()
    assert wf2["workflow_status"] == "awaiting_review"
    assert wf2["assigned_queue"] == "Human Review"


def test_specialized_extraction_tenant_isolation(db: Session, test_user: User, other_user: User):
    doc = create_doc(db, test_user, SYNTHETIC_INVOICE, "invoice")
    other_headers = get_auth_header(other_user)

    assert client.post(f"/api/v1/documents/{doc.id}/extract").status_code == 401
    assert client.post(f"/api/v1/documents/{doc.id}/extract", headers=other_headers).status_code == 404
    assert client.get(f"/api/v1/documents/{doc.id}/fields", headers=other_headers).status_code == 404
