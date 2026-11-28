"""
SQLAlchemy ORM Models Registry.
Exports all models to ensure complete metadata registration for Alembic and application queries.
"""
from app.database.base import Base
from app.models.user import User
from app.models.document import Document
from app.models.extraction import DocumentExtraction, ExtractedField
from app.models.log import ProcessingLog
from app.models.classification import DocumentClassification
from app.models.workflow import DocumentWorkflow, WorkflowHistory
from app.models.job import ProcessingJob, ProcessingJobStage
from app.models.search import DocumentSearchIndex, StorageCleanupTask
from app.models.export import ExportHistory

__all__ = [
    "Base",
    "User",
    "Document",
    "DocumentExtraction",
    "ExtractedField",
    "ProcessingLog",
    "DocumentClassification",
    "DocumentWorkflow",
    "WorkflowHistory",
    "ProcessingJob",
    "ProcessingJobStage",
    "DocumentSearchIndex",
    "StorageCleanupTask",
    "ExportHistory",
]
