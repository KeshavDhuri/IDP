"""
Contact Information Extractor.
Extracts and normalizes contact entities: full_name, email, phone, location,
linkedin_url, and github_url with deterministic regex and validation rules.
"""
import re
from typing import Dict, List, Optional
from app.processors.field_extractors.base import ExtractionResult


class ContactExtractor:
    """
    Extracts contact information from document raw text and detected header section.
    """

    # Email pattern (RFC 5322 compatible)
    EMAIL_REGEX = re.compile(
        r"[a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+",
        re.IGNORECASE,
    )

    # Phone patterns (International, North American, Indian, etc.)
    PHONE_REGEX = re.compile(
        r"(?:(?:\+?\d{1,3}[\s-]?)?(?:\(?\d{2,5}\)?[\s-]?)?\d{3,5}[\s-]?\d{3,5})",
    )

    # Specific Indian phone regex: +91 9876543210 or 10 digits starting with 6,7,8,9
    INDIAN_PHONE_REGEX = re.compile(
        r"(?:(?:\+91[\s\-]?)?[6-9]\d{9})",
    )

    # Specific US/International phone regex: +1 (555) 123-4567 or 555-123-4567
    US_INTL_PHONE_REGEX = re.compile(
        r"(?:\+?\d{1,3}[\s-]?)?\(?\d{3}\)?[\s-]?\d{3}[\s-]?\d{4}",
    )

    # LinkedIn profile URL regex
    LINKEDIN_REGEX = re.compile(
        r"(?:https?:\/\/)?(?:www\.)?linkedin\.com\/in\/([a-zA-Z0-9_\-\.]+)\/?",
        re.IGNORECASE,
    )

    # GitHub profile URL regex
    GITHUB_REGEX = re.compile(
        r"(?:https?:\/\/)?(?:www\.)?github\.com\/([a-zA-Z0-9_\-\.]+)\/?",
        re.IGNORECASE,
    )

    # Keywords that disqualify a line from being a person's name
    DISQUALIFIED_NAME_WORDS = {
        "resume", "curriculum", "vitae", "cv", "page", "email", "phone",
        "mobile", "contact", "address", "location", "profile", "summary",
        "objective", "education", "experience", "skills", "projects", "certifications",
        "languages", "date", "birth", "gender", "nationality", "declaration",
        "http", "https", "www", "github", "linkedin", "gmail", "yahoo", "outlook",
    }

    def extract_all(self, raw_text: str, sections: Dict[str, str]) -> List[ExtractionResult]:
        """
        Extracts all identifiable contact fields from raw text and sections.
        """
        results: List[ExtractionResult] = []
        header_text = sections.get("header") or raw_text

        # 1. Email Extraction
        email_res = self.extract_email(raw_text)
        if email_res:
            results.append(email_res)

        # 2. Phone Extraction
        phone_res = self.extract_phone(raw_text)
        if phone_res:
            results.append(phone_res)

        # 3. LinkedIn URL Extraction
        linkedin_res = self.extract_linkedin(raw_text)
        if linkedin_res:
            results.append(linkedin_res)

        # 4. GitHub URL Extraction
        github_res = self.extract_github(raw_text)
        if github_res:
            results.append(github_res)

        # 5. Full Name Extraction (uses header text)
        name_res = self.extract_name(header_text, raw_text)
        if name_res:
            results.append(name_res)

        # 6. Location Extraction
        location_res = self.extract_location(header_text, raw_text)
        if location_res:
            results.append(location_res)

        return results

    def extract_email(self, text: str) -> Optional[ExtractionResult]:
        """
        Finds and normalizes the primary email address.
        """
        match = self.EMAIL_REGEX.search(text)
        if not match:
            return None

        raw_val = match.group(0).strip()
        normalized_val = raw_val.lower().rstrip(".,;")

        # Validation
        is_valid = bool(re.match(r"^[^@]+@[^@]+\.[a-zA-Z]{2,}$", normalized_val))
        validation_msg = "Valid email format." if is_valid else "Malformed email domain structure."
        confidence = 0.95 if is_valid else 0.50

        return ExtractionResult(
            field_name="email",
            extracted_value=normalized_val,
            original_value=raw_val,
            confidence_score=confidence,
            is_validated=is_valid,
            validation_message=validation_msg,
            needs_review=not is_valid,
        )

    def extract_phone(self, text: str) -> Optional[ExtractionResult]:
        """
        Finds and normalizes contact phone number.
        """
        # First check specific formats (Indian 10-digit / US-intl)
        match = self.INDIAN_PHONE_REGEX.search(text) or self.US_INTL_PHONE_REGEX.search(text)
        if not match:
            # Fallback to general phone regex
            for candidate in self.PHONE_REGEX.finditer(text):
                matched_str = candidate.group(0).strip()
                digits_only = re.sub(r"\D", "", matched_str)
                if 10 <= len(digits_only) <= 15:
                    match = candidate
                    break

        if not match:
            return None

        raw_val = match.group(0).strip()
        # Normalize digits and country code
        digits_only = re.sub(r"\D", "", raw_val)
        
        # Format normalization
        if raw_val.startswith("+"):
            normalized_val = f"+{digits_only}"
        elif len(digits_only) == 10:
            normalized_val = digits_only
        elif len(digits_only) == 12 and digits_only.startswith("91"):
            normalized_val = f"+91 {digits_only[2:]}"
        else:
            normalized_val = digits_only

        is_valid = 10 <= len(digits_only) <= 15
        validation_msg = "Valid phone number digit count." if is_valid else "Invalid digit count for telephone number."
        confidence = 0.90 if is_valid else 0.50

        return ExtractionResult(
            field_name="phone",
            extracted_value=normalized_val,
            original_value=raw_val,
            confidence_score=confidence,
            is_validated=is_valid,
            validation_message=validation_msg,
            needs_review=not is_valid,
        )

    def extract_linkedin(self, text: str) -> Optional[ExtractionResult]:
        """
        Finds and standardizes LinkedIn profile URL.
        """
        match = self.LINKEDIN_REGEX.search(text)
        if not match:
            return None

        raw_val = match.group(0).strip()
        username = match.group(1).strip()
        normalized_val = f"https://www.linkedin.com/in/{username}"

        is_valid = len(username) >= 2
        validation_msg = "Valid LinkedIn URL." if is_valid else "Invalid LinkedIn username format."
        confidence = 0.95 if is_valid else 0.60

        return ExtractionResult(
            field_name="linkedin_url",
            extracted_value=normalized_val,
            original_value=raw_val,
            confidence_score=confidence,
            is_validated=is_valid,
            validation_message=validation_msg,
            needs_review=not is_valid,
        )

    def extract_github(self, text: str) -> Optional[ExtractionResult]:
        """
        Finds and standardizes GitHub profile URL.
        """
        match = self.GITHUB_REGEX.search(text)
        if not match:
            return None

        raw_val = match.group(0).strip()
        username = match.group(1).strip()
        # Avoid common non-profile github routes
        if username.lower() in {"features", "pricing", "explore", "topics", "trending", "collections"}:
            return None

        normalized_val = f"https://github.com/{username}"
        is_valid = len(username) >= 1
        validation_msg = "Valid GitHub URL." if is_valid else "Invalid GitHub username format."
        confidence = 0.95 if is_valid else 0.60

        return ExtractionResult(
            field_name="github_url",
            extracted_value=normalized_val,
            original_value=raw_val,
            confidence_score=confidence,
            is_validated=is_valid,
            validation_message=validation_msg,
            needs_review=not is_valid,
        )

    def extract_name(self, header_text: str, raw_text: str) -> Optional[ExtractionResult]:
        """
        Extracts candidate person name using explicit name labels first, falling
        back to top prominent lines with 2-4 alphabetic words.
        """
        lines = (header_text or raw_text).splitlines()[:15]

        # 1. Explicit labeled person name (e.g., "Full Name: Elena Rostova")
        for line in lines:
            clean = line.strip()
            if not clean:
                continue
            label_m = re.match(
                r"^(?:full\s+name|candidate\s+name|applicant\s+name|name)\s*[:\-]\s*([A-Za-z\.\'\-]+(?:\s+[A-Za-z\.\'\-]+){1,3})\s*$",
                clean,
                re.IGNORECASE,
            )
            if label_m:
                extracted = re.sub(r"\s+", " ", label_m.group(1)).strip()
                if not any(ch.isdigit() for ch in extracted):
                    lower_words = {w.lower().strip(".,:;-_|") for w in extracted.split()}
                    if not lower_words.intersection(self.DISQUALIFIED_NAME_WORDS):
                        return ExtractionResult(
                            field_name="full_name",
                            extracted_value=extracted,
                            original_value=clean,
                            confidence_score=0.92,
                            is_validated=True,
                            validation_message="Extracted from explicit name label.",
                            needs_review=False,
                        )

        # 2. Unlabeled prominent header lines (first 10 lines)
        candidate_name: Optional[str] = None
        for line in lines[:10]:
            clean = line.strip()
            if not clean or len(clean) > 50 or len(clean) < 3:
                continue

            # Skip lines with contact markers, numbers, or section words
            if any(char.isdigit() for char in clean):
                continue
            if "@" in clean or "http" in clean.lower() or ".com" in clean.lower():
                continue

            words = clean.split()
            if not (2 <= len(words) <= 4):
                continue

            # Check if any word is in disqualified list
            lower_words = {w.lower().strip(".,:;-_|") for w in words}
            if lower_words.intersection(self.DISQUALIFIED_NAME_WORDS):
                continue

            # Check if words are mostly alphabetic
            all_alpha = all(re.match(r"^[A-Za-z\.\'\-]+$", w) for w in words)
            if all_alpha:
                candidate_name = clean
                break

        if not candidate_name:
            return None

        # Normalization: Title Case
        raw_val = candidate_name
        normalized_val = " ".join(w.capitalize() for w in re.sub(r"[\s\:\-]+", " ", candidate_name).split())

        # Validation: 2 to 4 words, length between 3 and 60 chars
        words_count = len(normalized_val.split())
        is_valid = 2 <= words_count <= 4 and 3 <= len(normalized_val) <= 60
        validation_msg = "Extracted from prominent header line." if is_valid else "Name format requires human verification."
        confidence = 0.75 if is_valid else 0.50

        return ExtractionResult(
            field_name="full_name",
            extracted_value=normalized_val,
            original_value=raw_val,
            confidence_score=confidence,
            is_validated=is_valid,
            validation_message=validation_msg,
            needs_review=confidence < 0.70 or not is_valid,
        )

    def extract_location(self, header_text: str, raw_text: str) -> Optional[ExtractionResult]:
        """
        Extracts location/address information from header or contact area.
        """
        text_to_search = (header_text + "\n" + raw_text)
        
        # 1. Look for explicit "Location:" or "Address:" label
        label_match = re.search(
            r"(?:Location|Address|City|Place)[\s:]+([A-Za-z0-9\s,\.\-]+?)(?=\n|\||\s{3,}|$)",
            text_to_search,
            re.IGNORECASE,
        )
        if label_match:
            raw_val = label_match.group(0).strip()
            extracted = label_match.group(1).strip()
            if len(extracted) >= 3 and not any(w in extracted.lower() for w in ["email", "phone", "http"]):
                normalized_val = re.sub(r"\s+", " ", extracted).strip(" ,.-")
                return ExtractionResult(
                    field_name="location",
                    extracted_value=normalized_val,
                    original_value=raw_val,
                    confidence_score=0.85,
                    is_validated=True,
                    validation_message="Location matched with explicit label.",
                    needs_review=False,
                )

        # 2. Look for "City, State, Country" or "City, State Pin" pattern in header lines
        for line in (header_text or "").splitlines()[:6]:
            clean = line.strip()
            # Pattern: e.g. "Mumbai, Maharashtra, India" or "San Francisco, CA, USA"
            loc_match = re.search(r"([A-Za-z\s]{3,20},\s*[A-Za-z\s]{2,20}(?:,\s*[A-Za-z\s]{2,20})?)", clean)
            if loc_match:
                candidate = loc_match.group(1).strip()
                words = {w.lower() for w in candidate.split()}
                if not words.intersection(self.DISQUALIFIED_NAME_WORDS) and "@" not in clean:
                    raw_val = candidate
                    normalized_val = re.sub(r"\s+", " ", candidate).strip(" ,.-")
                    return ExtractionResult(
                        field_name="location",
                        extracted_value=normalized_val,
                        original_value=raw_val,
                        confidence_score=0.70,
                        is_validated=True,
                        validation_message="Location pattern extracted from contact header.",
                        needs_review=False,
                    )

        return None


# Singleton instance
contact_extractor = ContactExtractor()
