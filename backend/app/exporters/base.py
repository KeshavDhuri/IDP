"""
Canonical Structured Export Representation & Shared Sanitization Utilities (Phase 16).
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import date, datetime
import math
import re
from typing import Any, Dict, List, Optional, Tuple

DANGEROUS_SPREADSHEET_PREFIXES = ("=", "+", "-", "@", "\t", "\r")
CLEAN_INT_RE = re.compile(r"^[+-]?\d+$")
CLEAN_FLOAT_RE = re.compile(r"^[+-]?(?:\d+|\d{1,3}(?:,\d{3})+)(?:\.\d+)?$")
ISO_DATE_RE = re.compile(r"^(\d{4})-(\d{2})-(\d{2})$")
EXCEL_MAX_CELL_CHARS = 32767
ILLEGAL_SPREADSHEET_CHARS_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


def sanitize_spreadsheet_cell(
    value: Any,
    *,
    preserve_numbers: bool = True,
    max_len: Optional[int] = None,
) -> Any:
    """
    Neutralizes spreadsheet formula-injection triggers (`=`, `+`, `-`, `@`, `\\t`, `\\r`)
    on untrusted string values while preserving genuine typed numbers, booleans, and dates.
    """
    if value is None:
        return None
    if isinstance(value, bool):
        return value
    if isinstance(value, float):
        if not math.isfinite(value):
            return None
        return value if preserve_numbers else str(value)
    if isinstance(value, int) and preserve_numbers:
        return value
    if isinstance(value, (date, datetime)):
        return value

    text_val = ILLEGAL_SPREADSHEET_CHARS_RE.sub("", str(value))
    if not text_val:
        return ""

    stripped_left = text_val.lstrip(" ")
    if text_val.startswith(DANGEROUS_SPREADSHEET_PREFIXES) or stripped_left.startswith(
        DANGEROUS_SPREADSHEET_PREFIXES
    ):
        text_val = "'" + text_val

    if max_len is not None and len(text_val) > max_len:
        text_val = text_val[: max_len - 3] + "..."
    return text_val


def coerce_typed_scalar(
    raw_value: Optional[str],
    value_type: str,
    *,
    is_sensitive: bool = False,
) -> Any:
    """
    Safely parses a stored field string into native `int`, `float`, or ISO string
    ONLY when it matches strict syntax and is non-sensitive. Formula-like strings
    never parse as numbers and stay untyped strings so spreadsheet guards quote them.
    """
    if raw_value is None:
        return None
    if is_sensitive:
        return raw_value

    cleaned = raw_value.strip()
    if not cleaned:
        return None

    if value_type == "integer":
        if CLEAN_INT_RE.fullmatch(cleaned):
            try:
                return int(cleaned)
            except ValueError:
                return raw_value
        return raw_value

    if value_type == "number":
        norm = cleaned
        # Allow leading single currency marker only if remainder is strict number
        if norm and norm[0] in "$€£₹":
            norm = norm[1:].strip()
        if CLEAN_FLOAT_RE.fullmatch(norm):
            try:
                val = float(norm.replace(",", ""))
                return val if math.isfinite(val) else raw_value
            except ValueError:
                return raw_value
        return raw_value

    if value_type == "date":
        if ISO_DATE_RE.fullmatch(cleaned):
            return cleaned
        return raw_value

    return raw_value


@dataclass
class CanonicalFieldExport:
    """Single canonical field representation shared across JSON, CSV, and Excel."""
    field_name: str
    field_type: str  # "scalar" | "list" | "table"
    value_type: str  # "string" | "number" | "integer" | "date" | "list" | "table"
    value: Any  # Effective current value (masked if sensitive; never original_value)
    structured_value: Optional[Any] = None  # Sanitized nested list/table structure
    confidence_score: Optional[float] = None
    is_validated: bool = False
    is_edited: bool = False
    is_human_approved: bool = False
    needs_review: bool = False
    is_sensitive: bool = False
    extraction_method: str = "rule_based"
    source_page: Optional[int] = None
    source_snippet: Optional[str] = None
    validation_message: Optional[str] = None


@dataclass
class CanonicalDocumentExport:
    """Canonical export payload for a single owned document."""
    document_id: int
    original_filename: str
    display_name: Optional[str]
    effective_name: str
    document_type: str
    predicted_document_type: Optional[str]
    classification_confidence: Optional[float]
    is_classification_reviewed: bool
    classification_needs_review: Optional[bool]
    status: str
    is_archived: bool
    archived_at: Optional[datetime]
    created_at: datetime
    updated_at: datetime
    extraction_method: Optional[str]
    workflow_status: Optional[str]
    assigned_queue: Optional[str]
    is_workflow_manually_reviewed: bool
    is_fully_human_approved: bool
    review_required_after_reprocess: bool
    quality_warnings: List[str] = field(default_factory=list)
    fields: List[CanonicalFieldExport] = field(default_factory=list)


@dataclass
class OmittedDocumentNotice:
    """Explicit report item explaining why a requested document was skipped."""
    document_id: int
    reason: str
    code: str


@dataclass
class ExportOptionsSummary:
    """Normalized export options embedded into canonical export package."""
    include_confidence: bool = True
    include_evidence: bool = False
    include_workflow: bool = True
    approved_only: bool = False
    completed_workflows_only: bool = False
    validated_fields_only: bool = False
    exclude_fields_needing_review: bool = False
    include_archived: bool = False
    selected_fields: Optional[List[str]] = None
    category: Optional[str] = None


@dataclass
class ExportPackage:
    """Canonical multi-document export dataset passed to format serializers."""
    export_id: Optional[int]
    schema_version: str
    exported_at: datetime
    export_format: str
    export_scope: str
    requested_documents: int
    documents: List[CanonicalDocumentExport] = field(default_factory=list)
    omitted_documents: List[OmittedDocumentNotice] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)
    options: ExportOptionsSummary = field(default_factory=ExportOptionsSummary)
    filters_applied: Dict[str, Any] = field(default_factory=dict)
    privacy_notice: str = (
        "Protected identity and bank account identifiers remain masked. "
        "Raw OCR text, AI credentials, and internal storage paths are excluded."
    )

    @property
    def total_expanded_records(self) -> int:
        """Counts expanded CSV/Excel child records to enforce resource bounds cleanly."""
        count = 0
        for doc in self.documents:
            if not doc.fields:
                count += 1
                continue
            for f in doc.fields:
                if isinstance(f.structured_value, list) and f.structured_value:
                    count += len(f.structured_value)
                else:
                    count += 1
        return count


class BaseDataExporter(ABC):
    """Abstract contract for canonical format serializers."""

    format_name: str = ""
    media_type: str = "application/octet-stream"
    file_extension: str = ""

    @abstractmethod
    def export_bytes(self, package: ExportPackage) -> bytes:
        """Serializes `ExportPackage` cleanly to downloadable bytes."""
        raise NotImplementedError
