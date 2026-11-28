"""
Resume / CV Specialized Extractor.
Reuses Phase 7 modular extractors (contact, education, skills, dates) while adding
professional summary, structured work experience entries, job titles, employers,
employment dates, certifications, projects, and languages.
"""
import re
from typing import Any, Dict, List, Optional

from app.processors.extraction.base import (
    BaseDocumentExtractor,
    build_result,
    find_match_offset,
    locate_source_page,
)
from app.processors.field_extractors import (
    ExtractionResult,
    contact_extractor,
    education_extractor,
    general_extractor,
    section_detector,
    skills_extractor,
)


class ResumeExtractor(BaseDocumentExtractor):
    """Extracts scalar and structured nested fields for Resume / CV documents."""

    category = "resume"
    extraction_method = "rule_based_resume"

    DATE_RANGE_REGEX = re.compile(
        r"\b(?:(?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|Jun(?:e)?|"
        r"Jul(?:y)?|Aug(?:ust)?|Sep(?:t(?:ember)?)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)\s+)?(?:19|20)\d{2}"
        r"\s*(?:-|–|to)\s*"
        r"(?:(?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|Jun(?:e)?|"
        r"Jul(?:y)?|Aug(?:ust)?|Sep(?:t(?:ember)?)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)\s+)?(?:(?:19|20)\d{2}|Present|Current|Ongoing)\b",
        re.IGNORECASE,
    )

    ROLE_COMPANY_REGEX = re.compile(
        r"^([A-Za-z0-9\s,&/\.\-\+]{2,60}?)\s+(?:at|@|-|–|\|)\s+([A-Za-z0-9\s,&\.\-]{2,60}?)(?:\s*[\(\|].*)?$",
        re.IGNORECASE,
    )

    def _enrich_provenance(self, res: ExtractionResult, raw_text: str) -> ExtractionResult:
        offset = find_match_offset(raw_text, res.original_value)
        res.source_page = locate_source_page(raw_text, offset)
        if not res.source_snippet:
            res.source_snippet = res.original_value
        res.extraction_method = self.extraction_method
        return res

    def _extract_section_list(
        self,
        raw_text: str,
        section_content: str,
        field_name: str,
        validation_msg: str,
    ) -> Optional[ExtractionResult]:
        if not section_content or not section_content.strip():
            return None
        items: List[str] = []
        for line in section_content.splitlines():
            clean = re.sub(r"^[•\-\*\d\.\)\s]+", "", line).strip()
            if len(clean) >= 2:
                items.append(clean)
        if not items:
            return None
        # Split comma-delimited languages if single line
        if field_name == "languages" and len(items) == 1 and "," in items[0]:
            items = [x.strip() for x in items[0].split(",") if x.strip()]

        return build_result(
            raw_text,
            field_name=field_name,
            extracted_value=", ".join(items),
            original_value=section_content.strip(),
            confidence_score=0.88,
            is_validated=True,
            validation_message=validation_msg,
            extraction_method=self.extraction_method,
            field_type="list",
            structured_value=items,
        )

    def _extract_work_experience(
        self,
        raw_text: str,
        exp_text: str,
    ) -> List[ExtractionResult]:
        if not exp_text or not exp_text.strip():
            return []

        entries: List[Dict[str, Any]] = []
        job_titles: List[str] = []
        employers: List[str] = []
        employment_dates: List[str] = []

        current_entry: Optional[Dict[str, Any]] = None
        for raw_line in exp_text.splitlines():
            line = raw_line.strip()
            if not line:
                continue

            is_bullet = line.startswith(("-", "*", "•"))
            date_match = self.DATE_RANGE_REGEX.search(line)
            role_match = self.ROLE_COMPANY_REGEX.match(re.sub(r"^[•\-\*\s]+", "", line))

            if not is_bullet and (role_match or date_match):
                if current_entry:
                    entries.append(current_entry)
                date_str = date_match.group(0).strip() if date_match else None
                line_wo_date = (
                    line[: date_match.start()].strip(" ()|,-") if date_match else line
                )
                role_wo_date = self.ROLE_COMPANY_REGEX.match(line_wo_date)
                title = role_wo_date.group(1).strip() if role_wo_date else line_wo_date
                employer = role_wo_date.group(2).strip() if role_wo_date else None

                if title:
                    job_titles.append(title)
                if employer:
                    employers.append(employer)
                if date_str:
                    employment_dates.append(date_str)

                current_entry = {
                    "job_title": title or None,
                    "employer": employer,
                    "dates": date_str,
                    "highlights": [],
                }
            elif current_entry is not None:
                clean_bullet = re.sub(r"^[•\-\*\s]+", "", line).strip()
                if clean_bullet:
                    current_entry["highlights"].append(clean_bullet)

        if current_entry:
            entries.append(current_entry)

        if not entries:
            return []

        results: List[ExtractionResult] = [
            build_result(
                raw_text,
                field_name="work_experience",
                extracted_value=f"{len(entries)} work experience entry(ies)",
                original_value=exp_text.strip(),
                confidence_score=0.86,
                is_validated=True,
                validation_message=f"Extracted {len(entries)} structured work experience entry(ies).",
                extraction_method=self.extraction_method,
                field_type="table",
                structured_value=entries,
            )
        ]
        if job_titles:
            results.append(
                build_result(
                    raw_text,
                    field_name="job_titles",
                    extracted_value=", ".join(job_titles),
                    original_value="; ".join(job_titles),
                    confidence_score=0.85,
                    is_validated=True,
                    validation_message="Extracted job titles from experience section.",
                    extraction_method=self.extraction_method,
                    field_type="list",
                    structured_value=job_titles,
                )
            )
        if employers:
            results.append(
                build_result(
                    raw_text,
                    field_name="employers",
                    extracted_value=", ".join(employers),
                    original_value="; ".join(employers),
                    confidence_score=0.85,
                    is_validated=True,
                    validation_message="Extracted employer names from experience section.",
                    extraction_method=self.extraction_method,
                    field_type="list",
                    structured_value=employers,
                )
            )
        if employment_dates:
            results.append(
                build_result(
                    raw_text,
                    field_name="employment_dates",
                    extracted_value=", ".join(employment_dates),
                    original_value="; ".join(employment_dates),
                    confidence_score=0.88,
                    is_validated=True,
                    validation_message="Extracted employment date ranges.",
                    extraction_method=self.extraction_method,
                    field_type="list",
                    structured_value=employment_dates,
                )
            )
        return results

    def extract(
        self,
        raw_text: str,
        sections: Optional[Dict[str, str]] = None,
    ) -> List[ExtractionResult]:
        if not raw_text or not raw_text.strip():
            return []

        secs = sections if sections is not None else section_detector.detect_sections(raw_text)
        results: List[ExtractionResult] = []

        # 1. Reuse existing Phase 7 extractors cleanly
        for res in contact_extractor.extract_all(raw_text, secs):
            results.append(self._enrich_provenance(res, raw_text))

        for res in education_extractor.extract_all(raw_text, secs):
            results.append(self._enrich_provenance(res, raw_text))

        skills_res = skills_extractor.extract_skills(raw_text, secs)
        if skills_res:
            results.append(self._enrich_provenance(skills_res, raw_text))

        dates_res = general_extractor.extract_dates(raw_text)
        if dates_res:
            results.append(self._enrich_provenance(dates_res, raw_text))

        # 2. Phase 12 Resume-specific enrichments
        summary_text = (secs.get("summary") or "").strip()
        if summary_text:
            clean_summary = re.sub(r"\s+", " ", summary_text)
            results.append(
                build_result(
                    raw_text,
                    field_name="professional_summary",
                    extracted_value=clean_summary,
                    original_value=summary_text,
                    confidence_score=0.88,
                    is_validated=True,
                    validation_message="Extracted from professional summary/objective section.",
                    extraction_method=self.extraction_method,
                )
            )

        results.extend(self._extract_work_experience(raw_text, secs.get("experience") or ""))

        cert_res = self._extract_section_list(
            raw_text,
            secs.get("certifications") or "",
            "certifications",
            "Extracted certifications list.",
        )
        if cert_res:
            results.append(cert_res)

        proj_res = self._extract_section_list(
            raw_text,
            secs.get("projects") or "",
            "projects",
            "Extracted projects list.",
        )
        if proj_res:
            results.append(proj_res)

        lang_res = self._extract_section_list(
            raw_text,
            secs.get("languages") or "",
            "languages",
            "Extracted languages list.",
        )
        if lang_res:
            results.append(lang_res)

        return results

