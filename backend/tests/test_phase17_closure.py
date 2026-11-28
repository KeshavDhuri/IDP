"""
Phase 17.11 Security & Concurrency Closure Regression Tests:
- Transactional InnoDB lease fencing across extraction, classification, search index & workflow
- Active-job 409 conflicts across manual processing, field edits/approvals & workflow updates
- Cooperative mid-pipeline cancellation preserving valid intermediate checkpoints
- Filename PII redaction in exports, Identity document_number search exclusion, stale index updates
- Report CSV formula neutralization, illegal Excel char stripping / 32767 cap, EXPORT_MAX_BYTES guard
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
import io
import json
import uuid

import fitz
from fastapi.testclient import TestClient
from openpyxl import load_workbook
import pytest
from sqlalchemy import text

from app.core.config import get_settings
from app.core.security import create_access_token, get_password_hash
from app.database.session import SessionLocal
from app.exporters.base import (
    CanonicalDocumentExport,
    CanonicalFieldExport,
    EXCEL_MAX_CELL_CHARS,
    ExportOptionsSummary,
    ExportPackage,
)
from app.exporters.excel_exporter import excel_exporter
from app.models.classification import DocumentClassification
from app.models.document import Document
from app.models.export import ExportHistory
from app.models.extraction import DocumentExtraction, ExtractedField
from app.models.job import ProcessingJob
from app.models.search import DocumentSearchIndex
from app.models.user import User
from app.models.workflow import DocumentWorkflow
from app.services.classification_service import classification_service
from app.services.data_export_service import data_export_service
from app.services.document_processor import document_processor
from app.services.document_search_service import document_search_service
from app.services.job_service import JobStatus, job_service, utcnow_naive
from app.services.processing_pipeline import StaleWorkerLeaseError, processing_pipeline
from app.services.review_service import review_service
from app.services.storage import storage_service
from app.services.workflow_service import workflow_service
from app.main import app


client = TestClient(app)


def _make_sample_pdf_bytes(
    text_body: str = (
        "Invoice Number: INV-777\n"
        "Vendor: Acme Hardening Corporation Limited\n"
        "Subtotal: $100.00\n"
        "Total Amount Due: $100.00\n"
    ),
) -> bytes:
    doc = fitz.open()
    page = doc.new_page()
    page.insert_text((72, 72), text_body)
    data = doc.tobytes()
    doc.close()
    return data


def test_transactional_lease_fencing_blocks_superseded_worker_across_all_tables(tmp_path, monkeypatch):
    monkeypatch.setattr(storage_service, "storage_dir", tmp_path)
    db_a = SessionLocal()
    db_b = SessionLocal()
    user_id = None
    try:
        u = User(
            email=f"fence_{uuid.uuid4().hex[:8]}@example.com",
            hashed_password=get_password_hash("StrongPassword123!"),
            full_name="Fence User",
            is_active=True,
        )
        db_a.add(u)
        db_a.commit()
        db_a.refresh(u)
        user_id = u.id

        pdf_bytes = _make_sample_pdf_bytes()
        stored_name = f"fence_{uuid.uuid4().hex[:8]}.pdf"
        (tmp_path / stored_name).write_bytes(pdf_bytes)

        doc = Document(
            user_id=user_id,
            filename="fence_invoice.pdf",
            stored_filename=stored_name,
            file_path=f"storage/uploads/{stored_name}",
            file_size=len(pdf_bytes),
            mime_type="application/pdf",
            status="uploaded",
            document_type="unknown",
        )
        db_a.add(doc)
        db_a.commit()
        db_a.refresh(doc)

        job = job_service.create_job(db=db_a, document_id=doc.id, user_id=user_id)
        claimed = job_service.claim_next_job(db=db_a, worker_id="worker-A")
        assert claimed is not None

        # Session B simulates worker-B taking ownership after lease expiration/recovery
        db_b.query(ProcessingJob).filter(ProcessingJob.id == job.id).update(
            {
                ProcessingJob.worker_id: "worker-B",
                ProcessingJob.lease_expires_at: utcnow_naive() + timedelta(seconds=120),
            },
            synchronize_session=False,
        )
        db_b.commit()

        # Worker A tries to process document (text + search index) under transactional fence -> MUST fail & rollback
        with pytest.raises(StaleWorkerLeaseError):
            document_processor.process_document(
                db=db_a,
                document_id=doc.id,
                user_id=user_id,
                lease_check=lambda: processing_pipeline._assert_lease_only(db_a, job.id, "worker-A"),
            )

        db_b.rollback()
        db_b.expire_all()
        fresh_doc = db_b.query(Document).filter(Document.id == doc.id).first()
        assert fresh_doc.status == "uploaded"
        assert db_b.query(DocumentExtraction).filter(DocumentExtraction.document_id == doc.id).first() is None
        assert db_b.query(DocumentClassification).filter(DocumentClassification.document_id == doc.id).first() is None
        assert db_b.query(DocumentSearchIndex).filter(DocumentSearchIndex.document_id == doc.id).first() is None
        assert db_b.query(DocumentWorkflow).filter(DocumentWorkflow.document_id == doc.id).first() is None
    finally:
        db_a.rollback()
        db_b.rollback()
        if user_id is not None:
            db_a.execute(text("DELETE FROM users WHERE id = :uid"), {"uid": user_id})
            db_a.commit()
        db_a.close()
        db_b.close()


def test_concurrency_conflicts_and_mid_pipeline_cancellation(tmp_path, monkeypatch):
    monkeypatch.setattr(storage_service, "storage_dir", tmp_path)
    db = SessionLocal()
    user_id = None
    try:
        email = f"conc_{uuid.uuid4().hex[:8]}@example.com"
        u = User(
            email=email,
            hashed_password=get_password_hash("StrongPassword123!"),
            full_name="Concurrency User",
            is_active=True,
        )
        db.add(u)
        db.commit()
        db.refresh(u)
        user_id = u.id
        headers = {"Authorization": f"Bearer {create_access_token(str(user_id))}"}

        pdf_bytes = _make_sample_pdf_bytes()
        stored_name = f"conc_{uuid.uuid4().hex[:8]}.pdf"
        (tmp_path / stored_name).write_bytes(pdf_bytes)

        doc = Document(
            user_id=user_id,
            filename="conc_invoice.pdf",
            stored_filename=stored_name,
            file_path=f"storage/uploads/{stored_name}",
            file_size=len(pdf_bytes),
            mime_type="application/pdf",
            status="completed",
            document_type="invoice",
        )
        db.add(doc)
        db.commit()
        db.refresh(doc)

        ext = DocumentExtraction(
            document_id=doc.id,
            raw_text="Invoice INV-777\nSubtotal: $100.00\nTotal: $100.00",
            extraction_method="pymupdf",
            processing_time_ms=1.0,
        )
        db.add(ext)
        db.commit()
        db.refresh(ext)
        ef = ExtractedField(
            extraction_id=ext.id,
            field_name="invoice_number",
            field_type="scalar",
            field_value="INV-777",
            confidence_score=0.95,
            is_validated=True,
            is_edited=False,
            extraction_method="rule_based",
            is_sensitive=False,
        )
        db.add(ef)
        db.commit()
        db.refresh(ef)

        # Submit active background job -> manual endpoints & review mutations MUST reject 409
        job = job_service.create_job(db=db, document_id=doc.id, user_id=user_id)
        db.commit()

        assert client.post(f"/api/v1/documents/{doc.id}/process", headers=headers).status_code == 409
        assert client.post(f"/api/v1/documents/{doc.id}/extract", headers=headers).status_code == 409
        assert client.post(f"/api/v1/documents/{doc.id}/classify", headers=headers).status_code == 409
        assert client.patch(
            f"/api/v1/documents/{doc.id}/fields/{ef.id}",
            json={"field_value": "INV-888"},
            headers=headers,
        ).status_code == 409
        assert client.post(
            f"/api/v1/documents/{doc.id}/fields/{ef.id}/approve",
            headers=headers,
        ).status_code == 409
        assert client.patch(
            f"/api/v1/documents/{doc.id}/classification",
            json={"document_type": "receipt"},
            headers=headers,
        ).status_code == 409
        assert client.post(f"/api/v1/documents/{doc.id}/workflow/execute", headers=headers).status_code == 409
        assert client.patch(
            f"/api/v1/documents/{doc.id}/workflow",
            json={"workflow_status": "approved"},
            headers=headers,
        ).status_code == 409

        # Simulate mid-pipeline cancellation right after claiming: preserves existing extraction checkpoint cleanly
        claimed = job_service.claim_next_job(db=db, worker_id="worker-cancel-test")
        assert claimed is not None
        job_service.cancel_job(db=db, job_id=claimed.id, user_id=user_id)
        final_job = processing_pipeline.execute_job(db=db, job_id=claimed.id, worker_id="worker-cancel-test")
        assert final_job.status == JobStatus.CANCELLED.value

        # Checkpoint extraction stays intact; now manual review & search sync work cleanly!
        r_upd = client.patch(
            f"/api/v1/documents/{doc.id}/fields/{ef.id}",
            json={"field_value": "INV-999-UNIQUE"},
            headers=headers,
        )
        assert r_upd.status_code == 200
        db.commit()
        db.expire_all()
        search_after_edit = document_search_service.search_documents(
            db=db,
            user_id=user_id,
            search="INV-999-UNIQUE",
        )
        assert search_after_edit["total"] == 1
    finally:
        db.rollback()
        if user_id is not None:
            db.execute(text("DELETE FROM users WHERE id = :uid"), {"uid": user_id})
            db.commit()
        db.close()


def test_privacy_report_formula_sanitization_excel_limits_and_export_byte_cap(monkeypatch):
    db = SessionLocal()
    user_id = None
    try:
        u = User(
            email=f"expsec_{uuid.uuid4().hex[:8]}@example.com",
            hashed_password=get_password_hash("StrongPassword123!"),
            full_name="Export Hardening",
            is_active=True,
        )
        db.add(u)
        db.commit()
        db.refresh(u)
        user_id = u.id
        headers = {"Authorization": f"Bearer {create_access_token(str(user_id))}"}

        # 1. Sensitive filename + CSV formula trigger report check + identity document_number non-inference
        doc = Document(
            user_id=user_id,
            filename="=cmd|'/C calc'!A0_SSN_123-45-6789.pdf",
            stored_filename=f"exp_{uuid.uuid4().hex[:8]}.pdf",
            file_path="storage/uploads/exp.pdf",
            file_size=500,
            mime_type="application/pdf",
            status="completed",
            document_type="identity_document",
        )
        db.add(doc)
        db.commit()
        db.refresh(doc)

        ext = DocumentExtraction(
            document_id=doc.id,
            raw_text="Passport No: AB9876543\nSSN: 123-45-6789",
            extraction_method="pymupdf",
            processing_time_ms=1.0,
        )
        db.add(ext)
        db.commit()
        db.refresh(ext)
        db.add(
            ExtractedField(
                extraction_id=ext.id,
                field_name="document_number",
                field_type="scalar",
                field_value="*****6543",
                original_value="AB9876543",
                confidence_score=0.95,
                is_validated=True,
                is_edited=False,
                extraction_method="rule_based",
                is_sensitive=False,  # Deliberately unset flag to test identity_document guard
            )
        )
        db.commit()
        document_search_service.sync_document_index(db, doc.id, commit=True)

        # Sensitive doc number must NEVER be searchable even with is_sensitive=False on identity_document
        assert document_search_service.search_documents(db=db, user_id=user_id, search="AB9876543")["total"] == 0
        assert document_search_service.search_documents(db=db, user_id=user_id, search="123-45-6789")["total"] == 0

        # Analytics report CSV must neutralize formula-starting filenames (`'=...`)
        rep = client.get("/api/v1/reports/export?format=csv&report_type=inventory", headers=headers)
        assert rep.status_code == 200
        assert "'=cmd" in rep.text

        # Export endpoint scrubs raw SSN from Content-Disposition & JSON payload metadata
        exp_json = client.get(f"/api/v1/documents/{doc.id}/export?format=json", headers=headers)
        assert exp_json.status_code == 200
        assert "123-45-6789" not in exp_json.headers.get("Content-Disposition", "")
        assert "123-45-6789" not in exp_json.text

        # EXPORT_MAX_BYTES enforcement blocks oversized export cleanly (422)
        cfg = get_settings()
        monkeypatch.setattr(cfg, "EXPORT_MAX_BYTES", 200)
        too_big = client.get(f"/api/v1/documents/{doc.id}/export?format=json", headers=headers)
        assert too_big.status_code == 422
        assert too_big.json()["error"]["details"]["error_code"] == "EXPORT_BYTE_LIMIT_EXCEEDED"

        # Excel exporter handles illegal XML chars (\x00, \x07, \x1f) and >32767 chars cleanly
        evil_text = "=SUM(A1)\x00\x07\x1f" + ("Z" * (EXCEL_MAX_CELL_CHARS + 200))
        pkg = ExportPackage(
            export_id=9,
            schema_version="1.0.0",
            exported_at=datetime.now(timezone.utc),
            export_format="xlsx",
            export_scope="single",
            requested_documents=1,
            options=ExportOptionsSummary(),
            documents=[
                CanonicalDocumentExport(
                    document_id=doc.id,
                    original_filename="test.pdf",
                    display_name=None,
                    effective_name="test.pdf",
                    document_type="invoice",
                    predicted_document_type="invoice",
                    classification_confidence=0.95,
                    is_classification_reviewed=False,
                    classification_needs_review=False,
                    status="completed",
                    is_archived=False,
                    archived_at=None,
                    created_at=datetime.now(timezone.utc),
                    updated_at=datetime.now(timezone.utc),
                    extraction_method="rule_based",
                    workflow_status="completed",
                    assigned_queue="finance",
                    is_workflow_manually_reviewed=True,
                    is_fully_human_approved=True,
                    review_required_after_reprocess=False,
                    fields=[
                        CanonicalFieldExport(
                            field_name="vendor_name",
                            field_type="scalar",
                            value_type="string",
                            value=evil_text,
                        )
                    ],
                )
            ],
        )
        xlsx_bytes = excel_exporter.export_bytes(pkg)
        wb = load_workbook(io.BytesIO(xlsx_bytes))
        ws = wb["Invoice Details"]
        row_cells = [str(c.value) for c in ws[2] if c.value is not None]
        matching = [v for v in row_cells if "'=SUM(A1)" in v]
        assert len(matching) == 1
        cell_val = matching[0]
        assert cell_val.startswith("'=")
        assert "\x00" not in cell_val and "\x07" not in cell_val and "\x1f" not in cell_val
        assert len(cell_val) <= EXCEL_MAX_CELL_CHARS
    finally:
        db.rollback()
        if user_id is not None:
            db.execute(text("DELETE FROM users WHERE id = :uid"), {"uid": user_id})
            db.commit()
        db.close()
