"""
Document Workflow and Workflow History Models.
Tracks automated routing queues, workflow lifecycle states, human review decisions,
and structured audit history per document.
"""
from datetime import datetime
from typing import Any, Dict, List, Optional, TYPE_CHECKING
from sqlalchemy import String, Text, Boolean, DateTime, ForeignKey, JSON, func, text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import Base

if TYPE_CHECKING:
    from app.models.document import Document
    from app.models.user import User


class DocumentWorkflow(Base):
    """
    DocumentWorkflow entity definition.
    Maintains the active workflow state, assigned queue, routing rationale,
    and human review decisions for a document.
    """
    __tablename__ = "document_workflows"
    __table_args__ = {
        "mysql_charset": "utf8mb4",
        "mysql_collate": "utf8mb4_unicode_ci",
    }

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True, index=True)
    document_id: Mapped[int] = mapped_column(
        ForeignKey("documents.id", ondelete="CASCADE"),
        unique=True,
        index=True,
        nullable=False,
    )
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    workflow_status: Mapped[str] = mapped_column(
        String(50),
        default="pending",
        index=True,
        nullable=False,
    )
    assigned_queue: Mapped[str] = mapped_column(
        String(100),
        default="Manual Review",
        index=True,
        nullable=False,
    )
    routing_reason: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    rejection_reason: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    is_manually_reviewed: Mapped[bool] = mapped_column(
        Boolean,
        default=False,
        server_default=text("0"),
        nullable=False,
    )
    reviewed_by: Mapped[Optional[int]] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    reviewed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    workflow_metadata: Mapped[Dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)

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
    completed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)

    # Relationships
    document: Mapped["Document"] = relationship("Document", back_populates="workflow")
    owner: Mapped["User"] = relationship("User", foreign_keys=[user_id])
    reviewer: Mapped[Optional["User"]] = relationship("User", foreign_keys=[reviewed_by])
    history: Mapped[List["WorkflowHistory"]] = relationship(
        "WorkflowHistory",
        back_populates="workflow",
        cascade="all, delete-orphan",
        passive_deletes=True,
        order_by="WorkflowHistory.id.desc()",
    )

    def __repr__(self) -> str:
        return (
            f"<DocumentWorkflow(id={self.id}, doc_id={self.document_id}, "
            f"status='{self.workflow_status}', queue='{self.assigned_queue}')>"
        )


class WorkflowHistory(Base):
    """
    WorkflowHistory entity definition.
    Records an immutable audit trail of workflow creations, routing decisions,
    queue reassignments, status transitions, and human approvals/rejections.
    """
    __tablename__ = "workflow_history"
    __table_args__ = {
        "mysql_charset": "utf8mb4",
        "mysql_collate": "utf8mb4_unicode_ci",
    }

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True, index=True)
    workflow_id: Mapped[int] = mapped_column(
        ForeignKey("document_workflows.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    document_id: Mapped[int] = mapped_column(
        ForeignKey("documents.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    user_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )
    action: Mapped[str] = mapped_column(String(100), index=True, nullable=False)
    previous_status: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    new_status: Mapped[str] = mapped_column(String(50), nullable=False)
    previous_queue: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    new_queue: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    reason: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    event_metadata: Mapped[Optional[Dict[str, Any]]] = mapped_column(JSON, nullable=True)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )

    # Relationships
    workflow: Mapped["DocumentWorkflow"] = relationship("DocumentWorkflow", back_populates="history")
    document: Mapped["Document"] = relationship("Document")

    def __repr__(self) -> str:
        return (
            f"<WorkflowHistory(id={self.id}, workflow_id={self.workflow_id}, "
            f"action='{self.action}', '{self.previous_status}'->'{self.new_status}')>"
        )

