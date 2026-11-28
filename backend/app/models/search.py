"""
Derived Privacy-Safe Document Search Index and Storage Cleanup Models (Phase 15).
"""
from datetime import datetime
from typing import Optional, TYPE_CHECKING
from sqlalchemy import DateTime, ForeignKey, Integer, String, Text, func, text
from sqlalchemy.dialects.mysql import MEDIUMTEXT
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import Base

if TYPE_CHECKING:
    from app.models.document import Document


class DocumentSearchIndex(Base):
    """
    Derived, PII-sanitized searchable representation per document.
    Maintained across uploads, renames, extractions, edits, classifications, and workflows,
    and removed via ON DELETE CASCADE / explicit cleanup when a document is deleted.
    """
    __tablename__ = "document_search_indexes"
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
    metadata_text: Mapped[str] = mapped_column(Text, nullable=False, default="")
    fields_text: Mapped[str] = mapped_column(Text, nullable=False, default="")
    sanitized_text: Mapped[Optional[str]] = mapped_column(MEDIUMTEXT, nullable=True)
    source_signature: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )

    document: Mapped["Document"] = relationship("Document", back_populates="search_index")

    def __repr__(self) -> str:
        return f"<DocumentSearchIndex(id={self.id}, doc_id={self.document_id}, sig='{self.source_signature}')>"


class StorageCleanupTask(Base):
    """
    Durable cleanup tracking record bridging MySQL document deletion and disk removal.
    Enables recoverable cleanup if filesystem unlink encounters a transient OS failure.
    """
    __tablename__ = "storage_cleanup_tasks"
    __table_args__ = {
        "mysql_charset": "utf8mb4",
        "mysql_collate": "utf8mb4_unicode_ci",
    }

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True, index=True)
    document_id_ref: Mapped[int] = mapped_column(Integer, index=True, nullable=False)
    user_id_ref: Mapped[int] = mapped_column(Integer, index=True, nullable=False)
    stored_filename: Mapped[str] = mapped_column(String(255), nullable=False)
    file_path: Mapped[str] = mapped_column(String(512), nullable=False)
    status: Mapped[str] = mapped_column(String(30), default="pending", index=True, nullable=False)
    attempt_count: Mapped[int] = mapped_column(
        Integer,
        default=0,
        server_default=text("0"),
        nullable=False,
    )
    last_error: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )
    resolved_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)

    def __repr__(self) -> str:
        return (
            f"<StorageCleanupTask(id={self.id}, doc_ref={self.document_id_ref}, "
            f"status='{self.status}', file='{self.stored_filename}')>"
        )
