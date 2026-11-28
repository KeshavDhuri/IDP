"""
Custom Application Exceptions Hierarchy.
Provides standard error classes with custom HTTP status codes and structured details.
"""
from typing import Any, Dict, Optional


class AppException(Exception):
    """
    Base exception class for all custom domain errors in the IDP system.
    """
    def __init__(
        self,
        message: str,
        status_code: int = 500,
        error_code: str = "INTERNAL_SERVER_ERROR",
        details: Optional[Dict[str, Any]] = None,
        headers: Optional[Dict[str, str]] = None,
    ):
        super().__init__(message)
        self.message = message
        self.status_code = status_code
        self.error_code = error_code
        self.details = details or {}
        self.headers = headers or {}


class RateLimitExceededException(AppException):
    """Raised when a client exceeds an endpoint's sliding-window request quota."""
    def __init__(
        self,
        message: str = "Rate limit exceeded. Please retry later.",
        retry_after_seconds: int = 60,
        details: Optional[Dict[str, Any]] = None,
    ):
        retry_val = max(1, int(retry_after_seconds))
        super().__init__(
            message=message,
            status_code=429,
            error_code="RATE_LIMIT_EXCEEDED",
            details=details or {"retry_after_seconds": retry_val},
            headers={"Retry-After": str(retry_val)},
        )


class ResourceNotFoundError(AppException):
    """Raised when a requested resource (document, user, extraction) does not exist."""
    def __init__(self, resource_name: str, resource_id: Any, details: Optional[Dict[str, Any]] = None):
        super().__init__(
            message=f"{resource_name} with identifier '{resource_id}' was not found.",
            status_code=404,
            error_code="RESOURCE_NOT_FOUND",
            details=details or {"resource": resource_name, "identifier": str(resource_id)},
        )


class ValidationException(AppException):
    """Raised when request payload or business validation fails."""
    def __init__(self, message: str, details: Optional[Dict[str, Any]] = None):
        super().__init__(
            message=message,
            status_code=422,
            error_code="VALIDATION_ERROR",
            details=details,
        )


class FileValidationException(AppException):
    """Raised when an uploaded file violates format, size, or integrity rules."""
    def __init__(self, message: str, details: Optional[Dict[str, Any]] = None):
        super().__init__(
            message=message,
            status_code=400,
            error_code="INVALID_FILE",
            details=details,
        )


class DocumentProcessingException(AppException):
    """Raised when OCR, text parsing, or classification fails."""
    def __init__(self, message: str, stage: str, details: Optional[Dict[str, Any]] = None):
        merged_details = {"stage": stage}
        if details:
            merged_details.update(details)
        super().__init__(
            message=message,
            status_code=500,
            error_code="PROCESSING_ERROR",
            details=merged_details,
        )


class AuthenticationException(AppException):
    """Raised when JWT or credentials authentication fails."""
    def __init__(self, message: str = "Could not validate credentials", details: Optional[Dict[str, Any]] = None):
        super().__init__(
            message=message,
            status_code=401,
            error_code="UNAUTHORIZED",
            details=details,
        )


class PermissionDeniedException(AppException):
    """Raised when a user attempts to access a document belonging to another user."""
    def __init__(self, message: str = "You do not have permission to access this resource", details: Optional[Dict[str, Any]] = None):
        super().__init__(
            message=message,
            status_code=403,
            error_code="FORBIDDEN",
            details=details,
        )


class ConflictException(AppException):
    """Raised on duplicate active jobs or invalid state transitions."""
    def __init__(
        self,
        message: str = "Resource state conflict.",
        *,
        error_code: str = "CONFLICT",
        details: Optional[Dict[str, Any]] = None,
    ):
        super().__init__(
            message=message,
            status_code=409,
            error_code=error_code,
            details=details,
        )
