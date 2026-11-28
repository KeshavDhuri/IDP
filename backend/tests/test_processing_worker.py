from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
import importlib
import threading
import time
import uuid
from typing import Generator, List

import pytest
from sqlalchemy.orm import Session

from app.core.security import get_password_hash
from app.database.session import SessionLocal
from app.models.classification import DocumentClassification
from app.models.document import Document
from app.models.extraction import DocumentExtraction, ExtractedField
from app.models.job import ProcessingJob, ProcessingJobStage
from app.models.log import ProcessingLog
from app.models.user import User
from app.models.workflow import DocumentWorkflow, WorkflowHistory
from app.services.job_service import job_service, utcnow_naive
from app.services.processing_pipeline import processing_pipeline
from app.worker import WorkerRunner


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
        email=f"worker_user_{uuid.uuid4().hex[:8]}@example.com",
        hashed_password=get_password_hash("WorkerPass123!"),
        full_name="Worker Tester",
        is_active=True,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    yield user

    db.rollback()
    doc_ids = [d.id for d in db.query(Document.id).filter(Document.user_id == user.id).all()]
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
        db.query(Document).filter(Document.user_id == user.id).delete(synchronize_session=False)
    db.query(User).filter(User.id == user.id).delete(synchronize_session=False)
    db.commit()


def _create_ready_doc(db: Session, user: User, name: str = "worker_sample.pdf") -> Document:
    doc = Document(
        user_id=user.id,
        filename=name,
        stored_filename=f"{uuid.uuid4().hex}_{name}",
        file_path=f"storage/uploads/{uuid.uuid4().hex}_{name}",
        file_size=256,
        mime_type="application/pdf",
        status="completed",
        document_type="unknown",
    )
    db.add(doc)
    db.commit()
    db.refresh(doc)

    db.add(
        DocumentExtraction(
            document_id=doc.id,
            raw_text="Invoice Number: INV-WK-1\nVendor: BlueSky Inc\nSubtotal: $200.00\nTotal Amount: $200.00",
            extraction_method="pymupdf",
            processing_time_ms=3.0,
        )
    )
    db.commit()
    return doc


def test_worker_runner_processes_job_and_stops_cleanly(db: Session, test_user: User) -> None:
    doc = _create_ready_doc(db, test_user)
    job = job_service.create_job(db, document_id=doc.id, user_id=test_user.id, extraction_mode="rule_based")

    runner = WorkerRunner(concurrency=1, poll_interval=0.05, lease_timeout=30.0, heartbeat_interval=0)
    processed_count = runner.run_until_idle(max_cycles=5)
    assert processed_count == 1

    db.rollback()
    db.expire_all()
    finished = job_service.get_job(db, job.id, test_user.id)
    assert finished.status == "succeeded"
    assert finished.progress_percentage == 100
    assert finished.completed_at is not None

    # Verify graceful stop on background run_forever loop
    runner2 = WorkerRunner(concurrency=1, poll_interval=0.05, heartbeat_interval=0)
    t = threading.Thread(target=runner2.run_forever, daemon=True)
    t.start()
    time.sleep(0.15)
    runner2.stop()
    t.join(timeout=3.0)
    assert not t.is_alive()


def test_concurrent_worker_claims_prevent_duplicate_execution(db: Session, test_user: User) -> None:
    doc = _create_ready_doc(db, test_user, name="concurrent_claim.pdf")
    job = job_service.create_job(db, document_id=doc.id, user_id=test_user.id, extraction_mode="rule_based")

    def _attempt_claim(idx: int) -> int | None:
        local_db = SessionLocal()
        try:
            claimed = job_service.claim_next_job(local_db, f"concurrent-w-{idx}", lease_seconds=30.0)
            return claimed.id if claimed else None
        finally:
            local_db.close()

    with ThreadPoolExecutor(max_workers=6) as pool:
        results = list(pool.map(_attempt_claim, range(6)))

    successful_claims = [r for r in results if r == job.id]
    assert len(successful_claims) == 1

    # Finish claimed job so fixture cleanup leaves clean state
    db.rollback()
    db.expire_all()
    claimed_row = db.query(ProcessingJob).filter(ProcessingJob.id == job.id).first()
    assert claimed_row is not None and claimed_row.worker_id is not None
    processing_pipeline.execute_job(db, job.id, claimed_row.worker_id)
    db.expire_all()
    assert job_service.get_job(db, job.id, test_user.id).status == "succeeded"


def test_cooperative_cancellation_during_running_pipeline(
    db: Session, test_user: User, monkeypatch: pytest.MonkeyPatch
) -> None:
    doc = _create_ready_doc(db, test_user, name="cancel_running.pdf")
    job = job_service.create_job(db, document_id=doc.id, user_id=test_user.id, extraction_mode="rule_based")
    job_service.claim_next_job(db, "worker-cancel-1")

    cls_mod = importlib.import_module("app.services.classification_service")
    orig_classify = cls_mod.classification_service.classify_document

    # Simulate user calling cancel API while classification stage starts running
    def _cancel_midflight(*args, **kwargs):
        cancel_db = SessionLocal()
        try:
            job_service.cancel_job(cancel_db, job.id, test_user.id)
        finally:
            cancel_db.close()
        return orig_classify(*args, **kwargs)

    monkeypatch.setattr(cls_mod.classification_service, "classify_document", _cancel_midflight)
    res = processing_pipeline.execute_job(db, job.id, "worker-cancel-1")

    assert res.status == "cancelled"
    assert res.active_lock_key is None
    assert res.error_code == "JOB_CANCELLED"
    # Workflow routing stage must NOT have executed after cancellation at stage boundary
    hist = job_service.get_job_history(db, job.id, test_user.id)
    assert "workflow_routing" not in [h.stage_name for h in hist]
    assert any(h.stage_name == "cancelled" and h.status == "cancelled" for h in hist)


def test_worker_lease_expiration_recovery_and_stale_worker_prevention(db: Session, test_user: User) -> None:
    doc = _create_ready_doc(db, test_user, name="stale_lease.pdf")
    job = job_service.create_job(db, document_id=doc.id, user_id=test_user.id, extraction_mode="rule_based", max_attempts=3)

    # 1. Old crashed worker claims job with an expired lease timestamp
    job_service.claim_next_job(db, "crashed-worker-old", lease_seconds=1.0)
    db.query(ProcessingJob).filter(ProcessingJob.id == job.id).update(
        {ProcessingJob.lease_expires_at: utcnow_naive() - timedelta(seconds=60)},
        synchronize_session=False,
    )
    db.commit()

    # 2. Healthy worker recovers expired lease -> schedules retry cleanly
    recovered = job_service.recover_stale_jobs(db)
    assert recovered >= 1
    db.expire_all()
    rec_job = job_service.get_job(db, job.id, test_user.id)
    assert rec_job.status == "retry_scheduled"
    assert rec_job.error_code == "WORKER_LEASE_EXPIRED"

    # Make due immediately and let healthy worker-new reclaim and finish
    db.query(ProcessingJob).filter(ProcessingJob.id == job.id).update(
        {ProcessingJob.next_retry_at: utcnow_naive() - timedelta(seconds=1)},
        synchronize_session=False,
    )
    db.commit()
    claimed_new = job_service.claim_next_job(db, "healthy-worker-new", lease_seconds=60.0)
    assert claimed_new is not None and claimed_new.worker_id == "healthy-worker-new"

    # 3. Stale zombie worker attempting to run or record stages MUST be rejected without mutating DB!
    processing_pipeline.execute_job(db, job.id, "crashed-worker-old")
    db.expire_all()
    still_healthy = job_service.get_job(db, job.id, test_user.id)
    assert still_healthy.worker_id == "healthy-worker-new"
    assert still_healthy.status == "running"

    # Healthy worker completes successfully
    done = processing_pipeline.execute_job(db, job.id, "healthy-worker-new")
    assert done.status == "succeeded"
    assert done.attempt_count == 2
