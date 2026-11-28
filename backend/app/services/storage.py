"""
Storage Service.
Handles file validation, magic byte checking, unique filename generation,
secure disk persistence, and rollback cleanup.
"""
import os
import re
import uuid
import logging
from pathlib import Path
from typing import Tuple, Optional
from fastapi import UploadFile

from app.core.config import get_settings
from app.core.exceptions import FileValidationException

logger = logging.getLogger("idp.services.storage")
settings = get_settings()

# Supported file configurations
SUPPORTED_EXTENSIONS = {
    ".pdf": "application/pdf",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
}

SUPPORTED_MIME_TYPES = {
    "application/pdf": ".pdf",
    "image/png": ".png",
    "image/jpeg": ".jpg",
    "image/jpg": ".jpg",
}

# Magic bytes signatures
# PDF: %PDF (hex 25 50 44 46)
# PNG: \x89PNG\r\n\x1a\n (hex 89 50 4e 47 0d 0a 1a 0a)
# JPEG: \xff\xd8\xff (SOI marker)
MAGIC_SIGNATURES = {
    "application/pdf": [b"%PDF"],
    "image/png": [b"\x89PNG\r\n\x1a\n"],
    "image/jpeg": [b"\xff\xd8\xff"],
}


class StorageService:
    """
    Service responsible for secure file validation and disk storage.
    """

    def __init__(self):
        self.storage_dir = settings.ABSOLUTE_STORAGE_DIR
        self.max_size_bytes = settings.MAX_UPLOAD_SIZE_MB * 1024 * 1024

    @staticmethod
    def sanitize_filename(filename: Optional[str] = None) -> str:
        """
        Strips path traversal sequences, drive letters, and invalid characters
        from the user-supplied filename.
        """
        if not filename:
            return "document.unknown"

        # Extract only the base name (handles both Unix and Windows separators)
        clean_name = filename.replace("\\", "/").split("/")[-1].strip()
        # Remove any remaining path traversal attempts
        clean_name = re.sub(r"^[.\s]+", "", clean_name)

        # Fallback if sanitization results in an empty string
        if not clean_name:
            clean_name = "document"

        return clean_name

    def validate_file_metadata(self, filename: str, content_type: str) -> Tuple[str, str]:
        """
        Validates extension and client-provided MIME type.
        Returns normalized (extension, canonical_mime_type).
        """
        if not filename or not filename.strip():
            raise FileValidationException(
                message="Filename cannot be empty.",
                details={"reason": "MISSING_FILENAME"},
            )

        sanitized = self.sanitize_filename(filename)
        _, ext = os.path.splitext(sanitized)
        ext = ext.lower()

        if not ext or ext not in SUPPORTED_EXTENSIONS:
            raise FileValidationException(
                message=f"Unsupported file extension '{ext}'. Allowed: {list(SUPPORTED_EXTENSIONS.keys())}",
                details={"extension": ext, "allowed": list(SUPPORTED_EXTENSIONS.keys())},
            )

        normalized_mime = (content_type or "").lower().split(";")[0].strip()
        if normalized_mime == "image/jpg":
            normalized_mime = "image/jpeg"

        if normalized_mime not in SUPPORTED_MIME_TYPES:
            raise FileValidationException(
                message=f"Unsupported MIME type '{content_type}'. Allowed: {list(SUPPORTED_MIME_TYPES.keys())}",
                details={"mime_type": content_type, "allowed": list(SUPPORTED_MIME_TYPES.keys())},
            )

        # Verify extension aligns with MIME type
        expected_mime = SUPPORTED_EXTENSIONS[ext]
        if expected_mime != normalized_mime:
            raise FileValidationException(
                message=f"File extension '{ext}' does not match Content-Type '{normalized_mime}'.",
                details={"extension": ext, "content_type": normalized_mime},
            )

        return ext, normalized_mime

    def validate_magic_bytes(self, header_bytes: bytes, mime_type: str) -> None:
        """
        Verifies that initial file bytes match the expected binary signature.
        """
        signatures = MAGIC_SIGNATURES.get(mime_type, [])
        if not signatures:
            raise FileValidationException(
                message=f"No signature definition for MIME type '{mime_type}'.",
                details={"mime_type": mime_type},
            )

        matched = any(header_bytes.startswith(sig) for sig in signatures)
        if not matched:
            raise FileValidationException(
                message=f"File content does not match the expected format for '{mime_type}'. File signature mismatch.",
                details={"mime_type": mime_type, "reason": "MAGIC_BYTES_MISMATCH"},
            )

    async def save_upload_file(
        self,
        upload_file: UploadFile,
    ) -> Tuple[str, str, str, int, str]:
        """
        Validates, streams, and saves an UploadFile to the configured storage directory.
        Returns:
            (original_filename, stored_filename, relative_file_path, file_size, canonical_mime)
        """
        raw_filename = upload_file.filename or ""
        content_type = upload_file.content_type or ""

        # 1. Validate metadata
        ext, canonical_mime = self.validate_file_metadata(raw_filename, content_type)
        sanitized_filename = self.sanitize_filename(raw_filename)

        # 2. Generate unique safe stored filename
        unique_id = str(uuid.uuid4())
        stored_filename = f"{unique_id}{ext}"
        destination_path = self.storage_dir / stored_filename
        relative_path = f"{settings.STORAGE_DIR}/{stored_filename}"

        # 3. Stream and validate content
        total_bytes = 0
        chunk_size = 64 * 1024  # 64 KB chunks
        first_chunk = True

        try:
            # Ensure upload directory exists
            self.storage_dir.mkdir(parents=True, exist_ok=True)

            with open(destination_path, "wb") as buffer:
                while True:
                    chunk = await upload_file.read(chunk_size)
                    if not chunk:
                        break

                    if first_chunk:
                        # Magic bytes inspection on initial chunk
                        self.validate_magic_bytes(chunk, canonical_mime)
                        first_chunk = False

                    total_bytes += len(chunk)
                    if total_bytes > self.max_size_bytes:
                        raise FileValidationException(
                            message=f"File size exceeds maximum allowed limit of {settings.MAX_UPLOAD_SIZE_MB} MB.",
                            details={
                                "max_size_mb": settings.MAX_UPLOAD_SIZE_MB,
                                "max_size_bytes": self.max_size_bytes,
                                "bytes_received": total_bytes,
                            },
                        )

                    buffer.write(chunk)

            # Check if file was empty (0 bytes)
            if total_bytes == 0:
                self.delete_stored_file(destination_path)
                raise FileValidationException(
                    message="Uploaded file is empty (0 bytes).",
                    details={"reason": "EMPTY_FILE"},
                )

            logger.info(
                "File saved successfully: original='%s', stored='%s', size=%d bytes",
                sanitized_filename,
                stored_filename,
                total_bytes,
            )

            return sanitized_filename, stored_filename, relative_path, total_bytes, canonical_mime

        except Exception as exc:
            # Clean up on failure
            self.delete_stored_file(destination_path)
            if not isinstance(exc, FileValidationException):
                logger.error("Unexpected error saving upload file '%s': %s", raw_filename, exc, exc_info=True)
            raise exc

    def resolve_safe_document_path(
        self,
        stored_filename: str,
        relative_path: Optional[str] = None,
    ) -> Path:
        """
        Validates that a target stored document path resolves strictly inside the
        configured upload storage directory without path traversal or symlink escapes.
        """
        if not stored_filename or "/" in stored_filename or "\\" in stored_filename or ".." in stored_filename:
            raise FileValidationException(
                message="Unsafe stored filename rejected during storage operation.",
                details={"stored_filename": stored_filename},
            )

        storage_root = self.storage_dir.resolve(strict=False)
        candidate = self.storage_dir / stored_filename

        # Never follow or unlink a symbolic link pointing outside managed storage
        if candidate.is_symlink():
            link_target = candidate.resolve(strict=False)
            try:
                link_target.relative_to(storage_root)
            except ValueError as exc:
                raise FileValidationException(
                    message="Symbolic link escaping storage directory blocked.",
                    details={"stored_filename": stored_filename},
                ) from exc

        resolved_candidate = candidate.resolve(strict=False)
        try:
            resolved_candidate.relative_to(storage_root)
        except ValueError as exc:
            raise FileValidationException(
                message="Resolved path escapes configured storage directory.",
                details={"stored_filename": stored_filename},
            ) from exc

        return candidate

    def delete_stored_file(self, file_path: Path) -> bool:
        """
        Safely removes a stored file if it exists.
        Used for transaction rollback and cleanup.
        """
        try:
            if file_path.exists() and file_path.is_file():
                file_path.unlink()
                logger.info("Removed stored file: %s", file_path)
                return True
        except OSError as exc:
            logger.warning("Failed to remove file '%s': %s", file_path, exc)
        return False

    def safe_delete_document_file(
        self,
        stored_filename: str,
        relative_path: Optional[str] = None,
    ) -> Tuple[bool, str, Optional[str]]:
        """
        Validates storage containment and removes a persisted file cleanly.
        Returns `(file_deleted, cleanup_status, error_message)` where `cleanup_status`
        is `'completed'`, `'file_missing'`, or `'pending'`.
        """
        target = self.resolve_safe_document_path(stored_filename, relative_path)
        if not target.exists():
            logger.info("Stored file already absent during delete: %s", stored_filename)
            return False, "file_missing", None

        if target.is_dir():
            return False, "pending", "Target path resolves to a directory rather than a file."

        try:
            target.unlink()
            logger.info("Permanently removed stored file: %s", target)
            return True, "completed", None
        except OSError as exc:
            logger.warning("Filesystem deletion deferred for '%s': %s", target, exc)
            return False, "pending", str(exc)[:450]

    def scan_orphaned_files(self, known_stored_filenames: set[str], *, limit: int = 500) -> list[dict]:
        """
        Read-only audit utility reporting regular files present inside `storage_dir`
        whose filename is not present in `known_stored_filenames`.
        Never auto-deletes files during runtime or testing.
        """
        if not self.storage_dir.exists():
            return []

        orphans: list[dict] = []
        storage_root = self.storage_dir.resolve(strict=False)
        for entry in sorted(self.storage_dir.iterdir(), key=lambda p: p.name):
            if entry.name == ".gitkeep" or entry.is_dir():
                continue
            if entry.name in known_stored_filenames:
                continue
            resolved = entry.resolve(strict=False)
            try:
                resolved.relative_to(storage_root)
            except ValueError:
                continue
            try:
                size_bytes = entry.stat().st_size
            except OSError:
                size_bytes = 0
            orphans.append({"stored_filename": entry.name, "size_bytes": size_bytes})
            if len(orphans) >= limit:
                break
        return orphans


# Singleton instance
storage_service = StorageService()
