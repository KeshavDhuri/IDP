"""
Phase 15 Automated Tests — Advanced Server-Side Search, Filtering, Sorting,
Pagination, Search Result Evidence, and Sensitive Data Protection.
"""
from datetime import datetime, timedelta
from pathlib import Path
from typing import Generator, Optional
import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core.security import create_access_token, get_password_hash
from app.database.session import SessionLocal
from app.main import app
from app.models.classification import DocumentClassification
from app.models.document import Document
from app.models.extraction import DocumentExtraction, ExtractedField
from app.models.job import ProcessingJob, ProcessingJobStage
from app.models.log import ProcessingLog
from app.models.search import DocumentSearchIndex
from app.models.user import User
from app.models.workflow import DocumentWorkflow, WorkflowHistory
from app.services.document_search_service import document_search_service
from app.services.storage import storage_service

client = TestClient(app)


@pytest.fixture(autouse=True)
def isolated_storage(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    up_dir = tmp_path / "search_uploads"
    up_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(storage_service, "storage_dir", up_dir)
    return up_dir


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
    doc_ids = [d.id for d in db.query(Document.id).filter(Document.user_id == user_id).all()]
    if doc_ids:
        db.query(DocumentSearchIndex).filter(DocumentSearchIndex.document_id.in_(doc_ids)).delete(synchronize_session=False)
        db.query(ProcessingJobStage).filter(ProcessingJobStage.document_id.in_(doc_ids)).delete(synchronize_session=False)
        db.query(ProcessingJob).filter(ProcessingJob.document_id.in_(doc_ids)).delete(synchronize_session=False)
        db.query(WorkflowHistory).filter(WorkflowHistory.document_id.in_(doc_ids)).delete(synchronize_session=False)
        db.query(DocumentWorkflow).filter(DocumentWorkflow.document_id.in_(doc_ids)).delete(synchronize_session=False)
        db.query(DocumentClassification).filter(DocumentClassification.document_id.in_(doc_ids)).delete(synchronize_session=False)
        db.query(ProcessingLog).filter(ProcessingLog.document_id.in_(doc_ids)).delete(synchronize_session=False)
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
        email=f"p15_search_{uuid.uuid4().hex[:8]}@example.com",
        hashed_password=get_password_hash("StrongSearchPass123!"),
        full_name="Phase 15 Search User",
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
        email=f"p15_other_{uuid.uuid4().hex[:8]}@example.com",
        hashed_password=get_password_hash("StrongOtherPass123!"),
        full_name="Phase 15 Other User",
        is_active=True,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    yield user
    _cleanup_user(db, user.id)


def _auth(user: User) -> dict:
    return {"Authorization": f"Bearer {create_access_token(subject=str(user.id))}"}


def _seed_doc(
    db: Session,
    user: User,
    *,
    filename: str = "doc.pdf",
    display_name: Optional[str] = None,
    file_size: int = 1024,
    mime_type: str = "application/pdf",
    status: str = "completed",
    document_type: str = "invoice",
    confidence: Optional[float] = 0.9,
    needs_review: bool = False,
    cls_reviewed: bool = False,
    workflow_status: Optional[str] = None,
    assigned_queue: Optional[str] = None,
    wf_metadata: Optional[dict] = None,
    raw_text: Optional[str] = None,
    extraction_method: str = "pymupdf",
    fields: Optional[list] = None,
    created_at: Optional[datetime] = None,
) -> Document:
    stored = f"{uuid.uuid4().hex}.pdf"
    doc = Document(
        user_id=user.id,
        filename=filename,
        display_name=display_name,
        stored_filename=stored,
        file_path=f"storage/uploads/{stored}",
        file_size=file_size,
        mime_type=mime_type,
        status=status,
        document_type=document_type,
        classification_confidence=confidence,
    )
    if created_at is not None:
        doc.created_at = created_at
    db.add(doc)
    db.commit()
    db.refresh(doc)

    if confidence is not None:
        db.add(
            DocumentClassification(
                document_id=doc.id,
                document_type=document_type,
                predicted_document_type=document_type,
                confidence_score=confidence,
                matched_keywords=[document_type],
                classification_reason="Test seeded classification",
                needs_review=needs_review,
                is_manually_reviewed=cls_reviewed,
            )
        )

    if workflow_status is not None:
        db.add(
            DocumentWorkflow(
                document_id=doc.id,
                user_id=user.id,
                workflow_status=workflow_status,
                assigned_queue=assigned_queue or "Manual Review",
                routing_reason="Test workflow",
                workflow_metadata=wf_metadata or {},
            )
        )

    if raw_text is not None or fields:
        ext = DocumentExtraction(
            document_id=doc.id,
            raw_text=raw_text or "",
            extraction_method=extraction_method,
            processing_time_ms=12.5,
        )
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
                    original_value=fspec.get("original_value"),
                    confidence_score=fspec.get("confidence", 0.95),
                    is_validated=fspec.get("is_validated", True),
                    is_edited=fspec.get("is_edited", False),
                    source_page=fspec.get("source_page"),
                    extraction_method=fspec.get("extraction_method", "rule_based"),
                    is_sensitive=fspec.get("is_sensitive", False),
                )
            )
    db.commit()
    document_search_service.sync_document_index(db, doc.id, commit=True)
    return doc


def test_search_across_filename_text_structured_fields_and_qualifiers(
    db: Session, test_user: User
) -> None:
    d_inv = _seed_doc(
        db,
        test_user,
        filename="q4_vendor_bill.pdf",
        display_name="Acme Quarterly Invoice",
        document_type="invoice",
        workflow_status="awaiting_review",
        assigned_queue="Human Review",
        raw_text="--- Page 1 ---\nBilling summary\n--- Page 2 ---\nShipped to Mumbai warehouse\nINV-2026-001",
        fields=[
            {"name": "invoice_number", "value": "INV-2026-001", "source_page": 2},
            {"name": "vendor_name", "value": "ABC Industries", "source_page": 1},
        ],
    )
    d_res = _seed_doc(
        db,
        test_user,
        filename="candidate_alice.pdf",
        document_type="resume",
        workflow_status="completed",
        assigned_queue="HR Screening",
        raw_text="Senior developer skilled in Python and Go.",
        fields=[
            {"name": "skills", "type": "list", "value": "Python, SQL", "structured_value": ["Python", "SQL"]},
        ],
    )
    headers = _auth(test_user)

    # Free-text identifier search + page provenance
    res_id = client.get("/api/v1/documents?search=INV-2026-001", headers=headers)
    assert res_id.status_code == 200
    assert [d["id"] for d in res_id.json()["documents"]] == [d_inv.id]
    match_meta = res_id.json()["documents"][0]["search_match"]
    assert match_meta["matched_source"] == "structured_field"
    assert match_meta["matched_field_name"] == "invoice_number"
    assert match_meta["source_page"] == 2

    # Display name search
    res_dn = client.get("/api/v1/documents?search=Quarterly&search_scope=filename", headers=headers)
    assert [d["id"] for d in res_dn.json()["documents"]] == [d_inv.id]
    assert res_dn.json()["documents"][0]["search_match"]["matched_source"] == "filename"

    # Partial text match + verified page number from raw text marker
    res_city = client.get("/api/v1/documents?search=Mumb&search_scope=text", headers=headers)
    assert [d["id"] for d in res_city.json()["documents"]] == [d_inv.id]
    text_match = res_city.json()["documents"][0]["search_match"]
    assert text_match["matched_source"] == "extracted_text"
    assert text_match["source_page"] == 2

    # Short token fallback (< 3 chars, bypassing MySQL FULLTEXT min token limit cleanly)
    res_short = client.get("/api/v1/documents?search=Go&search_scope=text", headers=headers)
    assert [d["id"] for d in res_short.json()["documents"]] == [d_res.id]

    # Qualified searches: structured field, quoted phrase, nested list field
    assert [
        d["id"] for d in client.get("/api/v1/documents?search=invoice_number:INV-2026-001", headers=headers).json()["documents"]
    ] == [d_inv.id]
    assert [
        d["id"] for d in client.get("/api/v1/documents?search=skills:SQL", headers=headers).json()["documents"]
    ] == [d_res.id]
    assert [
        d["id"] for d in client.get('/api/v1/documents?search=vendor_name:"ABC Industries"', headers=headers).json()["documents"]
    ] == [d_inv.id]

    # Scope isolation: Mumbai exists in raw_text, not filename
    assert client.get("/api/v1/documents?search=Mumbai&search_scope=filename", headers=headers).json()["total"] == 0

    # Empty/whitespace queries return all active docs cleanly
    assert client.get("/api/v1/documents?search=   ", headers=headers).json()["total"] == 2


def test_sensitive_data_redaction_inference_prevention_and_sqli_resistance(
    db: Session, test_user: User, other_user: User
) -> None:
    doc = _seed_doc(
        db,
        test_user,
        filename="passport_kyc.pdf",
        document_type="id_card",
        raw_text=(
            "Holder: Priya Nair\n"
            "Passport No: P9876543\n"
            "Account Number: 998877665544\n"
            "PAN: ABCDE1234F\n"
            "City: Bengaluru"
        ),
        fields=[
            {"name": "full_name", "value": "Priya Nair"},
            {
                "name": "account_number",
                "value": "*****5544",
                "original_value": "998877665544",
                "is_sensitive": True,
            },
        ],
    )
    headers = _auth(test_user)

    # Normal text match returns redacted snippet (never exposing secret digits)
    res_city = client.get("/api/v1/documents?search=Account", headers=headers)
    assert res_city.status_code == 200
    assert res_city.json()["total"] == 1
    snippet = res_city.json()["documents"][0]["search_match"]["snippet"] or ""
    assert "998877665544" not in snippet
    assert "P9876543" not in snippet

    # Probing exact/partial hidden identifiers CANNOT infer secret values
    for secret_probe in ["998877665544", "5544", "P9876543", "ABCDE1234F", "account_number:9988", "account_number:5544"]:
        probe_res = client.get(f"/api/v1/documents?search={secret_probe}", headers=headers)
        assert probe_res.status_code == 200
        assert probe_res.json()["total"] == 0, f"Sensitive probe '{secret_probe}' must not match!"

    # SQL injection & wildcard special character probes cannot bypass tenant isolation
    _seed_doc(db, other_user, filename="secret_other_tenant.pdf", raw_text="Confidential other tenant doc")
    for sqli in ["' OR '1'='1", "'; DROP TABLE documents; --", "100%_test\\path"]:
        sqli_res = client.get("/api/v1/documents", params={"search": sqli}, headers=headers)
        assert sqli_res.status_code == 200
        returned_ids = [d["id"] for d in sqli_res.json()["documents"]]
        assert all(rid == doc.id or rid in {doc.id} for rid in returned_ids)

    # Unauthenticated access rejected
    assert client.get("/api/v1/documents").status_code == 401


def test_composable_filters_latest_job_semantics_sorting_and_pagination(
    db: Session, test_user: User
) -> None:
    now = datetime.utcnow()
    d1 = _seed_doc(
        db,
        test_user,
        filename="alpha_invoice.pdf",
        file_size=5000,
        mime_type="application/pdf",
        document_type="invoice",
        confidence=0.95,
        cls_reviewed=True,
        workflow_status="completed",
        assigned_queue="Finance Auto-Pay",
        extraction_method="pymupdf",
        fields=[{"name": "total", "value": "100", "is_edited": True, "is_validated": True, "extraction_method": "hybrid"}],
        created_at=now - timedelta(days=2),
    )
    # Multi-job history on d1: older FAILED job superseded by latest SUCCEEDED job!
    j_old = ProcessingJob(document_id=d1.id, user_id=test_user.id, status="failed", active_lock_key=None)
    db.add(j_old)
    db.commit()
    j_new = ProcessingJob(document_id=d1.id, user_id=test_user.id, status="succeeded", progress_percentage=100, active_lock_key=None)
    db.add(j_new)
    db.commit()

    d2 = _seed_doc(
        db,
        test_user,
        filename="beta_receipt.png",
        file_size=12000,
        mime_type="image/png",
        status="uploaded",
        document_type="unknown",
        confidence=None,
        raw_text=None,
        created_at=now - timedelta(days=1),
    )
    d3 = _seed_doc(
        db,
        test_user,
        filename="gamma_invoice.pdf",
        file_size=8000,
        mime_type="application/pdf",
        document_type="invoice",
        confidence=0.62,
        needs_review=True,
        workflow_status="awaiting_review",
        assigned_queue="Human Review",
        wf_metadata={"review_required_after_reprocess": True},
        extraction_method="tesseract",
        fields=[{"name": "tax", "value": "bad", "is_validated": False, "confidence": 0.40}],
        created_at=now,
    )
    headers = _auth(test_user)

    # Latest job filter: d1 has historical failed job but latest is succeeded!
    assert [
        d["id"] for d in client.get("/api/v1/documents?job_status=failed", headers=headers).json()["documents"]
    ] == []
    assert [
        d["id"] for d in client.get("/api/v1/documents?job_status=succeeded", headers=headers).json()["documents"]
    ] == [d1.id]

    # Extraction, classification, workflow & format filters
    assert [
        d["id"] for d in client.get("/api/v1/documents?has_edited_fields=true&extraction_method=hybrid", headers=headers).json()["documents"]
    ] == [d1.id]
    assert [
        d["id"] for d in client.get("/api/v1/documents?unclassified=true&file_format=png", headers=headers).json()["documents"]
    ] == [d2.id]
    assert [
        d["id"] for d in client.get("/api/v1/documents?review_required_after_reprocess=true&confidence_max=0.7", headers=headers).json()["documents"]
    ] == [d3.id]

    # Null-safe confidence sorting (non-nulls first, unclassified last)
    sorted_conf = client.get("/api/v1/documents?sort_by=classification_confidence&sort_order=desc", headers=headers).json()
    assert [d["id"] for d in sorted_conf["documents"]] == [d1.id, d3.id, d2.id]

    # Duplicate-free stable pagination
    page1 = client.get("/api/v1/documents?sort_by=file_size&sort_order=asc&skip=0&limit=2", headers=headers).json()
    page2 = client.get("/api/v1/documents?sort_by=file_size&sort_order=asc&skip=2&limit=2", headers=headers).json()
    assert page1["total"] == 3 and page1["has_more"] is True
    assert [d["id"] for d in page1["documents"]] == [d1.id, d3.id]
    assert [d["id"] for d in page2["documents"]] == [d2.id]

    # Parameter validation
    assert client.get("/api/v1/documents?limit=500", headers=headers).status_code == 422
    assert client.get("/api/v1/documents?sort_by=invalid_col", headers=headers).status_code == 422
