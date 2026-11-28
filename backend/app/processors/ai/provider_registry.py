"""
AI Provider Registry and Factory.
Resolves the configured BaseAIProvider from application settings without global
network initialization side effects, returning NullAIProvider when AI is disabled
or failing safely when configuration is incomplete.
"""
import logging
from typing import Callable, Dict, Optional

from app.core.config import Settings, get_settings
from app.processors.ai.base import AIProviderError, BaseAIProvider
from app.processors.ai.null_provider import NullAIProvider
from app.processors.ai.openai_compatible_provider import OpenAICompatibleProvider

logger = logging.getLogger("idp.processors.ai.registry")

OPENAI_COMPATIBLE_PROVIDERS = {"openai_compatible", "openai", "ollama", "vllm"}


class AIProviderRegistry:
    """
    Factory and registry mapping configured provider names to BaseAIProvider builders.
    """

    def __init__(self) -> None:
        self._custom_builders: Dict[str, Callable[[Settings], BaseAIProvider]] = {}

    def register(
        self,
        provider_key: str,
        builder: Callable[[Settings], BaseAIProvider],
    ) -> None:
        """Registers a custom AI provider builder by name."""
        self._custom_builders[provider_key.strip().lower()] = builder

    def create_provider(
        self,
        settings: Optional[Settings] = None,
        *,
        strict: bool = False,
    ) -> BaseAIProvider:
        """
        Resolves the active BaseAIProvider from settings.
        - Returns NullAIProvider when AI_EXTRACTION_ENABLED is False or AI_PROVIDER is 'null'.
        - When strict=False (default), incomplete or unknown configuration falls back safely
          to NullAIProvider with a warning rather than crashing the application.
        - When strict=True, raises AIProviderError on incomplete/unsupported configuration.
        """
        cfg = settings if settings is not None else get_settings()

        if not getattr(cfg, "AI_EXTRACTION_ENABLED", False):
            return NullAIProvider()

        provider_key = (getattr(cfg, "AI_PROVIDER", "null") or "null").strip().lower()
        if provider_key in {"", "null", "none", "disabled"}:
            return NullAIProvider()

        if provider_key in self._custom_builders:
            return self._custom_builders[provider_key](cfg)

        if provider_key in OPENAI_COMPATIBLE_PROVIDERS:
            base_url = (getattr(cfg, "AI_BASE_URL", "") or "").strip()
            model = (getattr(cfg, "AI_MODEL", "") or "").strip()
            api_key = (getattr(cfg, "AI_API_KEY", "") or "").strip()
            timeout_seconds = float(getattr(cfg, "AI_TIMEOUT_SECONDS", 30.0))
            max_retries = int(getattr(cfg, "AI_MAX_RETRIES", 0))

            if not base_url or not model:
                msg = (
                    f"AI provider '{provider_key}' is enabled but missing required "
                    f"AI_BASE_URL or AI_MODEL configuration."
                )
                if strict:
                    raise AIProviderError(
                        msg,
                        provider_name=provider_key,
                        error_code="AI_CONFIGURATION_INCOMPLETE",
                    )
                logger.warning("%s Falling back safely to NullAIProvider.", msg)
                return NullAIProvider()

            return OpenAICompatibleProvider(
                base_url=base_url,
                model=model,
                api_key=api_key,
                timeout_seconds=timeout_seconds,
                max_retries=max_retries,
                max_response_bytes=int(getattr(cfg, "AI_MAX_RESPONSE_BYTES", 1_048_576)),
                enabled=True,
                provider_label=provider_key,
            )

        msg = f"Unsupported AI_PROVIDER '{provider_key}'."
        if strict:
            raise AIProviderError(
                msg,
                provider_name=provider_key,
                error_code="AI_PROVIDER_UNSUPPORTED",
            )
        logger.warning("%s Falling back safely to NullAIProvider.", msg)
        return NullAIProvider()


ai_provider_registry = AIProviderRegistry()


def get_ai_provider(
    settings: Optional[Settings] = None,
    *,
    strict: bool = False,
) -> BaseAIProvider:
    """Convenience factory returning the configured BaseAIProvider instance."""
    return ai_provider_registry.create_provider(settings=settings, strict=strict)

