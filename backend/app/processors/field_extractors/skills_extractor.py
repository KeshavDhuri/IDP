"""
Skills Information Extractor.
Performs section-bounded extraction of technical skills, programming languages,
frameworks, databases, devops tools, and libraries.
"""
import re
from typing import Dict, List, Optional, Set
from app.processors.field_extractors.base import ExtractionResult


class SkillsExtractor:
    """
    Extracts structured technical competencies strictly bounded to recognized skills sections.
    """

    # Comprehensive canonical technical taxonomy
    TECHNICAL_TAXONOMY: Dict[str, str] = {
        # Programming & Scripting Languages
        "python": "Python",
        "java": "Java",
        "c++": "C++",
        "c#": "C#",
        "c": "C",
        "javascript": "JavaScript",
        "typescript": "TypeScript",
        "golang": "Go",
        "go": "Go",
        "rust": "Rust",
        "ruby": "Ruby",
        "php": "PHP",
        "swift": "Swift",
        "kotlin": "Kotlin",
        "r": "R",
        "scala": "Scala",
        "dart": "Dart",
        "html": "HTML",
        "html5": "HTML5",
        "css": "CSS",
        "css3": "CSS3",
        "sql": "SQL",
        "bash": "Bash",
        "shell": "Shell",

        # Frameworks & Web Technologies
        "react": "React",
        "react.js": "React",
        "reactjs": "React",
        "angular": "Angular",
        "vue": "Vue.js",
        "vue.js": "Vue.js",
        "next.js": "Next.js",
        "nextjs": "Next.js",
        "fastapi": "FastAPI",
        "django": "Django",
        "flask": "Flask",
        "spring": "Spring",
        "spring boot": "Spring Boot",
        "springboot": "Spring Boot",
        "express": "Express.js",
        "express.js": "Express.js",
        "expressjs": "Express.js",
        "nodejs": "Node.js",
        "node.js": "Node.js",
        "node": "Node.js",
        "nestjs": "NestJS",
        "asp.net": "ASP.NET",
        "tailwind": "Tailwind CSS",
        "tailwindcss": "Tailwind CSS",
        "bootstrap": "Bootstrap",

        # Databases & Caching
        "mysql": "MySQL",
        "postgresql": "PostgreSQL",
        "postgres": "PostgreSQL",
        "mongodb": "MongoDB",
        "redis": "Redis",
        "sqlite": "SQLite",
        "oracle": "Oracle",
        "cassandra": "Cassandra",
        "dynamodb": "DynamoDB",
        "mariadb": "MariaDB",
        "elasticsearch": "Elasticsearch",

        # AI / ML / Data Science
        "pytorch": "PyTorch",
        "tensorflow": "TensorFlow",
        "keras": "Keras",
        "scikit-learn": "Scikit-Learn",
        "scikit learn": "Scikit-Learn",
        "sklearn": "Scikit-Learn",
        "pandas": "Pandas",
        "numpy": "NumPy",
        "opencv": "OpenCV",
        "nlp": "NLP",
        "llm": "LLM",

        # DevOps, Cloud & Tools
        "docker": "Docker",
        "kubernetes": "Kubernetes",
        "k8s": "Kubernetes",
        "git": "Git",
        "github": "GitHub",
        "gitlab": "GitLab",
        "jenkins": "Jenkins",
        "aws": "AWS",
        "amazon web services": "AWS",
        "azure": "Azure",
        "gcp": "GCP",
        "google cloud": "GCP",
        "linux": "Linux",
        "ci/cd": "CI/CD",
        "terraform": "Terraform",
        "ansible": "Ansible",
        "postman": "Postman",
        "jira": "Jira",
        "nginx": "Nginx",
        "kafka": "Kafka",
        "rabbitmq": "RabbitMQ",
    }

    def extract_skills(self, raw_text: str, sections: Dict[str, str]) -> Optional[ExtractionResult]:
        """
        Extracts technical skills strictly from the skills section or dedicated text blocks.
        """
        skills_text = sections.get("skills") or ""
        
        # If no explicit skills section is detected, check if there are skills bullet lines in raw text
        is_section_bounded = bool(skills_text.strip())
        text_to_scan = skills_text if is_section_bounded else raw_text

        if not text_to_scan.strip():
            return None

        found_canonical_skills: Set[str] = set()
        matched_tokens: List[str] = []

        # 1. Match taxonomy against text_to_scan
        # Sort keys by length descending to match multi-word phrases first ("spring boot" before "spring")
        sorted_keys = sorted(self.TECHNICAL_TAXONOMY.keys(), key=len, reverse=True)
        
        for key in sorted_keys:
            # Word boundary regex matching
            escaped_key = re.escape(key)
            pattern = rf"(?<![a-zA-Z0-9_]){escaped_key}(?![a-zA-Z0-9_])"
            if re.search(pattern, text_to_scan, re.IGNORECASE):
                canonical = self.TECHNICAL_TAXONOMY[key]
                found_canonical_skills.add(canonical)

        # 2. In addition, if a dedicated skills section exists, extract comma/bullet separated items
        if is_section_bounded:
            # Split by commas, bullets, pipes, or semicolons
            tokens = re.split(r"[,;•|\n\t]+", skills_text)
            for t in tokens:
                clean_t = t.strip(" -:*•")
                if 2 <= len(clean_t) <= 30 and not any(w in clean_t.lower() for w in ["experience", "proficient", "knowledge", "working", "strong", "familiar", "skill", "year"]):
                    matched_tokens.append(clean_t)

        if not found_canonical_skills:
            return None

        # Build normalized sorted list
        sorted_skills = sorted(list(found_canonical_skills))
        normalized_str = ", ".join(sorted_skills)
        raw_val = skills_text.strip() if is_section_bounded else normalized_str

        confidence = 0.90 if is_section_bounded else 0.70
        is_valid = len(sorted_skills) > 0
        validation_msg = (
            f"Successfully extracted and normalized {len(sorted_skills)} technical skills."
            if is_valid
            else "No valid skills recognized."
        )

        return ExtractionResult(
            field_name="skills",
            extracted_value=normalized_str,
            original_value=raw_val,
            confidence_score=confidence,
            is_validated=is_valid,
            validation_message=validation_msg,
            needs_review=not is_valid or confidence < 0.70,
        )


# Singleton instance
skills_extractor = SkillsExtractor()
