"""
Pydantic Schemas Registry.
Exports request models, response DTOs, and validation schemas.
"""
from app.schemas.auth import (
    UserRegisterRequest,
    UserLoginRequest,
    TokenResponse,
)
from app.schemas.user import UserResponse
from app.schemas.document import (
    DocumentResponse,
    DocumentListResponse,
)
from app.schemas.extraction import (
    ProcessDocumentResponse,
    ExtractionResponse,
    ExtractedFieldResponse,
    ExtractFieldsResponse,
    DocumentFieldsResponse,
)

__all__ = [
    "UserRegisterRequest",
    "UserLoginRequest",
    "TokenResponse",
    "UserResponse",
    "DocumentResponse",
    "DocumentListResponse",
    "ProcessDocumentResponse",
    "ExtractionResponse",
    "ExtractedFieldResponse",
    "ExtractFieldsResponse",
    "DocumentFieldsResponse",
]
