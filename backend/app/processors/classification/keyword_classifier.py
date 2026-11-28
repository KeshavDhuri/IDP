"""
Deterministic Rule-Based & Keyword Document Classifier.
Scores candidate document categories using weighted keywords, section headings,
recognized field patterns, document-specific terminology, and structured fields.
"""
import re
from dataclasses import dataclass
from typing import Dict, List, Optional, Pattern, Tuple

from app.processors.classification.base import (
    BaseClassifier,
    ClassificationOutput,
    DocumentCategory,
    CATEGORY_DISPLAY_NAMES,
)


@dataclass(frozen=True)
class SignalRule:
    """A deterministic evidence rule with display label, regex, and weight."""
    label: str
    pattern: Pattern[str]
    weight: float


def _compile_rules(specs: List[Tuple[str, str, float]]) -> List[SignalRule]:
    return [
        SignalRule(label=label, pattern=re.compile(pattern, re.IGNORECASE | re.MULTILINE), weight=weight)
        for label, pattern, weight in specs
    ]


class KeywordClassifier(BaseClassifier):
    """
    Explainable rule-based classifier using domain keywords, section headings,
    structural field patterns, and extracted entity signals.
    """

    MINIMUM_EVIDENCE_SCORE = 2.5
    MINIMUM_SIGNAL_COUNT = 2
    SATURATION_SCORE = 9.0

    # Category-specific keyword, heading, and structural pattern rules
    CATEGORY_RULES: Dict[str, List[SignalRule]] = {
        DocumentCategory.RESUME.value: _compile_rules([
            ("Curriculum Vitae / Resume", r"\b(?:curriculum\s+vitae|resume)\b", 2.5),
            ("Education Section", r"^\s*(?:education|academic\s+qualifications|academic\s+background)\b", 2.0),
            ("Experience Section", r"^\s*(?:work\s+experience|professional\s+experience|experience|employment\s+history)\b", 2.4),
            ("Skills Section", r"^\s*(?:technical\s+skills|skills|core\s+competencies|skill\s+set)\b", 2.4),
            ("Projects Section", r"^\s*(?:academic\s+projects|personal\s+projects|key\s+projects|projects)\b", 2.0),
            ("Certifications Section", r"^\s*(?:certifications|licenses\s*(?:&|and)\s*certifications)\b", 1.6),
            ("Objective / Summary", r"^\s*(?:career\s+objective|objective|professional\s+summary|executive\s+summary)\b", 2.0),
            ("LinkedIn Profile", r"linkedin\.com/in/", 1.4),
            ("GitHub Profile", r"github\.com/", 1.4),
            ("Internship / Job Role", r"\b(?:intern|internship|software\s+(?:engineer|developer)|references\s+available)\b", 1.3),
            ("Academic Degree", r"\b(?:bachelor\s+of|master\s+of|b\.tech|m\.tech|b\.sc|m\.sc|b\.e\.|mba)\b", 1.0),
            ("CGPA / GPA", r"\b(?:cgpa|gpa)\b", 0.9),
        ]),
        DocumentCategory.INVOICE.value: _compile_rules([
            ("Tax / Commercial Invoice", r"\b(?:tax\s+invoice|commercial\s+invoice|proforma\s+invoice)\b", 3.0),
            ("Invoice Keyword", r"\binvoice\b", 1.6),
            ("Invoice Number", r"\b(?:invoice\s*(?:no\.?|number|#)|inv[-\s]*#?\d+)\b", 2.8),
            ("Bill To", r"\bbill\s+to\b", 2.4),
            ("Ship To", r"\bship\s+to\b", 1.8),
            ("Invoice Date", r"\binvoice\s+date\b", 2.2),
            ("Due Date", r"\bdue\s+date\b", 1.8),
            ("Purchase Order", r"\b(?:purchase\s+order|p\.?o\.?\s*(?:no\.?|number|#))\b", 2.0),
            ("Subtotal", r"\bsub[-\s]?total\b", 1.4),
            ("Tax / VAT / GST", r"\b(?:sales\s+tax|tax\s*\(?%|vat|gst|cgst|sgst|igst)\b", 1.2),
            ("Total Amount / Amount Due", r"\b(?:total\s+amount(?:\s+due)?|amount\s+due|balance\s+due)\b", 1.8),
            ("Payment Terms", r"\b(?:payment\s+terms|net\s+\d+|remit\s+to)\b", 1.8),
            ("Line Item Columns", r"\b(?:unit\s+price|qty|quantity)\b", 1.3),
        ]),
        DocumentCategory.RECEIPT.value: _compile_rules([
            ("Receipt Number", r"\breceipt\s*(?:no\.?|number|#)\b", 3.0),
            ("Receipt Header", r"\b(?:sales\s+receipt|payment\s+receipt|official\s+receipt|cash\s+receipt|receipt)\b", 2.0),
            ("Payment Method", r"\bpayment\s+method\b", 2.4),
            ("Transaction ID", r"\b(?:transaction\s*(?:id|no\.?|#)|txn\s*(?:id|no\.?))\b", 2.4),
            ("Amount Paid", r"\b(?:amount\s+paid|total\s+paid|paid\s+amount)\b", 2.2),
            ("Merchant", r"\bmerchant\b", 2.0),
            ("Cashier / Register / POS", r"\b(?:cashier|register\s*#|terminal\s*id|pos\b|store\s*#)\b", 2.0),
            ("Change Due", r"\bchange\s+due\b", 2.0),
            ("Card Payment", r"\b(?:visa|mastercard|amex|debit\s+card|credit\s+card|card\s+ending)\b", 1.6),
            ("Authorization Code", r"\b(?:auth\s*code|approval\s*code)\b", 1.6),
            ("Receipt Thank You", r"\bthank\s+you\s+for\s+(?:your\s+purchase|shopping)\b", 1.8),
            ("Tip / Gratuity", r"\b(?:tip|gratuity)\b", 1.2),
        ]),
        DocumentCategory.IDENTITY_DOCUMENT.value: _compile_rules([
            ("Passport", r"\bpassport\b", 3.0),
            ("Driver License", r"\b(?:driver'?s?\s+licen[cs]e|driving\s+licen[cs]e)\b", 3.0),
            ("National ID Card", r"\b(?:national\s+id(?:entity)?(?:\s+card)?|identity\s+card|identification\s+card|voter\s+id)\b", 2.8),
            ("Aadhaar / UIDAI", r"\b(?:aadhaar|unique\s+identification\s+authority)\b", 3.0),
            ("PAN Card", r"\b(?:permanent\s+account\s+number|income\s+tax\s+department)\b", 2.8),
            ("PAN Number Pattern", r"\b[A-Z]{5}\d{4}[A-Z]\b", 2.2),
            ("Aadhaar Number Pattern", r"\b\d{4}\s\d{4}\s\d{4}\b", 2.0),
            ("Passport MRZ", r"P<[A-Z]{3}[A-Z<]{5,}", 3.0),
            ("Date of Birth", r"\b(?:date\s+of\s+birth|d\.?o\.?b\.?)\b", 1.8),
            ("Nationality", r"\bnationality\b", 1.6),
            ("Issue / Expiry Date", r"\b(?:date\s+of\s+issue|issue\s+date|date\s+of\s+expiry|expiry\s+date|expiration\s+date|valid\s+thru)\b", 1.8),
            ("ID / Document Number", r"\b(?:passport\s+no\.?|licen[cs]e\s+no\.?|id\s+number|document\s+no\.?)\b", 2.0),
            ("Place of Birth / Issuing Authority", r"\b(?:place\s+of\s+birth|issuing\s+authority|sex\s*[:/]\s*[MFX])\b", 1.5),
        ]),
        DocumentCategory.ACADEMIC_CERTIFICATE.value: _compile_rules([
            ("Certification Phrase", r"\b(?:this\s+is\s+to\s+certify|hereby\s+certifies|has\s+been\s+awarded|conferred\s+upon)\b", 3.0),
            ("Degree / Provisional Certificate", r"\b(?:degree\s+certificate|provisional\s+certificate|certificate\s+of\s+(?:completion|achievement|merit|graduation))\b", 2.8),
            ("Marksheet / Transcript", r"\b(?:statement\s+of\s+marks|mark\s*sheet|grade\s+card|academic\s+transcript|official\s+transcript)\b", 2.8),
            ("Roll / Registration Number", r"\b(?:roll\s*(?:no\.?|number)|registration\s*(?:no\.?|number)|enrollment\s*(?:no\.?|number)|seat\s*(?:no\.?|number))\b", 2.2),
            ("Academic Officials", r"\b(?:controller\s+of\s+examinations|registrar|vice[-\s]?chancellor|chancellor|dean\s+of)\b", 2.4),
            ("Convocation / Diploma", r"\b(?:convocation|diploma\s+in|degree\s+of)\b", 2.0),
            ("University / Board", r"\b(?:university|board\s+of\s+(?:secondary|higher|technical)\s+education)\b", 1.4),
            ("Semester / Examination", r"\b(?:semester|examination\s+held|credit\s+hours|sgpa|first\s+class\s+with\s+distinction|cum\s+laude)\b", 1.6),
            ("Academic Score", r"\b(?:cgpa|grade\s+point\s+average|percentage\s+of\s+marks)\b", 1.0),
        ]),
        DocumentCategory.BANK_STATEMENT.value: _compile_rules([
            ("Bank / Account Statement", r"\b(?:bank\s+statement|account\s+statement|statement\s+of\s+account|monthly\s+statement)\b", 3.0),
            ("Account Number", r"\b(?:account\s*(?:no\.?|number)|a/c\s*(?:no\.?|number))\b", 2.2),
            ("Opening Balance", r"\b(?:opening\s+balance|beginning\s+balance|balance\s+brought\s+forward)\b", 2.4),
            ("Closing Balance", r"\b(?:closing\s+balance|ending\s+balance|balance\s+carried\s+forward|available\s+balance)\b", 2.4),
            ("Transaction History", r"\b(?:transaction\s+history|account\s+activity|account\s+summary|statement\s+period)\b", 2.2),
            ("Debit / Credit", r"\b(?:debit|credit)\b", 1.4),
            ("Banking Codes", r"\b(?:ifsc|iban|swift|routing\s+number|sort\s+code)\b", 2.0),
            ("Deposits / Withdrawals", r"\b(?:withdrawal|deposit|wire\s+transfer|ach|overdraft|checking\s+account|savings\s+account)\b", 1.6),
        ]),
        DocumentCategory.LEGAL_DOCUMENT.value: _compile_rules([
            ("Legal Agreement Title", r"\b(?:non-disclosure\s+agreement|confidentiality\s+agreement|lease\s+agreement|service\s+agreement|employment\s+agreement|memorandum\s+of\s+understanding)\b", 3.0),
            ("Power of Attorney / Affidavit", r"\b(?:power\s+of\s+attorney|affidavit|last\s+will\s+and\s+testament|legal\s+notice)\b", 3.0),
            ("Agreement / Contract", r"\b(?:this\s+agreement|contract|terms\s+and\s+conditions|deed)\b", 1.8),
            ("Recitals / Archaic Legal", r"\b(?:whereas|hereinafter|witnesseth|in\s+witness\s+whereof|now,?\s+therefore|pursuant\s+to)\b", 2.4),
            ("Party Clauses", r"\b(?:party\s+of\s+the\s+first\s+part|party\s+of\s+the\s+second\s+part|executed\s+by|undersigned)\b", 2.2),
            ("Governing Law / Jurisdiction", r"\b(?:governing\s+law|jurisdiction|arbitration|dispute\s+resolution|severability|force\s+majeure)\b", 2.2),
            ("Liability / Indemnification", r"\b(?:indemnify|indemnification|limitation\s+of\s+liability|breach\s+of\s+contract|termination\s+clause)\b", 2.0),
            ("Confidentiality / IP", r"\b(?:confidential\s+information|intellectual\s+property|binding\s+upon)\b", 1.6),
            ("Court / Litigation", r"\b(?:plaintiff|defendant|notary\s+public|court\s+of)\b", 1.8),
        ]),
    }

    # Optional structured field boosts from Phase 7 extraction
    STRUCTURED_FIELD_SIGNALS: Dict[str, Dict[str, float]] = {
        DocumentCategory.RESUME.value: {
            "skills": 1.4,
            "linkedin_url": 1.2,
            "github_url": 1.2,
            "full_name": 0.4,
        },
        DocumentCategory.ACADEMIC_CERTIFICATE.value: {
            "degree": 0.6,
            "institution": 0.6,
            "cgpa": 0.5,
        },
    }

    def classify(
        self,
        raw_text: str,
        structured_fields: Optional[Dict[str, str]] = None,
        sections: Optional[Dict[str, str]] = None,
        confidence_threshold: float = 0.70,
    ) -> ClassificationOutput:
        """
        Deterministically classifies raw_text and optional structured fields into
        one of the supported document categories with explainable evidence.
        """
        if not raw_text or not raw_text.strip():
            return ClassificationOutput(
                document_type=DocumentCategory.UNKNOWN.value,
                confidence_score=0.0,
                matched_keywords=[],
                classification_reason="No readable text was available to classify this document.",
                needs_review=True,
                category_scores={},
            )

        scores: Dict[str, float] = {}
        matched_by_category: Dict[str, List[str]] = {}

        # 1. Evaluate regex keyword, heading, and structural pattern rules
        for category, rules in self.CATEGORY_RULES.items():
            cat_score = 0.0
            cat_matches: List[str] = []

            for rule in rules:
                if rule.pattern.search(raw_text):
                    cat_score += rule.weight
                    cat_matches.append(rule.label)

            # 2. Integrate detected section headings if available
            if sections and category == DocumentCategory.RESUME.value:
                resume_sections = {"education", "experience", "skills", "projects", "certifications"}
                present_sections = resume_sections.intersection(sections.keys())
                # Small bonus only when explicit section headings exist and aren't already counted
                if len(present_sections) >= 2 and cat_score > 0:
                    for sec in sorted(present_sections):
                        sec_label = f"Detected '{sec.title()}' Section"
                        if not any(sec.title() in m for m in cat_matches):
                            cat_score += 1.0
                            cat_matches.append(sec_label)

            # 3. Integrate structured fields only as corroborating evidence (never standalone)
            if structured_fields and cat_score > 0:
                field_boosts = self.STRUCTURED_FIELD_SIGNALS.get(category, {})
                for field_name, boost in field_boosts.items():
                    if structured_fields.get(field_name):
                        cat_score += boost
                        cat_matches.append(f"Extracted Field: {field_name}")

            scores[category] = round(cat_score, 3)
            matched_by_category[category] = cat_matches

        # Rank categories by total evidence score
        ranked = sorted(scores.items(), key=lambda item: (item[1], len(matched_by_category[item[0]])), reverse=True)
        top_category, top_score = ranked[0]
        second_category, second_score = ranked[1] if len(ranked) > 1 else (DocumentCategory.UNKNOWN.value, 0.0)
        top_matches = matched_by_category[top_category]

        # 4. Enforce minimum evidence threshold -> fallback to Unknown
        if top_score < self.MINIMUM_EVIDENCE_SCORE or len(top_matches) < self.MINIMUM_SIGNAL_COUNT:
            weak_confidence = round(min(0.40, top_score / self.SATURATION_SCORE), 4) if top_score > 0 else 0.0
            if top_matches:
                reason = (
                    f"Insufficient category evidence to classify reliably (strongest partial signal: "
                    f"{CATEGORY_DISPLAY_NAMES.get(top_category, top_category)} with {len(top_matches)} match(es): "
                    f"{', '.join(top_matches)}). Categorized as Other / Unknown for human review."
                )
            else:
                reason = (
                    "No domain-specific keywords, section headings, or structural patterns matched "
                    "any supported document category. Categorized as Other / Unknown for human review."
                )
            return ClassificationOutput(
                document_type=DocumentCategory.UNKNOWN.value,
                confidence_score=weak_confidence,
                matched_keywords=top_matches,
                classification_reason=reason,
                needs_review=True,
                category_scores=scores,
            )

        # 5. Compute calibrated confidence score from evidence coverage & category separation
        coverage = min(1.0, top_score / self.SATURATION_SCORE)
        signal_breadth = min(1.0, len(top_matches) / 4.0)
        evidence_strength = (0.35 * signal_breadth) + (0.65 * coverage)

        # Penalize if runner-up category has competing evidence
        ratio = second_score / top_score if top_score > 0 else 0.0
        clarity = 1.0 if ratio <= 0.35 else max(0.55, 1.0 - (ratio - 0.35) * 0.70)

        confidence = round(min(0.99, max(0.05, evidence_strength * clarity)), 4)
        needs_review = confidence < confidence_threshold

        display_name = CATEGORY_DISPLAY_NAMES.get(top_category, top_category)
        evidence_preview = ", ".join(top_matches[:8])
        if len(top_matches) > 8:
            evidence_preview += f" (+{len(top_matches) - 8} more)"

        if needs_review:
            reason = (
                f"Classified as {display_name} with low confidence ({confidence:.0%}) based on "
                f"{len(top_matches)} signal(s): {evidence_preview}."
            )
            if ratio > 0.35 and second_score > 0:
                second_name = CATEGORY_DISPLAY_NAMES.get(second_category, second_category)
                reason += f" Competing signals also matched {second_name}."
            reason += f" Flagged for review (below {confidence_threshold:.0%} threshold)."
        else:
            reason = (
                f"Classified as {display_name} with {confidence:.0%} confidence based on "
                f"{len(top_matches)} evidence indicator(s): {evidence_preview}."
            )

        return ClassificationOutput(
            document_type=top_category,
            confidence_score=confidence,
            matched_keywords=top_matches,
            classification_reason=reason,
            needs_review=needs_review,
            category_scores=scores,
        )

