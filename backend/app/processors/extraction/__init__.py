"""
Document-Type-Specific Extraction Package (Phase 12).
"""
from app.processors.extraction.base import (
    BaseDocumentExtractor,
    ExtractionProvider,
    locate_source_page,
    mask_sensitive_identifier,
    parse_amount,
    parse_date_iso,
)
from app.processors.extraction.resume_extractor import ResumeExtractor
from app.processors.extraction.invoice_extractor import InvoiceExtractor
from app.processors.extraction.receipt_extractor import ReceiptExtractor
from app.processors.extraction.identity_extractor import IdentityDocumentExtractor
from app.processors.extraction.academic_extractor import AcademicCertificateExtractor
from app.processors.extraction.bank_statement_extractor import BankStatementExtractor
from app.processors.extraction.legal_extractor import LegalDocumentExtractor
from app.processors.extraction.extraction_router import (
    ExtractionRouter,
    GeneralFallbackExtractor,
    extraction_router,
)
from app.processors.extraction.schemas_registry import (
    CategorySchemaSpec,
    EXTRACTION_SCHEMAS,
    FieldSchemaSpec,
    get_extraction_schema,
)
from app.processors.extraction.ai_extractor import AIExtractionEngine
from app.processors.extraction.evidence_verifier import (
    EvidenceCheckResult,
    EvidenceVerifier,
    clamp_confidence,
    evidence_verifier,
)
from app.processors.extraction.validators import (
    SharedDomainValidator,
    ValidationReport,
    shared_validator,
)
from app.processors.extraction.hybrid_orchestrator import (
    ExtractionMode,
    HybridExtractionOrchestrator,
    HybridExtractionOutcome,
    SUPPORTED_EXTRACTION_MODES,
    hybrid_orchestrator,
)

__all__ = [
    "BaseDocumentExtractor",
    "ExtractionProvider",
    "locate_source_page",
    "mask_sensitive_identifier",
    "parse_amount",
    "parse_date_iso",
    "ResumeExtractor",
    "InvoiceExtractor",
    "ReceiptExtractor",
    "IdentityDocumentExtractor",
    "AcademicCertificateExtractor",
    "BankStatementExtractor",
    "LegalDocumentExtractor",
    "GeneralFallbackExtractor",
    "ExtractionRouter",
    "extraction_router",
    "CategorySchemaSpec",
    "EXTRACTION_SCHEMAS",
    "FieldSchemaSpec",
    "get_extraction_schema",
    "AIExtractionEngine",
    "EvidenceCheckResult",
    "EvidenceVerifier",
    "clamp_confidence",
    "evidence_verifier",
    "SharedDomainValidator",
    "ValidationReport",
    "shared_validator",
    "ExtractionMode",
    "HybridExtractionOrchestrator",
    "HybridExtractionOutcome",
    "SUPPORTED_EXTRACTION_MODES",
    "hybrid_orchestrator",
]

