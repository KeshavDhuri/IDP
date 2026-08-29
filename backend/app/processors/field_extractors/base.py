"""
Base Field Extractor Interfaces and Data Structures.
Defines standardized extraction outputs and normalization utilities.
"""
from dataclasses import dataclass
from typing import Optional


@dataclass
class ExtractionResult:
    """
    Standard container for an extracted field entity.
    Encapsulates normalized value, original match, confidence scoring,
    validation status, and human-in-the-loop review flags.
    """
    field_name: str
    extracted_value: Optional[str]
    original_value: Optional[str]
    confidence_score: float
    is_validated: bool = False
    validation_message: Optional[str] = None
    needs_review: bool = False
