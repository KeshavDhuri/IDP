"""
Education Information Extractor.
Extracts and normalizes academic qualifications: degree, institution,
specialization, cgpa, percentage, and graduation_year.
"""
import re
from typing import Dict, List, Optional
from app.processors.field_extractors.base import ExtractionResult


class EducationExtractor:
    """
    Extracts educational credentials, academic metrics, and degree metadata.
    """

    # Common Degree Patterns (Canonical Normalized Name -> Regex Patterns)
    DEGREE_PATTERNS = [
        ("B.Tech", r"\b(?:b\.?\s*tech(?:nology)?|bachelor\s+of\s+technology)\b"),
        ("B.E.", r"\b(?:b\.?\s*e\.?|bachelor\s+of\s+engineering)\b"),
        ("B.Sc", r"\b(?:b\.?\s*sc|b\.?\s*s\.?|bachelor\s+of\s+science)\b"),
        ("BCA", r"\b(?:b\.?\s*c\.?\s*a\.?|bachelor\s+of\s+computer\s+applications?)\b"),
        ("BBA", r"\b(?:b\.?\s*b\.?\s*a\.?|bachelor\s+of\s+business\s+administration)\b"),
        ("M.Tech", r"\b(?:m\.?\s*tech(?:nology)?|master\s+of\s+technology)\b"),
        ("M.E.", r"\b(?:m\.?\s*e\.?|master\s+of\s+engineering)\b"),
        ("M.Sc", r"\b(?:m\.?\s*sc|m\.?\s*s\.?|master\s+of\s+science)\b"),
        ("MCA", r"\b(?:m\.?\s*c\.?\s*a\.?|master\s+of\s+computer\s+applications?)\b"),
        ("MBA", r"\b(?:m\.?\s*b\.?\s*a\.?|master\s+of\s+business\s+administration)\b"),
        ("Ph.D.", r"\b(?:ph\.?\s*d\.?|doctor\s+of\s+philosophy|doctorate)\b"),
        ("Diploma", r"\b(?:diploma\s+(?:in|of)?)\b"),
        ("Higher Secondary (HSC)", r"\b(?:higher\s+secondary|hsc|12th|class\s+xii)\b"),
        ("Secondary (SSC)", r"\b(?:secondary\s+school|ssc|10th|class\s+x)\b"),
    ]

    # Institution Indicators
    INSTITUTION_KEYWORDS = [
        r"university",
        r"institute(?:\s+of\s+technology)?",
        r"college",
        r"polytechnic",
        r"academy",
        r"school",
        r"vidyalaya",
        r"campus",
    ]

    # Specialization / Major Keywords
    SPECIALIZATION_KEYWORDS = [
        "computer science and engineering",
        "computer science & engineering",
        "computer science",
        "information technology",
        "artificial intelligence and data science",
        "artificial intelligence",
        "data science",
        "cyber security",
        "machine learning",
        "software engineering",
        "electronics and telecommunication",
        "electronics & communication",
        "electronics and communication",
        "electrical and electronics",
        "electrical engineering",
        "mechanical engineering",
        "civil engineering",
        "chemical engineering",
        "biotechnology",
        "business analytics",
        "finance",
        "marketing",
    ]

    def extract_all(self, raw_text: str, sections: Dict[str, str]) -> List[ExtractionResult]:
        """
        Extracts all identifiable education fields from raw text and education section.
        """
        results: List[ExtractionResult] = []
        edu_text = sections.get("education") or ""
        search_text = (edu_text + "\n" + raw_text) if edu_text else raw_text

        # 1. Degree Extraction
        degree_res = self.extract_degree(edu_text, search_text)
        if degree_res:
            results.append(degree_res)

        # 2. Institution Extraction
        inst_res = self.extract_institution(edu_text, search_text)
        if inst_res:
            results.append(inst_res)

        # 3. Specialization Extraction
        spec_res = self.extract_specialization(edu_text, search_text)
        if spec_res:
            results.append(spec_res)

        # 4. CGPA Extraction
        cgpa_res = self.extract_cgpa(search_text)
        if cgpa_res:
            results.append(cgpa_res)

        # 5. Percentage Extraction
        pct_res = self.extract_percentage(search_text)
        if pct_res:
            results.append(pct_res)

        # 6. Graduation Year Extraction
        year_res = self.extract_graduation_year(edu_text, search_text)
        if year_res:
            results.append(year_res)

        return results

    def extract_degree(self, edu_text: str, search_text: str) -> Optional[ExtractionResult]:
        """
        Identifies degree qualification.
        """
        text_to_scan = edu_text if edu_text else search_text
        for canonical_name, pattern in self.DEGREE_PATTERNS:
            match = re.search(pattern, text_to_scan, re.IGNORECASE)
            if match:
                raw_val = match.group(0).strip()
                return ExtractionResult(
                    field_name="degree",
                    extracted_value=canonical_name,
                    original_value=raw_val,
                    confidence_score=0.90,
                    is_validated=True,
                    validation_message=f"Matched recognized degree '{canonical_name}'.",
                    needs_review=False,
                )
        return None

    INSTITUTION_BANNER_WORDS = (
        "transcript",
        "certificate",
        "marksheet",
        "mark sheet",
        "grade card",
        "diploma",
        "degree award",
        "statement of marks",
        "page ",
    )

    def extract_institution(self, edu_text: str, search_text: str) -> Optional[ExtractionResult]:
        """
        Identifies academic institution name, prioritizing explicitly labeled lines
        and ignoring generic document title banners such as 'UNIVERSITY TRANSCRIPT'.
        """
        lines = (edu_text or search_text).splitlines()

        # Pass 1: Explicitly labeled institution lines
        for line in lines:
            clean = line.strip()
            m_lbl = re.match(
                r"^(?:awarding\s+)?(?:institution|university|college|school|academy|institute(?:\s+name)?)\s*[:\-]\s*(.+)$",
                clean,
                flags=re.IGNORECASE,
            )
            if m_lbl:
                candidate = re.sub(r"\s*[\(\[].*?[\)\]]", "", m_lbl.group(1)).strip(" ,;:-")
                if len(candidate) >= 5 and not any(bw in candidate.lower() for bw in self.INSTITUTION_BANNER_WORDS):
                    normalized_val = re.sub(r"\s+", " ", candidate)
                    return ExtractionResult(
                        field_name="institution",
                        extracted_value=normalized_val,
                        original_value=clean,
                        confidence_score=0.90,
                        is_validated=True,
                        validation_message="Institution name extracted from explicit label.",
                        needs_review=False,
                    )

        # Pass 2: Keyword lines excluding document heading banners
        for line in lines:
            clean = line.strip()
            if not clean or len(clean) > 100 or len(clean) < 5:
                continue
            if any(bw in clean.lower() for bw in self.INSTITUTION_BANNER_WORDS):
                continue

            # Check if line contains institution keywords
            for kw in self.INSTITUTION_KEYWORDS:
                if re.search(r"\b" + kw + r"\b", clean, re.IGNORECASE):
                    # Clean up bullet points, explicit label prefixes, brackets, or dates
                    cleaned_name = re.sub(r"^[•\-\*\s]+", "", clean)
                    cleaned_name = re.sub(
                        r"^(?:institution|university|college|school|academy|institute\s+name)\s*[:\-]\s*",
                        "",
                        cleaned_name,
                        flags=re.IGNORECASE,
                    )
                    cleaned_name = re.sub(r"\s*[\(\[].*?[\)\]]", "", cleaned_name)
                    cleaned_name = re.sub(r"\b(?:20\d{2}|19\d{2})\b.*", "", cleaned_name)
                    cleaned_name = re.sub(r"[\s,;:-]+$", "", cleaned_name).strip()

                    if len(cleaned_name) >= 5:
                        raw_val = clean
                        normalized_val = re.sub(r"\s+", " ", cleaned_name)
                        return ExtractionResult(
                            field_name="institution",
                            extracted_value=normalized_val,
                            original_value=raw_val,
                            confidence_score=0.85,
                            is_validated=True,
                            validation_message="Institution name matched with recognized educational keyword.",
                            needs_review=False,
                        )
        return None

    def extract_specialization(self, edu_text: str, search_text: str) -> Optional[ExtractionResult]:
        """
        Identifies academic major or specialization field.
        """
        text_to_scan = edu_text if edu_text else search_text
        
        # 1. Match known specialization terms
        for spec in self.SPECIALIZATION_KEYWORDS:
            pattern = r"\b" + re.escape(spec) + r"\b"
            match = re.search(pattern, text_to_scan, re.IGNORECASE)
            if match:
                raw_val = match.group(0).strip()
                # Normalize Title Case
                normalized_val = " ".join(
                    w.capitalize() if w.lower() not in {"and", "of", "in", "&"} else w.lower()
                    for w in raw_val.split()
                )
                return ExtractionResult(
                    field_name="specialization",
                    extracted_value=normalized_val,
                    original_value=raw_val,
                    confidence_score=0.90,
                    is_validated=True,
                    validation_message=f"Matched recognized specialization '{normalized_val}'.",
                    needs_review=False,
                )

        # 2. Contextual pattern: "in <Specialization>" or "Major: <Specialization>"
        label_match = re.search(
            r"(?:in|major|specialization|branch|stream)[\s:]+([A-Za-z\s&]{3,40})(?=[,\n\.\(]|$)",
            text_to_scan,
            re.IGNORECASE,
        )
        if label_match:
            candidate = label_match.group(1).strip()
            if len(candidate) >= 3 and candidate.lower() not in {"the", "a", "an", "engineering"}:
                raw_val = label_match.group(0).strip()
                normalized_val = " ".join(w.capitalize() for w in candidate.split())
                return ExtractionResult(
                    field_name="specialization",
                    extracted_value=normalized_val,
                    original_value=raw_val,
                    confidence_score=0.75,
                    is_validated=True,
                    validation_message="Specialization extracted from contextual prefix.",
                    needs_review=False,
                )

        return None

    def extract_cgpa(self, text: str) -> Optional[ExtractionResult]:
        """
        Extracts CGPA / GPA score and validates against valid 0-10 or 0-4 range.
        Handles patterns like: 'CGPA: 8.26 / 10', 'CGPA 8.26', '8.26/10', 'GPA: 3.8/4.0'
        """
        # Pattern 1: Labeled CGPA / GPA with optional scale
        pattern1 = re.compile(
            r"(?:CGPA|GPA|Grade Point Average)[\s:]*([0-9]+(?:\.[0-9]+)?)(?:\s*\/\s*([0-9]+(?:\.[0-9]+)?))?",
            re.IGNORECASE,
        )
        match1 = pattern1.search(text)
        if match1:
            raw_val = match1.group(0).strip()
            score_str = match1.group(1).strip()
            scale_str = match1.group(2).strip() if match1.group(2) else None
            try:
                score_num = float(score_str)
                scale_num = float(scale_str) if scale_str else 10.0
                is_valid = 0.0 <= score_num <= (scale_num if scale_num > 0 else 10.0)
                validation_msg = (
                    f"Valid CGPA score ({score_num}/{scale_num})."
                    if is_valid
                    else f"CGPA score {score_num} is out of valid range (0-{scale_num})."
                )
                confidence = 0.95 if is_valid else 0.40
                return ExtractionResult(
                    field_name="cgpa",
                    extracted_value=str(score_num),
                    original_value=raw_val,
                    confidence_score=confidence,
                    is_validated=is_valid,
                    validation_message=validation_msg,
                    needs_review=not is_valid,
                )
            except ValueError:
                pass

        # Pattern 2: Standalone '8.26 / 10' or '8.26/10'
        pattern2 = re.compile(r"\b([0-9]\.[0-9]{1,2})\s*\/\s*10(?:\.0)?\b")
        match2 = pattern2.search(text)
        if match2:
            raw_val = match2.group(0).strip()
            score_str = match2.group(1).strip()
            try:
                score_num = float(score_str)
                is_valid = 0.0 <= score_num <= 10.0
                return ExtractionResult(
                    field_name="cgpa",
                    extracted_value=str(score_num),
                    original_value=raw_val,
                    confidence_score=0.90 if is_valid else 0.40,
                    is_validated=is_valid,
                    validation_message="CGPA score extracted from '/10' fraction pattern.",
                    needs_review=not is_valid,
                )
            except ValueError:
                pass

        return None

    def extract_percentage(self, text: str) -> Optional[ExtractionResult]:
        """
        Extracts percentage academic score and validates within 0-100 range.
        Handles patterns like: 'Percentage: 65.17%', '65.17%', 'Percentage 82.5%'
        """
        # Pattern 1: Labeled Percentage
        pattern1 = re.compile(
            r"(?:Percentage|Percent|Marks|Aggregate|Score)[\s:]*([0-9]{1,3}(?:\.[0-9]+)?)\s*%?",
            re.IGNORECASE,
        )
        match1 = pattern1.search(text)
        if match1:
            raw_val = match1.group(0).strip()
            score_str = match1.group(1).strip()
            try:
                score_num = float(score_str)
                is_valid = 0.0 <= score_num <= 100.0
                validation_msg = (
                    f"Valid percentage score ({score_num}%)."
                    if is_valid
                    else f"Percentage {score_num} is out of valid range (0-100%)."
                )
                confidence = 0.95 if is_valid else 0.40
                return ExtractionResult(
                    field_name="percentage",
                    extracted_value=str(score_num),
                    original_value=raw_val,
                    confidence_score=confidence,
                    is_validated=is_valid,
                    validation_message=validation_msg,
                    needs_review=not is_valid,
                )
            except ValueError:
                pass

        # Pattern 2: Standalone percentage number followed by '%'
        pattern2 = re.compile(r"\b([0-9]{2}(?:\.[0-9]{1,2})?)\s*%")
        for match2 in pattern2.finditer(text):
            raw_val = match2.group(0).strip()
            score_str = match2.group(1).strip()
            try:
                score_num = float(score_str)
                is_valid = 0.0 <= score_num <= 100.0
                return ExtractionResult(
                    field_name="percentage",
                    extracted_value=str(score_num),
                    original_value=raw_val,
                    confidence_score=0.85 if is_valid else 0.40,
                    is_validated=is_valid,
                    validation_message="Percentage score extracted from '%' symbol pattern.",
                    needs_review=not is_valid,
                )
            except ValueError:
                pass

        return None

    def extract_graduation_year(self, edu_text: str, search_text: str) -> Optional[ExtractionResult]:
        """
        Extracts graduation / passing year from education context.
        Handles: 'Graduation: 2024', 'Batch: 2020 - 2024', 'Class of 2023', '2020 - 2024'
        """
        text_to_scan = edu_text if edu_text else search_text

        # 1. Explicit labeled graduation / completion year
        label_match = re.search(
            r"(?:Graduation(?:\s+Year)?|Graduated(?:\s+(?:in|on|Year))?|Year\s+of\s+(?:Graduation|Passing|Completion)|"
            r"Passing\s+Year|Completion\s+Year|Batch|Class\s+of)\s*[:\-]?\s*(?:[12][0-9]{3}\s*[-–]\s*)?([12][0-9]{3})",
            text_to_scan,
            re.IGNORECASE,
        )
        if label_match:
            raw_val = label_match.group(0).strip()
            year_str = label_match.group(1).strip()
            try:
                year_num = int(year_str)
                is_valid = 1970 <= year_num <= 2035
                return ExtractionResult(
                    field_name="graduation_year",
                    extracted_value=str(year_num),
                    original_value=raw_val,
                    confidence_score=0.90 if is_valid else 0.45,
                    is_validated=is_valid,
                    validation_message=f"Graduation year {year_num} is within valid bounds." if is_valid else "Year out of expected calendar range.",
                    needs_review=not is_valid,
                )
            except ValueError:
                pass

        # 2. Date range in education text (e.g. 2020 - 2024) -> takes end year
        if edu_text:
            range_match = re.search(
                r"\b(?:20[0-2][0-9]|19[89][0-9])\s*[-–to\s]+\s*(20[0-2][0-9]|19[89][0-9]|Present|Current)\b",
                edu_text,
                re.IGNORECASE,
            )
            if range_match:
                raw_val = range_match.group(0).strip()
                end_str = range_match.group(1).strip()
                if end_str.isdigit():
                    year_num = int(end_str)
                    is_valid = 1970 <= year_num <= 2035
                    return ExtractionResult(
                        field_name="graduation_year",
                        extracted_value=str(year_num),
                        original_value=raw_val,
                        confidence_score=0.80,
                        is_validated=is_valid,
                        validation_message=f"Graduation year inferred from education date range ({raw_val}).",
                        needs_review=not is_valid,
                    )

        return None


# Singleton instance
education_extractor = EducationExtractor()
