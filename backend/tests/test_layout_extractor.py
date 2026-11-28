import inspect
from pathlib import Path
from typing import Dict, List

import fitz
import pytest
import pytesseract
from PIL import Image

from app.core.config import get_settings
from app.models.document import Document
from app.processors.layout_extractor import (
    BoundingBox,
    LayoutBlock,
    LayoutDocument,
    LayoutExtractionError,
    LayoutExtractor,
    LayoutLine,
    LayoutWord,
    layout_extractor,
)
from app.processors.ocr_extractor import ocr_extractor
from app.processors.pdf_extractor import pdf_extractor
from app.services.structured_extractor import structured_extractor


def _create_pdf(path: Path, draw_fn) -> Path:
    doc = fitz.open()
    draw_fn(doc)
    doc.save(str(path))
    doc.close()
    return path


def _create_png(path: Path, size=(800, 600)) -> Path:
    img = Image.new("RGB", size, color=(255, 255, 255))
    img.save(str(path), format="PNG")
    return path


def test_pdf_multiple_pages_preserves_page_numbers_and_no_duplication(tmp_path: Path) -> None:
    pdf_path = _create_pdf(
        tmp_path / "multipage.pdf",
        lambda doc: (
            doc.new_page(width=600, height=800).insert_text((50, 70), "Page One Header", fontsize=12),
            doc.new_page(width=600, height=800).insert_text((50, 70), "Page Two Footer", fontsize=12),
        ),
    )

    layout_doc = layout_extractor.extract_layout(pdf_path, mime_type="application/pdf")
    assert isinstance(layout_doc, LayoutDocument)
    assert layout_doc.total_pages == 2
    assert layout_doc.extraction_method == "pymupdf"
    assert [p.page_number for p in layout_doc.pages] == [1, 2]

    p1_text = " ".join(w.text for w in layout_doc.pages[0].words)
    p2_text = " ".join(w.text for w in layout_doc.pages[1].words)
    assert p1_text.count("Page") == 1
    assert p1_text.count("One") == 1
    assert p2_text.count("Page") == 1
    assert p2_text.count("Two") == 1


def test_single_page_pdf_preserves_page_number_one(tmp_path: Path) -> None:
    pdf_path = _create_pdf(
        tmp_path / "single.pdf",
        lambda doc: doc.new_page(width=500, height=700).insert_text(
            (40, 80), "Invoice #1042 Total Amount $450.00 Due Soon", fontsize=12
        ),
    )

    layout_doc = layout_extractor.extract_from_pdf(pdf_path)
    assert layout_doc.total_pages == 1
    assert len(layout_doc.pages) == 1
    page = layout_doc.pages[0]
    assert page.page_number == 1
    assert page.width == 500.0
    assert page.height == 700.0
    assert len(page.blocks) >= 1
    assert all(b.page_number == 1 for b in page.blocks)


def test_pdf_word_coordinates_are_normalized(tmp_path: Path) -> None:
    def _draw(doc: fitz.Document) -> None:
        page = doc.new_page(width=1000, height=1000)
        page.insert_text((100, 100), "TopLeft", fontsize=12)
        page.insert_text((700, 850), "BottomRight", fontsize=12)

    pdf_path = _create_pdf(tmp_path / "coords.pdf", _draw)
    layout_doc = layout_extractor.extract_from_pdf(pdf_path)
    words = {w.text: w for w in layout_doc.pages[0].words}

    assert "TopLeft" in words and "BottomRight" in words
    for word in words.values():
        assert 0.0 <= word.bbox.x0 <= word.bbox.x1 <= 1.0
        assert 0.0 <= word.bbox.y0 <= word.bbox.y1 <= 1.0

    assert words["TopLeft"].bbox.x0 < words["BottomRight"].bbox.x0
    assert words["TopLeft"].bbox.y0 < words["BottomRight"].bbox.y0


def test_empty_pdf_page_handling(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    # Avoid invoking external tesseract even if present on machine
    monkeypatch.setattr(ocr_extractor, "is_available", lambda: False)

    pdf_path = _create_pdf(tmp_path / "empty.pdf", lambda doc: doc.new_page(width=612, height=792))
    layout_doc = layout_extractor.extract_from_pdf(pdf_path)

    assert layout_doc.total_pages == 1
    assert len(layout_doc.pages) == 1
    page = layout_doc.pages[0]
    assert page.page_number == 1
    assert page.blocks == []
    assert page.reading_order == []
    assert page.words == []


def test_ocr_word_confidence_and_grouping(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    img_path = _create_png(tmp_path / "receipt.png", size=(1000, 500))
    monkeypatch.setattr(ocr_extractor, "is_available", lambda: True)

    mock_tsv: Dict[str, List] = {
        "level": [1, 5, 5, 5, 5],
        "page_num": [1, 1, 1, 1, 1],
        "block_num": [0, 1, 1, 1, 2],
        "par_num": [0, 1, 1, 1, 1],
        "line_num": [0, 1, 1, 2, 1],
        "word_num": [0, 1, 2, 1, 1],
        "left": [0, 50, 160, 50, 50],
        "top": [0, 40, 40, 90, 250],
        "width": [1000, 90, 110, 150, 200],
        "height": [500, 25, 25, 25, 30],
        "conf": ["-1", 92, 85, -1, 78],
        "text": ["", "Acme", "Store", "Total:", "$88.50"],
    }
    monkeypatch.setattr(pytesseract, "image_to_data", lambda *args, **kwargs: mock_tsv)

    layout_doc = layout_extractor.extract_layout(img_path, mime_type="image/png")
    assert layout_doc.extraction_method == "tesseract"
    assert layout_doc.total_pages == 1

    page = layout_doc.pages[0]
    assert page.page_number == 1
    assert page.width == 1000.0
    assert page.height == 500.0
    assert len(page.blocks) == 2

    # Block 1 has 2 lines
    blk0, blk1 = page.blocks[0], page.blocks[1]
    assert len(blk0.lines) == 2
    assert blk0.lines[0].text == "Acme Store"
    assert blk0.lines[1].text == "Total:"
    assert blk1.lines[0].text == "$88.50"

    # Confidence preserved & normalized to [0, 1], -1 -> None
    w_acme, w_store = blk0.lines[0].words
    assert w_acme.confidence == pytest.approx(0.92)
    assert w_store.confidence == pytest.approx(0.85)
    assert blk0.lines[1].words[0].confidence is None
    assert blk1.lines[0].words[0].confidence == pytest.approx(0.78)

    # Normalized coordinates check
    assert w_acme.bbox.x0 == pytest.approx(0.05)
    assert w_acme.bbox.x1 == pytest.approx(0.14)
    assert w_acme.bbox.y0 == pytest.approx(0.08)


def test_reading_order_and_basic_column_detection() -> None:
    extractor = LayoutExtractor()

    left_top = LayoutBlock(
        block_id="left_top",
        page_number=1,
        text="Left Col 1",
        bbox=BoundingBox(0.05, 0.15, 0.40, 0.25),
        lines=[LayoutLine("Left Col 1", BoundingBox(0.05, 0.15, 0.40, 0.25), words=[LayoutWord("Left", BoundingBox(0.05, 0.15, 0.15, 0.25))])],
    )
    right_top = LayoutBlock(
        block_id="right_top",
        page_number=1,
        text="Right Col 1",
        bbox=BoundingBox(0.55, 0.15, 0.90, 0.25),
        lines=[LayoutLine("Right Col 1", BoundingBox(0.55, 0.15, 0.90, 0.25), words=[LayoutWord("Right", BoundingBox(0.55, 0.15, 0.65, 0.25))])],
    )
    left_bottom = LayoutBlock(
        block_id="left_bottom",
        page_number=1,
        text="Left Col 2",
        bbox=BoundingBox(0.05, 0.30, 0.40, 0.40),
        lines=[LayoutLine("Left Col 2", BoundingBox(0.05, 0.30, 0.40, 0.40), words=[LayoutWord("Left2", BoundingBox(0.05, 0.30, 0.15, 0.40))])],
    )

    columns = extractor.detect_columns([right_top, left_bottom, left_top])
    assert len(columns) == 2
    assert columns[0].block_ids == ["left_top", "left_bottom"]
    assert columns[1].block_ids == ["right_top"]

    ordered = extractor.order_blocks_reading_order([right_top, left_bottom, left_top], columns)
    assert [b.block_id for b in ordered] == ["left_top", "left_bottom", "right_top"]


def test_table_row_grouping_and_no_false_positive_for_prose() -> None:
    extractor = LayoutExtractor()

    # 3 aligned multi-column rows separated by wide horizontal whitespace gaps
    table_block = LayoutBlock(
        block_id="p1_b0",
        page_number=1,
        text="Widget A   2   50.00\nWidget B   1   25.00\nWidget C   3   75.00",
        bbox=BoundingBox(0.05, 0.20, 0.90, 0.40),
        lines=[
            LayoutLine(
                text="Widget A 2 50.00",
                bbox=BoundingBox(0.05, 0.20, 0.90, 0.23),
                words=[
                    LayoutWord("Widget", BoundingBox(0.05, 0.20, 0.12, 0.23)),
                    LayoutWord("A", BoundingBox(0.13, 0.20, 0.15, 0.23)),
                    LayoutWord("2", BoundingBox(0.45, 0.20, 0.47, 0.23)),
                    LayoutWord("50.00", BoundingBox(0.80, 0.20, 0.88, 0.23)),
                ],
            ),
            LayoutLine(
                text="Widget B 1 25.00",
                bbox=BoundingBox(0.05, 0.25, 0.90, 0.28),
                words=[
                    LayoutWord("Widget", BoundingBox(0.05, 0.25, 0.12, 0.28)),
                    LayoutWord("B", BoundingBox(0.13, 0.25, 0.15, 0.28)),
                    LayoutWord("1", BoundingBox(0.45, 0.25, 0.47, 0.28)),
                    LayoutWord("25.00", BoundingBox(0.80, 0.25, 0.88, 0.28)),
                ],
            ),
            LayoutLine(
                text="Widget C 3 75.00",
                bbox=BoundingBox(0.05, 0.30, 0.90, 0.33),
                words=[
                    LayoutWord("Widget", BoundingBox(0.05, 0.30, 0.12, 0.33)),
                    LayoutWord("C", BoundingBox(0.13, 0.30, 0.15, 0.33)),
                    LayoutWord("3", BoundingBox(0.45, 0.30, 0.47, 0.33)),
                    LayoutWord("75.00", BoundingBox(0.80, 0.30, 0.88, 0.33)),
                ],
            ),
        ],
    )

    tables = extractor.detect_tables([table_block], page_number=1)
    assert len(tables) == 1
    tbl = tables[0]
    assert tbl.column_count == 3
    assert len(tbl.rows) == 3
    assert [c.text for c in tbl.rows[0].cells] == ["Widget A", "2", "50.00"]
    assert [c.text for c in tbl.rows[1].cells] == ["Widget B", "1", "25.00"]

    # Normal aligned prose paragraph with tight word gaps must NOT be detected as a table
    prose_block = LayoutBlock(
        block_id="p1_b1",
        page_number=1,
        text="This agreement is entered\nbetween the two parties.",
        bbox=BoundingBox(0.05, 0.50, 0.55, 0.60),
        lines=[
            LayoutLine(
                text="This agreement is entered",
                bbox=BoundingBox(0.05, 0.50, 0.55, 0.53),
                words=[
                    LayoutWord("This", BoundingBox(0.05, 0.50, 0.10, 0.53)),
                    LayoutWord("agreement", BoundingBox(0.11, 0.50, 0.22, 0.53)),
                    LayoutWord("is", BoundingBox(0.23, 0.50, 0.26, 0.53)),
                    LayoutWord("entered", BoundingBox(0.27, 0.50, 0.36, 0.53)),
                ],
            ),
            LayoutLine(
                text="between the two parties.",
                bbox=BoundingBox(0.05, 0.55, 0.55, 0.58),
                words=[
                    LayoutWord("between", BoundingBox(0.05, 0.55, 0.14, 0.58)),
                    LayoutWord("the", BoundingBox(0.15, 0.55, 0.19, 0.58)),
                    LayoutWord("two", BoundingBox(0.20, 0.55, 0.24, 0.58)),
                    LayoutWord("parties.", BoundingBox(0.25, 0.55, 0.34, 0.58)),
                ],
            ),
        ],
    )
    assert extractor.detect_tables([prose_block], page_number=1) == []


def test_invalid_pdf_handling(tmp_path: Path) -> None:
    bad_pdf = tmp_path / "corrupt.pdf"
    bad_pdf.write_bytes(b"NOT_A_VALID_PDF_STREAM")

    with pytest.raises(LayoutExtractionError) as exc_info:
        layout_extractor.extract_layout(bad_pdf, mime_type="application/pdf")
    assert exc_info.value.error_code == "INVALID_PDF"

    # Safe mode returns None cleanly without crashing
    assert layout_extractor.extract_layout(bad_pdf, mime_type="application/pdf", safe=True) is None


def test_missing_file_handling(tmp_path: Path) -> None:
    missing = tmp_path / "does_not_exist.pdf"

    with pytest.raises(LayoutExtractionError) as exc_info:
        layout_extractor.extract_layout(missing)
    assert exc_info.value.error_code == "FILE_NOT_FOUND"

    assert layout_extractor.extract_layout(missing, safe=True) is None


def test_unsupported_image_and_file_handling(tmp_path: Path) -> None:
    txt_file = tmp_path / "notes.txt"
    txt_file.write_text("plain text document", encoding="utf-8")

    with pytest.raises(LayoutExtractionError) as txt_exc:
        layout_extractor.extract_layout(txt_file)
    assert txt_exc.value.error_code == "UNSUPPORTED_FILE_FORMAT"

    gif_file = tmp_path / "anim.gif"
    img = Image.new("RGB", (50, 50), color=(255, 255, 255))
    img.save(str(gif_file), format="GIF")
    with pytest.raises(LayoutExtractionError) as gif_exc:
        layout_extractor.extract_from_image(gif_file)
    assert gif_exc.value.error_code == "UNSUPPORTED_IMAGE_FORMAT"

    bad_png = tmp_path / "broken.png"
    bad_png.write_bytes(b"\x89PNG\r\n\x1a\nCORRUPT")
    with pytest.raises(LayoutExtractionError) as png_exc:
        layout_extractor.extract_layout(bad_png, mime_type="image/png")
    assert png_exc.value.error_code == "UNSUPPORTED_IMAGE_FORMAT"
    assert layout_extractor.extract_layout(bad_png, mime_type="image/png", safe=True) is None


def test_graceful_ocr_failure_and_unavailable_tesseract(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    img_path = _create_png(tmp_path / "scan.png", size=(640, 480))

    # 1. Tesseract unavailable
    monkeypatch.setattr(ocr_extractor, "is_available", lambda: False)
    doc_unavail = layout_extractor.extract_from_image(img_path)
    assert doc_unavail.extraction_method == "ocr_unavailable"
    assert doc_unavail.total_pages == 1
    assert doc_unavail.pages[0].width == 640.0
    assert doc_unavail.pages[0].height == 480.0
    assert doc_unavail.pages[0].blocks == []
    assert doc_unavail.metadata["ocr_available"] is False

    # 2. Tesseract raises runtime error during image_to_data
    monkeypatch.setattr(ocr_extractor, "is_available", lambda: True)

    def _boom(*args, **kwargs):
        raise RuntimeError("Simulated Tesseract subprocess crash")

    monkeypatch.setattr(pytesseract, "image_to_data", _boom)
    doc_failed = layout_extractor.extract_from_image(img_path)
    assert doc_failed.extraction_method == "ocr_failed"
    assert doc_failed.total_pages == 1
    assert doc_failed.pages[0].blocks == []
    assert "Simulated Tesseract subprocess crash" in doc_failed.metadata["error"]


def test_existing_interfaces_and_optional_service_hook_compatibility() -> None:
    # Existing PDF & OCR interfaces unchanged
    assert list(inspect.signature(pdf_extractor.extract_native_text).parameters.keys()) == ["file_path"]
    assert list(inspect.signature(pdf_extractor.render_pdf_pages_to_images).parameters.keys()) == [
        "file_path",
        "scale",
    ]
    assert list(inspect.signature(ocr_extractor.is_available).parameters.keys()) == []
    assert list(inspect.signature(ocr_extractor.extract_text_from_image).parameters.keys()) == [
        "image_or_path"
    ]
    assert list(inspect.signature(ocr_extractor.extract_text_from_images).parameters.keys()) == [
        "images"
    ]

    # StructuredExtractorService backward-compatible signature and AI default state unchanged
    assert get_settings().AI_EXTRACTION_ENABLED is False
    sig = inspect.signature(structured_extractor.extract_fields)
    params = list(sig.parameters.values())
    assert [p.name for p in params[:4]] == ["db", "document_id", "user_id", "category"]
    assert all(p.default is None for p in params[3:])

    # Optional layout hook disabled by default and missing-file safe
    synthetic_doc = Document(
        user_id=1,
        filename="synthetic.pdf",
        stored_filename="nonexistent_synthetic_file.pdf",
        file_path="storage/uploads/nonexistent_synthetic_file.pdf",
        file_size=123,
        mime_type="application/pdf",
    )
    assert structured_extractor.extract_optional_layout(synthetic_doc) is None
    assert structured_extractor.extract_optional_layout(synthetic_doc, enabled=True) is None

