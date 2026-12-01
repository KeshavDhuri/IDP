"""
Targeted OCR Integration & Regression Tests (Phase 18).
Covers live Tesseract PNG/JPEG/multi-page scanned PDF extraction, OCR layout analysis,
EXIF orientation normalization, empty-segmentation PSM-6 fallback, timeout handling,
page/pixel bounds, and end-to-end scanned PDF background worker execution.
"""
from __future__ import annotations

import io
import uuid
from pathlib import Path
from typing import Generator, List

import fitz
import pytest
import pytesseract
from PIL import Image, ImageDraw, ImageFont

from app.core.config import get_settings
from app.core.exceptions import DocumentProcessingException
from app.core.security import create_access_token, get_password_hash
from app.database.session import SessionLocal
from app.models.classification import DocumentClassification
from app.models.document import Document
from app.models.extraction import DocumentExtraction, ExtractedField
from app.models.job import ProcessingJob, ProcessingJobStage
from app.models.log import ProcessingLog
from app.models.user import User
from app.models.workflow import DocumentWorkflow, WorkflowHistory
from app.processors.layout_extractor import layout_extractor
from app.processors.ocr_extractor import ocr_extractor
from app.processors.pdf_extractor import pdf_extractor
from app.services.job_service import job_service
from app.services.storage import storage_service
from app.worker import WorkerRunner


def _render_text_image(lines: List[str], *, size=(900, 420), font_size: int = 26) -> Image.Image:
    img = Image.new("RGB", size, color=(255, 255, 255))
    draw = ImageDraw.Draw(img)
    font = None
    for candidate in (
        r"C:\Windows\Fonts\arial.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    ):
        if Path(candidate).exists():
            try:
                font = ImageFont.truetype(candidate, size=font_size)
                break
            except Exception:
                pass
    if font is None:
        font = ImageFont.load_default()
    y = 40
    for line in lines:
        draw.text((40, y), line, fill=(10, 10, 10), font=font)
        y += int(font_size * 1.6)
    return img


def _make_scanned_pdf(path: Path, page_lines: List[List[str]]) -> Path:
    doc = fitz.open()
    for lines in page_lines:
        im = _render_text_image(lines)
        buf = io.BytesIO()
        im.save(buf, format="PNG")
        im.close()
        page = doc.new_page(width=612, height=792)
        page.insert_image(page.rect, stream=buf.getvalue())
    doc.save(str(path))
    doc.close()
    return path


@pytest.fixture(autouse=True)
def isolated_storage(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    d = tmp_path / "ocr_test_storage"
    d.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(storage_service, "storage_dir", d)
    return d


@pytest.fixture(scope="function")
def db_user() -> Generator[User, None, None]:
    db = SessionLocal()
    user = User(
        email=f"ocr_test_{uuid.uuid4().hex[:8]}@example.com",
        hashed_password=get_password_hash("OcrTestPass123!"),
        full_name="OCR Regression User",
        is_active=True,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    try:
        yield user
    finally:
        db.rollback()
        doc_ids = [r[0] for r in db.query(Document.id).filter(Document.user_id == user.id).all()]
        if doc_ids:
            ext_ids = [r[0] for r in db.query(DocumentExtraction.id).filter(DocumentExtraction.document_id.in_(doc_ids)).all()]
            if ext_ids:
                db.query(ExtractedField).filter(ExtractedField.extraction_id.in_(ext_ids)).delete(synchronize_session=False)
            db.query(DocumentExtraction).filter(DocumentExtraction.document_id.in_(doc_ids)).delete(synchronize_session=False)
            db.query(DocumentClassification).filter(DocumentClassification.document_id.in_(doc_ids)).delete(synchronize_session=False)
            db.query(WorkflowHistory).filter(WorkflowHistory.document_id.in_(doc_ids)).delete(synchronize_session=False)
            db.query(DocumentWorkflow).filter(DocumentWorkflow.document_id.in_(doc_ids)).delete(synchronize_session=False)
            db.query(ProcessingJob).filter(ProcessingJob.document_id.in_(doc_ids)).delete(synchronize_session=False)
            db.query(ProcessingLog).filter(ProcessingLog.document_id.in_(doc_ids)).delete(synchronize_session=False)
            db.query(Document).filter(Document.id.in_(doc_ids)).delete(synchronize_session=False)
        db.query(User).filter(User.id == user.id).delete(synchronize_session=False)
        db.commit()
        db.close()


def test_ocr_timeout_raises_domain_exception(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Verify Tesseract subprocess timeouts are translated to DocumentProcessingException(stage='ocr_timeout')."""
    img_path = tmp_path / "timeout_sample.png"
    _render_text_image(["Invoice INV-TIMEOUT"]).save(img_path, format="PNG")

    monkeypatch.setattr(ocr_extractor, "is_available", lambda: True)

    def _raise_timeout(*args, **kwargs):
        raise RuntimeError("Tesseract process timeout")

    monkeypatch.setattr(pytesseract, "image_to_string", _raise_timeout)

    with pytest.raises(DocumentProcessingException) as exc_info:
        ocr_extractor.extract_text_from_image(img_path)

    assert exc_info.value.details["stage"] == "ocr_timeout"
    assert "timed out" in exc_info.value.message.lower()


def test_ocr_empty_primary_triggers_psm6_fallback(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """When default PSM-3 yields empty text, OCRExtractor executes one bounded --psm 6 fallback."""
    img_path = tmp_path / "skewed_sample.png"
    _render_text_image(["Receipt Total $19.99"]).save(img_path, format="PNG")

    monkeypatch.setattr(ocr_extractor, "is_available", lambda: True)
    seen_configs: List[str] = []

    def _mock_image_to_string(img, lang=None, config="", **kwargs):
        seen_configs.append(config)
        if config == "--psm 6":
            return "Receipt Total $19.99"
        return ""

    monkeypatch.setattr(pytesseract, "image_to_string", _mock_image_to_string)

    out = ocr_extractor.extract_text_from_image(img_path)
    assert out == "Receipt Total $19.99"
    assert seen_configs == ["", "--psm 6"]


def test_ocr_rejects_oversized_pixel_and_spoofed_image(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Pixel ceiling and unreadable/spoofed magic-byte PNG files fail safely via DocumentProcessingException."""
    monkeypatch.setattr(ocr_extractor, "is_available", lambda: True)

    spoofed = tmp_path / "spoofed.png"
    spoofed.write_bytes(b"%PDF-1.4\n1 0 obj\n<<>>\nendobj\n")
    with pytest.raises(DocumentProcessingException) as exc_spoof:
        ocr_extractor.extract_text_from_image(spoofed)
    assert exc_spoof.value.details["stage"] == "ocr_image_validation"

    cfg = get_settings()
    monkeypatch.setattr(cfg, "MAX_IMAGE_PIXELS", 1000)
    try:
        big_path = tmp_path / "too_big.png"
        Image.new("RGB", (100, 20), color=(255, 255, 255)).save(big_path, format="PNG")
        with pytest.raises(DocumentProcessingException) as exc_big:
            ocr_extractor.extract_text_from_image(big_path)
        assert exc_big.value.details["stage"] == "ocr_image_validation"
    finally:
        get_settings.cache_clear()


def test_ocr_max_page_limit_enforced(monkeypatch: pytest.MonkeyPatch) -> None:
    """Batch OCR rejects image lists exceeding MAX_OCR_PAGES."""
    monkeypatch.setattr(ocr_extractor, "is_available", lambda: True)
    cfg = get_settings()
    monkeypatch.setattr(cfg, "MAX_OCR_PAGES", 2)
    imgs = [Image.new("RGB", (40, 40), color=(255, 255, 255)) for _ in range(3)]
    try:
        with pytest.raises(DocumentProcessingException) as exc_info:
            ocr_extractor.extract_text_from_images(imgs)
        assert exc_info.value.details["stage"] == "ocr_page_limit"
    finally:
        for im in imgs:
            im.close()
        get_settings.cache_clear()


def test_live_tesseract_png_jpeg_and_multipage_scanned_pdf(tmp_path: Path) -> None:
    """Live Tesseract test for PNG, JPEG, and multi-page scanned PDF + OCR layout output."""
    if not ocr_extractor.is_available():
        pytest.skip("Tesseract OCR binary not installed on host")

    assert "eng" in pytesseract.get_languages(config="")

    png_path = tmp_path / "live_invoice.png"
    jpg_path = tmp_path / "live_invoice.jpg"
    im = _render_text_image(["Invoice Number: INV-LIVE-8821", "Vendor: Zenith Robotics", "Total Amount: $320.00"])
    im.save(png_path, format="PNG")
    im.save(jpg_path, format="JPEG", quality=92)
    im.close()

    png_text = ocr_extractor.extract_text_from_image(png_path)
    jpg_text = ocr_extractor.extract_text_from_image(jpg_path)
    assert "INV-LIVE-8821" in png_text
    assert "320.00" in jpg_text

    # EXIF orientation tag (3 = 180-deg rotated) must still OCR upright via exif_transpose
    exif_path = tmp_path / "exif_rotated.jpg"
    upside_down = _render_text_image(["Merchant: Beacon Bakery", "Total Amount: $42.50"]).rotate(180)
    exif = Image.Exif()
    exif[0x0112] = 3
    upside_down.save(exif_path, format="JPEG", exif=exif.tobytes())
    upside_down.close()
    exif_text = ocr_extractor.extract_text_from_image(exif_path)
    assert "Beacon" in exif_text or "42.50" in exif_text

    # Multi-page scanned PDF (no embedded text layer)
    scanned_pdf = _make_scanned_pdf(
        tmp_path / "multipage_scanned.pdf",
        [
            ["Invoice Number: INV-MP-100", "Vendor: Alpine Systems"],
            ["Subtotal: $100.00", "Total Amount: $110.00"],
        ],
    )
    native_txt, pages, meaningful = pdf_extractor.extract_native_text(scanned_pdf)
    assert pages == 2
    assert meaningful is False

    rendered = pdf_extractor.render_pdf_pages_to_images(scanned_pdf)
    try:
        ocr_text, ocr_pages = ocr_extractor.extract_text_from_images(rendered)
    finally:
        for r in rendered:
            r.close()
    assert ocr_pages == 2
    assert "--- Page 1 ---" in ocr_text and "--- Page 2 ---" in ocr_text
    assert "INV-MP-100" in ocr_text and "110.00" in ocr_text

    # OCR layout representation on scanned PDF
    ldoc = layout_extractor.extract_layout(scanned_pdf, mime_type="application/pdf")
    assert ldoc is not None
    assert ldoc.extraction_method == "pymupdf+tesseract"
    assert ldoc.total_pages == 2
    assert all(0.0 <= w.bbox.x0 <= w.bbox.x1 <= 1.0 and 0.0 <= w.bbox.y0 <= w.bbox.y1 <= 1.0 for p in ldoc.pages for w in p.words)


def test_live_ocr_scanned_pdf_worker_pipeline(tmp_path: Path, db_user: User) -> None:
    """End-to-end background worker pipeline test for a scanned image-only invoice PDF."""
    if not ocr_extractor.is_available():
        pytest.skip("Tesseract OCR binary not installed on host")

    scanned_pdf = _make_scanned_pdf(
        tmp_path / "worker_scanned_invoice.pdf",
        [[
            "TAX INVOICE",
            "Invoice Number: INV-SCAN-7740",
            "Vendor: Horizon Logistics Inc.",
            "Invoice Date: 2026-06-15",
            "Subtotal: $500.00",
            "Tax Amount: $50.00",
            "Total Amount: $550.00",
        ]],
    )
    pdf_bytes = scanned_pdf.read_bytes()

    db = SessionLocal()
    try:
        stored_name = f"test_scan_{uuid.uuid4().hex[:8]}.pdf"
        dest = storage_service.storage_dir / stored_name
        dest.write_bytes(pdf_bytes)

        doc = Document(
            user_id=db_user.id,
            filename="worker_scanned_invoice.pdf",
            stored_filename=stored_name,
            file_path=stored_name,
            file_size=len(pdf_bytes),
            mime_type="application/pdf",
            status="uploaded",
        )
        db.add(doc)
        db.commit()
        db.refresh(doc)

        job = job_service.create_job(
            db,
            document_id=doc.id,
            user_id=db_user.id,
            extraction_mode="hybrid",
        )
        job_id = job.id
        doc_id = doc.id
    finally:
        db.close()

    runner = WorkerRunner(concurrency=1, poll_interval=0.05, lease_timeout=30.0, heartbeat_interval=0.5)
    processed = runner.run_until_idle(max_cycles=10)
    assert processed >= 1

    chk = SessionLocal()
    try:
        final_job = chk.query(ProcessingJob).filter(ProcessingJob.id == job_id).first()
        final_doc = chk.query(Document).filter(Document.id == doc_id).first()
        ext = chk.query(DocumentExtraction).filter(DocumentExtraction.document_id == doc_id).first()
        cls = chk.query(DocumentClassification).filter(DocumentClassification.document_id == doc_id).first()
        fields = chk.query(ExtractedField).filter(ExtractedField.extraction_id == ext.id).all()
        stages = {
            s.stage_name: s.status
            for s in chk.query(ProcessingJobStage).filter(ProcessingJobStage.job_id == job_id).all()
        }

        assert final_job is not None and final_job.status == "succeeded"
        assert final_doc is not None and final_doc.status == "completed"
        assert ext is not None and ext.extraction_method == "pymupdf+tesseract"
        assert cls is not None and cls.document_type == "invoice"
        assert stages.get("text_extraction") == "completed"
        assert stages.get("layout_analysis") == "completed"
        assert stages.get("workflow_routing") == "completed"
        field_map = {f.field_name: f.field_value for f in fields}
        assert field_map.get("invoice_number") == "INV-SCAN-7740"
        assert "550" in (field_map.get("total_amount") or "")
    finally:
        chk.close()
