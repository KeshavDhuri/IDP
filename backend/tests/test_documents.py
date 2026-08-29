"""
Comprehensive Unit and Integration Tests for Document Upload and Storage (Phase 5).
Tests multipart upload, file validation (MIME, extension, magic bytes, size limits),
filename sanitization, disk storage, database persistence, and user ownership isolation.
All disk writes are isolated to a temporary directory via the isolated_test_storage fixture.
"""
import os
import io
import uuid
from pathlib import Path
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
from app.services.storage import storage_service, StorageService
from app.services.document_service import document_service

settings = get_settings()
client = TestClient(app)

# Helper byte signatures for synthetic valid test files
VALID_PDF_BYTES = b"%PDF-1.4\n%Fake PDF content for test\n%%EOF"
VALID_PNG_BYTES = b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x06\x00\x00\x00"
VALID_JPEG_BYTES = b"\xff\xd8\xff\xe0\x00\x10JFIF\x00\x01\x01\x01\x00`\x00`\x00\x00\xff\xdb"


@pytest.fixture(autouse=True)
def isolated_test_storage(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """
    Redirects storage_service.storage_dir to a clean, isolated temporary directory
    for every test. Ensures real storage/uploads is never touched or polluted.
    """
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
    email = f"doc_user_{uuid.uuid4().hex[:8]}@example.com"
    user = User(
        email=email,
        hashed_password=get_password_hash("DocUserPassword123!"),
        full_name="Document Test User",
        is_active=True,
    )
    db.add(user)
    db.commit()
    db.refresh(user)

    yield user

    # Teardown: delete test user documents and user record
    db.rollback()
    db.query(Document).filter(Document.user_id == user.id).delete(synchronize_session=False)
    db.query(User).filter(User.id == user.id).delete(synchronize_session=False)
    db.commit()


@pytest.fixture(scope="function")
def other_user(db: Session) -> User:
    """Creates a second temporary authenticated test user for ownership tests."""
    email = f"other_user_{uuid.uuid4().hex[:8]}@example.com"
    user = User(
        email=email,
        hashed_password=get_password_hash("OtherUserPassword123!"),
        full_name="Other Test User",
        is_active=True,
    )
    db.add(user)
    db.commit()
    db.refresh(user)

    yield user

    # Teardown
    db.rollback()
    db.query(Document).filter(Document.user_id == user.id).delete(synchronize_session=False)
    db.query(User).filter(User.id == user.id).delete(synchronize_session=False)
    db.commit()


def get_auth_header(user: User) -> dict:
    """Generates an Authorization header with a valid JWT for the user."""
    token = create_access_token(subject=str(user.id))
    return {"Authorization": f"Bearer {token}"}


# =============================================================================
# 1. Success Upload Scenarios
# =============================================================================

def test_authenticated_pdf_upload_success(db: Session, test_user: User):
    """1. Test that authenticated PDF upload succeeds and creates valid DB and isolated disk artifacts."""
    headers = get_auth_header(test_user)
    files = {"file": ("test_invoice.pdf", VALID_PDF_BYTES, "application/pdf")}

    response = client.post("/api/v1/documents/upload", headers=headers, files=files)
    assert response.status_code == 201
    data = response.json()

    assert data["filename"] == "test_invoice.pdf"
    assert data["mime_type"] == "application/pdf"
    assert data["file_size"] == len(VALID_PDF_BYTES)
    assert data["status"] == "uploaded"
    assert data["document_type"] == "unknown"
    assert data["classification_confidence"] is None
    assert "id" in data

    # Refresh DB snapshot and verify database record
    db.rollback()
    doc = db.query(Document).filter(Document.id == data["id"]).first()
    assert doc is not None
    assert doc.user_id == test_user.id
    assert doc.stored_filename.endswith(".pdf")

    # Verify physical file existence in isolated test storage directory
    saved_path = storage_service.storage_dir / doc.stored_filename
    assert saved_path.exists()
    assert saved_path.read_bytes() == VALID_PDF_BYTES


def test_authenticated_png_upload_success(db: Session, test_user: User):
    """2. Test that authenticated PNG upload succeeds."""
    headers = get_auth_header(test_user)
    files = {"file": ("receipt_scan.png", VALID_PNG_BYTES, "image/png")}

    response = client.post("/api/v1/documents/upload", headers=headers, files=files)
    assert response.status_code == 201
    data = response.json()

    assert data["filename"] == "receipt_scan.png"
    assert data["mime_type"] == "image/png"
    assert data["status"] == "uploaded"

    db.rollback()
    doc = db.query(Document).filter(Document.id == data["id"]).first()
    assert doc is not None
    assert doc.stored_filename.endswith(".png")
    saved_path = storage_service.storage_dir / doc.stored_filename
    assert saved_path.exists()


def test_authenticated_jpeg_upload_success(db: Session, test_user: User):
    """3. Test that authenticated JPEG upload succeeds."""
    headers = get_auth_header(test_user)
    files = {"file": ("document_photo.jpg", VALID_JPEG_BYTES, "image/jpeg")}

    response = client.post("/api/v1/documents/upload", headers=headers, files=files)
    assert response.status_code == 201
    data = response.json()

    assert data["filename"] == "document_photo.jpg"
    assert data["mime_type"] == "image/jpeg"
    assert data["status"] == "uploaded"

    db.rollback()
    doc = db.query(Document).filter(Document.id == data["id"]).first()
    assert doc is not None
    assert doc.stored_filename.endswith(".jpg")
    saved_path = storage_service.storage_dir / doc.stored_filename
    assert saved_path.exists()


# =============================================================================
# 2. Authentication & Authorization Errors
# =============================================================================

def test_unauthenticated_upload_rejected():
    """4. Test that unauthenticated upload returns 401 Unauthorized."""
    files = {"file": ("invoice.pdf", VALID_PDF_BYTES, "application/pdf")}
    response = client.post("/api/v1/documents/upload", files=files)
    assert response.status_code == 401
    data = response.json()
    assert data["success"] is False
    assert data["error"]["code"] == "UNAUTHORIZED"


# =============================================================================
# 3. Validation & Format Errors
# =============================================================================

def test_missing_file_rejected(test_user: User):
    """5. Test that missing file field in form returns 422 Unprocessable Entity."""
    headers = get_auth_header(test_user)
    response = client.post("/api/v1/documents/upload", headers=headers, data={})
    assert response.status_code == 422
    data = response.json()
    assert data["success"] is False


def test_empty_file_rejected(test_user: User):
    """6. Test that an empty file (0 bytes) is rejected with 400 Bad Request."""
    headers = get_auth_header(test_user)
    files = {"file": ("empty.pdf", b"", "application/pdf")}

    response = client.post("/api/v1/documents/upload", headers=headers, files=files)
    assert response.status_code == 400
    data = response.json()
    assert data["success"] is False
    assert data["error"]["code"] == "INVALID_FILE"


def test_unsupported_extension_rejected(test_user: User):
    """7. Test that unsupported file extension (.exe, .txt, .docx) is rejected with 400."""
    headers = get_auth_header(test_user)
    files = {"file": ("malware.exe", b"MZ\x90\x00", "application/x-msdownload")}

    response = client.post("/api/v1/documents/upload", headers=headers, files=files)
    assert response.status_code == 400
    data = response.json()
    assert data["success"] is False
    assert data["error"]["code"] == "INVALID_FILE"


def test_unsupported_mime_type_rejected(test_user: User):
    """8. Test that mismatched or unsupported MIME type is rejected with 400."""
    headers = get_auth_header(test_user)
    files = {"file": ("test.pdf", VALID_PDF_BYTES, "text/plain")}

    response = client.post("/api/v1/documents/upload", headers=headers, files=files)
    assert response.status_code == 400
    data = response.json()
    assert data["success"] is False
    assert data["error"]["code"] == "INVALID_FILE"


def test_oversized_file_rejected(monkeypatch, test_user: User):
    """9. Test that files exceeding configured MAX_UPLOAD_SIZE_MB are rejected."""
    # Temporarily set max size to 100 bytes for fast unit testing
    headers = get_auth_header(test_user)
    large_payload = VALID_PDF_BYTES + (b"A" * 2000)

    monkeypatch.setattr(storage_service, "max_size_bytes", 100)

    files = {"file": ("large.pdf", large_payload, "application/pdf")}
    response = client.post("/api/v1/documents/upload", headers=headers, files=files)
    assert response.status_code == 400
    data = response.json()
    assert data["success"] is False
    assert data["error"]["code"] == "INVALID_FILE"


# =============================================================================
# 4. Magic Bytes & File Signature Validation
# =============================================================================

def test_pdf_magic_bytes_validation_spoof_rejected(test_user: User):
    """10. Test that a file named .pdf with invalid header bytes is rejected."""
    headers = get_auth_header(test_user)
    fake_pdf = b"This is plain text pretending to be PDF"
    files = {"file": ("fake.pdf", fake_pdf, "application/pdf")}

    response = client.post("/api/v1/documents/upload", headers=headers, files=files)
    assert response.status_code == 400
    data = response.json()
    assert data["success"] is False
    assert data["error"]["code"] == "INVALID_FILE"


def test_png_magic_bytes_validation_spoof_rejected(test_user: User):
    """11. Test that a file named .png with invalid header bytes is rejected."""
    headers = get_auth_header(test_user)
    fake_png = b"Not a PNG image data"
    files = {"file": ("fake.png", fake_png, "image/png")}

    response = client.post("/api/v1/documents/upload", headers=headers, files=files)
    assert response.status_code == 400
    data = response.json()
    assert data["success"] is False
    assert data["error"]["code"] == "INVALID_FILE"


def test_jpeg_magic_bytes_validation_spoof_rejected(test_user: User):
    """12. Test that a file named .jpg with invalid header bytes is rejected."""
    headers = get_auth_header(test_user)
    fake_jpeg = b"Not a JPEG image data"
    files = {"file": ("fake.jpg", fake_jpeg, "image/jpeg")}

    response = client.post("/api/v1/documents/upload", headers=headers, files=files)
    assert response.status_code == 400
    data = response.json()
    assert data["success"] is False
    assert data["error"]["code"] == "INVALID_FILE"


# =============================================================================
# 5. Filename Security & Path Traversal Prevention
# =============================================================================

def test_path_traversal_unix_sanitized(db: Session, test_user: User):
    """13. Test that path traversal sequences (../../evil.pdf) are safely stripped."""
    headers = get_auth_header(test_user)
    files = {"file": ("../../evil.pdf", VALID_PDF_BYTES, "application/pdf")}

    response = client.post("/api/v1/documents/upload", headers=headers, files=files)
    assert response.status_code == 201
    data = response.json()

    assert data["filename"] == "evil.pdf"
    assert ".." not in data["filename"]

    db.rollback()
    doc = db.query(Document).filter(Document.id == data["id"]).first()
    assert doc is not None
    assert ".." not in doc.stored_filename
    assert (storage_service.storage_dir / doc.stored_filename).exists()


def test_path_traversal_windows_sanitized(db: Session, test_user: User):
    """14. Test that Windows path traversal and drive letters (C:\\temp\\evil.pdf) are stripped."""
    headers = get_auth_header(test_user)
    files = {"file": (r"C:\temp\..\evil_win.pdf", VALID_PDF_BYTES, "application/pdf")}

    response = client.post("/api/v1/documents/upload", headers=headers, files=files)
    assert response.status_code == 201
    data = response.json()

    assert data["filename"] == "evil_win.pdf"
    assert "\\" not in data["filename"]
    assert ":" not in data["filename"]


def test_stored_filename_is_unique(db: Session, test_user: User):
    """15. Test that two uploads with the same original filename receive distinct stored filenames."""
    headers = get_auth_header(test_user)
    files1 = {"file": ("invoice.pdf", VALID_PDF_BYTES, "application/pdf")}
    files2 = {"file": ("invoice.pdf", VALID_PDF_BYTES, "application/pdf")}

    r1 = client.post("/api/v1/documents/upload", headers=headers, files=files1)
    r2 = client.post("/api/v1/documents/upload", headers=headers, files=files2)

    assert r1.status_code == 201
    assert r2.status_code == 201

    d1 = r1.json()
    d2 = r2.json()

    db.rollback()
    doc1 = db.query(Document).filter(Document.id == d1["id"]).first()
    doc2 = db.query(Document).filter(Document.id == d2["id"]).first()

    assert doc1 is not None and doc2 is not None
    assert doc1.stored_filename != doc2.stored_filename
    assert (storage_service.storage_dir / doc1.stored_filename).exists()
    assert (storage_service.storage_dir / doc2.stored_filename).exists()


# =============================================================================
# 6. User Ownership & Document Isolation
# =============================================================================

def test_document_listing_isolation(db: Session, test_user: User, other_user: User):
    """16. Test that GET /api/v1/documents only returns the authenticated user's documents."""
    headers_user1 = get_auth_header(test_user)
    headers_user2 = get_auth_header(other_user)

    # Upload doc for user 1
    client.post(
        "/api/v1/documents/upload",
        headers=headers_user1,
        files={"file": ("user1_doc.pdf", VALID_PDF_BYTES, "application/pdf")},
    )

    # Upload doc for user 2
    client.post(
        "/api/v1/documents/upload",
        headers=headers_user2,
        files={"file": ("user2_doc.pdf", VALID_PDF_BYTES, "application/pdf")},
    )

    # User 1 listing
    res1 = client.get("/api/v1/documents", headers=headers_user1)
    assert res1.status_code == 200
    data1 = res1.json()
    filenames_1 = [d["filename"] for d in data1["documents"]]
    assert "user1_doc.pdf" in filenames_1
    assert "user2_doc.pdf" not in filenames_1

    # User 2 listing
    res2 = client.get("/api/v1/documents", headers=headers_user2)
    assert res2.status_code == 200
    data2 = res2.json()
    filenames_2 = [d["filename"] for d in data2["documents"]]
    assert "user2_doc.pdf" in filenames_2
    assert "user1_doc.pdf" not in filenames_2


def test_document_get_by_id_ownership_enforcement(db: Session, test_user: User, other_user: User):
    """17. Test that GET /api/v1/documents/{id} returns 404 when requested by another user."""
    headers_user1 = get_auth_header(test_user)
    headers_user2 = get_auth_header(other_user)

    # Upload doc for user 1
    upload_res = client.post(
        "/api/v1/documents/upload",
        headers=headers_user1,
        files={"file": ("private_invoice.pdf", VALID_PDF_BYTES, "application/pdf")},
    )
    doc_id = upload_res.json()["id"]

    # User 1 can retrieve their own document
    get_res1 = client.get(f"/api/v1/documents/{doc_id}", headers=headers_user1)
    assert get_res1.status_code == 200
    assert get_res1.json()["id"] == doc_id
    assert get_res1.json()["filename"] == "private_invoice.pdf"

    # User 2 receives 404 when attempting to access User 1's document
    get_res2 = client.get(f"/api/v1/documents/{doc_id}", headers=headers_user2)
    assert get_res2.status_code == 404
    data2 = get_res2.json()
    assert data2["success"] is False
    assert data2["error"]["code"] == "RESOURCE_NOT_FOUND"


def test_get_nonexistent_document_returns_404(test_user: User):
    """18. Test that requesting a non-existent document ID returns 404."""
    headers = get_auth_header(test_user)
    response = client.get("/api/v1/documents/99999999", headers=headers)
    assert response.status_code == 404
    data = response.json()
    assert data["success"] is False
    assert data["error"]["code"] == "RESOURCE_NOT_FOUND"


# =============================================================================
# 7. Rollback & Atomicity Testing
# =============================================================================

def test_database_failure_cleans_up_orphaned_file(monkeypatch, test_user: User):
    """19. Test that if the database insert fails, the stored file is deleted from disk."""
    headers = get_auth_header(test_user)
    captured_stored_path = []

    # Intercept delete_stored_file to verify it gets invoked on DB error
    original_delete = storage_service.delete_stored_file

    def spy_delete(path):
        captured_stored_path.append(path)
        return original_delete(path)

    monkeypatch.setattr(storage_service, "delete_stored_file", spy_delete)

    # Monkeypatch Session.add to raise an exception during save
    from sqlalchemy.orm import Session
    original_add = Session.add

    def failing_add(self, instance):
        if isinstance(instance, Document):
            raise RuntimeError("Simulated Database Persistence Error")
        return original_add(self, instance)

    monkeypatch.setattr(Session, "add", failing_add)

    files = {"file": ("rollback_test.pdf", VALID_PDF_BYTES, "application/pdf")}
    response = client.post("/api/v1/documents/upload", headers=headers, files=files)
    assert response.status_code == 500
    data = response.json()
    assert data["error"]["code"] == "DATABASE_ERROR"

    # Verify that cleanup was executed
    assert len(captured_stored_path) > 0
    cleaned_path = captured_stored_path[0]
    assert not cleaned_path.exists()
