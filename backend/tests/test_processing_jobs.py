import importlib
import uuid
from typing import Dict, Generator, Optional

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.security import create_access_token, get_password_hash
from app.database.session import SessionLocal
from app.main import app
from app.models.classification import DocumentClassification
from app.models.document import Document
from app.models.extraction import DocumentExtraction, ExtractedField
from app.models.job import ProcessingJob, ProcessingJobStage
from app.models.log import ProcessingLog
from app.models.user import User
from app.models.workflow import DocumentWorkflow, WorkflowHistory
from app.processors.ai import AIProviderError
from app.services.job_service import (
    JobStatus,
    active_lock_key_for_document,
    job_service,
)
from app.services.processing_pipeline import processing_pipeline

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
    doc_ids = [d.id for d in db.query(Document.id).filter(Document.user_id == user_id).all()]
    if doc_ids:
        db.query(ProcessingJobStage).filter(ProcessingJobStage.document_id.in_(doc_ids)).delete(synchronize_session=False)
        db.query(ProcessingJob).filter(ProcessingJob.document_id.in_(doc_ids)).delete(synchronize_session=False)
        db.query(WorkflowHistory).filter(WorkflowHistory.document_id.in_(doc_ids)).delete(synchronize_session=False)
        db.query(DocumentWorkflow).filter(DocumentWorkflow.document_id.in_(doc_ids)).delete(synchronize_session=False)
        db.query(DocumentClassification).filter(DocumentClassification.document_id.in_(doc_ids)).delete(synchronize_session=False)
        db.query(ProcessingLog).filter(ProcessingLog.document_id.in_(doc_ids)).delete(synchronize_session=False)
        ext_ids = [e.id for e in db.query(DocumentExtraction.id).filter(DocumentExtraction.document_id.in_(doc_ids)).all()]
        if ext_ids:
            db.query(ExtractedField).filter(ExtractedField.extraction_id.in_(ext_ids)).delete(synchronize_session=False)
        db.query(DocumentExtraction).filter(DocumentExtraction.document_id.in_(doc_ids)).delete(synchronize_session=False)
        db.query(Document).filter(Document.user_id == user_id).delete(synchronize_session=False)
    db.query(User).filter(User.id == user_id).delete(synchronize_session=False)
    db.commit()


@pytest.fixture(scope="function")
def test_user(db: Session) -> Generator[User, None, None]:
    user = User(
        email=f"job_user_{uuid.uuid4().hex[:8]}@example.com",
        hashed_password=get_password_hash("JobPassword123!"),
        full_name="Job Owner",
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
        email=f"job_other_{uuid.uuid4().hex[:8]}@example.com",
        hashed_password=get_password_hash("JobOtherPass123!"),
        full_name="Other Job User",
        is_active=True,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    yield user
    _cleanup_user(db, user.id)


def _auth(user: User) -> Dict[str, str]:
    return {"Authorization": f"Bearer {create_access_token(subject=str(user.id))}"}


def _make_doc(db: Session, user: User, *, with_raw_text: Optional[str] = None) -> Document:
    doc = Document(
        user_id=user.id,
        filename="job_doc.pdf",
        stored_filename=f"{uuid.uuid4().hex}.pdf",
        file_path=f"storage/uploads/{uuid.uuid4().hex}.pdf",
        file_size=500,
        mime_type="application/pdf",
        status="completed" if with_raw_text else "uploaded",
        document_type="unknown",
    )
    db.add(doc)
    db.commit()
    db.refresh(doc)
    if with_raw_text is not None:
        db.add(
            DocumentExtraction(
                document_id=doc.id,
                raw_text=with_raw_text,
                extraction_method="pymupdf",
                processing_time_ms=4.0,
            )
        )
        db.commit()
    return doc


def test_job_submission_duplicate_prevention_db_lock_and_manual_conflict(
    db: Session, test_user: User, other_user: User
) -> None:
    doc = _make_doc(db, test_user, with_raw_text="Invoice Number: INV-77 Vendor: Orbit Total Amount: $50.00")
    headers = _auth(test_user)

    # 1. Invalid mode and arbitrary extra URL options rejected cleanly (422)
    bad_mode = client.post(
        f"/api/v1/documents/{doc.id}/jobs",
        headers=headers,
        json={"extraction_mode": "unsupported_mode"},
    )
    assert bad_mode.status_code == 422

    bad_extra = client.post(
        f"/api/v1/documents/{doc.id}/jobs",
        headers=headers,
        json={"extraction_mode": "rule_based", "provider_url": "http://evil.internal"},
    )
    assert bad_extra.status_code == 422

    # 2. Submit valid job -> 202 Accepted
    resp = client.post(
        f"/api/v1/documents/{doc.id}/jobs",
        headers=headers,
        json={"extraction_mode": "rule_based"},
    )
    assert resp.status_code == 202
    job_data = resp.json()
    assert job_data["status"] == "queued"
    assert job_data["progress_percentage"] == 0
    assert job_data["requested_extraction_mode"] == "rule_based"

    # 3. Duplicate submission returns 409 Conflict
    dup = client.post(f"/api/v1/documents/{doc.id}/jobs", headers=headers, json={})
    assert dup.status_code == 409
    assert dup.json()["error"]["code"] == "DUPLICATE_ACTIVE_JOB"

    # 4. DB-level unique lock enforcement prevents raw concurrent insert
    raw_dup = ProcessingJob(
        document_id=doc.id,
        user_id=test_user.id,
        status="queued",
        active_lock_key=active_lock_key_for_document(doc.id),
        completed_stages=[],
        processing_options={},
    )
    db.add(raw_dup)
    with pytest.raises(IntegrityError):
        db.commit()
    db.rollback()

    # 5. Manual synchronous endpoints return 409 for owner while job active, 404 for other user
    for ep in ("process", "extract", "classify"):
        conflict_res = client.post(f"/api/v1/documents/{doc.id}/{ep}", headers=headers)
        assert conflict_res.status_code == 409
        assert conflict_res.json()["error"]["code"] == "ACTIVE_PROCESSING_JOB_CONFLICT"

        unauth_res = client.post(f"/api/v1/documents/{doc.id}/{ep}", headers=_auth(other_user))
        assert unauth_res.status_code == 404


def test_job_listing_history_tenant_isolation_cancel_and_retry_endpoints(
    db: Session, test_user: User, other_user: User
) -> None:
    doc = _make_doc(
        db,
        test_user,
        with_raw_text=(
            "TAX INVOICE\n"
            "Invoice Number: INV-91\n"
            "Invoice Date: 2026-01-15\n"
            "Vendor: Star Co\n"
            "Bill To: Acme Corp\n"
            "Subtotal: $100.00\n"
            "Total Amount: $200.00\n"
            "Amount Due: $200.00"
        ),
    )
    headers = _auth(test_user)
    other_headers = _auth(other_user)

    sub = client.post(f"/api/v1/documents/{doc.id}/jobs", headers=headers, json={"extraction_mode": "rule_based"})
    assert sub.status_code == 202
    job_id = sub.json()["id"]

    # Unauthorized user blocked from viewing, retrying, cancelling, or reading history
    assert client.get(f"/api/v1/jobs/{job_id}", headers=other_headers).status_code == 404
    assert client.post(f"/api/v1/jobs/{job_id}/cancel", headers=other_headers).status_code == 404
    assert client.post(f"/api/v1/jobs/{job_id}/retry", headers=other_headers).status_code == 404
    assert client.get(f"/api/v1/jobs/{job_id}/history", headers=other_headers).status_code == 404
    assert client.get(f"/api/v1/documents/{doc.id}/jobs", headers=other_headers).status_code == 404
    assert client.get("/api/v1/jobs", headers=other_headers).json()["total"] == 0

    # Cancel queued job -> immediate cancelled; retrying a queued/cancelled job -> valid
    cancel_res = client.post(f"/api/v1/jobs/{job_id}/cancel", headers=headers)
    assert cancel_res.status_code == 200
    assert cancel_res.json()["status"] == "cancelled"

    # Double cancel on terminal job returns 409 Conflict
    assert client.post(f"/api/v1/jobs/{job_id}/cancel", headers=headers).status_code == 409

    # Retry cancelled job -> re-queued cleanly
    retry_res = client.post(f"/api/v1/jobs/{job_id}/retry", headers=headers)
    assert retry_res.status_code == 200
    assert retry_res.json()["status"] == "queued"

    # Retrying an already queued job -> 409 Conflict
    assert client.post(f"/api/v1/jobs/{job_id}/retry", headers=headers).status_code == 409

    # Claim and execute through pipeline: job succeeds while workflow sits awaiting_review (mismatched subtotal/total)
    claimed = job_service.claim_next_job(db, "worker-api-test")
    assert claimed is not None and claimed.id == job_id
    processing_pipeline.execute_job(db, job_id, "worker-api-test")

    final_job = client.get(f"/api/v1/jobs/{job_id}", headers=headers).json()
    assert final_job["status"] == "succeeded"
    assert final_job["progress_percentage"] == 100
    assert final_job["workflow_status"] == "awaiting_review"
    assert final_job["assigned_queue"] == "Human Review"

    # Cannot retry or cancel succeeded job
    assert client.post(f"/api/v1/jobs/{job_id}/retry", headers=headers).status_code == 409
    assert client.post(f"/api/v1/jobs/{job_id}/cancel", headers=headers).status_code == 409

    # Submitting a second job on the same document AFTER completion succeeds & preserves history
    sub2 = client.post(f"/api/v1/documents/{doc.id}/jobs", headers=headers, json={})
    assert sub2.status_code == 202
    assert sub2.json()["id"] != job_id

    doc_jobs = client.get(f"/api/v1/documents/{doc.id}/jobs", headers=headers).json()
    assert doc_jobs["total"] == 2
    list_res = client.get("/api/v1/jobs?status=succeeded", headers=headers).json()
    assert list_res["status_counts"]["succeeded"] >= 1
    assert list_res["status_counts"]["queued"] >= 1


def test_exponential_backoff_retry_scheduling_and_exhaustion(db: Session, test_user: User) -> None:
    assert job_service.compute_backoff_seconds(1, base_delay=5.0, max_delay=120.0) == 5.0
    assert job_service.compute_backoff_seconds(2, base_delay=5.0, max_delay=120.0) == 10.0
    assert job_service.compute_backoff_seconds(6, base_delay=5.0, max_delay=60.0) == 60.0

    assert job_service.is_transition_allowed(JobStatus.QUEUED.value, JobStatus.RUNNING.value) is True
    assert job_service.is_transition_allowed(JobStatus.SUCCEEDED.value, JobStatus.QUEUED.value) is False

    doc = _make_doc(db, test_user, with_raw_text="Invoice Number: INV-EXP-1\nVendor: Co\nTotal Amount: $10.00")
    job = job_service.create_job(db, document_id=doc.id, user_id=test_user.id, max_attempts=2)

    # Attempt 1 fails with retryable AI_TIMEOUT -> retry_scheduled
    job_service.claim_next_job(db, "w-retry-1")
    job_row = db.query(ProcessingJob).filter(ProcessingJob.id == job.id).first()
    err_code, err_msg, is_retry = processing_pipeline.classify_failure(
        AIProviderError("Timed out", provider_name="ollama", error_code="AI_TIMEOUT")
    )
    assert is_retry is True and err_code == "AI_TIMEOUT"

    # Simulate failure handler through monkeypatched execute or direct call
    cls_mod = importlib.import_module("app.services.classification_service")
    orig = cls_mod.classification_service.classify_document

    def _boom(*args, **kwargs):
        raise AIProviderError("Timed out", provider_name="ollama", error_code="AI_TIMEOUT")

    cls_mod.classification_service.classify_document = _boom
    try:
        res1 = processing_pipeline.execute_job(db, job.id, "w-retry-1")
        assert res1.status == "retry_scheduled"
        assert res1.attempt_count == 1
        assert res1.next_retry_at is not None

        # Make due immediately & claim attempt 2 -> retry exhaustion marks permanently failed!
        db.query(ProcessingJob).filter(ProcessingJob.id == job.id).update(
            {ProcessingJob.next_retry_at: None}, synchronize_session=False
        )
        db.commit()
        claimed2 = job_service.claim_next_job(db, "w-retry-2")
        assert claimed2 is not None and claimed2.attempt_count == 2

        res2 = processing_pipeline.execute_job(db, job.id, "w-retry-2")
        assert res2.status == "failed"
        assert res2.active_lock_key is None
        assert res2.error_code == "AI_TIMEOUT"
    finally:
        cls_mod.classification_service.classify_document = orig

    # /status exposes worker & job config
    st_res = client.get("/status")
    assert st_res.status_code == 200
    assert "worker_concurrency" in st_res.json()["processing"]
    assert "job_max_attempts" in st_res.json()["processing"]
