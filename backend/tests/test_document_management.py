"""
Phase 15 Automated Tests — Document Management (Rename, Archive, Restore),
Analytics Exclusion/Restoration, Safe Physical Path Deletion, Durable Cleanup Recovery,
Active-Job Deletion Protection, and Tenant Isolation.
"""
from concurrent.futures import ThreadPoolExecutor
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
from app.services.document_service import document_service
from app.services.job_service import active_lock_key_for_document
from app.services.storage import storage_service

client = TestClient(app)
VALID_PDF_BYTES = b"%PDF-1.4\n%Test Phase 15 doc\n%%EOF"


@pytest.fixture(autouse=True)
def isolated_storage(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    up_dir = tmp_path / "mgmt_uploads"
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
        email=f"p15_mgmt_{uuid.uuid4().hex[:8]}@example.com",
        hashed_password=get_password_hash("StrongMgmtPass123!"),
        full_name="Phase 15 Mgmt User",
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
        email=f"p15_mgmt_other_{uuid.uuid4().hex[:8]}@example.com",
        hashed_password=get_password_hash("StrongMgmtOtherPass123!"),
        full_name="Phase 15 Mgmt Other",
        is_active=True,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    yield user
    _cleanup_user(db, user.id)


def _auth(user: User) -> dict:
    return {"Authorization": f"Bearer {create_access_token(subject=str(user.id))}"}


def _upload_doc(user: User, filename: str = "contract_alpha.pdf") -> dict:
    res = client.post(
        "/api/v1/documents/upload",
        headers=_auth(user),
        files={"file": (filename, VALID_PDF_BYTES, "application/pdf")},
    )
    assert res.status_code == 201
    return res.json()


def test_rename_archive_restore_and_analytics_consistency(
    db: Session, test_user: User, other_user: User
) -> None:
    uploaded = _upload_doc(test_user, "orig_scan_001.pdf")
    doc_id = uploaded["id"]
    headers = _auth(test_user)
    other_headers = _auth(other_user)

    db.rollback()
    doc_row = db.query(Document).filter(Document.id == doc_id).first()
    orig_stored = doc_row.stored_filename
    assert (storage_service.storage_dir / orig_stored).exists()

    # Cross-tenant modifications return 404
    assert client.patch(f"/api/v1/documents/{doc_id}", headers=other_headers, json={"display_name": "Hacked"}).status_code == 404
    assert client.post(f"/api/v1/documents/{doc_id}/archive", headers=other_headers).status_code == 404
    assert client.delete(f"/api/v1/documents/{doc_id}", headers=other_headers).status_code == 404

    # Rename updates display_name, preserves original filename & disk path, and updates search index
    ren = client.patch(f"/api/v1/documents/{doc_id}", headers=headers, json={"display_name": "../Board Contract 2026"})
    assert ren.status_code == 200
    assert ren.json()["display_name"] == "Board Contract 2026"
    assert ren.json()["filename"] == "orig_scan_001.pdf"
    assert client.get("/api/v1/documents?search=Board", headers=headers).json()["total"] == 1
    assert (storage_service.storage_dir / orig_stored).exists()

    # Analytics includes doc while active
    ov_before = client.get("/api/v1/analytics/overview", headers=headers).json()
    assert ov_before["documents"]["total_documents"] == 1

    # Archive removes doc from default repository & analytics, visible in archived filter, blocks new jobs
    arch = client.post(f"/api/v1/documents/{doc_id}/archive", headers=headers)
    assert arch.status_code == 200
    assert arch.json()["is_archived"] is True
    assert client.get("/api/v1/documents", headers=headers).json()["total"] == 0
    assert client.get("/api/v1/documents?archived=archived", headers=headers).json()["total"] == 1
    assert client.get("/api/v1/analytics/overview", headers=headers).json()["documents"]["total_documents"] == 0
    assert client.post(f"/api/v1/documents/{doc_id}/jobs", headers=headers, json={}).status_code == 409

    # Restore brings doc back into active repo & analytics
    rest = client.post(f"/api/v1/documents/{doc_id}/restore", headers=headers)
    assert rest.status_code == 200
    assert rest.json()["is_archived"] is False
    assert client.get("/api/v1/documents", headers=headers).json()["total"] == 1
    assert client.get("/api/v1/analytics/overview", headers=headers).json()["documents"]["total_documents"] == 1


def test_safe_deletion_cascades_missing_file_active_job_block_and_storage_recovery(
    db: Session, test_user: User, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    headers = _auth(test_user)

    # 1. Active job blocks deletion & archiving; once cancelled, deletion succeeds & cascades all child records
    d_active = _upload_doc(test_user, "active_delete_test.pdf")
    d_id = d_active["id"]
    job_res = client.post(f"/api/v1/documents/{d_id}/jobs", headers=headers, json={})
    assert job_res.status_code == 202
    assert client.delete(f"/api/v1/documents/{d_id}", headers=headers).status_code == 409
    assert client.post(f"/api/v1/documents/{d_id}/archive", headers=headers).status_code == 409

    client.post(f"/api/v1/jobs/{job_res.json()['id']}/cancel", headers=headers)
    db.rollback()
    stored_name = db.query(Document).filter(Document.id == d_id).first().stored_filename
    assert (storage_service.storage_dir / stored_name).exists()

    del_ok = client.delete(f"/api/v1/documents/{d_id}", headers=headers)
    assert del_ok.status_code == 200
    assert del_ok.json()["deleted"] is True and del_ok.json()["file_deleted"] is True
    assert not (storage_service.storage_dir / stored_name).exists()
    db.rollback()
    assert db.query(Document).filter(Document.id == d_id).first() is None
    assert db.query(DocumentSearchIndex).filter(DocumentSearchIndex.document_id == d_id).first() is None
    assert db.query(ProcessingJob).filter(ProcessingJob.document_id == d_id).first() is None

    # 2. Missing physical file handled gracefully
    d_missing = _upload_doc(test_user, "missing_disk.pdf")
    m_id = d_missing["id"]
    db.rollback()
    m_stored = db.query(Document).filter(Document.id == m_id).first().stored_filename
    (storage_service.storage_dir / m_stored).unlink()
    del_m = client.delete(f"/api/v1/documents/{m_id}", headers=headers)
    assert del_m.status_code == 200
    assert del_m.json()["deleted"] is True
    assert del_m.json()["cleanup_status"] == "file_missing"

    # 3. Simulated storage deletion OS failure creates recoverable pending task & cleans up on retry
    d_retry = _upload_doc(test_user, "os_error_disk.pdf")
    r_id = d_retry["id"]
    db.rollback()
    r_stored = db.query(Document).filter(Document.id == r_id).first().stored_filename
    target_path = storage_service.storage_dir / r_stored

    orig_unlink = Path.unlink

    def _fail_once(self_path: Path, *args, **kwargs):
        if self_path.name == r_stored:
            raise PermissionError("Simulated OS file lock")
        return orig_unlink(self_path, *args, **kwargs)

    monkeypatch.setattr(Path, "unlink", _fail_once)
    del_fail = client.delete(f"/api/v1/documents/{r_id}", headers=headers)
    assert del_fail.status_code == 200
    assert del_fail.json()["deleted"] is True
    assert del_fail.json()["file_deleted"] is False
    assert del_fail.json()["cleanup_status"] == "pending"
    assert target_path.exists()

    # Restore unlink & recover pending cleanup task
    monkeypatch.setattr(Path, "unlink", orig_unlink)
    db.rollback()
    recovered = document_service.recover_pending_cleanups(db)
    assert recovered >= 1
    assert not target_path.exists()

    # 4. Path traversal safety: tampered DB stored_filename cannot delete external files
    external_secret = tmp_path / "outside_important.txt"
    external_secret.write_text("do not delete", encoding="utf-8")
    bad_doc = Document(
        user_id=test_user.id,
        filename="bad.pdf",
        stored_filename=f"../outside_important.txt",
        file_path=str(external_secret),
        file_size=10,
        mime_type="application/pdf",
        status="uploaded",
        document_type="unknown",
    )
    db.add(bad_doc)
    db.commit()
    res_bad = client.delete(f"/api/v1/documents/{bad_doc.id}", headers=headers)
    assert res_bad.status_code == 400
    assert external_secret.exists()


def test_concurrent_job_submission_and_deletion_serialize_safely(db: Session, test_user: User) -> None:
    d = _upload_doc(test_user, "race_doc.pdf")
    doc_id = d["id"]
    from app.services.job_service import job_service
    from app.core.exceptions import ConflictException, ResourceNotFoundError

    def _submit_job() -> str:
        s = SessionLocal()
        try:
            job = job_service.create_job(s, document_id=doc_id, user_id=test_user.id)
            return f"job:{job.id}"
        except (ConflictException, ResourceNotFoundError) as exc:
            return f"err:{exc.error_code}"
        finally:
            s.close()

    def _delete_doc() -> str:
        s = SessionLocal()
        try:
            document_service.delete_document_permanently(s, doc_id, test_user.id)
            return "deleted"
        except (ConflictException, ResourceNotFoundError) as exc:
            return f"err:{exc.error_code}"
        finally:
            s.close()

    with ThreadPoolExecutor(max_workers=2) as pool:
        f_job = pool.submit(_submit_job)
        f_del = pool.submit(_delete_doc)
        r_job, r_del = f_job.result(), f_del.result()

    # Either job won cleanly (blocking deletion with 409) OR deletion won cleanly (blocking job with 404)
    db.rollback()
    doc_exists = db.query(Document).filter(Document.id == doc_id).first() is not None
    if doc_exists:
        assert r_job.startswith("job:") and r_del == "err:ACTIVE_PROCESSING_JOB_CONFLICT"
    else:
        assert r_del == "deleted" and r_job == "err:RESOURCE_NOT_FOUND"

