"""
AI Provider Manager.

Handles provider selection, automatic failover on errors, and health tracking.
Implements the strategy pattern — the rest of the system calls provider_manager
and never talks to individual providers directly.

Supports 5 providers: Groq, OpenAI, Ollama (local), Anthropic, Gemini.
"""

import logging
from typing import AsyncIterator

from aron.ai.base_provider import AIProvider, AIResponse, Message, ProviderStatus
from aron.ai.groq_provider import GroqProvider
from aron.ai.openai_provider import OpenAIProvider
from aron.ai.ollama_provider import OllamaProvider
from aron.ai.anthropic_provider import AnthropicProvider
from aron.ai.gemini_provider import GeminiProvider
from aron.config import get_settings

logger = logging.getLogger(__name__)


class ProviderManager:
    """Manages AI providers with automatic failover."""

    def __init__(self):
        settings = get_settings()
        self._providers: dict[str, AIProvider] = {}
        self._provider_status: dict[str, ProviderStatus] = {}

        # Initialize all available providers
        providers_to_try: list[AIProvider] = [
            GroqProvider(),
            OpenAIProvider(),
            OllamaProvider(),
            AnthropicProvider(),
            GeminiProvider(),
        ]

        for provider in providers_to_try:
            if provider.is_available:
                self._providers[provider.name] = provider
                self._provider_status[provider.name] = ProviderStatus.HEALTHY

        self._primary_name = settings.primary_provider
        self._fallback_name = settings.fallback_provider

        logger.info(
            "Provider manager initialized: primary=%s, fallback=%s, available=%s",
            self._primary_name,
            self._fallback_name,
            list(self._providers.keys()),
        )

    @property
    def available_providers(self) -> list[str]:
        """List of available provider names."""
        return list(self._providers.keys())

    @property
    def primary_provider(self) -> AIProvider | None:
        """Get the primary provider if available."""
        return self._providers.get(self._primary_name)

    @property
    def fallback_provider(self) -> AIProvider | None:
        """Get the fallback provider if available."""
        return self._providers.get(self._fallback_name)

    def get_provider(self, name: str) -> AIProvider | None:
        """Get a specific provider by name."""
        return self._providers.get(name)

    def _get_ordered_providers(self) -> list[AIProvider]:
        """Get providers in priority order (primary first, then fallback, then rest)."""
        ordered = []
        seen = set()

        # Primary first
        if self._primary_name in self._providers:
            status = self._provider_status.get(self._primary_name, ProviderStatus.HEALTHY)
            if status != ProviderStatus.UNAVAILABLE:
                ordered.append(self._providers[self._primary_name])
                seen.add(self._primary_name)

        # Fallback second
        if self._fallback_name in self._providers and self._fallback_name not in seen:
            status = self._provider_status.get(self._fallback_name, ProviderStatus.HEALTHY)
            if status != ProviderStatus.UNAVAILABLE:
                ordered.append(self._providers[self._fallback_name])
                seen.add(self._fallback_name)

        # Any remaining
        for name, provider in self._providers.items():
            if name not in seen:
                ordered.append(provider)

        return ordered

    async def complete(
        self,
        messages: list[Message],
        tools: list[dict] | None = None,
        temperature: float = 0.7,
        max_tokens: int = 4096,
    ) -> AIResponse:
        """
        Send a completion request with automatic failover.

        Tries the primary provider first. If it fails, tries the fallback,
        and so on through all available providers.
        """
        providers = self._get_ordered_providers()
        if not providers:
            raise RuntimeError(
                "No AI providers available. Please configure at least one API key "
                "in your .env file (ARON_GROQ_API_KEY or ARON_OPENAI_API_KEY)."
            )

        last_error: Exception | None = None
        for provider in providers:
            try:
                logger.debug("Attempting completion with provider: %s", provider.name)
                response = await provider.complete(messages, tools, temperature, max_tokens)
                # Mark as healthy on success
                self._provider_status[provider.name] = ProviderStatus.HEALTHY
                return response
            except Exception as e:
                logger.warning(
                    "Provider %s failed: %s. Trying next provider...",
                    provider.name,
                    str(e),
                )
                self._provider_status[provider.name] = ProviderStatus.DEGRADED
                last_error = e

        # All providers failed
        raise RuntimeError(
            f"All AI providers failed. Last error: {last_error}"
        )

    async def stream(
        self,
        messages: list[Message],
        tools: list[dict] | None = None,
        temperature: float = 0.7,
        max_tokens: int = 4096,
    ) -> AsyncIterator[str]:
        """Stream a completion with automatic failover."""
        providers = self._get_ordered_providers()
        if not providers:
            raise RuntimeError("No AI providers available.")

        last_error: Exception | None = None
        for provider in providers:
            try:
                logger.debug("Attempting stream with provider: %s", provider.name)
                async for chunk in provider.stream(messages, tools, temperature, max_tokens):
                    yield chunk
                self._provider_status[provider.name] = ProviderStatus.HEALTHY
                return
            except Exception as e:
                logger.warning("Provider %s stream failed: %s", provider.name, str(e))
                self._provider_status[provider.name] = ProviderStatus.DEGRADED
                last_error = e

        raise RuntimeError(f"All AI providers failed to stream. Last error: {last_error}")

    async def get_status(self) -> dict[str, str]:
        """Get the health status of all providers."""
        return {
            name: status.value for name, status in self._provider_status.items()
        }
