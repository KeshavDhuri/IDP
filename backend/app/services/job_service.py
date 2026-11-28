"""
Background Processing Job Lifecycle Service (Phase 14).

Manages durable job creation, DB-backed duplicate-active-job prevention, state
transition validation, atomic MySQL 8.0 claiming (`FOR UPDATE SKIP LOCKED` +
conditional update), lease recovery, backoff calculation, cooperative
cancellation, and user-isolated queries.
"""
from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone
from enum import Enum
from typing import Any, Dict, List, Optional, Set, Tuple

from sqlalchemy import func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.exceptions import (
    ConflictException,
    ResourceNotFoundError,
    ValidationException,
)
from app.models.document import Document
from app.models.job import ProcessingJob, ProcessingJobStage
from app.processors.classification import SUPPORTED_DOCUMENT_CATEGORIES
from app.processors.extraction import ExtractionMode, SUPPORTED_EXTRACTION_MODES

logger = logging.getLogger("idp.services.job")
settings = get_settings()


class JobStatus(str, Enum):
    """Explicit background job lifecycle states (distinct from document/workflow states)."""
    QUEUED = "queued"
    RUNNING = "running"
    RETRY_SCHEDULED = "retry_scheduled"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    CANCELLING = "cancelling"
    CANCELLED = "cancelled"


SUPPORTED_JOB_STATUSES: List[str] = [s.value for s in JobStatus]
ACTIVE_JOB_STATUSES: Set[str] = {
    JobStatus.QUEUED.value,
    JobStatus.RUNNING.value,
    JobStatus.RETRY_SCHEDULED.value,
    JobStatus.CANCELLING.value,
}
TERMINAL_JOB_STATUSES: Set[str] = {
    JobStatus.SUCCEEDED.value,
    JobStatus.FAILED.value,
    JobStatus.CANCELLED.value,
}

# Explicit state transition graph
ALLOWED_JOB_TRANSITIONS: Dict[str, Set[str]] = {
    JobStatus.QUEUED.value: {
        JobStatus.RUNNING.value,
        JobStatus.CANCELLING.value,
        JobStatus.CANCELLED.value,
        JobStatus.FAILED.value,
    },
    JobStatus.RUNNING.value: {
        JobStatus.SUCCEEDED.value,
        JobStatus.FAILED.value,
        JobStatus.RETRY_SCHEDULED.value,
        JobStatus.CANCELLING.value,
        JobStatus.CANCELLED.value,
    },
    JobStatus.RETRY_SCHEDULED.value: {
        JobStatus.RUNNING.value,
        JobStatus.QUEUED.value,
        JobStatus.CANCELLING.value,
        JobStatus.CANCELLED.value,
        JobStatus.FAILED.value,
    },
    JobStatus.CANCELLING.value: {
        JobStatus.CANCELLED.value,
        JobStatus.FAILED.value,
        JobStatus.SUCCEEDED.value,
        JobStatus.RETRY_SCHEDULED.value,
    },
    JobStatus.FAILED.value: {
        JobStatus.QUEUED.value,
    },
    JobStatus.CANCELLED.value: {
        JobStatus.QUEUED.value,
    },
    JobStatus.SUCCEEDED.value: set(),
}


def utcnow_naive() -> datetime:
    """Returns current UTC naive datetime matching MySQL DateTime storage."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


def active_lock_key_for_document(document_id: int) -> str:
    return f"doc:{document_id}"


class JobService:
    """Coordinates job CRUD, concurrency-safe claiming, lease checks, and cancellation."""

    @staticmethod
    def is_transition_allowed(current_status: str, target_status: str) -> bool:
        if current_status == target_status:
            return True
        return target_status in ALLOWED_JOB_TRANSITIONS.get(current_status, set())

    @staticmethod
    def compute_backoff_seconds(
        attempt_count: int,
        *,
        base_delay: Optional[float] = None,
        max_delay: Optional[float] = None,
    ) -> float:
        cfg = get_settings()
        base = base_delay if base_delay is not None else float(cfg.JOB_RETRY_BASE_DELAY_SECONDS)
        cap = max_delay if max_delay is not None else float(cfg.JOB_RETRY_MAX_DELAY_SECONDS)
        exponent = max(attempt_count - 1, 0)
        return round(min(max(base, 0.5) * (2 ** exponent), max(cap, base)), 2)

    @staticmethod
    def resolve_and_validate_mode(requested_mode: Optional[str]) -> str:
        cfg = get_settings()
        if requested_mode is None or not str(requested_mode).strip():
            if getattr(cfg, "AI_EXTRACTION_ENABLED", False):
                default_m = (getattr(cfg, "AI_DEFAULT_MODE", ExtractionMode.HYBRID.value) or ExtractionMode.HYBRID.value).strip().lower()
                return default_m if default_m in SUPPORTED_EXTRACTION_MODES else ExtractionMode.HYBRID.value
            return ExtractionMode.RULE_BASED.value

        normalized = str(requested_mode).strip().lower()
        if normalized not in SUPPORTED_EXTRACTION_MODES:
            raise ValidationException(
                message=f"Unsupported extraction_mode '{requested_mode}'.",
                details={"allowed_modes": list(SUPPORTED_EXTRACTION_MODES)},
            )
        return normalized

    @staticmethod
    def validate_category_override(category: Optional[str]) -> Optional[str]:
        if category is None:
            return None
        normalized = category.strip().lower()
        if normalized not in SUPPORTED_DOCUMENT_CATEGORIES:
            raise ValidationException(
                message=f"Unsupported document category '{category}'.",
                details={"allowed_categories": list(SUPPORTED_DOCUMENT_CATEGORIES)},
            )
        return normalized

    def _get_owned_document(
        self,
        db: Session,
        document_id: int,
        user_id: int,
        *,
        for_update: bool = False,
    ) -> Document:
        q = db.query(Document).filter(Document.id == document_id, Document.user_id == user_id)
        if for_update:
            q = q.with_for_update()
        doc = q.first()
        if not doc:
            raise ResourceNotFoundError(resource_name="Document", resource_id=document_id)
        return doc

    def get_active_job_for_document(self, db: Session, document_id: int) -> Optional[ProcessingJob]:
        return (
            db.query(ProcessingJob)
            .populate_existing()
            .filter(
                ProcessingJob.document_id == document_id,
                ProcessingJob.status.in_(ACTIVE_JOB_STATUSES),
            )
            .order_by(ProcessingJob.id.desc())
            .first()
        )

    def ensure_no_active_job(self, db: Session, document_id: int) -> None:
        active = self.get_active_job_for_document(db, document_id)
        if active is not None:
            raise ConflictException(
                message=(
                    f"Document #{document_id} already has an active background processing job "
                    f"(#{active.id}, status='{active.status}')."
                ),
                error_code="ACTIVE_PROCESSING_JOB_CONFLICT",
                details={"document_id": document_id, "active_job_id": active.id, "job_status": active.status},
            )

    def create_job(
        self,
        db: Session,
        *,
        document_id: int,
        user_id: int,
        extraction_mode: Optional[str] = None,
        force_reprocess: bool = False,
        category: Optional[str] = None,
        max_attempts: Optional[int] = None,
    ) -> ProcessingJob:
        """
        Creates a durable queued ProcessingJob for an owned document while enforcing
        database-level active-job uniqueness.
        """
        cfg = get_settings()
        doc = self._get_owned_document(db, document_id, user_id, for_update=True)
        if doc.is_archived:
            db.rollback()
            raise ConflictException(
                message=f"Document #{doc.id} is archived. Restore it before submitting processing jobs.",
                error_code="DOCUMENT_ARCHIVED",
                details={"document_id": doc.id},
            )
        mode = self.resolve_and_validate_mode(extraction_mode)
        cat_override = self.validate_category_override(category)

        existing_active = self.get_active_job_for_document(db, doc.id)
        if existing_active is not None:
            raise ConflictException(
                message=(
                    f"An active processing job (#{existing_active.id}, status='{existing_active.status}') "
                    f"already exists for document #{doc.id}."
                ),
                error_code="DUPLICATE_ACTIVE_JOB",
                details={
                    "document_id": doc.id,
                    "active_job_id": existing_active.id,
                    "status": existing_active.status,
                },
            )

        attempts_limit = max(1, int(max_attempts if max_attempts is not None else cfg.JOB_MAX_ATTEMPTS))
        options: Dict[str, Any] = {
            "force_reprocess": bool(force_reprocess),
        }
        if cat_override is not None:
            options["category_override"] = cat_override

        job = ProcessingJob(
            document_id=doc.id,
            user_id=user_id,
            status=JobStatus.QUEUED.value,
            active_lock_key=active_lock_key_for_document(doc.id),
            current_stage="queued",
            completed_stages=[],
            progress_percentage=0,
            requested_extraction_mode=mode,
            executed_extraction_mode=None,
            processing_options=options,
            attempt_count=0,
            max_attempts=attempts_limit,
            cancellation_requested=False,
        )
        db.add(job)
        try:
            db.commit()
            db.refresh(job)
            logger.info(
                "Created ProcessingJob #%d for doc_id=%d (user_id=%d, mode='%s')",
                job.id,
                doc.id,
                user_id,
                mode,
            )
            return job
        except IntegrityError as exc:
            db.rollback()
            concurrent = self.get_active_job_for_document(db, doc.id)
            raise ConflictException(
                message=f"Concurrent active job conflict for document #{doc.id}.",
                error_code="DUPLICATE_ACTIVE_JOB",
                details={
                    "document_id": doc.id,
                    "active_job_id": concurrent.id if concurrent else None,
                },
            ) from exc

    def get_job(self, db: Session, job_id: int, user_id: int) -> ProcessingJob:
        job = (
            db.query(ProcessingJob)
            .populate_existing()
            .filter(ProcessingJob.id == job_id, ProcessingJob.user_id == user_id)
            .first()
        )
        if not job:
            raise ResourceNotFoundError(resource_name="ProcessingJob", resource_id=job_id)
        return job

    def list_document_jobs(self, db: Session, document_id: int, user_id: int) -> List[ProcessingJob]:
        doc = self._get_owned_document(db, document_id, user_id)
        return (
            db.query(ProcessingJob)
            .populate_existing()
            .filter(ProcessingJob.document_id == doc.id, ProcessingJob.user_id == user_id)
            .order_by(ProcessingJob.id.desc())
            .all()
        )

    def list_user_jobs(
        self,
        db: Session,
        user_id: int,
        *,
        status: Optional[str] = None,
        document_id: Optional[int] = None,
        skip: int = 0,
        limit: int = 50,
    ) -> Tuple[List[Dict[str, Any]], int, Dict[str, int]]:
        """
        Lists user jobs enriched with safe document & workflow summary fields,
        alongside aggregate persisted status counts.
        """
        if status is not None and status not in SUPPORTED_JOB_STATUSES:
            raise ValidationException(
                message=f"Unsupported job status filter '{status}'.",
                details={"allowed_statuses": SUPPORTED_JOB_STATUSES},
            )

        status_counts: Dict[str, int] = {s: 0 for s in SUPPORTED_JOB_STATUSES}
        count_rows = (
            db.query(ProcessingJob.status, func.count(ProcessingJob.id))
            .filter(ProcessingJob.user_id == user_id)
            .group_by(ProcessingJob.status)
            .all()
        )
        for st_val, cnt in count_rows:
            status_counts[st_val] = int(cnt)

        query = db.query(ProcessingJob).filter(ProcessingJob.user_id == user_id)
        if status is not None:
            query = query.filter(ProcessingJob.status == status)
        if document_id is not None:
            query = query.filter(ProcessingJob.document_id == document_id)

        total = query.count()
        jobs = (
            query.order_by(ProcessingJob.id.desc())
            .offset(skip)
            .limit(limit)
            .all()
        )

        # Preload document metadata safely (avoids detached lazy lookups)
        doc_ids = {j.document_id for j in jobs}
        docs_by_id: Dict[int, Document] = {}
        if doc_ids:
            for doc in db.query(Document).filter(Document.id.in_(doc_ids)).all():
                docs_by_id[doc.id] = doc

        enriched: List[Dict[str, Any]] = []
        for j in jobs:
            doc = docs_by_id.get(j.document_id)
            enriched.append(
                {
                    "job": j,
                    "filename": doc.filename if doc else None,
                    "document_status": doc.status if doc else None,
                    "document_type": doc.document_type if doc else None,
                    "workflow_status": doc.workflow_status if doc else None,
                    "assigned_queue": doc.assigned_queue if doc else None,
                }
            )
        return enriched, total, status_counts

    def get_job_history(self, db: Session, job_id: int, user_id: int) -> List[ProcessingJobStage]:
        job = self.get_job(db, job_id, user_id)
        return (
            db.query(ProcessingJobStage)
            .filter(ProcessingJobStage.job_id == job.id)
            .order_by(ProcessingJobStage.id.asc())
            .all()
        )

    def cancel_job(self, db: Session, job_id: int, user_id: int) -> ProcessingJob:
        """
        Requests cancellation cooperatively:
        - `queued` / `retry_scheduled` -> cancelled immediately & releases active lock.
        - `running` -> transitions to `cancelling` with `cancellation_requested=True`.
        - `terminal` -> raises 409 ConflictException.
        """
        job = self.get_job(db, job_id, user_id)
        if job.status in TERMINAL_JOB_STATUSES:
            raise ConflictException(
                message=f"Cannot cancel job #{job.id} in terminal status '{job.status}'.",
                error_code="INVALID_JOB_TRANSITION",
                details={"job_id": job.id, "status": job.status},
            )

        now = utcnow_naive()
        if job.status in {JobStatus.QUEUED.value, JobStatus.RETRY_SCHEDULED.value}:
            updated = (
                db.query(ProcessingJob)
                .filter(
                    ProcessingJob.id == job.id,
                    ProcessingJob.status.in_([JobStatus.QUEUED.value, JobStatus.RETRY_SCHEDULED.value]),
                )
                .update(
                    {
                        ProcessingJob.status: JobStatus.CANCELLED.value,
                        ProcessingJob.active_lock_key: None,
                        ProcessingJob.cancellation_requested: True,
                        ProcessingJob.completed_at: now,
                        ProcessingJob.error_code: "JOB_CANCELLED",
                        ProcessingJob.error_message: "Cancelled by user prior to execution.",
                        ProcessingJob.next_retry_at: None,
                    },
                    synchronize_session=False,
                )
            )
            db.commit()
            if updated == 1:
                db.expire(job)
                db.refresh(job)
                return job
            # Concurrent worker might have just claimed it -> fall through to running check
            db.expire(job)
            db.refresh(job)

        if job.status in {JobStatus.RUNNING.value, JobStatus.CANCELLING.value}:
            job.status = JobStatus.CANCELLING.value
            job.cancellation_requested = True
            db.commit()
            db.refresh(job)
            return job

        raise ConflictException(
            message=f"Cannot cancel job #{job.id} in status '{job.status}'.",
            error_code="INVALID_JOB_TRANSITION",
            details={"job_id": job.id, "status": job.status},
        )

    def retry_job(self, db: Session, job_id: int, user_id: int) -> ProcessingJob:
        """
        Retries an eligible `failed` or `cancelled` job, enforcing transition rules
        and single-active-job uniqueness per document.
        """
        job = self.get_job(db, job_id, user_id)
        doc = self._get_owned_document(db, job.document_id, user_id, for_update=True)
        if doc.is_archived:
            db.rollback()
            raise ConflictException(
                message=f"Document #{doc.id} is archived. Restore it before retrying jobs.",
                error_code="DOCUMENT_ARCHIVED",
                details={"document_id": doc.id},
            )
        if not self.is_transition_allowed(job.status, JobStatus.QUEUED.value):
            raise ConflictException(
                message=f"Job #{job.id} in status '{job.status}' cannot be retried.",
                error_code="INVALID_JOB_TRANSITION",
                details={"job_id": job.id, "status": job.status},
            )

        self.ensure_no_active_job(db, job.document_id)

        job.status = JobStatus.QUEUED.value
        job.active_lock_key = active_lock_key_for_document(job.document_id)
        job.current_stage = "queued"
        job.completed_stages = []
        job.progress_percentage = 0
        job.error_code = None
        job.error_message = None
        job.worker_id = None
        job.heartbeat_at = None
        job.lease_expires_at = None
        job.next_retry_at = None
        job.cancellation_requested = False
        job.completed_at = None
        if job.attempt_count >= job.max_attempts:
            job.max_attempts = job.attempt_count + 1

        try:
            db.commit()
            db.refresh(job)
            return job
        except IntegrityError as exc:
            db.rollback()
            raise ConflictException(
                message=f"Another active job already exists for document #{job.document_id}.",
                error_code="DUPLICATE_ACTIVE_JOB",
                details={"document_id": job.document_id},
            ) from exc

    # -------------------------------------------------------------------------
    # Worker Claiming, Leases, Heartbeats & Crash Recovery
    # -------------------------------------------------------------------------

    def recover_stale_jobs(
        self,
        db: Session,
        *,
        now: Optional[datetime] = None,
    ) -> int:
        """
        Detects expired leases left by crashed workers/restarts and either schedules
        a backoff retry or finalizes failure/cancellation safely without race conditions.
        """
        cur_time = now or utcnow_naive()
        stale_jobs = (
            db.query(ProcessingJob)
            .filter(
                ProcessingJob.status.in_([JobStatus.RUNNING.value, JobStatus.CANCELLING.value]),
                ProcessingJob.lease_expires_at.isnot(None),
                ProcessingJob.lease_expires_at < cur_time,
            )
            .with_for_update(skip_locked=True)
            .all()
        )
        recovered = 0
        for stale in stale_jobs:
            if stale.cancellation_requested or stale.status == JobStatus.CANCELLING.value:
                res = (
                    db.query(ProcessingJob)
                    .filter(
                        ProcessingJob.id == stale.id,
                        ProcessingJob.status.in_([JobStatus.RUNNING.value, JobStatus.CANCELLING.value]),
                        ProcessingJob.lease_expires_at < cur_time,
                    )
                    .update(
                        {
                            ProcessingJob.status: JobStatus.CANCELLED.value,
                            ProcessingJob.active_lock_key: None,
                            ProcessingJob.worker_id: None,
                            ProcessingJob.lease_expires_at: None,
                            ProcessingJob.completed_at: cur_time,
                            ProcessingJob.error_code: "JOB_CANCELLED",
                            ProcessingJob.error_message: "Cancellation finalized after worker lease expired.",
                        },
                        synchronize_session=False,
                    )
                )
            elif stale.attempt_count < stale.max_attempts:
                delay = self.compute_backoff_seconds(stale.attempt_count)
                retry_at = cur_time + timedelta(seconds=delay)
                res = (
                    db.query(ProcessingJob)
                    .filter(
                        ProcessingJob.id == stale.id,
                        ProcessingJob.status == JobStatus.RUNNING.value,
                        ProcessingJob.lease_expires_at < cur_time,
                    )
                    .update(
                        {
                            ProcessingJob.status: JobStatus.RETRY_SCHEDULED.value,
                            ProcessingJob.worker_id: None,
                            ProcessingJob.lease_expires_at: None,
                            ProcessingJob.next_retry_at: retry_at,
                            ProcessingJob.error_code: "WORKER_LEASE_EXPIRED",
                            ProcessingJob.error_message: (
                                "Previous worker heartbeat timed out; automatic retry scheduled."
                            ),
                        },
                        synchronize_session=False,
                    )
                )
            else:
                res = (
                    db.query(ProcessingJob)
                    .filter(
                        ProcessingJob.id == stale.id,
                        ProcessingJob.status == JobStatus.RUNNING.value,
                        ProcessingJob.lease_expires_at < cur_time,
                    )
                    .update(
                        {
                            ProcessingJob.status: JobStatus.FAILED.value,
                            ProcessingJob.active_lock_key: None,
                            ProcessingJob.worker_id: None,
                            ProcessingJob.lease_expires_at: None,
                            ProcessingJob.completed_at: cur_time,
                            ProcessingJob.error_code: "WORKER_LEASE_EXPIRED",
                            ProcessingJob.error_message: (
                                "Worker lease expired and maximum retry attempts exhausted."
                            ),
                        },
                        synchronize_session=False,
                    )
                )
            if res == 1:
                recovered += 1

        if recovered > 0:
            db.commit()
            db.expire_all()
            logger.warning("Recovered %d abandoned/stale processing job(s).", recovered)
        else:
            db.rollback()
        return recovered

    def claim_next_job(
        self,
        db: Session,
        worker_id: str,
        *,
        lease_seconds: Optional[float] = None,
    ) -> Optional[ProcessingJob]:
        """
        Atomically claims the next eligible `queued` or due `retry_scheduled` job
        for `worker_id` using MySQL `FOR UPDATE SKIP LOCKED` + conditional state check.
        """
        cfg = get_settings()
        lease_dur = float(lease_seconds if lease_seconds is not None else cfg.JOB_LEASE_TIMEOUT_SECONDS)
        now = utcnow_naive()
        lease_exp = now + timedelta(seconds=lease_dur)

        candidate = (
            db.query(ProcessingJob)
            .filter(
                (ProcessingJob.status == JobStatus.QUEUED.value)
                | (
                    (ProcessingJob.status == JobStatus.RETRY_SCHEDULED.value)
                    & (
                        ProcessingJob.next_retry_at.is_(None)
                        | (ProcessingJob.next_retry_at <= now)
                    )
                )
            )
            .order_by(ProcessingJob.created_at.asc(), ProcessingJob.id.asc())
            .with_for_update(skip_locked=True)
            .first()
        )
        if candidate is None:
            db.rollback()
            return None

        # Conditional atomic claim verification
        next_attempt = int(candidate.attempt_count or 0) + 1
        updated = (
            db.query(ProcessingJob)
            .filter(
                ProcessingJob.id == candidate.id,
                ProcessingJob.status.in_([JobStatus.QUEUED.value, JobStatus.RETRY_SCHEDULED.value]),
            )
            .update(
                {
                    ProcessingJob.status: JobStatus.RUNNING.value,
                    ProcessingJob.worker_id: worker_id,
                    ProcessingJob.heartbeat_at: now,
                    ProcessingJob.lease_expires_at: lease_exp,
                    ProcessingJob.started_at: candidate.started_at or now,
                    ProcessingJob.attempt_count: next_attempt,
                    ProcessingJob.next_retry_at: None,
                    ProcessingJob.current_stage: "document_validation",
                    ProcessingJob.progress_percentage: 0,
                    ProcessingJob.completed_stages: [],
                    ProcessingJob.error_code: None,
                    ProcessingJob.error_message: None,
                },
                synchronize_session=False,
            )
        )
        db.commit()
        if updated != 1:
            return None

        db.expire(candidate)
        claimed = (
            db.query(ProcessingJob)
            .populate_existing()
            .filter(ProcessingJob.id == candidate.id)
            .first()
        )
        return claimed

    def refresh_heartbeat(
        self,
        db: Session,
        job_id: int,
        worker_id: str,
        *,
        lease_seconds: Optional[float] = None,
    ) -> bool:
        """Renews worker lease iff `worker_id` still owns this active job."""
        cfg = get_settings()
        lease_dur = float(lease_seconds if lease_seconds is not None else cfg.JOB_LEASE_TIMEOUT_SECONDS)
        now = utcnow_naive()
        lease_exp = now + timedelta(seconds=lease_dur)

        updated = (
            db.query(ProcessingJob)
            .filter(
                ProcessingJob.id == job_id,
                ProcessingJob.worker_id == worker_id,
                ProcessingJob.status.in_([JobStatus.RUNNING.value, JobStatus.CANCELLING.value]),
            )
            .update(
                {
                    ProcessingJob.heartbeat_at: now,
                    ProcessingJob.lease_expires_at: lease_exp,
                },
                synchronize_session=False,
            )
        )
        db.commit()
        return updated == 1

    def check_worker_control_state(
        self,
        db: Session,
        job_id: int,
        worker_id: str,
    ) -> Tuple[bool, bool]:
        """
        Verifies whether `worker_id` still owns the lease and whether cancellation was requested.
        Always queries fresh DB state so external cancellations or lease expirations are observed.
        Returns `(owns_lease, cancellation_requested)`.
        """
        job = (
            db.query(ProcessingJob)
            .populate_existing()
            .filter(ProcessingJob.id == job_id)
            .first()
        )
        if not job or job.worker_id != worker_id:
            return False, False
        if job.status not in {JobStatus.RUNNING.value, JobStatus.CANCELLING.value}:
            return False, bool(job.cancellation_requested)
        if job.lease_expires_at is not None and job.lease_expires_at < utcnow_naive():
            return False, bool(job.cancellation_requested or job.status == JobStatus.CANCELLING.value)
        return True, bool(job.cancellation_requested or job.status == JobStatus.CANCELLING.value)

    def acquire_lease_fence(
        self,
        db: Session,
        job_id: int,
        worker_id: str,
        *,
        lease_seconds: Optional[float] = None,
    ) -> bool:
        """
        Transactionally fences a domain commit in the caller's open DB transaction.
        Executes a conditional UPDATE on `processing_jobs` requiring active ownership
        and an unexpired lease, acquiring an InnoDB row lock held until `db.commit()`.
        Returns True iff this worker still owns a valid lease; False otherwise.
        """
        cfg = get_settings()
        lease_dur = float(lease_seconds if lease_seconds is not None else cfg.JOB_LEASE_TIMEOUT_SECONDS)
        now = utcnow_naive()
        lease_exp = now + timedelta(seconds=lease_dur)

        updated = (
            db.query(ProcessingJob)
            .filter(
                ProcessingJob.id == job_id,
                ProcessingJob.worker_id == worker_id,
                ProcessingJob.status.in_([JobStatus.RUNNING.value, JobStatus.CANCELLING.value]),
                (ProcessingJob.lease_expires_at.is_(None) | (ProcessingJob.lease_expires_at >= now)),
            )
            .update(
                {
                    ProcessingJob.heartbeat_at: now,
                    ProcessingJob.lease_expires_at: lease_exp,
                },
                synchronize_session=False,
            )
        )
        return updated == 1


job_service = JobService()
