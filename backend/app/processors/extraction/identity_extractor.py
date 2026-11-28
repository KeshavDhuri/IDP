"""
Identity Document Specialized Extractor.
Extracts necessary identity fields with mandatory masking of sensitive identifiers,
date consistency validation, and strict avoidance of authenticity claims.
"""
import re
from datetime import date
from typing import Dict, List, Optional

from app.processors.extraction.base import (
    BaseDocumentExtractor,
    build_result,
    extract_labeled_pattern,
    mask_sensitive_identifier,
    parse_date_iso,
)
from app.processors.field_extractors.base import ExtractionResult


class IdentityDocumentExtractor(BaseDocumentExtractor):
    """Deterministic extractor for Passports, Driver Licenses, and National IDs."""

    category = "identity_document"
    extraction_method = "rule_based_identity"

    DOC_TYPE_PATTERNS = [
        ("Passport", re.compile(r"\bpassport\b", re.IGNORECASE)),
        ("Driver License", re.compile(r"\b(?:driver'?s?\s+licen[cs]e|driving\s+licen[cs]e)\b", re.IGNORECASE)),
        ("Aadhaar Card", re.compile(r"\b(?:aadhaar|unique\s+identification\s+authority)\b", re.IGNORECASE)),
        ("PAN Card", re.compile(r"\b(?:permanent\s+account\s+number|income\s+tax\s+department)\b", re.IGNORECASE)),
        ("National ID", re.compile(r"\b(?:national\s+id(?:entity)?(?:\s+card)?|identity\s+card|voter\s+id)\b", re.IGNORECASE)),
    ]

    DOC_NO_RE = re.compile(
        r"\b(?:passport\s*(?:no\.?\b|number\b)|licen[cs]e\s*(?:no\.?\b|number\b)|id\s*(?:no\.?\b|number\b)|document\s*(?:no\.?\b|number\b)|aadhaar\s*(?:no\.?\b|number\b)?|pan)\s*[:\-]\s*([A-Z0-9][A-Z0-9\- ]{3,24})(?=\n|$)",
        re.IGNORECASE,
    )
    PAN_PATTERN_RE = re.compile(r"\b([A-Z]{5}\d{4}[A-Z])\b")
    AADHAAR_PATTERN_RE = re.compile(r"\b(\d{4} \d{4} \d{4})\b")

    NAME_RE = re.compile(r"(?:full\s+name|name|surname\s*/\s*given\s+names)\s*[:\-]\s*([A-Za-z \.\'-]{3,60})(?=\n|$)", re.IGNORECASE)
    DOB_RE = re.compile(r"(?:date\s+of\s+birth|d\.?o\.?b\.?)\s*[:\-]\s*([A-Za-z0-9,/\- ]{6,25})(?=\n|$)", re.IGNORECASE)
    ISSUE_DATE_RE = re.compile(r"(?:date\s+of\s+issue|issue\s+date|issued\s+on)\s*[:\-]\s*([A-Za-z0-9,/\- ]{6,25})(?=\n|$)", re.IGNORECASE)
    EXPIRY_DATE_RE = re.compile(r"(?:date\s+of\s+expiry|expiry\s+date|expiration\s+date|valid\s+(?:thru|until))\s*[:\-]\s*([A-Za-z0-9,/\- ]{6,25})(?=\n|$)", re.IGNORECASE)
    AUTHORITY_RE = re.compile(r"(?:issuing\s+authority|issued\s+by|authority|republic\s+of)\s*[:\-]?\s*([^\n]{3,80})", re.IGNORECASE)
    NATIONALITY_RE = re.compile(r"nationality\s*[:\-]\s*([A-Za-z ]{2,50})(?=\n|$)", re.IGNORECASE)

    def extract(
        self,
        raw_text: str,
        sections: Optional[Dict[str, str]] = None,
    ) -> List[ExtractionResult]:
        if not raw_text or not raw_text.strip():
            return []

        results: List[ExtractionResult] = []

        # 1. Identity Document Type
        for label, pat in self.DOC_TYPE_PATTERNS:
            m = pat.search(raw_text)
            if m:
                results.append(
                    build_result(
                        raw_text,
                        field_name="identity_document_type",
                        extracted_value=label,
                        original_value=m.group(0).strip(),
                        confidence_score=0.92,
                        is_validated=True,
                        validation_message=f"Identified document type '{label}' (format check only; does not verify authenticity).",
                        extraction_method=self.extraction_method,
                        match_span=(m.start(), m.end()),
                    )
                )
                break

        # 2. Masked Document Number (NEVER expose full identifier)
        doc_no_res = extract_labeled_pattern(
            raw_text,
            self.DOC_NO_RE,
            "document_number",
            self.extraction_method,
            confidence=0.90,
            validation_message="Document number extracted and masked for security.",
            is_sensitive=True,
        )
        if not doc_no_res:
            m_pan = self.PAN_PATTERN_RE.search(raw_text) or self.AADHAAR_PATTERN_RE.search(raw_text)
            if m_pan:
                masked = mask_sensitive_identifier(m_pan.group(1))
                doc_no_res = build_result(
                    raw_text,
                    field_name="document_number",
                    extracted_value=masked,
                    original_value=masked,
                    confidence_score=0.88,
                    is_validated=True,
                    validation_message="Document identifier matched and masked for security.",
                    extraction_method=self.extraction_method,
                    match_span=(m_pan.start(), m_pan.end()),
                    is_sensitive=True,
                )
        if doc_no_res:
            results.append(doc_no_res)

        # 3. Full Name
        name_res = extract_labeled_pattern(
            raw_text,
            self.NAME_RE,
            "full_name",
            self.extraction_method,
            confidence=0.86,
            validation_message="Holder full name extracted.",
            normalizer=lambda v: " ".join(w.capitalize() for w in v.split()),
        )
        if name_res:
            results.append(name_res)

        # 4. Dates (DOB, Issue Date, Expiry Date) with Consistency Validation
        dob_res = extract_labeled_pattern(raw_text, self.DOB_RE, "date_of_birth", self.extraction_method, confidence=0.90)
        parsed_dob = None
        if dob_res:
            parsed_dob = parse_date_iso(dob_res.extracted_value or "")
            if parsed_dob and parsed_dob < date.today():
                dob_res.extracted_value = parsed_dob.isoformat()
                dob_res.is_validated = True
                dob_res.validation_message = "Valid date of birth."
            else:
                dob_res.is_validated = False
                dob_res.needs_review = True
                dob_res.confidence_score = 0.45
                dob_res.validation_message = "Invalid or future date of birth."
            results.append(dob_res)

        issue_res = extract_labeled_pattern(raw_text, self.ISSUE_DATE_RE, "issue_date", self.extraction_method, confidence=0.90)
        parsed_issue = None
        if issue_res:
            parsed_issue = parse_date_iso(issue_res.extracted_value or "")
            if parsed_issue:
                issue_res.extracted_value = parsed_issue.isoformat()
                if parsed_dob and parsed_issue <= parsed_dob:
                    issue_res.is_validated = False
                    issue_res.needs_review = True
                    issue_res.confidence_score = 0.45
                    issue_res.validation_message = "Issue date cannot precede date of birth."
                else:
                    issue_res.is_validated = True
                    issue_res.validation_message = "Valid document issue date."
            else:
                issue_res.is_validated = False
                issue_res.needs_review = True
                issue_res.confidence_score = 0.45
                issue_res.validation_message = "Unrecognized issue date format."
            results.append(issue_res)

        exp_res = extract_labeled_pattern(raw_text, self.EXPIRY_DATE_RE, "expiry_date", self.extraction_method, confidence=0.90)
        if exp_res:
            parsed_exp = parse_date_iso(exp_res.extracted_value or "")
            if parsed_exp:
                exp_res.extracted_value = parsed_exp.isoformat()
                if parsed_issue and parsed_exp <= parsed_issue:
                    exp_res.is_validated = False
                    exp_res.needs_review = True
                    exp_res.confidence_score = 0.45
                    exp_res.validation_message = "Expiry date must be after issue date."
                elif parsed_exp < date.today():
                    exp_res.is_validated = False
                    exp_res.needs_review = True
                    exp_res.confidence_score = 0.65
                    exp_res.validation_message = "Document expiry date is in the past (expired)."
                else:
                    exp_res.is_validated = True
                    exp_res.validation_message = "Valid active expiry date (format check only; not authenticity proof)."
            else:
                exp_res.is_validated = False
                exp_res.needs_review = True
                exp_res.confidence_score = 0.45
                exp_res.validation_message = "Unrecognized expiry date format."
            results.append(exp_res)

        # 5. Issuing Authority & Nationality
        auth_res = extract_labeled_pattern(
            raw_text, self.AUTHORITY_RE, "issuing_authority", self.extraction_method,
            confidence=0.82, validation_message="Issuing authority extracted.",
        )
        if auth_res:
            results.append(auth_res)

        nat_res = extract_labeled_pattern(
            raw_text, self.NATIONALITY_RE, "nationality", self.extraction_method,
            confidence=0.88, validation_message="Nationality extracted.",
        )
        if nat_res:
            results.append(nat_res)

        return results
