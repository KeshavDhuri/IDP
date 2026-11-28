"""
Phase 15 Automated Tests — Bulk Document Operations (`POST /api/v1/documents/bulk`):
Processing submission, failed job retry, workflow re-evaluation preserving human
decisions, archive, restore, permanent delete, deduplication, selection limits, and
cross-tenant isolation.
"""
from pathlib import Path
from typing import Generator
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
from app.models.search import DocumentSearchIndex, StorageCleanupTask
from app.models.user import User
from app.models.workflow import DocumentWorkflow, WorkflowHistory
from app.services.storage import storage_service

client = TestClient(app)
VALID_PDF_BYTES = b"%PDF-1.4\n%Bulk Phase 15 doc\n%%EOF"


@pytest.fixture(autouse=True)
def isolated_storage(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    up_dir = tmp_path / "bulk_uploads"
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
    db.query(StorageCleanupTask).filter(StorageCleanupTask.user_id_ref == user_id).delete(synchronize_session=False)
    db.query(User).filter(User.id == user_id).delete(synchronize_session=False)
    db.commit()


@pytest.fixture(scope="function")
def test_user(db: Session) -> Generator[User, None, None]:
    user = User(
        email=f"p15_bulk_{uuid.uuid4().hex[:8]}@example.com",
        hashed_password=get_password_hash("StrongBulkPass123!"),
        full_name="Phase 15 Bulk User",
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
        email=f"p15_bulk_other_{uuid.uuid4().hex[:8]}@example.com",
        hashed_password=get_password_hash("StrongBulkOtherPass123!"),
        full_name="Phase 15 Bulk Other",
        is_active=True,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    yield user
    _cleanup_user(db, user.id)


def _auth(user: User) -> dict:
    return {"Authorization": f"Bearer {create_access_token(subject=str(user.id))}"}


def _upload_doc(user: User, filename: str) -> int:
    res = client.post(
        "/api/v1/documents/upload",
        headers=_auth(user),
        files={"file": (filename, VALID_PDF_BYTES, "application/pdf")},
    )
    assert res.status_code == 201
    return res.json()["id"]


def test_bulk_process_retry_dedup_partial_success_and_tenant_isolation(
    db: Session, test_user: User, other_user: User
) -> None:
    d1 = _upload_doc(test_user, "b1.pdf")
    d2 = _upload_doc(test_user, "b2.pdf")
    other_d = _upload_doc(other_user, "tenant_secret.pdf")
    headers = _auth(test_user)

    # Pre-queue d2 so bulk process shows duplicate-job protection & partial success
    j2 = client.post(f"/api/v1/documents/{d2}/jobs", headers=headers, json={})
    assert j2.status_code == 202

    # Submit duplicate IDs + valid d1 + active d2 + cross-tenant other_d
    bulk_res = client.post(
        "/api/v1/documents/bulk",
        headers=headers,
        json={"action": "process", "document_ids": [d1, d1, d2, other_d]},
    )
    assert bulk_res.status_code == 200
    body = bulk_res.json()
    assert body["requested_count"] == 4
    assert body["deduplicated_count"] == 3
    assert body["succeeded_count"] == 1
    assert body["failed_count"] == 2
    by_id = {r["document_id"]: r for r in body["results"]}
    assert by_id[d1]["status"] == "succeeded" and by_id[d1]["job_id"] is not None
    assert by_id[d2]["code"] == "DUPLICATE_ACTIVE_JOB"
    # Never disclose cross-tenant existence
    assert by_id[other_d]["code"] == "RESOURCE_NOT_FOUND"
    assert by_id[other_d]["message"] == "Document not found."

    # Mark d2's job as cancelled and bulk retry
    client.post(f"/api/v1/jobs/{j2.json()['id']}/cancel", headers=headers)
    retry_res = client.post(
        "/api/v1/documents/bulk",
        headers=headers,
        json={"action": "retry", "document_ids": [d2]},
    )
    assert retry_res.status_code == 200
    assert retry_res.json()["succeeded_count"] == 1


def test_bulk_route_preserves_manual_decisions_and_bulk_archive_restore_delete(
    db: Session, test_user: User, other_user: User
) -> None:
    d_approved = _upload_doc(test_user, "approved_doc.pdf")
    d_idle = _upload_doc(test_user, "idle_doc.pdf")
    d_other = _upload_doc(other_user, "other_tenant_route.pdf")
    headers = _auth(test_user)

    # Give d_approved a manually reviewed classification & manually approved workflow
    db.rollback()
    db.add(
        DocumentClassification(
            document_id=d_approved,
            document_type="legal",
            predicted_document_type="legal",
            confidence_score=0.95,
            matched_keywords=["agreement"],
            is_manually_reviewed=True,
            needs_review=False,
        )
    )
    db.add(
        DocumentWorkflow(
            document_id=d_approved,
            user_id=test_user.id,
            workflow_status="approved",
            assigned_queue="Legal Review",
            routing_reason="Manually approved contract",
            is_manually_reviewed=True,
        )
    )
    # Give d_idle an awaiting_review workflow — bulk 'route' must NEVER auto-approve it!
    db.query(Document).filter(Document.id == d_idle).update({"status": "completed", "document_type": "invoice"})
    db.add(
        DocumentExtraction(document_id=d_idle, raw_text="Invoice text", extraction_method="pymupdf")
    )
    db.commit()

    route_res = client.post(
        "/api/v1/documents/bulk",
        headers=headers,
        json={"action": "route", "document_ids": [d_approved, d_idle, d_other]},
    )
    assert route_res.status_code == 200
    assert route_res.json()["succeeded_count"] == 2
    db.rollback()
    wf_app = db.query(DocumentWorkflow).filter(DocumentWorkflow.document_id == d_approved).first()
    assert wf_app.workflow_status == "approved" and wf_app.is_manually_reviewed is True
    wf_idle = db.query(DocumentWorkflow).filter(DocumentWorkflow.document_id == d_idle).first()
    assert wf_idle.workflow_status != "approved"

    # Bulk archive & restore
    assert client.post("/api/v1/documents/bulk", headers=headers, json={"action": "archive", "document_ids": [d_approved, d_idle]}).json()["succeeded_count"] == 2
    assert client.get("/api/v1/documents", headers=headers).json()["total"] == 0
    assert client.post("/api/v1/documents/bulk", headers=headers, json={"action": "restore", "document_ids": [d_approved, d_idle]}).json()["succeeded_count"] == 2
    assert client.get("/api/v1/documents", headers=headers).json()["total"] == 2

    # Bulk delete requires confirm_delete=True
    assert client.post("/api/v1/documents/bulk", headers=headers, json={"action": "delete", "document_ids": [d_approved]}).status_code == 422
    del_bulk = client.post(
        "/api/v1/documents/bulk",
        headers=headers,
        json={"action": "delete", "document_ids": [d_approved, d_idle, d_other], "confirm_delete": True},
    )
    assert del_bulk.status_code == 200
    assert del_bulk.json()["succeeded_count"] == 2
    assert del_bulk.json()["failed_count"] == 1
    assert client.get("/api/v1/documents", headers=headers).json()["total"] == 0

    # Max selection limit > 50 unique IDs rejected; unauthenticated rejected
    assert client.post("/api/v1/documents/bulk", headers=headers, json={"action": "archive", "document_ids": list(range(1, 55))}).status_code == 422
    assert client.post("/api/v1/documents/bulk", json={"action": "archive", "document_ids": [1]}).status_code == 401
