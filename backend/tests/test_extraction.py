"""
Comprehensive Test Suite for Phase 7: Structured Information Extraction.
Tests deterministic field extraction, section detection, value normalization,
confidence scoring, field validation, review flagging, database idempotency,
user ownership isolation, audit logging, and API endpoints.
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
from app.processors.field_extractors import (
    section_detector,
    contact_extractor,
    education_extractor,
    skills_extractor,
    general_extractor,
)
from app.services.structured_extractor import structured_extractor

settings = get_settings()
client = TestClient(app)

# Sample realistic raw texts for testing
SAMPLE_RESUME_TEXT = """
KESHAV DHURI
Email: KESHAVDHURI242004@GMAIL.COM | Phone: +91 98765 43210
Location: Mumbai, Maharashtra, India
LinkedIn: https://www.linkedin.com/in/keshav-dhuri/
GitHub: github.com/keshavdhuri

OBJECTIVE
Motivated software engineer passionate about building high-throughput systems.

EDUCATION
Bachelor of Technology in Computer Science and Engineering
Indian Institute of Technology, Bombay
CGPA: 8.26 / 10
Passing Year: 2024

SKILLS
Technical Skills: Python, FastAPI, Docker, MySQL, React, Git, Linux, PyTorch, Kubernetes

EXPERIENCE
Software Development Intern at Acme Tech (June 2023 - August 2023)
- Built automated microservices with FastAPI and PostgreSQL.

PROJECTS
Intelligent Document Processing Pipeline
- Implemented OCR and structured extraction workflows.
"""

SAMPLE_RESUME_WITH_PERCENTAGE = """
Jane Doe
Email: jane.doe@example.com
Phone: (555) 123-4567
LinkedIn: linkedin.com/in/janedoe
GitHub: https://github.com/janedoe

ACADEMIC QUALIFICATIONS
Master of Science in Artificial Intelligence
Stanford University
Percentage: 88.50%
Graduation: 2023

TECHNICAL SKILLS
Python, TensorFlow, Scikit-Learn, Pandas, NumPy, MongoDB, AWS
"""

SAMPLE_TEXT_WITH_MALFORMED_VALUES = """
John Malformed
Email: invalid-email-without-at-sign
Phone: 1234
EDUCATION
B.Tech in Computer Science
CGPA: 15.8 / 10
Percentage: 180%
Graduation: 1950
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
    """Creates a temporary primary authenticated test user."""
    email = f"extract_user_{uuid.uuid4().hex[:8]}@example.com"
    user = User(
        email=email,
        hashed_password=get_password_hash("Password123!"),
        full_name="Extract Test User",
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
    """Creates a secondary authenticated test user for access-control isolation tests."""
    email = f"other_extract_{uuid.uuid4().hex[:8]}@example.com"
    user = User(
        email=email,
        hashed_password=get_password_hash("OtherUserPassword123!"),
        full_name="Other User",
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


def create_mock_processed_document(db: Session, user: User, raw_text: str) -> Document:
    """Helper to create a document with stored raw extraction."""
    doc = Document(
        user_id=user.id,
        filename="resume.pdf",
        stored_filename=f"{uuid.uuid4().hex}.pdf",
        file_path="storage/uploads/mock.pdf",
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
        raw_text=raw_text,
        extraction_method="pymupdf",
        processing_time_ms=10.0,
    )
    db.add(extraction)
    db.commit()
    db.refresh(doc)
    return doc


# =============================================================================
# 1. Section Detection Tests
# =============================================================================

def test_section_detector_detects_common_sections():
    """Verify SectionDetector correctly segments sections by heading tokens."""
    sections = section_detector.detect_sections(SAMPLE_RESUME_TEXT)
    assert "header" in sections
    assert "education" in sections
    assert "skills" in sections
    assert "experience" in sections
    assert "projects" in sections
    assert "KESHAV DHURI" in sections["header"]
    assert "Bachelor of Technology" in sections["education"]
    assert "Python" in sections["skills"]


def test_section_detector_handles_empty_text():
    """Verify SectionDetector handles empty or whitespace text gracefully."""
    sections = section_detector.detect_sections("   ")
    assert sections.get("header") == ""


# =============================================================================
# 2. Contact Extractor Unit Tests
# =============================================================================

def test_email_extraction_and_normalization():
    """Verify email extraction, lowercasing normalization, and validation."""
    res = contact_extractor.extract_email(SAMPLE_RESUME_TEXT)
    assert res is not None
    assert res.field_name == "email"
    assert res.extracted_value == "keshavdhuri242004@gmail.com"
    assert res.original_value == "KESHAVDHURI242004@GMAIL.COM"
    assert res.confidence_score >= 0.90
    assert res.is_validated is True
    assert res.needs_review is False


def test_phone_extraction_and_normalization():
    """Verify phone extraction and digit cleaning."""
    res = contact_extractor.extract_phone(SAMPLE_RESUME_TEXT)
    assert res is not None
    assert res.field_name == "phone"
    assert "9876543210" in res.extracted_value
    assert res.is_validated is True


def test_linkedin_and_github_url_extraction():
    """Verify LinkedIn and GitHub URL extraction and HTTPS standardization."""
    res_li = contact_extractor.extract_linkedin(SAMPLE_RESUME_TEXT)
    assert res_li is not None
    assert res_li.field_name == "linkedin_url"
    assert res_li.extracted_value == "https://www.linkedin.com/in/keshav-dhuri"
    assert res_li.is_validated is True

    res_gh = contact_extractor.extract_github(SAMPLE_RESUME_TEXT)
    assert res_gh is not None
    assert res_gh.field_name == "github_url"
    assert res_gh.extracted_value == "https://github.com/keshavdhuri"
    assert res_gh.is_validated is True


def test_name_extraction_from_header():
    """Verify prominent name extraction from header with title case normalization."""
    sections = section_detector.detect_sections(SAMPLE_RESUME_TEXT)
    res = contact_extractor.extract_name(sections["header"], SAMPLE_RESUME_TEXT)
    assert res is not None
    assert res.field_name == "full_name"
    assert res.extracted_value == "Keshav Dhuri"
    assert res.confidence_score >= 0.70
    assert res.is_validated is True


def test_location_extraction():
    """Verify location extraction from contact area."""
    sections = section_detector.detect_sections(SAMPLE_RESUME_TEXT)
    res = contact_extractor.extract_location(sections["header"], SAMPLE_RESUME_TEXT)
    assert res is not None
    assert res.field_name == "location"
    assert "Mumbai" in res.extracted_value


# =============================================================================
# 3. Education Extractor Unit Tests
# =============================================================================

def test_degree_extraction():
    """Verify degree qualification extraction."""
    sections = section_detector.detect_sections(SAMPLE_RESUME_TEXT)
    res = education_extractor.extract_degree(sections["education"], SAMPLE_RESUME_TEXT)
    assert res is not None
    assert res.field_name == "degree"
    assert res.extracted_value == "B.Tech"
    assert res.is_validated is True


def test_institution_extraction():
    """Verify institution extraction."""
    sections = section_detector.detect_sections(SAMPLE_RESUME_TEXT)
    res = education_extractor.extract_institution(sections["education"], SAMPLE_RESUME_TEXT)
    assert res is not None
    assert res.field_name == "institution"
    assert "Indian Institute of Technology" in res.extracted_value
    assert res.is_validated is True


def test_specialization_extraction():
    """Verify specialization extraction."""
    sections = section_detector.detect_sections(SAMPLE_RESUME_TEXT)
    res = education_extractor.extract_specialization(sections["education"], SAMPLE_RESUME_TEXT)
    assert res is not None
    assert res.field_name == "specialization"
    assert "Computer Science" in res.extracted_value


def test_cgpa_extraction_and_validation():
    """Verify CGPA extraction with normalization and 0-10 validation."""
    res = education_extractor.extract_cgpa(SAMPLE_RESUME_TEXT)
    assert res is not None
    assert res.field_name == "cgpa"
    assert res.extracted_value == "8.26"
    assert res.original_value == "CGPA: 8.26 / 10"
    assert res.is_validated is True
    assert res.confidence_score >= 0.90
    assert res.needs_review is False


def test_percentage_extraction_and_validation():
    """Verify percentage extraction with normalization and 0-100 validation."""
    res = education_extractor.extract_percentage(SAMPLE_RESUME_WITH_PERCENTAGE)
    assert res is not None
    assert res.field_name == "percentage"
    assert res.extracted_value == "88.5"
    assert res.is_validated is True


def test_graduation_year_extraction():
    """Verify graduation year extraction and range validation."""
    sections = section_detector.detect_sections(SAMPLE_RESUME_TEXT)
    res = education_extractor.extract_graduation_year(sections["education"], SAMPLE_RESUME_TEXT)
    assert res is not None
    assert res.field_name == "graduation_year"
    assert res.extracted_value == "2024"
    assert res.is_validated is True


# =============================================================================
# 4. Skills Extractor Unit Tests
# =============================================================================

def test_skills_extraction_section_bounded():
    """Verify skills extraction from designated section with taxonomy matching."""
    sections = section_detector.detect_sections(SAMPLE_RESUME_TEXT)
    res = skills_extractor.extract_skills(SAMPLE_RESUME_TEXT, sections)
    assert res is not None
    assert res.field_name == "skills"
    assert "Python" in res.extracted_value
    assert "FastAPI" in res.extracted_value
    assert "Docker" in res.extracted_value
    assert "MySQL" in res.extracted_value
    assert "React" in res.extracted_value
    assert res.is_validated is True
    assert res.confidence_score >= 0.85


# =============================================================================
# 5. General & Dates Extractor Unit Tests
# =============================================================================

def test_dates_extraction():
    """Verify date range extraction."""
    res = general_extractor.extract_dates(SAMPLE_RESUME_TEXT)
    assert res is not None
    assert res.field_name == "dates"
    assert "2023" in res.extracted_value


# =============================================================================
# 6. Malformed & Out-of-Bounds Validation Tests
# =============================================================================

def test_cgpa_out_of_bounds_flagged():
    """Verify out-of-bounds CGPA (>10) is marked invalid and flagged for review."""
    res = education_extractor.extract_cgpa(SAMPLE_TEXT_WITH_MALFORMED_VALUES)
    assert res is not None
    assert res.is_validated is False
    assert res.needs_review is True
    assert res.confidence_score < 0.70


def test_percentage_out_of_bounds_flagged():
    """Verify out-of-bounds Percentage (>100) is marked invalid and flagged for review."""
    res = education_extractor.extract_percentage(SAMPLE_TEXT_WITH_MALFORMED_VALUES)
    assert res is not None
    assert res.is_validated is False
    assert res.needs_review is True


# =============================================================================
# 7. No Fabrication Tests
# =============================================================================

def test_no_fabrication_when_fields_missing():
    """Verify missing fields in source text produce no extracted entities."""
    empty_resume = "Just some random text with no contact or education details."
    assert contact_extractor.extract_email(empty_resume) is None
    assert contact_extractor.extract_phone(empty_resume) is None
    assert contact_extractor.extract_linkedin(empty_resume) is None
    assert education_extractor.extract_cgpa(empty_resume) is None
    assert education_extractor.extract_percentage(empty_resume) is None


# =============================================================================
# 8. Service Layer & Reprocessing Idempotency Tests
# =============================================================================

def test_structured_extractor_service_execution(db: Session, test_user: User):
    """Verify end-to-end service execution, database persistence, and audit logs."""
    doc = create_mock_processed_document(db, test_user, SAMPLE_RESUME_TEXT)

    fields, duration, extraction = structured_extractor.extract_fields(
        db=db,
        document_id=doc.id,
        user_id=test_user.id,
    )

    assert len(fields) >= 8
    assert duration > 0
    field_names = {f.field_name for f in fields}
    assert "email" in field_names
    assert "full_name" in field_names
    assert "degree" in field_names
    assert "cgpa" in field_names
    assert "skills" in field_names

    # Verify ProcessingLog created
    log = (
        db.query(ProcessingLog)
        .filter(ProcessingLog.document_id == doc.id, ProcessingLog.stage == "structured_extraction")
        .first()
    )
    assert log is not None
    assert log.status == "completed"
    assert log.execution_time_ms is not None


def test_reprocessing_idempotency_does_not_duplicate(db: Session, test_user: User):
    """Verify running structured extraction repeatedly replaces records without duplicates."""
    doc = create_mock_processed_document(db, test_user, SAMPLE_RESUME_TEXT)

    # First run
    fields1, _, _ = structured_extractor.extract_fields(db, doc.id, test_user.id)
    count1 = db.query(ExtractedField).filter(ExtractedField.extraction_id == doc.extractions[0].id).count()

    # Second run
    fields2, _, _ = structured_extractor.extract_fields(db, doc.id, test_user.id)
    count2 = db.query(ExtractedField).filter(ExtractedField.extraction_id == doc.extractions[0].id).count()

    assert count1 == count2 == len(fields1) == len(fields2)


# =============================================================================
# 9. API Endpoint Integration Tests
# =============================================================================

def test_api_extract_fields_success(db: Session, test_user: User):
    """Verify POST /api/v1/documents/{document_id}/extract succeeds for document owner."""
    doc = create_mock_processed_document(db, test_user, SAMPLE_RESUME_TEXT)
    headers = get_auth_header(test_user)

    response = client.post(
        f"/api/v1/documents/{doc.id}/extract",
        headers=headers,
    )

    assert response.status_code == 200
    data = response.json()
    assert data["document_id"] == doc.id
    assert data["status"] == "completed"
    assert data["fields_extracted"] >= 8
    assert len(data["fields"]) >= 8

    # Verify email field structure in response
    email_field = next((f for f in data["fields"] if f["field_name"] == "email"), None)
    assert email_field is not None
    assert email_field["field_value"] == "keshavdhuri242004@gmail.com"
    assert email_field["original_value"] == "KESHAVDHURI242004@GMAIL.COM"
    assert email_field["confidence_score"] >= 0.90
    assert email_field["is_validated"] is True
    assert email_field["needs_review"] is False


def test_api_get_fields_success(db: Session, test_user: User):
    """Verify GET /api/v1/documents/{document_id}/fields retrieves structured fields."""
    doc = create_mock_processed_document(db, test_user, SAMPLE_RESUME_TEXT)
    headers = get_auth_header(test_user)

    # Run extraction first
    client.post(
        f"/api/v1/documents/{doc.id}/extract",
        headers=headers,
    )

    # Fetch fields
    response = client.get(
        f"/api/v1/documents/{doc.id}/fields",
        headers=headers,
    )

    assert response.status_code == 200
    data = response.json()
    assert data["document_id"] == doc.id
    assert data["total_fields"] >= 8
    assert len(data["fields"]) == data["total_fields"]


def test_api_unauthenticated_rejected(db: Session, test_user: User):
    """Verify unauthenticated requests are rejected with 401 Unauthorized."""
    doc = create_mock_processed_document(db, test_user, SAMPLE_RESUME_TEXT)

    res_post = client.post(f"/api/v1/documents/{doc.id}/extract")
    assert res_post.status_code == 401

    res_get = client.get(f"/api/v1/documents/{doc.id}/fields")
    assert res_get.status_code == 401


def test_api_user_isolation_unauthorized_access(db: Session, test_user: User, other_user: User):
    """Verify User B cannot extract or access User A's document fields (returns 404)."""
    doc = create_mock_processed_document(db, test_user, SAMPLE_RESUME_TEXT)
    other_headers = get_auth_header(other_user)

    # User B tries to extract User A's document
    res_post = client.post(
        f"/api/v1/documents/{doc.id}/extract",
        headers=other_headers,
    )
    assert res_post.status_code == 404

    # User B tries to get User A's fields
    res_get = client.get(
        f"/api/v1/documents/{doc.id}/fields",
        headers=other_headers,
    )
    assert res_get.status_code == 404


def test_api_extract_fails_if_unprocessed(db: Session, test_user: User):
    """Verify extraction fails gracefully if document has not been processed in Phase 6."""
    doc = Document(
        user_id=test_user.id,
        filename="unprocessed.pdf",
        stored_filename=f"{uuid.uuid4().hex}.pdf",
        file_path="storage/uploads/mock.pdf",
        file_size=1024,
        mime_type="application/pdf",
        status="uploaded",
        document_type="unknown",
    )
    db.add(doc)
    db.commit()
    db.refresh(doc)

    headers = get_auth_header(test_user)
    response = client.post(
        f"/api/v1/documents/{doc.id}/extract",
        headers=headers,
    )
    assert response.status_code == 404
