"""
Document-Type-Specific Extraction Router & Safe General Fallback.
Selects the appropriate specialized extractor based on Phase 9 document classification,
falling back safely to general extraction for unknown / unclassified documents.
"""
from typing import Dict, List, Optional

from app.processors.classification import DocumentCategory
from app.processors.extraction.academic_extractor import AcademicCertificateExtractor
from app.processors.extraction.bank_statement_extractor import BankStatementExtractor
from app.processors.extraction.base import (
    BaseDocumentExtractor,
    ExtractionProvider,
    find_match_offset,
    locate_source_page,
)
from app.processors.extraction.identity_extractor import IdentityDocumentExtractor
from app.processors.extraction.invoice_extractor import InvoiceExtractor
from app.processors.extraction.legal_extractor import LegalDocumentExtractor
from app.processors.extraction.receipt_extractor import ReceiptExtractor
from app.processors.extraction.resume_extractor import ResumeExtractor
from app.processors.field_extractors import (
    ExtractionResult,
    contact_extractor,
    general_extractor,
    section_detector,
)


class GeneralFallbackExtractor(BaseDocumentExtractor):
    """
    Safe general extraction for Unknown / Other or unclassified documents.
    Extracts non-category-specific contact identifiers and dates without forcing
    a specialized document schema.
    """

    category = DocumentCategory.UNKNOWN.value
    extraction_method = "rule_based_general"

    def extract(
        self,
        raw_text: str,
        sections: Optional[Dict[str, str]] = None,
    ) -> List[ExtractionResult]:
        if not raw_text or not raw_text.strip():
            return []

        results: List[ExtractionResult] = []
        for fn in (
            contact_extractor.extract_email,
            contact_extractor.extract_phone,
            contact_extractor.extract_linkedin,
            contact_extractor.extract_github,
            general_extractor.extract_dates,
        ):
            res = fn(raw_text)
            if res is not None:
                offset = find_match_offset(raw_text, res.original_value)
                res.source_page = locate_source_page(raw_text, offset)
                if not res.source_snippet:
                    res.source_snippet = res.original_value
                res.extraction_method = self.extraction_method
                results.append(res)
        return results


class ExtractionRouter(ExtractionProvider):
    """
    Routes extraction to the specialized extractor matching the document's
    classified category, preserving modularity and extensibility for future AI providers.
    """

    def __init__(self) -> None:
        self._extractors: Dict[str, BaseDocumentExtractor] = {
            DocumentCategory.RESUME.value: ResumeExtractor(),
            DocumentCategory.INVOICE.value: InvoiceExtractor(),
            DocumentCategory.RECEIPT.value: ReceiptExtractor(),
            DocumentCategory.IDENTITY_DOCUMENT.value: IdentityDocumentExtractor(),
            DocumentCategory.ACADEMIC_CERTIFICATE.value: AcademicCertificateExtractor(),
            DocumentCategory.BANK_STATEMENT.value: BankStatementExtractor(),
            DocumentCategory.LEGAL_DOCUMENT.value: LegalDocumentExtractor(),
            DocumentCategory.UNKNOWN.value: GeneralFallbackExtractor(),
        }
        self._fallback = self._extractors[DocumentCategory.UNKNOWN.value]

    def register_extractor(self, category: str, extractor: BaseDocumentExtractor) -> None:
        """Registers or overrides a category extractor at runtime."""
        self._extractors[category.lower()] = extractor

    def get_extractor(self, category: Optional[str]) -> BaseDocumentExtractor:
        normalized = (category or DocumentCategory.UNKNOWN.value).strip().lower()
        return self._extractors.get(normalized, self._fallback)

    def extract_for_category(
        self,
        category: Optional[str],
        raw_text: str,
        sections: Optional[Dict[str, str]] = None,
    ) -> List[ExtractionResult]:
        if not raw_text or not raw_text.strip():
            return []
        secs = sections if sections is not None else section_detector.detect_sections(raw_text)
        extractor = self.get_extractor(category)
        return extractor.extract(raw_text, sections=secs)


# Singleton instance
extraction_router = ExtractionRouter()

