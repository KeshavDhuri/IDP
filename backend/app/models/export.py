"""
Structured Data Export Audit History Model (Phase 16).
Metadata-only export history table tracking format, scope, counts, status,
and sanitized configuration summary without storing exported document contents.
"""
from datetime import datetime
from typing import Any, Dict, Optional
from sqlalchemy import DateTime, ForeignKey, Integer, JSON, String, func, text
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base


class ExportHistory(Base):
    """
    Lightweight, tenant-isolated audit record for structured data exports.
    Does NOT persist exported document content, raw text, or unmasked secrets.
    """
    __tablename__ = "export_history"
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
    export_format: Mapped[str] = mapped_column(String(20), index=True, nullable=False)
    export_scope: Mapped[str] = mapped_column(String(30), index=True, nullable=False)
    status: Mapped[str] = mapped_column(String(30), default="completed", index=True, nullable=False)
    requested_documents: Mapped[int] = mapped_column(Integer, default=0, server_default=text("0"), nullable=False)
    exported_documents: Mapped[int] = mapped_column(Integer, default=0, server_default=text("0"), nullable=False)
    exported_records: Mapped[int] = mapped_column(Integer, default=0, server_default=text("0"), nullable=False)
    download_filename: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    failure_reason: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    options_summary: Mapped[Dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )
    completed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)

    def __repr__(self) -> str:
        return (
            f"<ExportHistory(id={self.id}, user_id={self.user_id}, format='{self.export_format}', "
            f"scope='{self.export_scope}', docs={self.exported_documents})>"
        )
