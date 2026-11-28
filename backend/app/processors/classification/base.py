"""
Base Classification Interfaces and Data Structures.
Provides abstract classifier contract, supported document categories,
and explainable classification result containers.
"""
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from enum import Enum
from typing import Dict, List, Optional


class DocumentCategory(str, Enum):
    """Canonical supported document classification categories."""
    RESUME = "resume"
    INVOICE = "invoice"
    RECEIPT = "receipt"
    IDENTITY_DOCUMENT = "identity_document"
    ACADEMIC_CERTIFICATE = "academic_certificate"
    BANK_STATEMENT = "bank_statement"
    LEGAL_DOCUMENT = "legal_document"
    UNKNOWN = "unknown"


SUPPORTED_DOCUMENT_CATEGORIES: List[str] = [cat.value for cat in DocumentCategory]

CATEGORY_DISPLAY_NAMES: Dict[str, str] = {
    DocumentCategory.RESUME.value: "Resume / CV",
    DocumentCategory.INVOICE.value: "Invoice",
    DocumentCategory.RECEIPT.value: "Receipt",
    DocumentCategory.IDENTITY_DOCUMENT.value: "Identity Document",
    DocumentCategory.ACADEMIC_CERTIFICATE.value: "Academic Certificate",
    DocumentCategory.BANK_STATEMENT.value: "Bank Statement",
    DocumentCategory.LEGAL_DOCUMENT.value: "Legal Document",
    DocumentCategory.UNKNOWN.value: "Other / Unknown",
}


@dataclass
class ClassificationOutput:
    """
    Explainable classification output returned by a classifier implementation.
    All confidence scores and matched keywords are derived from actual document evidence.
    """
    document_type: str
    confidence_score: float
    matched_keywords: List[str] = field(default_factory=list)
    classification_reason: str = ""
    needs_review: bool = False
    category_scores: Dict[str, float] = field(default_factory=dict)


class BaseClassifier(ABC):
    """
    Abstract base class for document classifiers.
    Allows deterministic rule-based and future ML/LLM classifiers to share a uniform interface.
    """

    @abstractmethod
    def classify(
        self,
        raw_text: str,
        structured_fields: Optional[Dict[str, str]] = None,
        sections: Optional[Dict[str, str]] = None,
        confidence_threshold: float = 0.70,
    ) -> ClassificationOutput:
        """
        Classifies a document based on extracted text, optional structured fields,
        and detected sections.
        """
        raise NotImplementedError

