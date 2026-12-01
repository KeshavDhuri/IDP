"""
Phase 16 Automated Tests — Export Formats (CSV, JSON, Excel .xlsx),
Unicode/Multiline Escaping, Typed Cells, Nested Relationships, and Empty Exports.
"""
import csv
import io
import json
from typing import Generator, Optional
import uuid

from openpyxl import load_workbook
import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core.security import create_access_token, get_password_hash
from app.database.session import SessionLocal
from app.models.classification import DocumentClassification
from app.models.document import Document
from app.models.export import ExportHistory
from app.models.extraction import DocumentExtraction, ExtractedField
from app.models.user import User
from app.models.workflow import DocumentWorkflow
from app.main import app

client = TestClient(app)


@pytest.fixture(scope="function")
def db() -> Generator[Session, None, None]:
    session = SessionLocal()
    try:
        yield session
    finally:
        session.rollback()
        session.close()


@pytest.fixture(scope="function")
def test_user(db: Session) -> Generator[User, None, None]:
    user = User(
        email=f"p16_fmt_{uuid.uuid4().hex[:8]}@example.com",
        hashed_password=get_password_hash("StrongExportFmt123!"),
        full_name="Phase 16 Format User",
        is_active=True,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    yield user

    db.rollback()
    db.query(ExportHistory).filter(ExportHistory.user_id == user.id).delete(synchronize_session=False)
    doc_ids = [d.id for d in db.query(Document.id).filter(Document.user_id == user.id).all()]
    if doc_ids:
        db.query(DocumentWorkflow).filter(DocumentWorkflow.document_id.in_(doc_ids)).delete(synchronize_session=False)
        db.query(DocumentClassification).filter(DocumentClassification.document_id.in_(doc_ids)).delete(synchronize_session=False)
        db.query(ExtractedField).filter(
            ExtractedField.extraction_id.in_(
                db.query(DocumentExtraction.id).filter(DocumentExtraction.document_id.in_(doc_ids))
            )
        ).delete(synchronize_session=False)
        db.query(DocumentExtraction).filter(DocumentExtraction.document_id.in_(doc_ids)).delete(synchronize_session=False)
        db.query(Document).filter(Document.id.in_(doc_ids)).delete(synchronize_session=False)
    db.query(User).filter(User.id == user.id).delete(synchronize_session=False)
    db.commit()


def _auth(user: User) -> dict:
    return {"Authorization": f"Bearer {create_access_token(subject=str(user.id))}"}


def _seed_invoice_doc(db: Session, user: User) -> Document:
    stored = f"{uuid.uuid4().hex}.pdf"
    doc = Document(
        user_id=user.id,
        filename="vendor_invoice_unicode.pdf",
        display_name='Acme "Global", Corp — Invoice',
        stored_filename=stored,
        file_path=f"storage/uploads/{stored}",
        file_size=2048,
        mime_type="application/pdf",
        status="completed",
        document_type="invoice",
        classification_confidence=0.94,
    )
    db.add(doc)
    db.commit()
    db.refresh(doc)

    db.add(
        DocumentClassification(
            document_id=doc.id,
            document_type="invoice",
            predicted_document_type="invoice",
            confidence_score=0.94,
            matched_keywords=["invoice", "total"],
            needs_review=False,
            is_manually_reviewed=True,
        )
    )
    db.add(
        DocumentWorkflow(
            document_id=doc.id,
            user_id=user.id,
            workflow_status="approved",
            assigned_queue="Finance Auto-Pay",
            routing_reason="Verified invoice",
            is_manually_reviewed=True,
        )
    )
    ext = DocumentExtraction(
        document_id=doc.id,
        raw_text="CONFIDENTIAL RAW OCR TEXT DO NOT EXPORT",
        extraction_method="pymupdf",
        processing_time_ms=15.0,
    )
    db.add(ext)
    db.flush()

    fields = [
        ("invoice_number", "scalar", "INV-2026-042", None, 1),
        ("invoice_date", "scalar", "2026-05-14", None, 1),
        ("vendor_name", "scalar", 'Müller & Sons\nLine 2, "München"', None, 1),
        ("discount", "scalar", "-50.25", None, 1),
        ("total_amount", "scalar", "1250.75", None, 1),
        (
            "line_items",
            "table",
            "2 record(s)",
            [
                {"description": "Cloud Hosting € Plan", "quantity": 2, "unit_price": 500.0, "line_total": 1000.0},
                {"description": "Support Tier", "quantity": 1, "unit_price": 301.0, "line_total": 301.0},
            ],
            2,
        ),
    ]
    for fname, ftype, fval, sval, pg in fields:
        db.add(
            ExtractedField(
                extraction_id=ext.id,
                field_name=fname,
                field_type=ftype,
                field_value=fval,
                structured_value=sval,
                original_value="OLD_RAW_MACHINE_VAL",
                confidence_score=0.96,
                is_validated=True,
                is_edited=False,
                source_page=pg,
                source_snippet="Invoice evidence snippet",
                extraction_method="rule_based_invoice",
                is_sensitive=False,
            )
        )
    db.commit()
    return doc


def test_csv_json_and_excel_formats_preserve_types_unicode_and_nested_rows(
    db: Session, test_user: User
) -> None:
    doc = _seed_invoice_doc(db, test_user)
    headers = _auth(test_user)

    # 1. JSON Export: schema version, native numbers, nested array objects, no raw text
    j_res = client.post(
        "/api/v1/exports",
        headers=headers,
        json={"format": "json", "scope": "single", "document_id": doc.id, "options": {"include_evidence": True}},
    )
    assert j_res.status_code == 200
    assert j_res.headers["content-type"].startswith("application/json")
    j_data = json.loads(j_res.content.decode("utf-8"))
    assert j_data["schema_version"] == "1.0.0"
    assert j_data["summary"]["exported_documents"] == 1
    doc_payload = j_data["documents"][0]
    assert doc_payload["document_id"] == doc.id
    assert doc_payload["structured_data"]["total_amount"] == pytest.approx(1250.75)
    assert doc_payload["structured_data"]["discount"] == pytest.approx(-50.25)
    assert isinstance(doc_payload["structured_data"]["line_items"], list)
    assert len(doc_payload["structured_data"]["line_items"]) == 2
    assert doc_payload["structured_data"]["line_items"][0]["description"] == "Cloud Hosting € Plan"
    assert "CONFIDENTIAL RAW OCR TEXT" not in j_res.text
    assert "OLD_RAW_MACHINE_VAL" not in j_res.text

    # 2. CSV Export: UTF-8, proper comma/quote/multiline escaping, normalized nested records
    c_res = client.post(
        "/api/v1/exports",
        headers=headers,
        json={"format": "csv", "scope": "single", "document_id": doc.id},
    )
    assert c_res.status_code == 200
    assert "text/csv" in c_res.headers["content-type"]
    rows = list(csv.DictReader(io.StringIO(c_res.content.decode("utf-8"))))
    assert len(rows) > 6
    vendor_row = next(r for r in rows if r["field_name"] == "vendor_name")
    assert 'Müller & Sons\nLine 2, "München"' == vendor_row["value"]
    line_item_rows = [r for r in rows if r["field_name"] == "line_items" and r["record_scope"] == "table_row"]
    assert len(line_item_rows) == 8  # 2 rows * 4 dict keys
    assert any(r["record_index"] == "0" and r["sub_key"] == "description" and r["value"] == "Cloud Hosting € Plan" for r in line_item_rows)

    # 3. Excel (.xlsx) Export: real multi-worksheet workbook verified with openpyxl
    x_res = client.post(
        "/api/v1/exports",
        headers=headers,
        json={"format": "xlsx", "scope": "single", "document_id": doc.id},
    )
    assert x_res.status_code == 200
    assert "spreadsheetml.sheet" in x_res.headers["content-type"]
    wb = load_workbook(io.BytesIO(x_res.content))
    assert "Documents" in wb.sheetnames
    assert "Invoice Details" in wb.sheetnames
    assert "Line Items" in wb.sheetnames
    assert "Field Validation" in wb.sheetnames
    assert "Export Metadata" in wb.sheetnames

    ws_inv = wb["Invoice Details"]
    assert ws_inv.freeze_panes == "A2"
    inv_headers = [ws_inv.cell(1, col).value for col in range(1, ws_inv.max_column + 1)]
    total_col = inv_headers.index("total_amount") + 1
    discount_col = inv_headers.index("discount") + 1
    date_col = inv_headers.index("invoice_date") + 1
    assert ws_inv.cell(2, total_col).value == pytest.approx(1250.75)
    assert ws_inv.cell(2, discount_col).value == pytest.approx(-50.25)
    assert ws_inv.cell(2, date_col).value is not None

    ws_items = wb["Line Items"]
    assert ws_items.max_row == 3  # 1 header + 2 line items
    assert ws_items.cell(2, 1).value == doc.id
    assert ws_items.cell(2, 3).value == 0  # record_index


def test_empty_exports_produce_valid_csv_json_and_xlsx_artifacts(test_user: User) -> None:
    headers = _auth(test_user)
    for fmt in ("csv", "json", "xlsx"):
        res = client.post(
            "/api/v1/exports",
            headers=headers,
            json={"format": fmt, "scope": "filtered", "filters": {"document_type": "legal"}},
        )
        assert res.status_code == 200
        assert res.headers["x-export-document-count"] == "0"
        if fmt == "json":
            parsed = json.loads(res.content.decode("utf-8"))
            assert parsed["summary"]["exported_documents"] == 0
            assert parsed["documents"] == []
        elif fmt == "csv":
            csv_rows = list(csv.reader(io.StringIO(res.content.decode("utf-8"))))
            assert len(csv_rows) == 1  # headers only
        else:
            wb = load_workbook(io.BytesIO(res.content))
            assert "Documents" in wb.sheetnames and wb["Documents"].max_row == 1


def test_excel_truncation_emits_explicit_warning_and_metadata_notice(test_user: User) -> None:
    headers = _auth(test_user)
    db = SessionLocal()
    try:
        doc = Document(
            user_id=test_user.id,
            filename="long_cell_notice.pdf",
            stored_filename=f"long_{uuid.uuid4().hex[:8]}.pdf",
            file_path="long_cell_notice.pdf",
            file_size=500,
            mime_type="application/pdf",
            status="completed",
            document_type="unknown",
        )
        db.add(doc)
        db.flush()
        db.add(DocumentWorkflow(document_id=doc.id, user_id=test_user.id, workflow_status="processed", assigned_queue="general"))
        ext = DocumentExtraction(document_id=doc.id, raw_text="Long body", extraction_method="pymupdf_native")
        db.add(ext)
        db.flush()
        db.add(
            ExtractedField(
                extraction_id=ext.id,
                field_name="notes",
                field_type="scalar",
                field_value="X" * 33500,
                confidence_score=0.95,
                is_validated=True,
                extraction_method="rule_based",
            )
        )
        db.commit()

        res = client.post(
            "/api/v1/exports",
            headers=headers,
            json={"format": "xlsx", "scope": "selected", "document_ids": [doc.id]},
        )
        assert res.status_code == 200
        assert int(res.headers.get("X-Export-Warning-Count", "0")) >= 1
        wb = load_workbook(io.BytesIO(res.content), data_only=False)
        meta_ws = wb["Export Metadata"]
        warnings = [str(row[1]) for row in meta_ws.iter_rows(min_row=2, values_only=True) if str(row[0]).startswith("warning_")]
        assert any("32,767" in w for w in warnings), f"Expected 32,767 truncation notice in warnings={warnings}"
    finally:
        db.close()
