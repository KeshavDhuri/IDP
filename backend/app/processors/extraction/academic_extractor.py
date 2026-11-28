"""
Academic Certificate Specialized Extractor.
Extracts student details, institution, qualification, specialization, academic &
graduation years, certificate number, ordered subject grades, CGPA, percentage,
and awarding authority with range validation.
"""
import re
from typing import Any, Dict, List, Optional

from app.processors.extraction.base import (
    BaseDocumentExtractor,
    build_result,
    extract_labeled_pattern,
    find_match_offset,
    locate_source_page,
)
from app.processors.field_extractors import education_extractor
from app.processors.field_extractors.base import ExtractionResult


class AcademicCertificateExtractor(BaseDocumentExtractor):
    """Deterministic extractor for Degrees, Transcripts, Marksheets, and Diplomas."""

    category = "academic_certificate"
    extraction_method = "rule_based_academic"

    STUDENT_NAME_RE = re.compile(
        r"(?:this\s+is\s+to\s+certify\s+that|hereby\s+certifies\s+that|awarded\s+to|conferred\s+upon|student\s+name|candidate\s+name|name\s+of\s+(?:the\s+)?student)\s*[:\-]?\s*([A-Z][A-Za-z\.\'\-\s]{2,55}?)(?=\s*\(|\s+(?:has|bearing|roll|reg|having)\b|\n|,|$)",
        re.IGNORECASE,
    )
    CERT_NO_RE = re.compile(
        r"(?:certificate\s*(?:no\.?|number|#)|serial\s*(?:no\.?|number)|registration\s*(?:no\.?|number)|roll\s*(?:no\.?|number))\s*[:\-]?\s*([A-Z0-9\-_/]{3,35})",
        re.IGNORECASE,
    )
    ACADEMIC_YEAR_RE = re.compile(
        r"(?:academic\s+year|session|batch)\s*[:\-]?\s*((?:19|20)\d{2}(?:\s*[-–/]\s*(?:(?:19|20)?\d{2}))?)",
        re.IGNORECASE,
    )
    AWARDING_AUTHORITY_RE = re.compile(
        r"\b(Controller\s+of\s+Examinations|Registrar|Vice[-\s]?Chancellor|Chancellor|Dean\s+of\s+[A-Za-z\s]+|Board\s+of\s+[A-Za-z\s]+)\b",
        re.IGNORECASE,
    )
    GRADE_ROW_RE = re.compile(
        r"^([A-Za-z][A-Za-z0-9\s,&\-\(\)]{3,50}?)\s{2,}([A-F][+\-]?|O|S|\d{1,3}(?:\.\d{1,2})?)\s{2,}(\d+(?:\.\d+)?)$"
    )

    def extract(
        self,
        raw_text: str,
        sections: Optional[Dict[str, str]] = None,
    ) -> List[ExtractionResult]:
        if not raw_text or not raw_text.strip():
            return []

        results: List[ExtractionResult] = []

        # 1. Student Name
        student_res = extract_labeled_pattern(
            raw_text,
            self.STUDENT_NAME_RE,
            "student_name",
            self.extraction_method,
            confidence=0.88,
            validation_message="Student name extracted from certification statement.",
            normalizer=lambda v: " ".join(w.capitalize() for w in v.split()),
        )
        if student_res:
            results.append(student_res)

        # 2. Reuse EducationExtractor for Institution, Qualification (degree), Specialization, CGPA, Percentage, Graduation Year
        inst_res = education_extractor.extract_institution("", raw_text)
        if inst_res:
            inst_res.source_page = locate_source_page(raw_text, find_match_offset(raw_text, inst_res.original_value))
            inst_res.source_snippet = inst_res.original_value
            inst_res.extraction_method = self.extraction_method
            results.append(inst_res)

        deg_res = education_extractor.extract_degree("", raw_text)
        if deg_res:
            deg_res.field_name = "qualification"
            deg_res.source_page = locate_source_page(raw_text, find_match_offset(raw_text, deg_res.original_value))
            deg_res.source_snippet = deg_res.original_value
            deg_res.extraction_method = self.extraction_method
            results.append(deg_res)

        spec_res = education_extractor.extract_specialization("", raw_text)
        if spec_res:
            spec_res.source_page = locate_source_page(raw_text, find_match_offset(raw_text, spec_res.original_value))
            spec_res.source_snippet = spec_res.original_value
            spec_res.extraction_method = self.extraction_method
            results.append(spec_res)

        ay_res = extract_labeled_pattern(
            raw_text, self.ACADEMIC_YEAR_RE, "academic_year", self.extraction_method,
            confidence=0.88, validation_message="Academic year extracted.",
        )
        if ay_res:
            results.append(ay_res)

        grad_res = education_extractor.extract_graduation_year("", raw_text)
        if grad_res:
            grad_res.source_page = locate_source_page(raw_text, find_match_offset(raw_text, grad_res.original_value))
            grad_res.source_snippet = grad_res.original_value
            grad_res.extraction_method = self.extraction_method
            results.append(grad_res)

        cert_no_res = extract_labeled_pattern(
            raw_text, self.CERT_NO_RE, "certificate_number", self.extraction_method,
            confidence=0.92, validation_message="Certificate/registration number extracted.",
        )
        if cert_no_res:
            results.append(cert_no_res)

        # 3. Ordered Subject Grades Table (if transcript / marksheet)
        grades: List[Dict[str, Any]] = []
        raw_grade_lines: List[str] = []
        for line in raw_text.splitlines():
            clean = line.strip()
            m_g = self.GRADE_ROW_RE.match(clean)
            if m_g:
                subj = m_g.group(1).strip()
                if subj.lower() in {"subject", "course", "title"}:
                    continue
                grades.append({
                    "subject": subj,
                    "grade": m_g.group(2).strip(),
                    "credits": m_g.group(3).strip(),
                })
                raw_grade_lines.append(clean)

        if grades:
            results.append(
                build_result(
                    raw_text,
                    field_name="grades",
                    extracted_value=f"{len(grades)} subject grade(s)",
                    original_value="\n".join(raw_grade_lines),
                    confidence_score=0.88,
                    is_validated=True,
                    validation_message=f"Extracted {len(grades)} ordered academic grade entry(ies).",
                    extraction_method=self.extraction_method,
                    field_type="table",
                    structured_value=grades,
                )
            )

        cgpa_res = education_extractor.extract_cgpa(raw_text)
        if cgpa_res:
            cgpa_res.source_page = locate_source_page(raw_text, find_match_offset(raw_text, cgpa_res.original_value))
            cgpa_res.source_snippet = cgpa_res.original_value
            cgpa_res.extraction_method = self.extraction_method
            results.append(cgpa_res)

        pct_res = education_extractor.extract_percentage(raw_text)
        if pct_res:
            pct_res.source_page = locate_source_page(raw_text, find_match_offset(raw_text, pct_res.original_value))
            pct_res.source_snippet = pct_res.original_value
            pct_res.extraction_method = self.extraction_method
            results.append(pct_res)

        # 4. Awarding Authority
        auth_matches = list(self.AWARDING_AUTHORITY_RE.finditer(raw_text))
        if auth_matches:
            authorities = []
            for m in auth_matches:
                val = re.sub(r"\s+", " ", m.group(1)).strip()
                if val not in authorities:
                    authorities.append(val)
            results.append(
                build_result(
                    raw_text,
                    field_name="awarding_authority",
                    extracted_value=", ".join(authorities),
                    original_value=", ".join(authorities),
                    confidence_score=0.88,
                    is_validated=True,
                    validation_message="Awarding academic authority extracted.",
                    extraction_method=self.extraction_method,
                    match_span=(auth_matches[0].start(), auth_matches[0].end()),
                )
            )

        return results

