"""
Null AI Provider Implementation.
Safe offline/disabled provider that never performs network I/O and always
reports itself unavailable. Used by default and for deterministic tests.
"""
from app.processors.ai.base import (
    AIExtractionRequest,
    AIExtractionResponse,
    BaseAIProvider,
)


class NullAIProvider(BaseAIProvider):
    """
    No-op AI provider used when AI extraction is disabled or unconfigured.
    """

    @property
    def provider_name(self) -> str:
        return "null"

    def is_available(self) -> bool:
        return False

    def extract_structured(self, request: AIExtractionRequest) -> AIExtractionResponse:
        """Returns a predictable empty response without performing network requests."""
        return AIExtractionResponse(
            data={},
            provider_name=self.provider_name,
            model_name="none",
            processing_time_ms=0.0,
            token_usage=None,
            response_metadata={"disabled": True, "reason": "AI extraction is disabled."},
        )

