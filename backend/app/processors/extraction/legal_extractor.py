"""
Legal Document Specialized Extractor.
Extracts document type, title, parties involved, effective/execution/expiry dates,
jurisdiction, contract value, identifiable clause headings, and signatory names.
Strictly avoids providing legal advice or legal conclusions.
"""
import re
from typing import Dict, List, Optional

from app.processors.extraction.base import (
    BaseDocumentExtractor,
    build_result,
    extract_labeled_pattern,
    parse_amount,
    parse_date_iso,
)
from app.processors.field_extractors.base import ExtractionResult


class LegalDocumentExtractor(BaseDocumentExtractor):
    """Deterministic extractor for Contracts, NDAs, Leases, and Legal Agreements."""

    category = "legal_document"
    extraction_method = "rule_based_legal"

    LEGAL_TYPES = [
        ("Non-Disclosure Agreement", re.compile(r"\bnon-disclosure\s+agreement|confidentiality\s+agreement|\bnda\b", re.IGNORECASE)),
        ("Lease Agreement", re.compile(r"\blease\s+agreement\b", re.IGNORECASE)),
        ("Service Agreement", re.compile(r"\bservice\s+agreement|master\s+services\s+agreement\b", re.IGNORECASE)),
        ("Employment Agreement", re.compile(r"\bemployment\s+agreement\b", re.IGNORECASE)),
        ("Memorandum of Understanding", re.compile(r"\bmemorandum\s+of\s+understanding\b", re.IGNORECASE)),
        ("Power of Attorney", re.compile(r"\bpower\s+of\s+attorney\b", re.IGNORECASE)),
        ("Affidavit", re.compile(r"\baffidavit\b", re.IGNORECASE)),
        ("Legal Agreement", re.compile(r"\bthis\s+agreement\b|\bcontract\b", re.IGNORECASE)),
    ]

    EFFECTIVE_DATE_RE = re.compile(
        r"(?:effective\s+date|entered\s+into\s+as\s+of|commencement\s+date)\s*[:\-]?\s*([A-Za-z0-9,/\- ]{6,25}?)(?=\.|,?\s+by|\n|$)",
        re.IGNORECASE,
    )
    EXECUTION_DATE_RE = re.compile(
        r"(?:execution\s+date|executed\s+on|signed\s+on|date\s+of\s+execution)\s*[:\-]\s*([A-Za-z0-9,/\- ]{6,25}?)(?=\n|$)",
        re.IGNORECASE,
    )
    EXPIRY_DATE_RE = re.compile(
        r"(?:expiry\s+date|expiration\s+date|termination\s+date|valid\s+until)\s*[:\-]\s*([A-Za-z0-9,/\- ]{6,25}?)(?=\n|$)",
        re.IGNORECASE,
    )
    JURISDICTION_RE = re.compile(
        r"(?:governing\s+law(?:\s*(?:&|and)\s*jurisdiction)?|jurisdiction)\s*[:\-]\s*([^\n\.]{3,90})",
        re.IGNORECASE,
    )
    CONTRACT_VALUE_RE = re.compile(
        r"(?:contract\s+value|total\s+consideration|agreement\s+value|fee\s+amount)\s*[:\-]\s*([$€£₹]?\s*[\d,]+(?:\.\d{1,2})?)",
        re.IGNORECASE,
    )
    PARTIES_RE = re.compile(
        r"by\s+and\s+between\s+([A-Za-z0-9 ,&\.\'-]{2,70}?)\s*(?:\([^\)]+\))?\s+and\s+([A-Za-z0-9 ,&\.\'-]{2,70}?)(?=\s*\(|\s*\.|\n|,\s*each)",
        re.IGNORECASE,
    )
    CLAUSE_HEADING_RE = re.compile(
        r"^(?:(?:section|article|clause)\s+\d+(?:\.\d+)?|\d+\.)\s+([A-Z][A-Za-z ,&/\-]{3,60})$",
        re.MULTILINE,
    )
    SIGNATORY_RE = re.compile(
        r"(?:signed\s+by|signatory|name)\s*[:\-]\s*([A-Z][A-Za-z\.\'\- ]{2,55})(?=\n|$)",
        re.IGNORECASE,
    )

    def extract(
        self,
        raw_text: str,
        sections: Optional[Dict[str, str]] = None,
    ) -> List[ExtractionResult]:
        if not raw_text or not raw_text.strip():
            return []

        results: List[ExtractionResult] = []

        # 1. Legal Document Type & Title
        for label, pat in self.LEGAL_TYPES:
            m = pat.search(raw_text)
            if m:
                results.append(
                    build_result(
                        raw_text,
                        field_name="legal_document_type",
                        extracted_value=label,
                        original_value=m.group(0).strip(),
                        confidence_score=0.90,
                        is_validated=True,
                        validation_message=f"Matched legal document category '{label}' (informational extraction only, not legal advice).",
                        extraction_method=self.extraction_method,
                        match_span=(m.start(), m.end()),
                    )
                )
                break

        first_lines = [ln.strip() for ln in raw_text.splitlines() if ln.strip()][:5]
        for ln in first_lines:
            if 4 <= len(ln) <= 90 and any(
                kw in ln.lower() for kw in ("agreement", "contract", "memorandum", "affidavit", "deed", "terms", "power of attorney")
            ):
                results.append(
                    build_result(
                        raw_text,
                        field_name="title",
                        extracted_value=ln,
                        original_value=ln,
                        confidence_score=0.88,
                        is_validated=True,
                        validation_message="Document title extracted from header.",
                        extraction_method=self.extraction_method,
                    )
                )
                break

        # 2. Parties Involved
        m_parties = self.PARTIES_RE.search(raw_text)
        if m_parties:
            parties = [
                re.sub(r"\s+", " ", m_parties.group(1)).strip(" ,."),
                re.sub(r"\s+", " ", m_parties.group(2)).strip(" ,."),
            ]
            results.append(
                build_result(
                    raw_text,
                    field_name="parties_involved",
                    extracted_value=" & ".join(parties),
                    original_value=m_parties.group(0).strip(),
                    confidence_score=0.86,
                    is_validated=True,
                    validation_message="Identified contracting parties from agreement preamble.",
                    extraction_method=self.extraction_method,
                    match_span=(m_parties.start(), m_parties.end()),
                    field_type="list",
                    structured_value=parties,
                )
            )

        # 3. Dates (Effective, Execution, Expiry) & Important Dates
        important_dates: List[str] = []
        eff_res = extract_labeled_pattern(raw_text, self.EFFECTIVE_DATE_RE, "effective_date", self.extraction_method, confidence=0.88)
        parsed_eff = None
        if eff_res:
            parsed_eff = parse_date_iso(eff_res.extracted_value or "")
            if parsed_eff:
                eff_res.extracted_value = parsed_eff.isoformat()
                eff_res.is_validated = True
                eff_res.validation_message = "Valid effective date."
                important_dates.append(f"Effective: {parsed_eff.isoformat()}")
            else:
                eff_res.is_validated = False
                eff_res.needs_review = True
                eff_res.confidence_score = 0.50
                eff_res.validation_message = "Effective date requires human verification."
            results.append(eff_res)

        exec_res = extract_labeled_pattern(raw_text, self.EXECUTION_DATE_RE, "execution_date", self.extraction_method, confidence=0.88)
        if exec_res:
            parsed_exec = parse_date_iso(exec_res.extracted_value or "")
            if parsed_exec:
                exec_res.extracted_value = parsed_exec.isoformat()
                exec_res.is_validated = True
                exec_res.validation_message = "Valid execution date."
                important_dates.append(f"Execution: {parsed_exec.isoformat()}")
            else:
                exec_res.is_validated = False
                exec_res.needs_review = True
                exec_res.confidence_score = 0.50
                exec_res.validation_message = "Execution date requires human verification."
            results.append(exec_res)

        exp_res = extract_labeled_pattern(raw_text, self.EXPIRY_DATE_RE, "expiry_date", self.extraction_method, confidence=0.88)
        if exp_res:
            parsed_exp = parse_date_iso(exp_res.extracted_value or "")
            if parsed_exp:
                exp_res.extracted_value = parsed_exp.isoformat()
                if parsed_eff and parsed_exp < parsed_eff:
                    exp_res.is_validated = False
                    exp_res.needs_review = True
                    exp_res.confidence_score = 0.45
                    exp_res.validation_message = "Expiry date precedes effective date."
                else:
                    exp_res.is_validated = True
                    exp_res.validation_message = "Valid expiry date."
                important_dates.append(f"Expiry: {parsed_exp.isoformat()}")
            else:
                exp_res.is_validated = False
                exp_res.needs_review = True
                exp_res.confidence_score = 0.50
                exp_res.validation_message = "Expiry date requires human verification."
            results.append(exp_res)

        if important_dates:
            results.append(
                build_result(
                    raw_text,
                    field_name="important_dates",
                    extracted_value=", ".join(important_dates),
                    original_value="; ".join(important_dates),
                    confidence_score=0.88,
                    is_validated=True,
                    validation_message="Chronological summary of extracted agreement dates.",
                    extraction_method=self.extraction_method,
                    field_type="list",
                    structured_value=important_dates,
                )
            )

        # 4. Jurisdiction & Contract Value
        jur_res = extract_labeled_pattern(
            raw_text, self.JURISDICTION_RE, "jurisdiction", self.extraction_method,
            confidence=0.90, validation_message="Governing law / jurisdiction extracted.",
        )
        if jur_res:
            results.append(jur_res)

        val_res = extract_labeled_pattern(raw_text, self.CONTRACT_VALUE_RE, "contract_value", self.extraction_method, confidence=0.88)
        if val_res:
            amt = parse_amount(val_res.extracted_value or "")
            if amt is not None:
                val_res.extracted_value = f"{amt:.2f}"
                val_res.is_validated = True
                val_res.validation_message = "Valid numeric contract value."
            else:
                val_res.is_validated = False
                val_res.needs_review = True
                val_res.confidence_score = 0.45
                val_res.validation_message = "Contract value could not be parsed numerically."
            results.append(val_res)

        # 5. Clause Headings (Ordered)
        clauses: List[str] = []
        for m_c in self.CLAUSE_HEADING_RE.finditer(raw_text):
            heading = re.sub(r"\s+", " ", m_c.group(1)).strip(" :-.")
            if heading and heading not in clauses:
                clauses.append(heading)
        if clauses:
            results.append(
                build_result(
                    raw_text,
                    field_name="clause_headings",
                    extracted_value=", ".join(clauses),
                    original_value="\n".join(clauses),
                    confidence_score=0.86,
                    is_validated=True,
                    validation_message=f"Identified {len(clauses)} clause heading(s) (no legal interpretation performed).",
                    extraction_method=self.extraction_method,
                    field_type="list",
                    structured_value=clauses,
                )
            )

        # 6. Signatory Names
        signatories: List[str] = []
        for m_s in self.SIGNATORY_RE.finditer(raw_text):
            sig = re.sub(r"\s+", " ", m_s.group(1)).strip(" ,.")
            if sig and sig not in signatories:
                signatories.append(sig)
        if signatories:
            results.append(
                build_result(
                    raw_text,
                    field_name="signatories",
                    extracted_value=", ".join(signatories),
                    original_value=", ".join(signatories),
                    confidence_score=0.85,
                    is_validated=True,
                    validation_message="Extracted signatory name(s).",
                    extraction_method=self.extraction_method,
                    field_type="list",
                    structured_value=signatories,
                )
            )

        return results
