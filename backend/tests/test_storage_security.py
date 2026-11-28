"""
Phase 17.3 Storage, PDF, OCR & Cleanup Hardening Tests:
- Encrypted PDF rejection
- PDF max page limit enforcement
- OCR / Layout image decompression bomb pixel cap
- Path traversal & symlink containment on physical document reads
- Read-only orphaned storage scanner & bounded cleanup retry attempts
"""
from __future__ import annotations

from pathlib import Path
import uuid

import fitz
import pytest
from PIL import Image

from app.core.config import get_settings
from app.core.exceptions import DocumentProcessingException, FileValidationException
from app.database.session import SessionLocal
from app.models.document import Document
from app.models.search import StorageCleanupTask
from app.processors.layout_extractor import LayoutExtractionError, layout_extractor
from app.processors.ocr_extractor import ocr_extractor
from app.processors.pdf_extractor import pdf_extractor
from app.services.document_processor import document_processor
from app.services.document_service import document_service
from app.services.storage import storage_service


def test_pdf_extractor_blocks_excess_pages_and_encrypted_pdfs(tmp_path: Path, monkeypatch):
    cfg = get_settings()
    monkeypatch.setattr(cfg, "MAX_PDF_PAGES", 3)
    monkeypatch.setattr(cfg, "MAX_OCR_PAGES", 2)

    # 1. Multi-page PDF exceeding limit
    pdf_path = tmp_path / "many_pages.pdf"
    doc = fitz.open()
    for i in range(5):
        page = doc.new_page()
        page.insert_text((72, 72), f"Sample text on page {i + 1}")
    doc.save(str(pdf_path))
    doc.close()

    with pytest.raises(DocumentProcessingException, match="exceeds maximum allowed limit"):
        pdf_extractor.extract_native_text(pdf_path)

    with pytest.raises(DocumentProcessingException, match="OCR page limit"):
        pdf_extractor.render_pdf_pages_to_images(pdf_path)

    with pytest.raises(LayoutExtractionError) as lay_err:
        layout_extractor.extract_from_pdf(pdf_path)
    assert lay_err.value.error_code == "PDF_PAGE_LIMIT_EXCEEDED"

    # 2. Password-protected PDF
    enc_path = tmp_path / "encrypted.pdf"
    edoc = fitz.open()
    epage = edoc.new_page()
    epage.insert_text((72, 72), "Confidential secret")
    edoc.save(str(enc_path), encryption=fitz.PDF_ENCRYPT_AES_256, user_pw="secret123", owner_pw="owner123")
    edoc.close()

    with pytest.raises(DocumentProcessingException, match="Encrypted"):
        pdf_extractor.extract_native_text(enc_path)

    with pytest.raises(LayoutExtractionError) as enc_lay:
        layout_extractor.extract_from_pdf(enc_path)
    assert enc_lay.value.error_code == "INVALID_PDF"


def test_image_pixel_limits_block_decompression_bombs(tmp_path: Path, monkeypatch):
    cfg = get_settings()
    monkeypatch.setattr(cfg, "MAX_IMAGE_PIXELS", 10_000)

    img_path = tmp_path / "oversized.png"
    img = Image.new("RGB", (200, 100), color="white")  # 20,000 pixels > 10,000 limit
    img.save(str(img_path))
    img.close()

    # Layout extractor must reject without crashing
    with pytest.raises(LayoutExtractionError) as err:
        layout_extractor.extract_from_image(img_path)
    assert err.value.error_code == "IMAGE_PIXEL_LIMIT_EXCEEDED"

    # OCR extractor enforces same bound even if OCR engine is mocked available
    monkeypatch.setattr(ocr_extractor, "is_available", lambda: True)
    with pytest.raises(DocumentProcessingException, match="exceed safe limit"):
        ocr_extractor.extract_text_from_image(img_path)


def test_resolve_file_path_rejects_traversal_and_outside_paths(tmp_path: Path, monkeypatch):
    managed = tmp_path / "managed_uploads"
    managed.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(storage_service, "storage_dir", managed)

    outside_file = tmp_path / "secret.pdf"
    outside_file.write_bytes(b"%PDF-1.4\n%secret\n")

    evil_doc = Document(
        user_id=1,
        filename="secret.pdf",
        stored_filename="../secret.pdf",
        file_path=str(outside_file),
        file_size=16,
        mime_type="application/pdf",
        status="uploaded",
        document_type="unknown",
    )
    with pytest.raises(FileValidationException):
        document_processor.resolve_file_path(evil_doc)

    # Valid path inside storage_dir still resolves
    good_file = managed / "good.pdf"
    good_file.write_bytes(b"%PDF-1.4\n%ok\n")
    good_doc = Document(
        user_id=1,
        filename="good.pdf",
        stored_filename="good.pdf",
        file_path="storage/uploads/good.pdf",
        file_size=12,
        mime_type="application/pdf",
        status="uploaded",
        document_type="unknown",
    )
    resolved = document_processor.resolve_file_path(good_doc)
    assert resolved == good_file


def test_orphan_scanner_is_readonly_and_cleanup_retries_bounded(tmp_path: Path, monkeypatch):
    managed = tmp_path / "uploads"
    managed.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(storage_service, "storage_dir", managed)

    tracked = managed / "tracked.pdf"
    orphan = managed / "orphan_leftover.pdf"
    tracked.write_bytes(b"%PDF-1.4 tracked")
    orphan.write_bytes(b"%PDF-1.4 orphan")

    found = storage_service.scan_orphaned_files({"tracked.pdf"})
    assert len(found) == 1
    assert found[0]["stored_filename"] == "orphan_leftover.pdf"
    # Dry-run scanner must NEVER delete files
    assert tracked.exists()
    assert orphan.exists()

    # Bounded cleanup attempt recovery transitions exhausted tasks to failed
    cfg = get_settings()
    monkeypatch.setattr(cfg, "MAX_STORAGE_CLEANUP_ATTEMPTS", 2)
    db = SessionLocal()
    task_id = None
    try:
        t = StorageCleanupTask(
            document_id_ref=999999,
            user_id_ref=1,
            stored_filename=f"missing_{uuid.uuid4().hex[:8]}.pdf",
            file_path="storage/uploads/missing.pdf",
            status="pending",
            attempt_count=2,
        )
        db.add(t)
        db.commit()
        db.refresh(t)
        task_id = t.id

        document_service.recover_pending_cleanups(db, limit=10)
        db.expire_all()
        updated = db.query(StorageCleanupTask).filter(StorageCleanupTask.id == task_id).first()
        assert updated.status == "failed"
    finally:
        if task_id is not None:
            db.query(StorageCleanupTask).filter(StorageCleanupTask.id == task_id).delete()
            db.commit()
        db.close()
