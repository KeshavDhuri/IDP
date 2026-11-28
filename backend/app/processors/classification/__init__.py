"""
Document Classification Engine Package.
Exports canonical categories, classifier contracts, rule-based classifier, and orchestrator.
"""
from app.processors.classification.base import (
    BaseClassifier,
    ClassificationOutput,
    DocumentCategory,
    SUPPORTED_DOCUMENT_CATEGORIES,
    CATEGORY_DISPLAY_NAMES,
)
from app.processors.classification.keyword_classifier import KeywordClassifier
from app.processors.classification.document_classifier import (
    DocumentClassifier,
    document_classifier,
)

__all__ = [
    "BaseClassifier",
    "ClassificationOutput",
    "DocumentCategory",
    "SUPPORTED_DOCUMENT_CATEGORIES",
    "CATEGORY_DISPLAY_NAMES",
    "KeywordClassifier",
    "DocumentClassifier",
    "document_classifier",
]

