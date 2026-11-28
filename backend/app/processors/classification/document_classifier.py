"""
Document Classifier Orchestrator.
Provides a modular facade over pluggable classifiers (currently deterministic KeywordClassifier,
extensible to future ML/NLP classifiers without altering service or API contracts).
"""
from typing import Dict, Optional

from app.core.config import get_settings
from app.processors.field_extractors.section_detector import section_detector
from app.processors.classification.base import BaseClassifier, ClassificationOutput
from app.processors.classification.keyword_classifier import KeywordClassifier

settings = get_settings()


class DocumentClassifier:
    """
    Facade orchestrating section segmentation and document classification.
    """

    def __init__(self, classifier: Optional[BaseClassifier] = None):
        self._classifier: BaseClassifier = classifier or KeywordClassifier()

    @property
    def classifier(self) -> BaseClassifier:
        return self._classifier

    def classify(
        self,
        raw_text: str,
        structured_fields: Optional[Dict[str, str]] = None,
        confidence_threshold: Optional[float] = None,
    ) -> ClassificationOutput:
        """
        Runs section detection and invokes the active classifier implementation.
        """
        threshold = (
            confidence_threshold
            if confidence_threshold is not None
            else settings.DEFAULT_CONFIDENCE_THRESHOLD
        )
        sections = section_detector.detect_sections(raw_text) if raw_text else {}
        return self._classifier.classify(
            raw_text=raw_text,
            structured_fields=structured_fields,
            sections=sections,
            confidence_threshold=threshold,
        )


# Singleton instance
document_classifier = DocumentClassifier()

