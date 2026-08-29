"""
General Information and Date Extractor.
Extracts standard chronological entities and date ranges with deterministic normalization.
"""
import re
from typing import Dict, List, Optional
from app.processors.field_extractors.base import ExtractionResult


class GeneralExtractor:
    """
    Extracts dates and document chronological metadata.
    """

    MONTH_MAP = {
        "jan": "01", "january": "01",
        "feb": "02", "february": "02",
        "mar": "03", "march": "03",
        "apr": "04", "april": "04",
        "may": "05",
        "jun": "06", "june": "06",
        "jul": "07", "july": "07",
        "aug": "08", "august": "08",
        "sep": "09", "sept": "09", "september": "09",
        "oct": "10", "october": "10",
        "nov": "11", "november": "11",
        "dec": "12", "december": "12",
    }

    # ISO date regex: 2024-05-18
    ISO_DATE_REGEX = re.compile(r"\b(20\d{2}|19\d{2})-(0[1-9]|1[0-2])-(0[1-9]|[12]\d|3[01])\b")

    # Slash / dash date: DD/MM/YYYY or MM/DD/YYYY
    SLASH_DATE_REGEX = re.compile(r"\b(0[1-9]|[12]\d|3[01])[\/\.-](0[1-9]|1[0-2])[\/\.-](20\d{2}|19\d{2})\b")

    # Month Year range regex: Jan 2021 - May 2023
    MONTH_YEAR_RANGE_REGEX = re.compile(
        r"\b([A-Za-z]{3,9})\s+([12][0-9]{3})\s*(?:-|–|to)\s*([A-Za-z]{3,9}\s+[12][0-9]{3}|Present|Current|Ongoing)\b",
        re.IGNORECASE,
    )

    def extract_dates(self, raw_text: str) -> Optional[ExtractionResult]:
        """
        Extracts prominent valid dates or date ranges from the document.
        """
        # 1. Check for Month Year range (common in resumes)
        range_match = self.MONTH_YEAR_RANGE_REGEX.search(raw_text)
        if range_match:
            raw_val = range_match.group(0).strip()
            start_month_name = range_match.group(1).lower()
            start_year = range_match.group(2)
            end_part = range_match.group(3).strip()

            start_month_num = self.MONTH_MAP.get(start_month_name, "01")
            start_iso = f"{start_year}-{start_month_num}"

            if end_part.lower() in {"present", "current", "ongoing"}:
                end_iso = "Present"
            else:
                end_tokens = end_part.split()
                if len(end_tokens) == 2:
                    end_m_name = end_tokens[0].lower()
                    end_y = end_tokens[1]
                    end_m_num = self.MONTH_MAP.get(end_m_name, "01")
                    end_iso = f"{end_y}-{end_m_num}"
                else:
                    end_iso = end_part

            normalized_val = f"{start_iso} to {end_iso}"
            return ExtractionResult(
                field_name="dates",
                extracted_value=normalized_val,
                original_value=raw_val,
                confidence_score=0.85,
                is_validated=True,
                validation_message="Standard date range format.",
                needs_review=False,
            )

        # 2. Check for ISO Date
        iso_match = self.ISO_DATE_REGEX.search(raw_text)
        if iso_match:
            raw_val = iso_match.group(0).strip()
            return ExtractionResult(
                field_name="dates",
                extracted_value=raw_val,
                original_value=raw_val,
                confidence_score=0.95,
                is_validated=True,
                validation_message="Valid ISO 8601 date.",
                needs_review=False,
            )

        # 3. Check for standard DD/MM/YYYY
        slash_match = self.SLASH_DATE_REGEX.search(raw_text)
        if slash_match:
            raw_val = slash_match.group(0).strip()
            d, m, y = slash_match.group(1), slash_match.group(2), slash_match.group(3)
            normalized_val = f"{y}-{m.zfill(2)}-{d.zfill(2)}"
            return ExtractionResult(
                field_name="dates",
                extracted_value=normalized_val,
                original_value=raw_val,
                confidence_score=0.90,
                is_validated=True,
                validation_message="Standard formatted date.",
                needs_review=False,
            )

        return None


# Singleton instance
general_extractor = GeneralExtractor()
