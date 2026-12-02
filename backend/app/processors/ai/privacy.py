"""
External AI Privacy & Security Policy Enforcement (Phase 13).

Enforces strict locality classification, explicit opt-in for external AI endpoints,
and input-side redaction of sensitive personal/financial identifiers before any text
leaves the local environment. Never logs raw source text or API keys.
"""
from __future__ import annotations

import ipaddress
import re
import socket
from dataclasses import dataclass, field
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple
from urllib.parse import urlparse

from app.core.config import Settings, get_settings
from app.processors.ai.base import AIProviderError, BaseAIProvider

LOOPBACK_HOSTNAMES = {"localhost", "127.0.0.1", "::1"}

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


def _is_blocked_metadata_or_unsafe_ip(ip_obj: ipaddress._BaseAddress) -> bool:
    """Blocks link-local/cloud metadata (169.254.0.0/16), unspecified, and multicast targets."""
    return bool(ip_obj.is_link_local or ip_obj.is_unspecified or ip_obj.is_multicast)


def _is_local_hostname(
    hostname: Optional[str],
    *,
    trusted_local_hosts: Optional[Sequence[str]] = None,
) -> bool:
    """
    Returns True ONLY for strict loopback hosts (`localhost`, `127.0.0.1`, `::1`)
    or explicitly allowlisted `AI_TRUSTED_LOCAL_HOSTS`. Never treats arbitrary
    RFC-1918 LAN IPs or link-local metadata IPs (`169.254.169.254`) as local.
    """
    if not hostname:
        return False
    host = hostname.strip().lower().rstrip(".")
    if host in LOOPBACK_HOSTNAMES:
        return True
    trusted = {h.strip().lower().rstrip(".") for h in (trusted_local_hosts or ()) if str(h).strip()}
    if host in trusted:
        try:
            ip_obj = ipaddress.ip_address(host)
            if _is_blocked_metadata_or_unsafe_ip(ip_obj):
                return False
        except ValueError:
            pass
        return True
    try:
        ip_obj = ipaddress.ip_address(host)
        if _is_blocked_metadata_or_unsafe_ip(ip_obj):
            return False
        return bool(ip_obj.is_loopback)
    except ValueError:
        return False


def validate_ai_endpoint_url(
    url: str,
    *,
    allow_external: bool = False,
    trusted_local_hosts: Optional[Iterable[str]] = None,
    provider_name: str = "openai_compatible",
) -> str:
    """
    Validates AI provider endpoint URL against SSRF, dangerous schemes,
    cloud metadata / link-local ranges, DNS resolution to blocked IPs, and
    external transmission policy.
    """
    raw = (url or "").strip()
    parsed = urlparse(raw)
    scheme = (parsed.scheme or "").lower()
    if scheme not in {"http", "https"}:
        raise AIProviderError(
            f"Unsupported AI endpoint URL scheme '{parsed.scheme}'. Only HTTP/HTTPS are allowed.",
            provider_name=provider_name,
            error_code="AI_UNSAFE_ENDPOINT_URL",
        )

    hostname = (parsed.hostname or "").strip().lower().rstrip(".")
    if not hostname:
        raise AIProviderError(
            "AI endpoint URL is missing a valid hostname.",
            provider_name=provider_name,
            error_code="AI_UNSAFE_ENDPOINT_URL",
        )

    trusted_list = [str(h).strip().lower() for h in (trusted_local_hosts or ()) if str(h).strip()]

    # 1. Literal IP check (blocks 169.254.169.254, 0.0.0.0, fe80::, etc. unconditionally)
    literal_ip: Optional[ipaddress._BaseAddress] = None
    try:
        literal_ip = ipaddress.ip_address(hostname)
    except ValueError:
        literal_ip = None

    if literal_ip is not None:
        if _is_blocked_metadata_or_unsafe_ip(literal_ip):
            raise AIProviderError(
                "AI endpoint IP address is blocked (link-local/metadata/unspecified address).",
                provider_name=provider_name,
                error_code="AI_SSRF_BLOCKED",
            )
        if literal_ip.is_private and not literal_ip.is_loopback and hostname not in trusted_list:
            raise AIProviderError(
                "Private network AI endpoint IP requires explicit AI_TRUSTED_LOCAL_HOSTS allowlist.",
                provider_name=provider_name,
                error_code="AI_SSRF_BLOCKED",
            )
    elif hostname not in LOOPBACK_HOSTNAMES:
        # 2. DNS resolution guard against SSRF to link-local / metadata / untrusted private IPs
        is_explicit_trusted = hostname in trusted_list
        try:
            addr_info = socket.getaddrinfo(hostname, parsed.port or (443 if scheme == "https" else 80), type=socket.SOCK_STREAM)
            for _fam, _type, _proto, _canon, sockaddr in addr_info:
                resolved_ip = ipaddress.ip_address(sockaddr[0])
                if _is_blocked_metadata_or_unsafe_ip(resolved_ip):
                    raise AIProviderError(
                        "AI endpoint hostname resolves to blocked link-local/metadata IP.",
                        provider_name=provider_name,
                        error_code="AI_SSRF_BLOCKED",
                    )
                if resolved_ip.is_private and not resolved_ip.is_loopback and not is_explicit_trusted:
                    raise AIProviderError(
                        "AI endpoint hostname resolves to untrusted private IP.",
                        provider_name=provider_name,
                        error_code="AI_SSRF_BLOCKED",
                    )
        except AIProviderError:
            raise
        except socket.gaierror:
            # Offline/container-alias hostnames in trusted_list remain permitted; external check follows
            pass

    if not _is_local_hostname(hostname, trusted_local_hosts=trusted_list) and not allow_external:
        raise AIProviderError(
            "External AI endpoint blocked by privacy policy (AI_ALLOW_EXTERNAL_PROVIDERS is false).",
            provider_name=provider_name,
            error_code="AI_EXTERNAL_TRANSMISSION_BLOCKED",
        )
    return raw


def classify_provider_locality(
    provider: BaseAIProvider,
    base_url: Optional[str] = None,
    *,
    settings: Optional[Settings] = None,
) -> str:
    """
    Determines whether a BaseAIProvider communicates with a verified loopback/trusted
    local endpoint or an external network host.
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

    cfg = settings if settings is not None else get_settings()
    trusted = getattr(cfg, "AI_TRUSTED_LOCAL_HOSTS", [])
    parsed = urlparse(str(candidate_url))
    return "local" if _is_local_hostname(parsed.hostname, trusted_local_hosts=trusted) else "external"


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
    base_url = getattr(provider, "_base_url", None)
    if base_url:
        validate_ai_endpoint_url(
            str(base_url),
            allow_external=bool(getattr(cfg, "AI_ALLOW_EXTERNAL_PROVIDERS", False)),
            trusted_local_hosts=getattr(cfg, "AI_TRUSTED_LOCAL_HOSTS", []),
            provider_name=provider.provider_name,
        )

    locality = classify_provider_locality(provider, settings=cfg)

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
