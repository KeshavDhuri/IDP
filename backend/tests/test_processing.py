"""
Comprehensive Unit and Integration Tests for Document Processing and Text Extraction (Phase 6).
Tests native PyMuPDF extraction, multi-page PDFs, OCR fallback (when available),
error handling, lifecycle state transitions, database extraction records, audit logs,
reprocessing idempotency, and user ownership isolation.
"""
import io
import uuid
from pathlib import Path
from typing import Generator, List
import pytest
import fitz  # PyMuPDF
from PIL import Image, ImageDraw
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.main import app
from app.core.config import get_settings
from app.core.security import get_password_hash, create_access_token
from app.database.session import SessionLocal
from app.models.user import User
from app.models.document import Document
from app.models.extraction import DocumentExtraction
from app.models.log import ProcessingLog
from app.processors.ocr_extractor import ocr_extractor
from app.processors.pdf_extractor import pdf_extractor
from app.services.storage import storage_service
from app.services.document_processor import document_processor

settings = get_settings()
client = TestClient(app)


def generate_pdf_bytes(page_texts: List[str]) -> bytes:
    """Generates a valid synthetic in-memory PDF with specified text per page."""
    doc = fitz.open()
    for text in page_texts:
        page = doc.new_page()
        page.insert_text((50, 72), text, fontsize=12)
    pdf_bytes = doc.tobytes()
    doc.close()
    return pdf_bytes


def generate_image_bytes(text: str = "INVOICE #998811") -> bytes:
    """Generates a valid synthetic in-memory PNG image with drawn text."""
    img = Image.new("RGB", (400, 120), color=(255, 255, 255))
    draw = ImageDraw.Draw(img)
    draw.text((20, 40), text, fill=(0, 0, 0))
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


@pytest.fixture(autouse=True)
def isolated_test_storage(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Redirects storage_service.storage_dir to a clean, isolated temporary directory."""
    test_upload_dir = tmp_path / "test_uploads"
    test_upload_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(storage_service, "storage_dir", test_upload_dir)
    return test_upload_dir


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
    """Creates a temporary authenticated test user."""
    email = f"proc_user_{uuid.uuid4().hex[:8]}@example.com"
    user = User(
        email=email,
        hashed_password=get_password_hash("ProcUserPassword123!"),
        full_name="Processing Test User",
        is_active=True,
    )
    db.add(user)
    db.commit()
    db.refresh(user)

    yield user

    # Teardown
    db.rollback()
    db.query(ProcessingLog).filter(ProcessingLog.document_id.in_(
        db.query(Document.id).filter(Document.user_id == user.id)
    )).delete(synchronize_session=False)
    db.query(DocumentExtraction).filter(DocumentExtraction.document_id.in_(
        db.query(Document.id).filter(Document.user_id == user.id)
    )).delete(synchronize_session=False)
    db.query(Document).filter(Document.user_id == user.id).delete(synchronize_session=False)
    db.query(User).filter(User.id == user.id).delete(synchronize_session=False)
    db.commit()


@pytest.fixture(scope="function")
def other_user(db: Session) -> User:
    """Creates a second temporary authenticated test user."""
    email = f"proc_other_{uuid.uuid4().hex[:8]}@example.com"
    user = User(
        email=email,
        hashed_password=get_password_hash("OtherProcPassword123!"),
        full_name="Other Processing User",
        is_active=True,
    )
    db.add(user)
    db.commit()
    db.refresh(user)

    yield user

    # Teardown
    db.rollback()
    db.query(ProcessingLog).filter(ProcessingLog.document_id.in_(
        db.query(Document.id).filter(Document.user_id == user.id)
    )).delete(synchronize_session=False)
    db.query(DocumentExtraction).filter(DocumentExtraction.document_id.in_(
        db.query(Document.id).filter(Document.user_id == user.id)
    )).delete(synchronize_session=False)
    db.query(Document).filter(Document.user_id == user.id).delete(synchronize_session=False)
    db.query(User).filter(User.id == user.id).delete(synchronize_session=False)
    db.commit()


def get_auth_header(user: User) -> dict:
    """Generates an Authorization header with a valid JWT for the user."""
    token = create_access_token(subject=str(user.id))
    return {"Authorization": f"Bearer {token}"}


def upload_test_document(user: User, filename: str, content: bytes, mime_type: str) -> int:
    """Helper to upload a document and return its document ID."""
    headers = get_auth_header(user)
    files = {"file": (filename, content, mime_type)}
    response = client.post("/api/v1/documents/upload", headers=headers, files=files)
    assert response.status_code == 201
    return response.json()["id"]


# =============================================================================
# 1. Native PDF Text Extraction
# =============================================================================

def test_process_single_page_text_pdf_success(db: Session, test_user: User):
    """1. Test that processing a text-based single page PDF extracts text using PyMuPDF."""
    text_content = (
        "INVOICE #INV-2026-001\n"
        "Customer: Acme Global Corporation\n"
        "Total Amount Due: $1,450.00\n"
        "Due Date: September 30, 2026\n"
        "Thank you for your business!"
    )
    pdf_bytes = generate_pdf_bytes([text_content])
    doc_id = upload_test_document(test_user, "invoice_sample.pdf", pdf_bytes, "application/pdf")

    headers = get_auth_header(test_user)
    response = client.post(f"/api/v1/documents/{doc_id}/process", headers=headers)
    assert response.status_code == 200
    data = response.json()

    assert data["document_id"] == doc_id
    assert data["status"] == "completed"
    assert data["extraction_method"] == "pymupdf"
    assert data["page_count"] == 1
    assert data["raw_text_length"] > 50
    assert data["processing_time_ms"] > 0

    # Verify Database state
    db.rollback()
    doc = db.query(Document).filter(Document.id == doc_id).first()
    assert doc.status == "completed"

    extraction = db.query(DocumentExtraction).filter(DocumentExtraction.document_id == doc_id).first()
    assert extraction is not None
    assert "Acme Global Corporation" in extraction.raw_text
    assert "$1,450.00" in extraction.raw_text
    assert extraction.extraction_method == "pymupdf"

    # Verify ProcessingLog
    log = db.query(ProcessingLog).filter(ProcessingLog.document_id == doc_id).first()
    assert log is not None
    assert log.status == "completed"
    assert "pymupdf" in log.message


def test_process_multipage_text_pdf_preserves_order(db: Session, test_user: User):
    """2. Test that multi-page PDF processing extracts and preserves page order."""
    page1 = "Page 1 Content: Executive Summary of Annual Performance Report 2026."
    page2 = "Page 2 Content: Detailed Financial Metrics, Revenue Breakdown, and Projections."
    page3 = "Page 3 Content: Conclusion, Signatures, and Official Certification Stamp."
    pdf_bytes = generate_pdf_bytes([page1, page2, page3])
    doc_id = upload_test_document(test_user, "multipage_report.pdf", pdf_bytes, "application/pdf")

    headers = get_auth_header(test_user)
    response = client.post(f"/api/v1/documents/{doc_id}/process", headers=headers)
    assert response.status_code == 200
    data = response.json()

    assert data["status"] == "completed"
    assert data["page_count"] == 3
    assert data["extraction_method"] == "pymupdf"

    # Check extraction endpoint
    ext_res = client.get(f"/api/v1/documents/{doc_id}/extraction", headers=headers)
    assert ext_res.status_code == 200
    ext_data = ext_res.json()

    raw_text = ext_data["raw_text"]
    assert "--- Page 1 ---" in raw_text
    assert "--- Page 2 ---" in raw_text
    assert "--- Page 3 ---" in raw_text

    # Verify order
    p1_idx = raw_text.find("Executive Summary")
    p2_idx = raw_text.find("Detailed Financial")
    p3_idx = raw_text.find("Conclusion")
    assert p1_idx < p2_idx < p3_idx


def test_pdf_extractor_unit_methods(tmp_path: Path):
    """3. Direct unit test of PDFExtractor native text extraction and page rendering."""
    pdf_bytes = generate_pdf_bytes(["Page One Alpha Content.", "Page Two Beta Content."])
    pdf_path = tmp_path / "unit_test.pdf"
    pdf_path.write_bytes(pdf_bytes)

    # 1. Text extraction
    text, pages, is_meaningful = pdf_extractor.extract_native_text(pdf_path)
    assert pages == 2
    assert "Page One Alpha" in text
    assert "Page Two Beta" in text

    # 2. Page rendering
    images = pdf_extractor.render_pdf_pages_to_images(pdf_path)
    assert len(images) == 2
    assert all(isinstance(img, Image.Image) for img in images)


# =============================================================================
# 2. OCR Fallback & Image Processing
# =============================================================================

def test_process_raster_image_ocr_or_clean_failure(db: Session, test_user: User):
    """4. Test image processing: succeeds if Tesseract is available, or cleanly fails if not."""
    img_bytes = generate_image_bytes("RECEIPT STORE #42 TOTAL $88.50")
    doc_id = upload_test_document(test_user, "receipt_photo.png", img_bytes, "image/png")

    headers = get_auth_header(test_user)
    response = client.post(f"/api/v1/documents/{doc_id}/process", headers=headers)

    db.rollback()
    doc = db.query(Document).filter(Document.id == doc_id).first()

    if ocr_extractor.is_available():
        assert response.status_code == 200
        data = response.json()
        assert data["status"] == "completed"
        assert data["extraction_method"] == "tesseract"
        assert doc.status == "completed"
    else:
        # Graceful failure when Tesseract binary is not installed
        assert response.status_code == 500
        assert doc.status == "failed"
        log = db.query(ProcessingLog).filter(ProcessingLog.document_id == doc_id).first()
        assert log.status == "failed"


def test_scanned_pdf_triggers_ocr_fallback(monkeypatch, db: Session, test_user: User):
    """5. Test that a scanned PDF with insufficient native text triggers OCR fallback."""
    # PDF with very short text (< 50 chars threshold)
    short_text_pdf = generate_pdf_bytes(["Hi"])
    doc_id = upload_test_document(test_user, "scanned_doc.pdf", short_text_pdf, "application/pdf")

    # Mock OCR extractor to simulate successful OCR response
    monkeypatch.setattr(ocr_extractor, "is_available", lambda: True)
    monkeypatch.setattr(
        ocr_extractor,
        "extract_text_from_images",
        lambda images: ("Scanned Invoice Extracted Text via Mock OCR Engine", len(images)),
    )

    headers = get_auth_header(test_user)
    response = client.post(f"/api/v1/documents/{doc_id}/process", headers=headers)
    assert response.status_code == 200
    data = response.json()

    assert data["status"] == "completed"
    assert data["extraction_method"] == "pymupdf+tesseract"
    assert data["raw_text_length"] > 0

    db.rollback()
    extraction = db.query(DocumentExtraction).filter(DocumentExtraction.document_id == doc_id).first()
    assert extraction is not None
    assert "Scanned Invoice Extracted Text" in extraction.raw_text
    assert extraction.extraction_method == "pymupdf+tesseract"


def test_ocr_unavailable_scanned_pdf_fails_gracefully(monkeypatch, db: Session, test_user: User):
    """6. Test that if OCR is unavailable, a scanned PDF fails gracefully without crashing."""
    short_text_pdf = generate_pdf_bytes(["A"])
    doc_id = upload_test_document(test_user, "scanned_no_ocr.pdf", short_text_pdf, "application/pdf")

    # Mock OCR extractor as unavailable
    monkeypatch.setattr(ocr_extractor, "is_available", lambda: False)

    headers = get_auth_header(test_user)
    response = client.post(f"/api/v1/documents/{doc_id}/process", headers=headers)
    assert response.status_code == 500
    data = response.json()
    assert data["success"] is False

    db.rollback()
    doc = db.query(Document).filter(Document.id == doc_id).first()
    assert doc.status == "failed"

    log = db.query(ProcessingLog).filter(ProcessingLog.document_id == doc_id).first()
    assert log is not None
    assert log.status == "failed"
    assert "OCR" in log.message


# =============================================================================
# 3. Error Handling & Edge Cases
# =============================================================================

def test_process_empty_pdf_fails_safely(db: Session, test_user: User):
    """7. Test that processing an empty/blank PDF with no extractable text fails safely."""
    doc = fitz.open()
    doc.new_page()  # 1 blank page
    pdf_bytes = doc.tobytes()
    doc.close()

    doc_id = upload_test_document(test_user, "blank.pdf", pdf_bytes, "application/pdf")

    headers = get_auth_header(test_user)
    response = client.post(f"/api/v1/documents/{doc_id}/process", headers=headers)

    assert response.status_code == 500
    data = response.json()
    assert data["success"] is False

    db.rollback()
    doc_db = db.query(Document).filter(Document.id == doc_id).first()
    assert doc_db.status == "failed"

    log = db.query(ProcessingLog).filter(ProcessingLog.document_id == doc_id).first()
    assert log is not None
    assert log.status == "failed"


def test_process_missing_stored_file_fails_safely(db: Session, test_user: User):
    """8. Test that if physical file is missing from disk, processing marks status as failed."""
    pdf_bytes = generate_pdf_bytes(["Sample text content for deleted file test."])
    doc_id = upload_test_document(test_user, "deleted_source.pdf", pdf_bytes, "application/pdf")

    # Manually remove the file from storage directory to simulate missing disk artifact
    db.rollback()
    doc = db.query(Document).filter(Document.id == doc_id).first()
    physical_file = storage_service.storage_dir / doc.stored_filename
    if physical_file.exists():
        physical_file.unlink()

    headers = get_auth_header(test_user)
    response = client.post(f"/api/v1/documents/{doc_id}/process", headers=headers)
    assert response.status_code == 500
    data = response.json()
    assert data["success"] is False

    db.rollback()
    doc_db = db.query(Document).filter(Document.id == doc_id).first()
    assert doc_db.status == "failed"


def test_process_nonexistent_document_returns_404(test_user: User):
    """9. Test that attempting to process a non-existent document ID returns 404."""
    headers = get_auth_header(test_user)
    response = client.post("/api/v1/documents/99999999/process", headers=headers)
    assert response.status_code == 404
    data = response.json()
    assert data["success"] is False
    assert data["error"]["code"] == "RESOURCE_NOT_FOUND"


# =============================================================================
# 4. Security & Tenant Isolation
# =============================================================================

def test_unauthorized_user_cannot_process_other_user_document(test_user: User, other_user: User):
    """10. Test that User B cannot process User A's document."""
    pdf_bytes = generate_pdf_bytes(["Confidential User A Executive Document Data."])
    doc_id = upload_test_document(test_user, "user_a_private.pdf", pdf_bytes, "application/pdf")

    headers_user_b = get_auth_header(other_user)
    response = client.post(f"/api/v1/documents/{doc_id}/process", headers=headers_user_b)
    assert response.status_code == 404
    data = response.json()
    assert data["success"] is False
    assert data["error"]["code"] == "RESOURCE_NOT_FOUND"


def test_unauthorized_user_cannot_get_extraction(test_user: User, other_user: User):
    """11. Test that User B cannot access User A's extracted text."""
    pdf_bytes = generate_pdf_bytes(["Sensitive Financial Information for Owner Eyes Only."])
    doc_id = upload_test_document(test_user, "sensitive.pdf", pdf_bytes, "application/pdf")

    # Process by Owner
    headers_owner = get_auth_header(test_user)
    client.post(f"/api/v1/documents/{doc_id}/process", headers=headers_owner)

    # Attempt retrieval by other user
    headers_other = get_auth_header(other_user)
    response = client.get(f"/api/v1/documents/{doc_id}/extraction", headers=headers_other)
    assert response.status_code == 404
    data = response.json()
    assert data["success"] is False
    assert data["error"]["code"] == "RESOURCE_NOT_FOUND"


def test_get_extraction_on_unprocessed_document_returns_404(test_user: User):
    """12. Test that querying extraction on an un-processed document returns 404."""
    pdf_bytes = generate_pdf_bytes(["Pending document that has not been processed yet."])
    doc_id = upload_test_document(test_user, "pending.pdf", pdf_bytes, "application/pdf")

    headers = get_auth_header(test_user)
    response = client.get(f"/api/v1/documents/{doc_id}/extraction", headers=headers)
    assert response.status_code == 404
    data = response.json()
    assert data["success"] is False
    assert data["error"]["code"] == "RESOURCE_NOT_FOUND"


# =============================================================================
# 5. Reprocessing & Idempotency
# =============================================================================

def test_reprocessing_updates_extraction_in_place(db: Session, test_user: User):
    """13. Test that reprocessing an already processed document updates the record without duplicating rows."""
    pdf_bytes = generate_pdf_bytes(["Initial version of invoice text content for reprocessing test."])
    doc_id = upload_test_document(test_user, "reprocess_test.pdf", pdf_bytes, "application/pdf")

    headers = get_auth_header(test_user)

    # First processing pass
    r1 = client.post(f"/api/v1/documents/{doc_id}/process", headers=headers)
    assert r1.status_code == 200

    db.rollback()
    count_1 = db.query(DocumentExtraction).filter(DocumentExtraction.document_id == doc_id).count()
    assert count_1 == 1

    # Second processing pass (reprocessing)
    r2 = client.post(f"/api/v1/documents/{doc_id}/process", headers=headers)
    assert r2.status_code == 200

    db.rollback()
    count_2 = db.query(DocumentExtraction).filter(DocumentExtraction.document_id == doc_id).count()
    assert count_2 == 1  # Record was updated in-place, NOT duplicated

    # Verify audit logs preserved both runs
    logs = db.query(ProcessingLog).filter(ProcessingLog.document_id == doc_id).all()
    assert len(logs) >= 2
