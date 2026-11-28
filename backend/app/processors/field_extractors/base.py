"""
Base Field Extractor Interfaces and Data Structures.
Defines standardized extraction outputs and normalization utilities.
"""
from dataclasses import dataclass
from typing import Any, Optional


@dataclass
class ExtractionResult:
    """
    Standard container for an extracted field entity.
    Encapsulates scalar/structured values, original match, confidence scoring,
    validation status, provenance metadata, and human-in-the-loop review flags.
    """
    field_name: str
    extracted_value: Optional[str]
    original_value: Optional[str]
    confidence_score: float
    is_validated: bool = False
    validation_message: Optional[str] = None
    needs_review: bool = False
    field_type: str = "scalar"
    structured_value: Optional[Any] = None
    source_page: Optional[int] = None
    source_snippet: Optional[str] = None
    extraction_method: str = "rule_based"
    is_sensitive: bool = False
