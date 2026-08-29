"""
Document Service.
Handles business logic for document upload, transactional consistency,
user ownership enforcement, and querying.
"""
import logging
from typing import List, Tuple
from fastapi import UploadFile
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.exceptions import ResourceNotFoundError, AppException
from app.models.document import Document
from app.models.user import User
from app.services.storage import storage_service

logger = logging.getLogger("idp.services.document")
settings = get_settings()


class DocumentService:
    """
    Service for managing document lifecycle, persistence, and tenant isolation.
    """

    async def upload_document(
        self,
        db: Session,
        user: User,
        file: UploadFile,
    ) -> Document:
        """
        Validates, stores file on disk, and records document entity in MySQL.
        Maintains transactional consistency by rolling back disk writes if DB insert fails.
        """
        logger.info(
            "Starting document upload for user_id=%d, original_filename='%s'",
            user.id,
            file.filename,
        )

        # 1. Stream, validate, and save file to disk
        (
            sanitized_filename,
            stored_filename,
            relative_path,
            file_size,
            canonical_mime,
        ) = await storage_service.save_upload_file(file)

        # 2. Persist to MySQL database with rollback safety
        try:
            document = Document(
                user_id=user.id,
                filename=sanitized_filename,
                stored_filename=stored_filename,
                file_path=relative_path,
                file_size=file_size,
                mime_type=canonical_mime,
                status="uploaded",
                document_type="unknown",
                classification_confidence=None,
            )
            db.add(document)
            db.commit()
            db.refresh(document)

            logger.info(
                "Document record created successfully: doc_id=%d, user_id=%d, stored_filename='%s'",
                document.id,
                user.id,
                stored_filename,
            )
            return document

        except Exception as exc:
            db.rollback()
            # Clean up the file written to disk so no orphan file remains
            stored_path = storage_service.storage_dir / stored_filename
            storage_service.delete_stored_file(stored_path)
            logger.error(
                "Database error while saving document for user_id=%d. Cleaned up file '%s': %s",
                user.id,
                stored_filename,
                exc,
                exc_info=True,
            )
            raise AppException(
                message="Failed to persist document metadata to database.",
                status_code=500,
                error_code="DATABASE_ERROR",
                details={"filename": sanitized_filename},
            ) from exc

    def list_documents(
        self,
        db: Session,
        user_id: int,
        skip: int = 0,
        limit: int = 100,
    ) -> Tuple[List[Document], int]:
        """
        Retrieves all documents belonging exclusively to the specified user.
        """
        query = db.query(Document).filter(Document.user_id == user_id)
        total = query.count()
        documents = (
            query.order_by(Document.created_at.desc())
            .offset(skip)
            .limit(limit)
            .all()
        )
        return documents, total

    def get_document(
        self,
        db: Session,
        document_id: int,
        user_id: int,
    ) -> Document:
        """
        Retrieves a single document by ID, strictly enforcing user ownership.
        Returns 404 if the document does not exist or belongs to another user.
        """
        document = (
            db.query(Document)
            .filter(Document.id == document_id, Document.user_id == user_id)
            .first()
        )
        if not document:
            logger.warning(
                "Document lookup failed or unauthorized: doc_id=%d, user_id=%d",
                document_id,
                user_id,
            )
            raise ResourceNotFoundError(
                resource_name="Document",
                resource_id=document_id,
            )
        return document


# Singleton instance
document_service = DocumentService()
