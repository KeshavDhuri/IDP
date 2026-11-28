"""
Provider-Independent AI Abstraction Interfaces and Data Contracts.
Defines BaseAIProvider, AIExtractionRequest, AIExtractionResponse, and AIProviderError
without coupling to any specific AI vendor, document category, or extraction logic.
"""
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any, Dict, Optional


class AIProviderError(Exception):
    """
    Dedicated exception raised when an AI provider fails, times out,
    returns malformed output, or is misconfigured.
    Never contains raw API keys or source document text.
    """

    def __init__(
        self,
        message: str,
        *,
        provider_name: str = "unknown",
        error_code: str = "AI_PROVIDER_ERROR",
        status_code: Optional[int] = None,
        details: Optional[Dict[str, Any]] = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.provider_name = provider_name
        self.error_code = error_code
        self.status_code = status_code
        self.details = details or {}


@dataclass(frozen=True)
class AIExtractionRequest:
    """
    Provider-independent structured extraction request payload.
    """
    category: str
    source_text: str
    schema_spec: Dict[str, Any] = field(default_factory=dict)
    layout_context: Optional[Dict[str, Any]] = None
    metadata: Dict[str, Any] = field(default_factory=dict)


@dataclass
class AIExtractionResponse:
    """
    Provider-independent structured extraction response container.
    """
    data: Dict[str, Any] = field(default_factory=dict)
    provider_name: str = ""
    model_name: str = ""
    processing_time_ms: float = 0.0
    token_usage: Optional[Dict[str, int]] = None
    response_metadata: Optional[Dict[str, Any]] = None


class BaseAIProvider(ABC):
    """
    Abstract contract for pluggable AI extraction providers
    (e.g., NullAIProvider, local Ollama/vLLM, OpenAI-compatible HTTP APIs).
    """

    @property
    @abstractmethod
    def provider_name(self) -> str:
        """Canonical identifier for this AI provider implementation."""
        raise NotImplementedError

    @abstractmethod
    def is_available(self) -> bool:
        """Returns True only when the provider is explicitly enabled and properly configured."""
        raise NotImplementedError

    @abstractmethod
    def extract_structured(self, request: AIExtractionRequest) -> AIExtractionResponse:
        """
        Executes a structured JSON extraction request against the underlying provider.
        Implementations must raise AIProviderError on failure and avoid logging secrets or document text.
        """
        raise NotImplementedError

