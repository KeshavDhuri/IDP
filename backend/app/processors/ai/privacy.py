"""
External AI Privacy & Security Policy Enforcement (Phase 13).

Enforces strict locality classification, explicit opt-in for external AI endpoints,
and input-side redaction of sensitive personal/financial identifiers before any text
leaves the local environment. Never logs raw source text or API keys.
"""
from __future__ import annotations

import ipaddress
import re
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import urlparse

from app.core.config import Settings, get_settings
from app.processors.ai.base import AIProviderError, BaseAIProvider

LOCAL_HOSTNAMES = {"localhost", "127.0.0.1", "::1", "0.0.0.0", "host.docker.internal"}

# Input-side sensitive identifier patterns redacted prior to external transmission
LABELED_ACCOUNT_RE = re.compile(
    r"(\b(?:account\s*(?:number|no\.?|#)|a/c\s*(?:number|no\.?)|iban|routing\s*(?:number|no\.?))\s*[:\-]?\s*)([A-Z0-9*X\-]{4,28})",
    re.IGNORECASE,
)
LABELED_ID_NO_RE = re.compile(
    r"(\b(?:passport\s*(?:no\.?\b|number\b)|licen[cs]e\s*(?:no\.?\b|number\b)|id\s*(?:no\.?\b|number\b)|"
    r"document\s*(?:no\.?\b|number\b)|ssn|social\s+security|aadhaar\s*(?:no\.?\b|number\b)?|pan)\s*[:\-]?\s*)"
    r"([A-Z0-9][A-Z0-9\- ]{3,24})(?=\n|$)",
    re.IGNORECASE,
)
AADHAAR_STANDALONE_RE = re.compile(r"\b\d{4}\s\d{4}\s\d{4}\b")
PAN_STANDALONE_RE = re.compile(r"\b[A-Z]{5}\d{4}[A-Z]\b")
SSN_STANDALONE_RE = re.compile(r"\b\d{3}-\d{2}-\d{4}\b")
CARD_PAN_RE = re.compile(r"\b(?:\d[ -]*?){13,19}\b")


@dataclass(frozen=True)
class PrivacyAuditSummary:
    """Metadata describing provider locality and input-side PII redaction checks."""
    locality: str  # "local" | "external"
    permitted: bool
    redaction_applied: bool
    redacted_categories: List[str] = field(default_factory=list)
    reason: str = ""


def _is_local_hostname(hostname: Optional[str]) -> bool:
    if not hostname:
        return True
    host = hostname.strip().lower().rstrip(".")
    if host in LOCAL_HOSTNAMES or host.endswith(".local"):
        return True
    try:
        ip_obj = ipaddress.ip_address(host)
        return ip_obj.is_loopback or ip_obj.is_private
    except ValueError:
        return False


def classify_provider_locality(provider: BaseAIProvider, base_url: Optional[str] = None) -> str:
    """
    Determines whether a BaseAIProvider communicates with a local endpoint
    or an external network host.
    """
    if provider.provider_name == "null":
        return "local"

    explicit_external = getattr(provider, "is_external", None)
    if explicit_external is True:
        return "external"
    if explicit_external is False:
        return "local"

    candidate_url = base_url if base_url is not None else getattr(provider, "_base_url", None)
    if not candidate_url:
        # In-memory / test providers with no external base_url are treated as local
        return "local"

    parsed = urlparse(str(candidate_url))
    return "local" if _is_local_hostname(parsed.hostname) else "external"


def redact_sensitive_text(source_text: str, category: Optional[str] = None) -> Tuple[str, List[str]]:
    """
    Applies conservative input-side redaction of sensitive identity/account identifiers
    while preserving field labels, surrounding document structure, and page markers.
    """
    if not source_text:
        return "", []

    redacted = source_text
    applied: List[str] = []

    def _sub_labeled_account(match: re.Match) -> str:
        applied.append("account_number")
        return f"{match.group(1)}[REDACTED_ACCOUNT]"

    def _sub_labeled_id(match: re.Match) -> str:
        applied.append("document_number")
        return f"{match.group(1)}[REDACTED_ID]"

    redacted = LABELED_ACCOUNT_RE.sub(_sub_labeled_account, redacted)
    redacted = LABELED_ID_NO_RE.sub(_sub_labeled_id, redacted)

    if AADHAAR_STANDALONE_RE.search(redacted):
        redacted = AADHAAR_STANDALONE_RE.sub("[REDACTED_ID]", redacted)
        applied.append("aadhaar")

    if PAN_STANDALONE_RE.search(redacted):
        redacted = PAN_STANDALONE_RE.sub("[REDACTED_ID]", redacted)
        applied.append("pan")

    if SSN_STANDALONE_RE.search(redacted):
        redacted = SSN_STANDALONE_RE.sub("[REDACTED_SSN]", redacted)
        applied.append("ssn")

    # Mask 13-19 digit payment/card sequences while avoiding short dates/totals
    if CARD_PAN_RE.search(redacted):
        def _mask_card(m: re.Match) -> str:
            digits = re.sub(r"\D", "", m.group(0))
            if 13 <= len(digits) <= 19:
                applied.append("card_number")
                return "[REDACTED_CARD]"
            return m.group(0)

        redacted = CARD_PAN_RE.sub(_mask_card, redacted)

    deduped = list(dict.fromkeys(applied))
    return redacted, deduped


def enforce_ai_privacy_policy(
    provider: BaseAIProvider,
    source_text: str,
    *,
    category: Optional[str] = None,
    settings: Optional[Settings] = None,
) -> Tuple[str, PrivacyAuditSummary]:
    """
    Enforces external transmission opt-in and input-side PII redaction before
    dispatching text to an AI provider. Raises AIProviderError on policy violation.
    """
    cfg = settings if settings is not None else get_settings()
    locality = classify_provider_locality(provider)

    if locality == "local":
        return source_text, PrivacyAuditSummary(
            locality="local",
            permitted=True,
            redaction_applied=False,
            reason="Local provider permitted without external transmission.",
        )

    # External provider requires explicit configuration opt-in
    if not getattr(cfg, "AI_ALLOW_EXTERNAL_PROVIDERS", False):
        raise AIProviderError(
            "External AI transmission blocked by privacy policy (AI_ALLOW_EXTERNAL_PROVIDERS is false).",
            provider_name=provider.provider_name,
            error_code="AI_EXTERNAL_TRANSMISSION_BLOCKED",
            details={"locality": "external", "policy": "opt_in_required"},
        )

    redact_required = getattr(cfg, "AI_REDACT_PII_FOR_EXTERNAL", True)
    if not redact_required:
        # Fail safely if external transmission is asked without input PII protection for sensitive docs
        normalized_cat = (category or "").strip().lower()
        if normalized_cat in {"identity_document", "bank_statement"}:
            raise AIProviderError(
                f"External AI transmission blocked for '{normalized_cat}' without PII redaction.",
                provider_name=provider.provider_name,
                error_code="AI_PRIVACY_POLICY_BLOCKED",
                details={"locality": "external", "category": normalized_cat},
            )
        return source_text, PrivacyAuditSummary(
            locality="external",
            permitted=True,
            redaction_applied=False,
            reason="External provider explicitly permitted for non-restricted category.",
        )

    safe_text, redacted_kinds = redact_sensitive_text(source_text, category=category)
    return safe_text, PrivacyAuditSummary(
        locality="external",
        permitted=True,
        redaction_applied=bool(redacted_kinds),
        redacted_categories=redacted_kinds,
        reason="External provider permitted with input-side PII redaction applied.",
    )
