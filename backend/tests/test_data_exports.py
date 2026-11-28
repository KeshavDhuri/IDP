"""
Phase 16 Automated Tests — Export Scopes, Phase 15 Filter Reuse, Quality & Review
Controls, Active-Job Consistency, Resource Limits, Audit History & Backward Compatibility.
"""
import io
import json
from typing import Generator, Optional
import uuid

from openpyxl import load_workbook
import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.security import create_access_token, get_password_hash
from app.database.session import SessionLocal
from app.main import app
from app.models.classification import DocumentClassification
from app.models.document import Document
from app.models.export import ExportHistory
from app.models.extraction import DocumentExtraction, ExtractedField
from app.models.job import ProcessingJob, ProcessingJobStage
from app.models.search import DocumentSearchIndex
from app.models.user import User
from app.models.workflow import DocumentWorkflow
from app.services.document_search_service import document_search_service
from app.services.job_service import active_lock_key_for_document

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
        email=f"p16_exp_{uuid.uuid4().hex[:8]}@example.com",
        hashed_password=get_password_hash("StrongExportPass123!"),
        full_name="Phase 16 Export User",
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
        db.query(DocumentSearchIndex).filter(DocumentSearchIndex.document_id.in_(doc_ids)).delete(synchronize_session=False)
        db.query(ProcessingJobStage).filter(ProcessingJobStage.document_id.in_(doc_ids)).delete(synchronize_session=False)
        db.query(ProcessingJob).filter(ProcessingJob.document_id.in_(doc_ids)).delete(synchronize_session=False)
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


def _seed_doc(
    db: Session,
    user: User,
    *,
    filename: str,
    document_type: str = "invoice",
    is_archived: bool = False,
    wf_status: str = "approved",
    wf_manual: bool = True,
    reprocess_required: bool = False,
    with_active_job: bool = False,
    fields: Optional[list] = None,
) -> Document:
    stored = f"{uuid.uuid4().hex}.pdf"
    doc = Document(
        user_id=user.id,
        filename=filename,
        stored_filename=stored,
        file_path=f"storage/uploads/{stored}",
        file_size=512,
        mime_type="application/pdf",
        status="completed",
        document_type=document_type,
        classification_confidence=0.92,
        is_archived=is_archived,
    )
    db.add(doc)
    db.commit()
    db.refresh(doc)

    db.add(
        DocumentClassification(
            document_id=doc.id,
            document_type=document_type,
            predicted_document_type=document_type,
            confidence_score=0.92,
            matched_keywords=[document_type],
            needs_review=False,
            is_manually_reviewed=wf_manual,
        )
    )
    db.add(
        DocumentWorkflow(
            document_id=doc.id,
            user_id=user.id,
            workflow_status=wf_status,
            assigned_queue="Finance Auto-Pay" if wf_status == "approved" else "Human Review",
            routing_reason="Test",
            is_manually_reviewed=wf_manual,
            workflow_metadata={"review_required_after_reprocess": True} if reprocess_required else {},
        )
    )
    ext = DocumentExtraction(document_id=doc.id, raw_text="Sample text INV-101", extraction_method="pymupdf")
    db.add(ext)
    db.flush()
    for fspec in fields or []:
        db.add(
            ExtractedField(
                extraction_id=ext.id,
                field_name=fspec["name"],
                field_type=fspec.get("type", "scalar"),
                field_value=fspec.get("value"),
                structured_value=fspec.get("structured_value"),
                original_value=fspec.get("original_value", "ORIG_MACHINE"),
                confidence_score=fspec.get("confidence", 0.95),
                is_validated=fspec.get("is_validated", True),
                is_edited=fspec.get("is_edited", False),
                source_snippet=fspec.get("snippet", "Verified snippet"),
                source_page=fspec.get("source_page", 1),
                extraction_method="rule_based",
            )
        )
    if with_active_job:
        db.add(
            ProcessingJob(
                document_id=doc.id,
                user_id=user.id,
                status="running",
                active_lock_key=active_lock_key_for_document(doc.id),
            )
        )
    db.commit()
    document_search_service.sync_document_index(db, doc.id, commit=True)
    return doc


def test_export_scopes_archived_controls_dedup_and_single_endpoint(db: Session, test_user: User) -> None:
    d_inv = _seed_doc(
        db,
        test_user,
        filename="inv_1.pdf",
        document_type="invoice",
        fields=[{"name": "invoice_number", "value": "INV-EDITED-99", "original_value": "INV-OLD-11", "is_edited": True}],
    )
    d_rec = _seed_doc(
        db,
        test_user,
        filename="rec_1.pdf",
        document_type="receipt",
        fields=[{"name": "merchant_name", "value": "Cafe Latte"}],
    )
    d_arch = _seed_doc(
        db,
        test_user,
        filename="arch_inv.pdf",
        document_type="invoice",
        is_archived=True,
        fields=[{"name": "invoice_number", "value": "INV-ARCH"}],
    )
    headers = _auth(test_user)

    # Single convenience endpoint returns human-edited value, not original
    s_res = client.get(f"/api/v1/documents/{d_inv.id}/export?format=json", headers=headers)
    assert s_res.status_code == 200
    s_json = json.loads(s_res.content.decode("utf-8"))
    assert s_json["documents"][0]["structured_data"]["invoice_number"] == "INV-EDITED-99"
    assert "INV-OLD-11" not in s_res.text

    # Single export on archived doc blocked unless include_archived=true
    assert client.get(f"/api/v1/documents/{d_arch.id}/export?format=json", headers=headers).status_code == 409
    assert client.get(f"/api/v1/documents/{d_arch.id}/export?format=json&include_archived=true", headers=headers).status_code == 200

    # Selected scope deduplicates document IDs & reports archived omission explicitly
    sel_res = client.post(
        "/api/v1/exports",
        headers=headers,
        json={"format": "json", "scope": "selected", "document_ids": [d_inv.id, d_inv.id, d_arch.id]},
    )
    assert sel_res.status_code == 200
    sel_json = json.loads(sel_res.content.decode("utf-8"))
    assert sel_json["summary"]["requested_documents"] == 2
    assert sel_json["summary"]["exported_documents"] == 1
    assert sel_json["omitted_documents"][0]["code"] == "ARCHIVED"

    # Filtered scope reuses Phase 15 filters across multiple docs (explicit include_archived works too)
    flt_res = client.post(
        "/api/v1/exports",
        headers=headers,
        json={
            "format": "json",
            "scope": "filtered",
            "filters": {"document_type": "invoice"},
            "options": {"include_archived": True},
        },
    )
    assert flt_res.status_code == 200
    flt_ids = {d["document_id"] for d in json.loads(flt_res.content.decode("utf-8"))["documents"]}
    assert flt_ids == {d_inv.id, d_arch.id}

    # Category scope
    cat_res = client.post(
        "/api/v1/exports",
        headers=headers,
        json={"format": "json", "scope": "category", "category": "receipt"},
    )
    assert [d["document_id"] for d in json.loads(cat_res.content.decode("utf-8"))["documents"]] == [d_rec.id]


def test_review_quality_controls_reprocess_flag_active_jobs_limits_and_history(
    db: Session, test_user: User, monkeypatch: pytest.MonkeyPatch
) -> None:
    d_ok = _seed_doc(
        db,
        test_user,
        filename="approved_clean.pdf",
        wf_status="approved",
        wf_manual=True,
        fields=[
            {"name": "invoice_number", "value": "INV-A", "confidence": 0.98, "is_validated": True},
            {"name": "tax_amount", "value": "15.00", "confidence": 0.45, "is_validated": False},
        ],
    )
    d_reproc = _seed_doc(
        db,
        test_user,
        filename="reprocessed.pdf",
        wf_status="completed",
        wf_manual=True,
        reprocess_required=True,
        fields=[{"name": "invoice_number", "value": "INV-R"}],
    )
    d_machine = _seed_doc(
        db,
        test_user,
        filename="machine_only.pdf",
        wf_status="completed",
        wf_manual=False,
        fields=[{"name": "invoice_number", "value": "INV-M"}],
    )
    d_running = _seed_doc(
        db,
        test_user,
        filename="in_flight.pdf",
        with_active_job=True,
        fields=[{"name": "invoice_number", "value": "INV-LIVE"}],
    )
    headers = _auth(test_user)

    # Active job blocks single export (409)
    assert client.post(
        "/api/v1/exports", headers=headers, json={"format": "json", "scope": "single", "document_id": d_running.id}
    ).status_code == 409

    # approved_only=true excludes machine-only & reprocessed docs (and active job is omitted cleanly)
    res_app = client.post(
        "/api/v1/exports",
        headers=headers,
        json={
            "format": "json",
            "scope": "selected",
            "document_ids": [d_ok.id, d_reproc.id, d_machine.id, d_running.id],
            "options": {
                "approved_only": True,
                "validated_fields_only": True,
                "include_confidence": False,
                "selected_fields": ["invoice_number"],
            },
        },
    )
    assert res_app.status_code == 200
    body = json.loads(res_app.content.decode("utf-8"))
    assert [d["document_id"] for d in body["documents"]] == [d_ok.id]
    assert list(body["documents"][0]["structured_data"].keys()) == ["invoice_number"]
    assert "confidence_score" not in body["documents"][0]["classification"]
    omitted_codes = {o["document_id"]: o["code"] for o in body["omitted_documents"]}
    assert omitted_codes[d_reproc.id] == "REPROCESS_REVIEW_REQUIRED"
    assert omitted_codes[d_machine.id] == "NOT_HUMAN_APPROVED"
    assert omitted_codes[d_running.id] == "ACTIVE_PROCESSING_JOB"

    # Quality warning on reprocess_required doc even when exported unlocked
    res_rep = client.post(
        "/api/v1/exports",
        headers=headers,
        json={"format": "json", "scope": "single", "document_id": d_reproc.id},
    )
    rep_doc = json.loads(res_rep.content.decode("utf-8"))["documents"][0]
    assert rep_doc["quality"]["is_fully_human_approved"] is False
    assert rep_doc["quality"]["review_required_after_reprocess"] is True
    assert any("re-review required" in w.lower() for w in rep_doc["quality"]["warnings"])

    # Limits enforcement (no silent truncation!)
    cfg = get_settings()
    monkeypatch.setattr(cfg, "EXPORT_MAX_DOCUMENTS", 2)
    lim_res = client.post(
        "/api/v1/exports",
        headers=headers,
        json={"format": "json", "scope": "selected", "document_ids": [d_ok.id, d_reproc.id, d_machine.id]},
    )
    assert lim_res.status_code == 422

    # Record-count ceiling enforcement
    monkeypatch.setattr(cfg, "EXPORT_MAX_DOCUMENTS", 250)
    monkeypatch.setattr(cfg, "EXPORT_MAX_RECORDS", 1)
    rec_lim_res = client.post(
        "/api/v1/exports",
        headers=headers,
        json={"format": "json", "scope": "single", "document_id": d_ok.id},
    )
    assert rec_lim_res.status_code == 422

    # History & capabilities endpoints + Phase 11 /reports/export backward compatibility
    hist = client.get("/api/v1/exports/history", headers=headers)
    assert hist.status_code == 200 and hist.json()["total"] >= 3
    caps = client.get("/api/v1/exports/capabilities", headers=headers)
    assert caps.status_code == 200 and "invoice" in caps.json()["category_fields"]
    rep11 = client.get("/api/v1/reports/export?format=csv&report_type=inventory", headers=headers)
    assert rep11.status_code == 200
