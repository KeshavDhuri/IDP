"""
Extraction Schemas.
Pydantic schemas for document processing execution responses,
raw extraction retrieval, and structured field extraction.
"""
from datetime import datetime
from typing import Any, List, Optional
from pydantic import BaseModel, ConfigDict, Field, computed_field

from app.core.config import get_settings

settings = get_settings()


class ProcessDocumentResponse(BaseModel):
    """
    Response schema for document processing operations.
    Returns metadata about extraction execution without dumping full raw text.
    """
    model_config = ConfigDict(from_attributes=True)

    document_id: int = Field(..., description="Unique document identifier")
    status: str = Field(..., description="Updated processing status ('completed' or 'failed')")
    extraction_method: str = Field(..., description="Method used for text extraction ('pymupdf', 'tesseract', 'pymupdf+tesseract')")
    processing_time_ms: float = Field(..., description="Total execution time in milliseconds")
    raw_text_length: int = Field(..., description="Character length of extracted text")
    page_count: Optional[int] = Field(default=None, description="Total document pages processed")
    message: str = Field(..., description="Human-readable processing summary")


class ExtractionResponse(BaseModel):
    """
    Response schema for retrieving raw extracted text and extraction metadata.
    """
    model_config = ConfigDict(from_attributes=True)

    id: int = Field(..., description="Unique extraction record ID")
    document_id: int = Field(..., description="Associated document ID")
    raw_text: Optional[str] = Field(default=None, description="Full raw extracted text")
    extraction_method: str = Field(..., description="Method used ('pymupdf', 'tesseract', 'pymupdf+tesseract')")
    processing_time_ms: Optional[float] = Field(default=None, description="Processing duration in milliseconds")
    created_at: datetime = Field(..., description="Timestamp of extraction record creation/update")


class ExtractedFieldResponse(BaseModel):
    """
    Response schema for individual structured key-value extracted field.
    """
    model_config = ConfigDict(from_attributes=True)

    id: int = Field(..., description="Unique field identifier")
    extraction_id: int = Field(..., description="Associated document extraction ID")
    field_name: str = Field(..., description="Standardized field entity name")
    field_type: str = Field(default="scalar", description="Value shape: scalar, list, or table")
    field_value: Optional[str] = Field(default=None, description="Normalized extracted value or summary")
    structured_value: Optional[Any] = Field(default=None, description="Ordered nested/tabular JSON value for repeated records")
    original_value: Optional[str] = Field(default=None, description="Verbatim extracted raw text value")
    confidence_score: Optional[float] = Field(default=None, description="Deterministic confidence score between 0.0 and 1.0")
    is_validated: bool = Field(default=False, description="Whether the value satisfied validation rules")
    is_edited: bool = Field(default=False, description="Whether the value was manually edited")
    validation_message: Optional[str] = Field(default=None, description="Detailed validation diagnosis message")
    source_page: Optional[int] = Field(default=None, description="Source page number if reliably mapped, otherwise null")
    source_snippet: Optional[str] = Field(default=None, description="Provenance evidence snippet")
    extraction_method: str = Field(default="rule_based", description="Extractor module used for this field")
    is_sensitive: bool = Field(default=False, description="Whether this field contains masked sensitive identifiers")
    created_at: datetime = Field(..., description="Record creation timestamp")

    @computed_field
    @property
    def needs_review(self) -> bool:
        """
        Flags field for human review if validation failed or confidence is below threshold.
        """
        if not self.is_validated:
            return True
        if self.confidence_score is not None and self.confidence_score < settings.DEFAULT_CONFIDENCE_THRESHOLD:
            return True
        return False


class ExtractFieldsResponse(BaseModel):
    """
    Response schema for structured extraction execution (POST /extract).
    """
    model_config = ConfigDict(from_attributes=True)

    document_id: int = Field(..., description="Target document ID")
    extraction_id: int = Field(..., description="Extraction ID")
    document_type: str = Field(default="unknown", description="Document category used for specialized extraction")
    extraction_method: str = Field(default="rule_based", description="Specialized extraction method executed")
    status: str = Field(default="completed", description="Execution status")
    fields_extracted: int = Field(..., description="Total count of structured fields extracted")
    processing_time_ms: float = Field(..., description="Execution time in milliseconds")
    fields: List[ExtractedFieldResponse] = Field(default_factory=list, description="Extracted field entities")
    message: str = Field(..., description="Human-readable execution summary")
    requested_mode: Optional[str] = Field(default=None, description="Requested extraction mode (hybrid, rule_based, ai)")
    executed_mode: Optional[str] = Field(default=None, description="Effective extraction mode executed")
    ai_invoked: bool = Field(default=False, description="Whether AI assistance was invoked")
    warnings: List[str] = Field(default_factory=list, description="Non-fatal extraction or fallback warnings")


class DocumentFieldsResponse(BaseModel):
    """
    Response schema for structured fields retrieval (GET /fields).
    """
    model_config = ConfigDict(from_attributes=True)

    document_id: int = Field(..., description="Target document ID")
    extraction_id: int = Field(..., description="Extraction ID")
    document_type: str = Field(default="unknown", description="Active document category")
    total_fields: int = Field(..., description="Total count of extracted fields")
    fields: List[ExtractedFieldResponse] = Field(default_factory=list, description="List of structured fields")
