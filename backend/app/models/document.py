"""
Document Model.
Represents uploaded documents (Invoices, Resumes, Receipts) and their processing state.
"""
from datetime import datetime
from typing import List, Optional, TYPE_CHECKING
from sqlalchemy import String, BigInteger, Float, Boolean, DateTime, ForeignKey, func, text, inspect as sa_inspect
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import Base

if TYPE_CHECKING:
    from app.models.user import User
    from app.models.extraction import DocumentExtraction
    from app.models.log import ProcessingLog
    from app.models.classification import DocumentClassification
    from app.models.workflow import DocumentWorkflow
    from app.models.job import ProcessingJob
    from app.models.search import DocumentSearchIndex


class Document(Base):
    """
    Document entity definition.
    """
    __tablename__ = "documents"
    __table_args__ = {
        "mysql_charset": "utf8mb4",
        "mysql_collate": "utf8mb4_unicode_ci",
    }

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True, index=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    filename: Mapped[str] = mapped_column(String(255), nullable=False)
    display_name: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    stored_filename: Mapped[str] = mapped_column(String(255), unique=True, index=True, nullable=False)
    file_path: Mapped[str] = mapped_column(String(512), nullable=False)
    file_size: Mapped[int] = mapped_column(BigInteger, nullable=False)
    mime_type: Mapped[str] = mapped_column(String(100), nullable=False)
    status: Mapped[str] = mapped_column(String(50), default="uploaded", index=True, nullable=False)
    document_type: Mapped[str] = mapped_column(String(50), default="unknown", index=True, nullable=False)
    classification_confidence: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    is_archived: Mapped[bool] = mapped_column(
        Boolean,
        default=False,
        server_default=text("0"),
        index=True,
        nullable=False,
    )
    archived_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )

    # Relationships
    user: Mapped["User"] = relationship("User", back_populates="documents")
    extractions: Mapped[List["DocumentExtraction"]] = relationship(
        "DocumentExtraction",
        back_populates="document",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
    logs: Mapped[List["ProcessingLog"]] = relationship(
        "ProcessingLog",
        back_populates="document",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
    classification: Mapped[Optional["DocumentClassification"]] = relationship(
        "DocumentClassification",
        back_populates="document",
        cascade="all, delete-orphan",
        passive_deletes=True,
        uselist=False,
        lazy="selectin",
    )
    workflow: Mapped[Optional["DocumentWorkflow"]] = relationship(
        "DocumentWorkflow",
        back_populates="document",
        cascade="all, delete-orphan",
        passive_deletes=True,
        uselist=False,
        lazy="selectin",
    )
    jobs: Mapped[List["ProcessingJob"]] = relationship(
        "ProcessingJob",
        back_populates="document",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
    search_index: Mapped[Optional["DocumentSearchIndex"]] = relationship(
        "DocumentSearchIndex",
        back_populates="document",
        cascade="all, delete-orphan",
        passive_deletes=True,
        uselist=False,
    )

    @property
    def effective_name(self) -> str:
        """Returns user-facing display name when renamed, otherwise original filename."""
        return self.display_name or self.filename

    def _loaded_classification(self) -> Optional["DocumentClassification"]:
        """Safely reads classification relation without triggering detached-instance loads."""
        if "classification" in sa_inspect(self).unloaded:
            return None
        return self.classification

    def _loaded_workflow(self) -> Optional["DocumentWorkflow"]:
        """Safely reads workflow relation without triggering detached-instance loads."""
        if "workflow" in sa_inspect(self).unloaded:
            return None
        return self.workflow

    @property
    def classification_needs_review(self) -> Optional[bool]:
        """Returns whether the document's classification currently requires human review."""
        cls_record = self._loaded_classification()
        return cls_record.needs_review if cls_record is not None else None

    @property
    def is_classification_reviewed(self) -> bool:
        """Returns whether the document's classification has been manually reviewed."""
        cls_record = self._loaded_classification()
        return bool(cls_record.is_manually_reviewed) if cls_record is not None else False

    @property
    def classification_reason(self) -> Optional[str]:
        """Returns the explanation for the document's latest classification."""
        cls_record = self._loaded_classification()
        return cls_record.classification_reason if cls_record is not None else None

    @property
    def matched_keywords(self) -> Optional[List[str]]:
        """Returns the matched keywords for the document's latest classification."""
        cls_record = self._loaded_classification()
        return cls_record.matched_keywords if cls_record is not None else None

    @property
    def workflow_status(self) -> Optional[str]:
        """Returns the current workflow status if a workflow exists."""
        wf = self._loaded_workflow()
        return wf.workflow_status if wf is not None else None

    @property
    def assigned_queue(self) -> Optional[str]:
        """Returns the assigned routing queue if a workflow exists."""
        wf = self._loaded_workflow()
        return wf.assigned_queue if wf is not None else None

    @property
    def workflow_routing_reason(self) -> Optional[str]:
        """Returns the active workflow routing reason if a workflow exists."""
        wf = self._loaded_workflow()
        return wf.routing_reason if wf is not None else None

    def __repr__(self) -> str:
        return (
            f"<Document(id={self.id}, filename='{self.filename}', "
            f"type='{self.document_type}', status='{self.status}')>"
        )
