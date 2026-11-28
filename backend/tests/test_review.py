"""
Comprehensive Test Suite for Phase 8: Document Review & Human-in-the-Loop Workflow.
Tests field editing, original value preservation, domain validation rules,
reviewer approvals, audit logging, smart merge re-extraction, and secure document file streaming.
"""
import uuid
from typing import Generator
import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.main import app
from app.core.config import get_settings
from app.core.security import get_password_hash, create_access_token
from app.database.session import SessionLocal
from app.models.user import User
from app.models.document import Document
from app.models.extraction import DocumentExtraction, ExtractedField
from app.models.log import ProcessingLog
from app.services.structured_extractor import structured_extractor
from app.services.review_service import review_service

settings = get_settings()
client = TestClient(app)

SAMPLE_RESUME_TEXT = """
KESHAV DHURI
Email: KESHAVDHURI242004@GMAIL.COM | Phone: +91 98765 43210
Location: Mumbai, Maharashtra, India

EDUCATION
Bachelor of Technology in Computer Science
CGPA: 8.26 / 10
Passing Year: 2024

SKILLS
Python, FastAPI, Docker, MySQL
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


@pytest.fixture(scope="function")
def test_user(db: Session) -> User:
    """Creates a primary authenticated test user."""
    email = f"review_user_{uuid.uuid4().hex[:8]}@example.com"
    user = User(
        email=email,
        hashed_password=get_password_hash("ReviewPassword123!"),
        full_name="Review Test User",
        is_active=True,
    )
    db.add(user)
    db.commit()
    db.refresh(user)

    yield user

    # Teardown
    db.rollback()
    doc_ids = [d.id for d in db.query(Document.id).filter(Document.user_id == user.id).all()]
    if doc_ids:
        db.query(ProcessingLog).filter(ProcessingLog.document_id.in_(doc_ids)).delete(synchronize_session=False)
        db.query(ExtractedField).filter(ExtractedField.extraction_id.in_(
            db.query(DocumentExtraction.id).filter(DocumentExtraction.document_id.in_(doc_ids))
        )).delete(synchronize_session=False)
        db.query(DocumentExtraction).filter(DocumentExtraction.document_id.in_(doc_ids)).delete(synchronize_session=False)
        db.query(Document).filter(Document.user_id == user.id).delete(synchronize_session=False)
    db.query(User).filter(User.id == user.id).delete(synchronize_session=False)
    db.commit()


@pytest.fixture(scope="function")
def other_user(db: Session) -> User:
    """Creates a secondary authenticated test user."""
    email = f"other_review_{uuid.uuid4().hex[:8]}@example.com"
    user = User(
        email=email,
        hashed_password=get_password_hash("OtherUserPassword123!"),
        full_name="Other Review User",
        is_active=True,
    )
    db.add(user)
    db.commit()
    db.refresh(user)

    yield user

    # Teardown
    db.rollback()
    doc_ids = [d.id for d in db.query(Document.id).filter(Document.user_id == user.id).all()]
    if doc_ids:
        db.query(ProcessingLog).filter(ProcessingLog.document_id.in_(doc_ids)).delete(synchronize_session=False)
        db.query(ExtractedField).filter(ExtractedField.extraction_id.in_(
            db.query(DocumentExtraction.id).filter(DocumentExtraction.document_id.in_(doc_ids))
        )).delete(synchronize_session=False)
        db.query(DocumentExtraction).filter(DocumentExtraction.document_id.in_(doc_ids)).delete(synchronize_session=False)
        db.query(Document).filter(Document.user_id == user.id).delete(synchronize_session=False)
    db.query(User).filter(User.id == user.id).delete(synchronize_session=False)
    db.commit()


def get_auth_header(user: User) -> dict:
    """Generates an Authorization header with a valid JWT for the user."""
    token = create_access_token(subject=str(user.id))
    return {"Authorization": f"Bearer {token}"}


def create_mock_extracted_document(db: Session, user: User) -> Document:
    """Helper to create a document with extracted fields for testing review workflows."""
    stored_name = f"{uuid.uuid4().hex}.pdf"
    file_path = settings.ABSOLUTE_STORAGE_DIR / stored_name
    file_path.write_bytes(b"%PDF-1.4 mock content for preview test")

    doc = Document(
        user_id=user.id,
        filename="review_sample.pdf",
        stored_filename=stored_name,
        file_path=str(file_path),
        file_size=1024,
        mime_type="application/pdf",
        status="completed",
        document_type="resume",
    )
    db.add(doc)
    db.commit()
    db.refresh(doc)

    extraction = DocumentExtraction(
        document_id=doc.id,
        raw_text=SAMPLE_RESUME_TEXT,
        extraction_method="pymupdf",
        processing_time_ms=12.0,
    )
    db.add(extraction)
    db.commit()

    fields, _, _ = structured_extractor.extract_fields(db, doc.id, user.id)
    return doc


# =============================================================================
# 1. Field Editing & Original Value Preservation Tests
# =============================================================================

def test_edit_field_preserves_original_value_and_sets_edited(db: Session, test_user: User):
    """Verify editing a field value sets is_edited=True and preserves original_value."""
    doc = create_mock_extracted_document(db, test_user)
    headers = get_auth_header(test_user)

    # Get existing fields
    fields_res = client.get(f"/api/v1/documents/{doc.id}/fields", headers=headers)
    fields = fields_res.json()["fields"]
    cgpa_field = next(f for f in fields if f["field_name"] == "cgpa")
    original_cgpa = cgpa_field["field_value"]

    # User corrects CGPA from 8.26 to 8.28
    response = client.patch(
        f"/api/v1/documents/{doc.id}/fields/{cgpa_field['id']}",
        headers=headers,
        json={"field_value": "8.28"},
    )

    assert response.status_code == 200
    data = response.json()
    assert data["field_value"] == "8.28"
    assert data["original_value"] == cgpa_field["original_value"]
    assert data["is_edited"] is True
    assert data["is_validated"] is True
    assert data["needs_review"] is False

    # Check ProcessingLog
    db.commit()
    log = (
        db.query(ProcessingLog)
        .filter(ProcessingLog.document_id == doc.id, ProcessingLog.stage == "human_review")
        .first()
    )
    assert log is not None
    assert "updated by user" in log.message


def test_edit_field_validates_domain_rules(db: Session, test_user: User):
    """Verify domain validation catches invalid formats upon editing."""
    doc = create_mock_extracted_document(db, test_user)
    headers = get_auth_header(test_user)

    fields_res = client.get(f"/api/v1/documents/{doc.id}/fields", headers=headers)
    fields = fields_res.json()["fields"]
    email_field = next(f for f in fields if f["field_name"] == "email")

    # 1. Edit with invalid email
    res_invalid = client.patch(
        f"/api/v1/documents/{doc.id}/fields/{email_field['id']}",
        headers=headers,
        json={"field_value": "invalid-email-no-domain"},
    )
    assert res_invalid.status_code == 200
    data_invalid = res_invalid.json()
    assert data_invalid["is_validated"] is False
    assert data_invalid["needs_review"] is True
    assert "Invalid email" in data_invalid["validation_message"]

    # 2. Edit with valid email
    res_valid = client.patch(
        f"/api/v1/documents/{doc.id}/fields/{email_field['id']}",
        headers=headers,
        json={"field_value": "corrected.email@example.com"},
    )
    assert res_valid.status_code == 200
    data_valid = res_valid.json()
    assert data_valid["is_validated"] is True
    assert data_valid["needs_review"] is False


def test_edit_cgpa_out_of_bounds_validation(db: Session, test_user: User):
    """Verify out-of-bounds CGPA (>10) is marked invalid."""
    doc = create_mock_extracted_document(db, test_user)
    headers = get_auth_header(test_user)

    fields_res = client.get(f"/api/v1/documents/{doc.id}/fields", headers=headers)
    fields = fields_res.json()["fields"]
    cgpa_field = next(f for f in fields if f["field_name"] == "cgpa")

    response = client.patch(
        f"/api/v1/documents/{doc.id}/fields/{cgpa_field['id']}",
        headers=headers,
        json={"field_value": "15.5"},
    )
    assert response.status_code == 200
    data = response.json()
    assert data["is_validated"] is False
    assert data["needs_review"] is True
    assert "out of valid range" in data["validation_message"]


# =============================================================================
# 2. Field Approval Tests
# =============================================================================

def test_approve_field_success(db: Session, test_user: User):
    """Verify POST /approve marks field validated and clears review requirements."""
    doc = create_mock_extracted_document(db, test_user)
    headers = get_auth_header(test_user)

    fields_res = client.get(f"/api/v1/documents/{doc.id}/fields", headers=headers)
    field = fields_res.json()["fields"][0]

    response = client.post(
        f"/api/v1/documents/{doc.id}/fields/{field['id']}/approve",
        headers=headers,
    )
    assert response.status_code == 200
    data = response.json()
    assert data["is_validated"] is True
    assert data["needs_review"] is False
    assert "Approved by reviewer" in data["validation_message"]


# =============================================================================
# 3. Smart Merge Re-Extraction Tests
# =============================================================================

def test_smart_merge_reextraction_preserves_user_edits(db: Session, test_user: User):
    """Verify running structured extraction again preserves human-edited fields."""
    doc = create_mock_extracted_document(db, test_user)
    headers = get_auth_header(test_user)

    # Edit CGPA to 9.99
    fields_res = client.get(f"/api/v1/documents/{doc.id}/fields", headers=headers)
    cgpa_field = next(f for f in fields_res.json()["fields"] if f["field_name"] == "cgpa")
    client.patch(
        f"/api/v1/documents/{doc.id}/fields/{cgpa_field['id']}",
        headers=headers,
        json={"field_value": "9.99"},
    )

    # Re-run extraction
    extract_res = client.post(f"/api/v1/documents/{doc.id}/extract", headers=headers)
    assert extract_res.status_code == 200

    # Verify that CGPA field_value is still 9.99 (preserved!) while original_value is updated
    fields_after = client.get(f"/api/v1/documents/{doc.id}/fields", headers=headers).json()["fields"]
    cgpa_after = next(f for f in fields_after if f["field_name"] == "cgpa")

    assert cgpa_after["field_value"] == "9.99"
    assert cgpa_after["is_edited"] is True
    assert "8.26" in cgpa_after["original_value"]


# =============================================================================
# 4. Document File Streaming & Security Tests
# =============================================================================

def test_stream_document_file_success(db: Session, test_user: User):
    """Verify GET /documents/{id}/file streams binary document with proper content-type."""
    doc = create_mock_extracted_document(db, test_user)
    headers = get_auth_header(test_user)

    response = client.get(f"/api/v1/documents/{doc.id}/file", headers=headers)
    assert response.status_code == 200
    assert response.headers["content-type"] == "application/pdf"
    assert b"%PDF-1.4" in response.content


def test_unauthenticated_review_endpoints_rejected(db: Session, test_user: User):
    """Verify unauthenticated requests are rejected with 401."""
    doc = create_mock_extracted_document(db, test_user)

    res_patch = client.patch(f"/api/v1/documents/{doc.id}/fields/1", json={"field_value": "test"})
    assert res_patch.status_code == 401

    res_approve = client.post(f"/api/v1/documents/{doc.id}/fields/1/approve")
    assert res_approve.status_code == 401

    res_file = client.get(f"/api/v1/documents/{doc.id}/file")
    assert res_file.status_code == 401


def test_unauthorized_user_cannot_access_or_modify_other_user_document(
    db: Session, test_user: User, other_user: User
):
    """Verify User B cannot access, edit, approve, or download User A's document/fields."""
    doc = create_mock_extracted_document(db, test_user)
    other_headers = get_auth_header(other_user)

    # User B tries to patch User A's field
    res_patch = client.patch(
        f"/api/v1/documents/{doc.id}/fields/1",
        headers={**other_headers},
        json={"field_value": "hack"},
    )
    assert res_patch.status_code == 404

    # User B tries to approve User A's field
    res_approve = client.post(
        f"/api/v1/documents/{doc.id}/fields/1/approve",
        headers={**other_headers},
    )
    assert res_approve.status_code == 404

    # User B tries to stream User A's file
    res_file = client.get(
        f"/api/v1/documents/{doc.id}/file",
        headers={**other_headers},
    )
    assert res_file.status_code == 404
