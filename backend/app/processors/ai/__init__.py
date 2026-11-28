"""
Provider-Independent AI Integration Package (Phase 13.2).
Exports AI provider contracts, NullAIProvider, OpenAICompatibleProvider, and registry factory.
"""
from app.processors.ai.base import (
    AIExtractionRequest,
    AIExtractionResponse,
    AIProviderError,
    BaseAIProvider,
)
from app.processors.ai.null_provider import NullAIProvider
from app.processors.ai.openai_compatible_provider import OpenAICompatibleProvider
from app.processors.ai.provider_registry import (
    AIProviderRegistry,
    ai_provider_registry,
    get_ai_provider,
)
from app.processors.ai.privacy import (
    PrivacyAuditSummary,
    classify_provider_locality,
    enforce_ai_privacy_policy,
    redact_sensitive_text,
    validate_ai_endpoint_url,
)

__all__ = [
    "AIExtractionRequest",
    "AIExtractionResponse",
    "AIProviderError",
    "BaseAIProvider",
    "NullAIProvider",
    "OpenAICompatibleProvider",
    "AIProviderRegistry",
    "ai_provider_registry",
    "get_ai_provider",
    "PrivacyAuditSummary",
    "classify_provider_locality",
    "enforce_ai_privacy_policy",
    "redact_sensitive_text",
    "validate_ai_endpoint_url",
]

