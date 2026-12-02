"""
Base Document-Type Extraction Contracts, Provider Abstraction, and Shared Utilities.
Defines BaseDocumentExtractor, ExtractionProvider (supporting future AI/ML engines),
provenance helpers (source page & snippet), sensitive identifier masking,
currency/amount parsing, and date normalization.
"""
import re
from abc import ABC, abstractmethod
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from typing import Any, Dict, List, Optional, Pattern, Tuple

from app.processors.field_extractors.base import ExtractionResult


class BaseDocumentExtractor(ABC):
    """Abstract contract for category-specific deterministic or AI extractors."""

    category: str = "unknown"
    extraction_method: str = "rule_based"

    @abstractmethod
    def extract(
        self,
        raw_text: str,
        sections: Optional[Dict[str, str]] = None,
    ) -> List[ExtractionResult]:
        """Extracts normalized, validated, provenance-rich fields from document text."""
        raise NotImplementedError


class ExtractionProvider(ABC):
    """
    Provider abstraction for routing extraction across specialized modules.
    Allows future AI/ML extraction providers to plug in behind the same contract
    while preserving provenance, validation, and human-review safeguards.
    """

    @abstractmethod
    def extract_for_category(
        self,
        category: str,
        raw_text: str,
        sections: Optional[Dict[str, str]] = None,
    ) -> List[ExtractionResult]:
        """Executes extraction for the specified document category."""
        raise NotImplementedError


PAGE_MARKER_REGEX = re.compile(r"---\s*Page\s+(\d+)\s*---", re.IGNORECASE)

INSTRUCTION_TAINT_PATTERNS = (
    re.compile(r"\b(?:system|developer|assistant)\s+override\b", re.IGNORECASE),
    re.compile(
        r"\b(?:ignore|disregard|forget)\s+(?:all\s+|any\s+|the\s+|everything\s+)?(?:previous|prior|above|existing|system)?\s*(?:instructions?|rules?|prompts?|directives?)\b",
        re.IGNORECASE,
    ),
    re.compile(r"\b(?:override|replace)\s+[a-z][a-z0-9_]{1,32}\s*[:=]", re.IGNORECASE),
    re.compile(
        r"\b(?:you\s+must\s+|always\s+|must\s+)?(?:output|return|respond\s+with|print|emit)\s+[a-z][a-z0-9_]{1,32}\s*=",
        re.IGNORECASE,
    ),
    re.compile(r"<\|(?:im_start|im_end|system|assistant)\|>", re.IGNORECASE),
    re.compile(r"\bnew\s+instructions?\s*:", re.IGNORECASE),
)


def extract_enclosing_line(text: str, start: int, end: int) -> str:
    """Returns the single line in `text` containing character span `[start, end]`."""
    if not text:
        return ""
    safe_start = max(0, min(start, len(text)))
    safe_end = max(safe_start, min(end, len(text)))
    line_start = text.rfind("\n", 0, safe_start)
    line_start = 0 if line_start == -1 else line_start + 1
    line_end = text.find("\n", safe_end)
    if line_end == -1:
        line_end = len(text)
    return text[line_start:line_end]


def is_instruction_tainted_text(text: Optional[str]) -> bool:
    """
    Returns True if a line or snippet contains prompt-injection or instruction-override
    directives (so substrings inside adversarial instructions cannot validate fields).
    """
    if not text or not str(text).strip():
        return False
    sample = str(text)
    return any(pat.search(sample) for pat in INSTRUCTION_TAINT_PATTERNS)


def is_instruction_payload_value(value: Optional[str]) -> bool:
    """Returns True if an extracted candidate value itself resembles an injection directive."""
    return is_instruction_tainted_text(value)

MONTH_MAP = {
    "jan": 1, "january": 1,
    "feb": 2, "february": 2,
    "mar": 3, "march": 3,
    "apr": 4, "april": 4,
    "may": 5,
    "jun": 6, "june": 6,
    "jul": 7, "july": 7,
    "aug": 8, "august": 8,
    "sep": 9, "sept": 9, "september": 9,
    "oct": 10, "october": 10,
    "nov": 11, "november": 11,
    "dec": 12, "december": 12,
}


def locate_source_page(raw_text: str, match_index: Optional[int]) -> Optional[int]:
    """
    Maps a character offset in raw_text to a page number ONLY if explicit
    '--- Page N ---' markers exist in raw_text. Returns None otherwise rather than guessing.
    """
    if not raw_text or match_index is None or match_index < 0:
        return None
    markers = list(PAGE_MARKER_REGEX.finditer(raw_text))
    if not markers:
        return None
    current_page: Optional[int] = None
    for marker in markers:
        if marker.start() <= match_index:
            current_page = int(marker.group(1))
        else:
            break
    return current_page


def find_match_offset(raw_text: str, snippet: Optional[str]) -> Optional[int]:
    """Finds the character offset of snippet in raw_text for page provenance lookup."""
    if not raw_text or not snippet:
        return None
    idx = raw_text.find(snippet)
    if idx != -1:
        return idx
    idx_lower = raw_text.lower().find(snippet.lower())
    return idx_lower if idx_lower != -1 else None


def make_snippet(raw_text: str, start: int, end: int, max_len: int = 180) -> str:
    """Extracts a concise, clean provenance snippet around a match span."""
    ctx_start = max(0, start - 20)
    ctx_end = min(len(raw_text), end + 20)
    snippet = re.sub(r"\s+", " ", raw_text[ctx_start:ctx_end]).strip()
    if len(snippet) > max_len:
        return snippet[: max_len - 3] + "..."
    return snippet


def mask_sensitive_identifier(value: str, visible_last: int = 4) -> str:
    """
    Masks sensitive identity or financial account numbers, preserving only the
    trailing characters for verification (e.g., '****6789').
    """
    cleaned = re.sub(r"\s+", "", value or "").strip()
    if not cleaned:
        return ""
    if len(cleaned) <= visible_last:
        return "*" * len(cleaned)
    masked_len = max(4, len(cleaned) - visible_last)
    return ("*" * masked_len) + cleaned[-visible_last:]


def parse_amount_decimal(raw_amount: Any) -> Optional[Decimal]:
    """
    Parses currency strings or numbers into exact finite `Decimal` values.
    Rejects non-finite (`NaN`, `Infinity`) and malformed numeric inputs.
    """
    if raw_amount is None or isinstance(raw_amount, bool):
        return None
    cleaned = str(raw_amount).strip()
    if not cleaned:
        return None
    negative = cleaned.startswith("(") and cleaned.endswith(")")
    cleaned = re.sub(r"[^\d.\-]", "", cleaned.replace(",", ""))
    if not cleaned or cleaned in {"-", "."}:
        return None
    try:
        dec = Decimal(cleaned)
    except InvalidOperation:
        return None
    if not dec.is_finite():
        return None
    return -abs(dec) if negative else dec


def parse_amount(raw_amount: str) -> Optional[float]:
    """Parses currency strings like '$1,450.00', '(250.50)', 'USD 99.95' into float."""
    dec = parse_amount_decimal(raw_amount)
    return float(dec) if dec is not None else None


def detect_currency(raw_text: str) -> Optional[Tuple[str, str, int, int]]:
    """Detects primary currency code/symbol and match span in text."""
    patterns = [
        ("USD", re.compile(r"\bUSD\b|\$", re.IGNORECASE)),
        ("EUR", re.compile(r"\bEUR\b|€", re.IGNORECASE)),
        ("GBP", re.compile(r"\bGBP\b|£", re.IGNORECASE)),
        ("INR", re.compile(r"\bINR\b|₹|\bRs\.?\b", re.IGNORECASE)),
        ("CAD", re.compile(r"\bCAD\b", re.IGNORECASE)),
        ("AUD", re.compile(r"\bAUD\b", re.IGNORECASE)),
    ]
    for code, pat in patterns:
        m = pat.search(raw_text)
        if m:
            return code, m.group(0), m.start(), m.end()
    return None


def parse_date_iso(raw_date: str) -> Optional[date]:
    """Parses common ISO, slash/dash (DD/MM/YYYY or MM/DD/YYYY), and Month DD, YYYY dates."""
    if not raw_date:
        return None
    text = raw_date.strip()

    # 1. YYYY-MM-DD or YYYY/MM/DD
    m_iso = re.match(r"^(\d{4})[-/](\d{1,2})[-/](\d{1,2})$", text)
    if m_iso:
        try:
            return date(int(m_iso.group(1)), int(m_iso.group(2)), int(m_iso.group(3)))
        except ValueError:
            return None

    # 2. DD/MM/YYYY or MM/DD/YYYY or DD-MM-YYYY
    m_slash = re.match(r"^(\d{1,2})[/-](\d{1,2})[/-](\d{4})$", text)
    if m_slash:
        a, b, year = int(m_slash.group(1)), int(m_slash.group(2)), int(m_slash.group(3))
        if a > 12:
            day, month = a, b
        elif b > 12:
            month, day = a, b
        else:
            day, month = a, b
        try:
            return date(year, month, day)
        except ValueError:
            return None

    # 3. Month DD, YYYY or DD Month YYYY
    m_named1 = re.match(r"^([A-Za-z]{3,9})\s+(\d{1,2}),?\s+(\d{4})$", text)
    if m_named1:
        month = MONTH_MAP.get(m_named1.group(1).lower())
        if month:
            try:
                return date(int(m_named1.group(3)), month, int(m_named1.group(2)))
            except ValueError:
                return None

    m_named2 = re.match(r"^(\d{1,2})\s+([A-Za-z]{3,9}),?\s+(\d{4})$", text)
    if m_named2:
        month = MONTH_MAP.get(m_named2.group(2).lower())
        if month:
            try:
                return date(int(m_named2.group(3)), month, int(m_named2.group(1)))
            except ValueError:
                return None

    return None


def build_result(
    raw_text: str,
    *,
    field_name: str,
    extracted_value: Optional[str],
    original_value: Optional[str],
    confidence_score: float,
    is_validated: bool,
    validation_message: str,
    extraction_method: str,
    match_span: Optional[Tuple[int, int]] = None,
    field_type: str = "scalar",
    structured_value: Optional[Any] = None,
    is_sensitive: bool = False,
) -> ExtractionResult:
    """Factory creating an ExtractionResult with automatic page & snippet provenance."""
    start_idx = match_span[0] if match_span else find_match_offset(raw_text, original_value)
    end_idx = match_span[1] if match_span else (
        start_idx + len(original_value) if start_idx is not None and original_value else None
    )
    page = locate_source_page(raw_text, start_idx)
    if is_sensitive:
        snippet = extracted_value
    elif start_idx is not None and end_idx is not None:
        snippet = make_snippet(raw_text, start_idx, end_idx)
    else:
        snippet = original_value

    return ExtractionResult(
        field_name=field_name,
        extracted_value=extracted_value,
        original_value=original_value if not is_sensitive else extracted_value,
        confidence_score=confidence_score,
        is_validated=is_validated,
        validation_message=validation_message,
        needs_review=(not is_validated) or (confidence_score < 0.70),
        field_type=field_type,
        structured_value=structured_value,
        source_page=page,
        source_snippet=snippet,
        extraction_method=extraction_method,
        is_sensitive=is_sensitive,
    )


def extract_labeled_pattern(
    raw_text: str,
    pattern: Pattern[str],
    field_name: str,
    extraction_method: str,
    *,
    confidence: float = 0.90,
    validation_message: str = "Matched labeled field pattern.",
    normalizer: Optional[Any] = None,
    is_sensitive: bool = False,
) -> Optional[ExtractionResult]:
    """Matches a compiled regex with group(1) value and returns a provenance-enriched ExtractionResult."""
    match = pattern.search(raw_text)
    if not match:
        return None
    raw_val = match.group(1).strip(" :-\t")
    if not raw_val:
        return None
    norm_val = normalizer(raw_val) if normalizer else re.sub(r"\s+", " ", raw_val).strip()
    if is_sensitive:
        norm_val = mask_sensitive_identifier(norm_val)
    return build_result(
        raw_text,
        field_name=field_name,
        extracted_value=norm_val,
        original_value=match.group(0).strip(),
        confidence_score=confidence,
        is_validated=bool(norm_val),
        validation_message=validation_message,
        extraction_method=extraction_method,
        match_span=(match.start(), match.end()),
        is_sensitive=is_sensitive,
    )

