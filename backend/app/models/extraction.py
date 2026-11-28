"""
Extraction and Extracted Field Models.
Stores full-text extraction outputs and structured key-value entities.
"""
from datetime import datetime
from typing import Any, List, Optional, TYPE_CHECKING
from sqlalchemy import String, Text, Integer, Float, Boolean, DateTime, ForeignKey, JSON, func, text
from sqlalchemy.dialects.mysql import MEDIUMTEXT
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import Base

if TYPE_CHECKING:
    from app.models.document import Document


class DocumentExtraction(Base):
    """
    DocumentExtraction entity definition.
    Stores raw OCR/PyMuPDF text and execution performance metadata.
    """
    __tablename__ = "document_extractions"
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
    raw_text: Mapped[Optional[str]] = mapped_column(MEDIUMTEXT, nullable=True)
    extraction_method: Mapped[str] = mapped_column(String(50), default="hybrid", nullable=False)
    processing_time_ms: Mapped[Optional[float]] = mapped_column(Float, nullable=True)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )

    # Relationships
    document: Mapped["Document"] = relationship("Document", back_populates="extractions")
    fields: Mapped[List["ExtractedField"]] = relationship(
        "ExtractedField",
        back_populates="extraction",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )

    def __repr__(self) -> str:
        return (
            f"<DocumentExtraction(id={self.id}, doc_id={self.document_id}, "
            f"method='{self.extraction_method}')>"
        )


class ExtractedField(Base):
    """
    ExtractedField entity definition.
    Stores normalized extracted key-value fields, confidence scores, and validation flags.
    """
    __tablename__ = "extracted_fields"
    __table_args__ = {
        "mysql_charset": "utf8mb4",
        "mysql_collate": "utf8mb4_unicode_ci",
    }

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True, index=True)
    extraction_id: Mapped[int] = mapped_column(
        ForeignKey("document_extractions.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    field_name: Mapped[str] = mapped_column(String(100), index=True, nullable=False)
    field_type: Mapped[str] = mapped_column(String(30), default="scalar", server_default="scalar", nullable=False)
    field_value: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    structured_value: Mapped[Optional[Any]] = mapped_column(JSON, nullable=True)
    original_value: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    confidence_score: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    is_validated: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    is_edited: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    validation_message: Mapped[Optional[str]] = mapped_column(String(512), nullable=True)
    source_page: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    source_snippet: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    extraction_method: Mapped[str] = mapped_column(
        String(50),
        default="rule_based",
        server_default="rule_based",
        nullable=False,
    )
    is_sensitive: Mapped[bool] = mapped_column(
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

    # Relationships
    extraction: Mapped["DocumentExtraction"] = relationship("DocumentExtraction", back_populates="fields")

    def __repr__(self) -> str:
        return (
            f"<ExtractedField(id={self.id}, name='{self.field_name}', "
            f"val='{self.field_value}', confidence={self.confidence_score})>"
        )
