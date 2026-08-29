"""
Modular Field Extractors Package.
Exports base dataclasses and domain-specific extractor instances.
"""
from app.processors.field_extractors.base import ExtractionResult
from app.processors.field_extractors.section_detector import section_detector, SectionDetector
from app.processors.field_extractors.contact_extractor import contact_extractor, ContactExtractor
from app.processors.field_extractors.education_extractor import education_extractor, EducationExtractor
from app.processors.field_extractors.skills_extractor import skills_extractor, SkillsExtractor
from app.processors.field_extractors.general_extractor import general_extractor, GeneralExtractor

__all__ = [
    "ExtractionResult",
    "section_detector",
    "SectionDetector",
    "contact_extractor",
    "ContactExtractor",
    "education_extractor",
    "EducationExtractor",
    "skills_extractor",
    "SkillsExtractor",
    "general_extractor",
    "GeneralExtractor",
]
