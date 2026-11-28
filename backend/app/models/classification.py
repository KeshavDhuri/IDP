"""
Document Classification Model.
Stores explainable document classification results, confidence scores,
matched evidence keywords, and human review flags.
"""
from datetime import datetime
from typing import List, Optional, TYPE_CHECKING
from sqlalchemy import String, Text, Float, Boolean, DateTime, ForeignKey, JSON, func, text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import Base

if TYPE_CHECKING:
    from app.models.document import Document


class DocumentClassification(Base):
    """
    DocumentClassification entity definition.
    Maintains the active classification result per document along with
    machine prediction evidence and human-in-the-loop review state.
    """
    __tablename__ = "document_classifications"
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
    document_type: Mapped[str] = mapped_column(String(50), index=True, nullable=False)
    predicted_document_type: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    confidence_score: Mapped[float] = mapped_column(Float, nullable=False)
    matched_keywords: Mapped[List[str]] = mapped_column(JSON, nullable=False, default=list)
    classification_reason: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    needs_review: Mapped[bool] = mapped_column(
        Boolean,
        default=False,
        server_default=text("0"),
        nullable=False,
    )
    is_manually_reviewed: Mapped[bool] = mapped_column(
        Boolean,
        default=False,
        server_default=text("0"),
        nullable=False,
    )
    reviewed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    processing_time_ms: Mapped[Optional[float]] = mapped_column(Float, nullable=True)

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
    document: Mapped["Document"] = relationship("Document", back_populates="classification")

    def __repr__(self) -> str:
        return (
            f"<DocumentClassification(id={self.id}, doc_id={self.document_id}, "
            f"type='{self.document_type}', confidence={self.confidence_score}, "
            f"needs_review={self.needs_review})>"
        )

