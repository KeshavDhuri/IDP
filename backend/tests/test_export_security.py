"""
Phase 16 Automated Tests — Export Security, Tenant Isolation, Sensitive Field Masking,
Evidence Sanitization, and CSV/Excel Formula-Injection Prevention.
"""
import csv
import io
import json
from typing import Generator
import uuid

from openpyxl import load_workbook
import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core.security import create_access_token, get_password_hash
from app.database.session import SessionLocal
from app.main import app
from app.models.document import Document
from app.models.export import ExportHistory
from app.models.extraction import DocumentExtraction, ExtractedField
from app.models.user import User

client = TestClient(app)


@pytest.fixture(scope="function")
def db() -> Generator[Session, None, None]:
    session = SessionLocal()
    try:
        yield session
    finally:
        session.rollback()
        session.close()


def _cleanup_user(db: Session, user_id: int) -> None:
    db.rollback()
    db.query(ExportHistory).filter(ExportHistory.user_id == user_id).delete(synchronize_session=False)
    doc_ids = [d.id for d in db.query(Document.id).filter(Document.user_id == user_id).all()]
    if doc_ids:
        db.query(ExtractedField).filter(
            ExtractedField.extraction_id.in_(
                db.query(DocumentExtraction.id).filter(DocumentExtraction.document_id.in_(doc_ids))
            )
        ).delete(synchronize_session=False)
        db.query(DocumentExtraction).filter(DocumentExtraction.document_id.in_(doc_ids)).delete(synchronize_session=False)
        db.query(Document).filter(Document.id.in_(doc_ids)).delete(synchronize_session=False)
    db.query(User).filter(User.id == user_id).delete(synchronize_session=False)
    db.commit()


@pytest.fixture(scope="function")
def test_user(db: Session) -> Generator[User, None, None]:
    user = User(
        email=f"p16_sec_{uuid.uuid4().hex[:8]}@example.com",
        hashed_password=get_password_hash("StrongExportSec123!"),
        full_name="Phase 16 Sec User",
        is_active=True,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    yield user
    _cleanup_user(db, user.id)


@pytest.fixture(scope="function")
def other_user(db: Session) -> Generator[User, None, None]:
    user = User(
        email=f"p16_sec_other_{uuid.uuid4().hex[:8]}@example.com",
        hashed_password=get_password_hash("StrongExportOther123!"),
        full_name="Phase 16 Sec Other",
        is_active=True,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    yield user
    _cleanup_user(db, user.id)


def _auth(user: User) -> dict:
    return {"Authorization": f"Bearer {create_access_token(subject=str(user.id))}"}


def test_export_authentication_tenant_isolation_masking_and_formula_injection_protection(
    db: Session, test_user: User, other_user: User
) -> None:
    # Seed owned malicious/sensitive document + foreign tenant document
    doc = Document(
        user_id=test_user.id,
        filename="=CMD|' /C calc'!A0.pdf",
        display_name="+2+5*cmd",
        stored_filename=f"{uuid.uuid4().hex}.pdf",
        file_path="storage/uploads/secret_internal.pdf",
        file_size=1024,
        mime_type="application/pdf",
        status="completed",
        document_type="bank_statement",
        classification_confidence=0.91,
    )
    other_doc = Document(
        user_id=other_user.id,
        filename="other_private_doc.pdf",
        stored_filename=f"{uuid.uuid4().hex}.pdf",
        file_path="storage/uploads/other_private.pdf",
        file_size=500,
        mime_type="application/pdf",
        status="completed",
        document_type="invoice",
    )
    db.add_all([doc, other_doc])
    db.commit()
    db.refresh(doc)
    db.refresh(other_doc)

    ext = DocumentExtraction(
        document_id=doc.id,
        raw_text="INTERNAL_RAW_OCR_MUST_NOT_LEAK Passport No: P9988776 Account Number: 998877661234",
        extraction_method="pymupdf",
    )
    db.add(ext)
    db.flush()

    db.add_all(
        [
            ExtractedField(
                extraction_id=ext.id,
                field_name="account_number",
                field_type="scalar",
                field_value="998877661234",  # even if unmasked in DB row, exporter MUST mask!
                original_value="998877661234",
                is_validated=True,
                is_sensitive=True,
                source_snippet="Account Number: 998877661234",
            ),
            ExtractedField(
                extraction_id=ext.id,
                field_name="bank_name",
                field_type="scalar",
                field_value="@SUM(1+1)",
                original_value="ORIG",
                is_validated=True,
                source_snippet="=HYPERLINK(\"http://evil.example\") Bank SSN: 123-45-6789",
            ),
            ExtractedField(
                extraction_id=ext.id,
                field_name="closing_balance",
                field_type="scalar",
                field_value="-125.75",
                is_validated=True,
            ),
            ExtractedField(
                extraction_id=ext.id,
                field_name="transactions",
                field_type="table",
                field_value="1 record(s)",
                structured_value=[
                    {
                        "description": "-1+1+cmd",
                        "reference": "\t=1+2",
                        "debit_amount": 50.0,
                        "account_number": "445566778899",
                    }
                ],
                is_validated=True,
            ),
        ]
    )
    db.commit()

    headers = _auth(test_user)
    other_headers = _auth(other_user)

    # 1. Unauthenticated requests rejected
    assert client.post("/api/v1/exports", json={"format": "json", "scope": "single", "document_id": doc.id}).status_code == 401
    assert client.get("/api/v1/exports/history").status_code == 401
    assert client.get("/api/v1/exports/capabilities").status_code == 401
    assert client.get(f"/api/v1/documents/{doc.id}/export").status_code == 401

    # 2. Cross-tenant export access returns 404 (zero tenant disclosure)
    assert client.post("/api/v1/exports", headers=other_headers, json={"format": "json", "scope": "single", "document_id": doc.id}).status_code == 404
    assert client.get(f"/api/v1/documents/{doc.id}/export", headers=other_headers).status_code == 404

    # 3. Mixed-ownership selected export keeps owned doc and returns generic NOT_FOUND notice
    mix_res = client.post(
        "/api/v1/exports",
        headers=headers,
        json={"format": "json", "scope": "selected", "document_ids": [doc.id, other_doc.id], "options": {"include_evidence": True}},
    )
    assert mix_res.status_code == 200
    assert "998877661234" not in mix_res.text
    assert "445566778899" not in mix_res.text
    assert "123-45-6789" not in mix_res.text
    assert "INTERNAL_RAW_OCR_MUST_NOT_LEAK" not in mix_res.text
    mix_json = json.loads(mix_res.content.decode("utf-8"))
    assert mix_json["omitted_documents"][0]["reason"] == "Document not found or inaccessible."
    assert mix_json["documents"][0]["structured_data"]["account_number"].endswith("1234")
    assert mix_json["documents"][0]["structured_data"]["account_number"].startswith("*")
    assert mix_json["documents"][0]["structured_data"]["transactions"][0]["account_number"].startswith("*")

    # Other user's history contains ONLY their own blocked attempts, NEVER test_user's completed export
    other_hist = client.get("/api/v1/exports/history", headers=other_headers).json()
    assert all(h["status"] == "failed" for h in other_hist["history"])
    assert mix_json["export_id"] not in {h["id"] for h in other_hist["history"]}

    # 4. CSV Formula-Injection Protection (while negative closing_balance remains genuine float string)
    csv_res = client.post(
        "/api/v1/exports",
        headers=headers,
        json={"format": "csv", "scope": "single", "document_id": doc.id, "options": {"include_evidence": True}},
    )
    assert csv_res.status_code == 200
    assert "filename=\"idp_doc_" in csv_res.headers["content-disposition"]
    csv_rows = list(csv.DictReader(io.StringIO(csv_res.content.decode("utf-8"))))
    bank_row = next(r for r in csv_rows if r["field_name"] == "bank_name")
    assert bank_row["document_name"].startswith("'+2+5")
    assert bank_row["original_filename"].startswith("'=CMD")
    assert bank_row["value"].startswith("'@SUM")
    assert bank_row["source_snippet"].startswith("'=HYPERLINK")
    tx_desc = next(r for r in csv_rows if r["field_name"] == "transactions" and r["sub_key"] == "description")
    assert tx_desc["value"].startswith("'-1+1")
    bal_row = next(r for r in csv_rows if r["field_name"] == "closing_balance")
    assert bal_row["value"] == "-125.75"

    # 5. Excel Formula-Injection Protection (cells stored safely as text 's', never formulas 'f', while -125.75 stays numeric!)
    xlsx_res = client.post(
        "/api/v1/exports",
        headers=headers,
        json={"format": "xlsx", "scope": "single", "document_id": doc.id, "options": {"include_evidence": True}},
    )
    assert xlsx_res.status_code == 200
    wb = load_workbook(io.BytesIO(xlsx_res.content))
    ws_stmt = wb["Statement Summary"]
    hdrs = [ws_stmt.cell(1, c).value for c in range(1, ws_stmt.max_column + 1)]
    bank_cell = ws_stmt.cell(2, hdrs.index("bank_name") + 1)
    bal_cell = ws_stmt.cell(2, hdrs.index("closing_balance") + 1)
    assert bank_cell.data_type != "f" and str(bank_cell.value).startswith("'@SUM")
    assert bal_cell.value == pytest.approx(-125.75)

    ws_tx = wb["Transactions"]
    tx_hdrs = [ws_tx.cell(1, c).value for c in range(1, ws_tx.max_column + 1)]
    tx_desc_cell = ws_tx.cell(2, tx_hdrs.index("description") + 1)
    tx_ref_cell = ws_tx.cell(2, tx_hdrs.index("reference") + 1)
    assert tx_desc_cell.data_type != "f" and str(tx_desc_cell.value).startswith("'-1+1")
    assert tx_ref_cell.data_type != "f" and str(tx_ref_cell.value).startswith("'\t=1+2")

    # 6. Audit logs contain zero sensitive extracted values
    hist_rows = db.query(ExportHistory).filter(ExportHistory.user_id == test_user.id).all()
    assert len(hist_rows) >= 3
    for hr in hist_rows:
        serialized = json.dumps(hr.options_summary)
        assert "998877661234" not in serialized
