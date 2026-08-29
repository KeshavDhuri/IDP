"""
SQLAlchemy ORM Models Registry.
Exports all models to ensure complete metadata registration for Alembic and application queries.
"""
from app.database.base import Base
from app.models.user import User
from app.models.document import Document
from app.models.extraction import DocumentExtraction, ExtractedField
from app.models.log import ProcessingLog

__all__ = [
    "Base",
    "User",
    "Document",
    "DocumentExtraction",
    "ExtractedField",
    "ProcessingLog",
]
