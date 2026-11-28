"""
Processing Job and Stage Execution Models (Phase 14).
Stores persistent background pipeline jobs, concurrency-safe active-document lock keys,
leases/heartbeats, retries, cooperative cancellation flags, and stage execution history.
"""
from datetime import datetime
from typing import Any, Dict, List, Optional, TYPE_CHECKING
from sqlalchemy import (
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    JSON,
    String,
    Text,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import Base

if TYPE_CHECKING:
    from app.models.document import Document
    from app.models.user import User


class ProcessingJob(Base):
    """
    Durable background processing job for unified end-to-end document execution.
    Enforces single-active-job-per-document uniqueness in MySQL via nullable unique `active_lock_key`.
    """
    __tablename__ = "processing_jobs"
    __table_args__ = {
        "mysql_charset": "utf8mb4",
        "mysql_collate": "utf8mb4_unicode_ci",
    }

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True, index=True)
    document_id: Mapped[int] = mapped_column(
        ForeignKey("documents.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    status: Mapped[str] = mapped_column(
        String(30),
        default="queued",
        index=True,
        nullable=False,
    )
    # Non-null ONLY while job is active (queued/running/retry_scheduled/cancelling).
    # Set to NULL upon reaching succeeded/failed/cancelled, allowing MySQL UNIQUE index
    # to guarantee zero concurrent active jobs for the same document while retaining history.
    active_lock_key: Mapped[Optional[str]] = mapped_column(
        String(64),
        unique=True,
        nullable=True,
    )
    current_stage: Mapped[str] = mapped_column(
        String(60),
        default="queued",
        nullable=False,
    )
    completed_stages: Mapped[List[str]] = mapped_column(
        JSON,
        nullable=False,
        default=list,
    )
    progress_percentage: Mapped[int] = mapped_column(
        Integer,
        default=0,
        server_default=text("0"),
        nullable=False,
    )
    requested_extraction_mode: Mapped[str] = mapped_column(
        String(30),
        default="rule_based",
        nullable=False,
    )
    executed_extraction_mode: Mapped[Optional[str]] = mapped_column(
        String(50),
        nullable=True,
    )
    processing_options: Mapped[Dict[str, Any]] = mapped_column(
        JSON,
        nullable=False,
        default=dict,
    )
    attempt_count: Mapped[int] = mapped_column(
        Integer,
        default=0,
        server_default=text("0"),
        nullable=False,
    )
    max_attempts: Mapped[int] = mapped_column(
        Integer,
        default=3,
        server_default=text("3"),
        nullable=False,
    )
    error_code: Mapped[Optional[str]] = mapped_column(String(80), nullable=True)
    error_message: Mapped[Optional[str]] = mapped_column(String(1000), nullable=True)
    worker_id: Mapped[Optional[str]] = mapped_column(String(120), index=True, nullable=True)
    heartbeat_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    lease_expires_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True),
        index=True,
        nullable=True,
    )
    next_retry_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True),
        index=True,
        nullable=True,
    )
    cancellation_requested: Mapped[bool] = mapped_column(
        Boolean,
        default=False,
        server_default=text("0"),
        nullable=False,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )
    started_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )
    completed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)

    # Relationships
    document: Mapped["Document"] = relationship("Document", back_populates="jobs")
    owner: Mapped["User"] = relationship("User")
    stages: Mapped[List["ProcessingJobStage"]] = relationship(
        "ProcessingJobStage",
        back_populates="job",
        cascade="all, delete-orphan",
        passive_deletes=True,
        order_by="ProcessingJobStage.id.asc()",
    )

    def __repr__(self) -> str:
        return (
            f"<ProcessingJob(id={self.id}, doc_id={self.document_id}, "
            f"status='{self.status}', stage='{self.current_stage}', progress={self.progress_percentage}%)>"
        )


class ProcessingJobStage(Base):
    """
    Granular per-attempt stage execution log for ProcessingJob progress & audit history.
    """
    __tablename__ = "processing_job_stages"
    __table_args__ = {
        "mysql_charset": "utf8mb4",
        "mysql_collate": "utf8mb4_unicode_ci",
    }

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True, index=True)
    job_id: Mapped[int] = mapped_column(
        ForeignKey("processing_jobs.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    document_id: Mapped[int] = mapped_column(
        ForeignKey("documents.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    attempt_number: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    stage_name: Mapped[str] = mapped_column(String(60), index=True, nullable=False)
    status: Mapped[str] = mapped_column(String(30), index=True, nullable=False)  # running|completed|skipped|failed|cancelled
    message: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    duration_ms: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    stage_metadata: Mapped[Optional[Dict[str, Any]]] = mapped_column(JSON, nullable=True)
    started_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )

    # Relationships
    job: Mapped["ProcessingJob"] = relationship("ProcessingJob", back_populates="stages")

    def __repr__(self) -> str:
        return (
            f"<ProcessingJobStage(id={self.id}, job_id={self.job_id}, "
            f"attempt={self.attempt_number}, stage='{self.stage_name}', status='{self.status}')>"
        )
