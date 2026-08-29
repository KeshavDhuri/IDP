"""
Section Detector Processor.
Segments unstructured document raw text into semantic sections
(e.g., Header/Contact, Education, Skills, Work Experience, Projects, Certifications).
"""
import re
from typing import Dict, List, Tuple


class SectionDetector:
    """
    Identifies common resume and document section boundaries using deterministic
    heading patterns, case-insensitive normalization, and line scanning.
    """

    # Mapping of canonical section keys to regex patterns matching section headings
    SECTION_PATTERNS: Dict[str, List[str]] = {
        "summary": [
            r"^(?:professional\s+)?summary(?:\s+statement)?",
            r"^profile(?:\s+summary)?",
            r"^about\s+me",
            r"^(?:career\s+)?objective",
            r"^executive\s+summary",
        ],
        "education": [
            r"^education(?:al\s+qualifications)?",
            r"^academic\s+(?:background|qualifications|record|history)",
            r"^qualifications",
            r"^academics",
        ],
        "skills": [
            r"^(?:technical\s+)?skills(?:\s+summary)?",
            r"^technical\s+competencies",
            r"^core\s+competencies",
            r"^programming(?:\s+languages)?",
            r"^tools\s*(?:&|and)\s*technologies",
            r"^technologies",
            r"^areas\s+of\s+expertise",
            r"^skill\s+set",
        ],
        "experience": [
            r"^(?:work|professional|employment)\s+experience",
            r"^experience",
            r"^work\s+history",
            r"^employment\s+history",
            r"^career\s+history",
        ],
        "projects": [
            r"^(?:academic|personal|key|selected)?\s*projects",
            r"^project\s+experience",
            r"^project\s+work",
        ],
        "certifications": [
            r"^(?:licenses\s*(?:&|and)\s*)?certifications",
            r"^certificates",
            r"^courses\s*(?:&|and)\s*certifications",
            r"^achievements(?:\s*(?:&|and)\s*awards)?",
            r"^honors\s*(?:&|and)\s*awards",
        ],
        "languages": [
            r"^languages(?:\s+known)?",
            r"^language\s+proficiency",
        ],
    }

    def detect_sections(self, raw_text: str) -> Dict[str, str]:
        """
        Parses full raw text into a dictionary of section names and text blocks.
        The top portion before any detected heading is captured as 'header'.
        """
        if not raw_text or not raw_text.strip():
            return {"header": "", "full_text": ""}

        lines = raw_text.splitlines()
        detected_boundaries: List[Tuple[int, str]] = []

        for idx, line in enumerate(lines):
            clean_line = line.strip()
            # Headings are generally short lines (<= 50 chars)
            if not clean_line or len(clean_line) > 50:
                continue

            # Strip trailing colons, dashes, bullet dots or underlines
            heading_candidate = re.sub(r"[\s\:\-\_\|\#\*\=]+$", "", clean_line).strip()
            heading_candidate = re.sub(r"^[\s\:\-\_\|\#\*\=]+", "", heading_candidate).strip()

            if not heading_candidate:
                continue

            # Check if candidate matches any known section pattern
            matched_section = None
            for section_key, patterns in self.SECTION_PATTERNS.items():
                for pat in patterns:
                    if re.match(pat, heading_candidate, re.IGNORECASE):
                        matched_section = section_key
                        break
                if matched_section:
                    break

            if matched_section:
                detected_boundaries.append((idx, matched_section))

        sections: Dict[str, str] = {
            "full_text": raw_text,
            "header": "",
        }

        if not detected_boundaries:
            # If no explicit headings found, entire text acts as header/full_text
            sections["header"] = raw_text
            return sections

        # Extract text before first heading as 'header'
        first_idx, _ = detected_boundaries[0]
        sections["header"] = "\n".join(lines[:first_idx]).strip()

        # Extract text between consecutive headings
        for i in range(len(detected_boundaries)):
            start_idx, section_key = detected_boundaries[i]
            # End index is next heading start index or end of document
            end_idx = detected_boundaries[i + 1][0] if i + 1 < len(detected_boundaries) else len(lines)
            section_content = "\n".join(lines[start_idx + 1:end_idx]).strip()

            # If section repeated, concatenate content
            if section_key in sections and sections[section_key]:
                sections[section_key] += "\n" + section_content
            else:
                sections[section_key] = section_content

        return sections


# Singleton instance
section_detector = SectionDetector()
