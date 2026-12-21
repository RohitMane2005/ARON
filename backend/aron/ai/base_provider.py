"""
Abstract base class for AI providers.

Every provider (Groq, OpenAI, etc.) implements this interface so the
rest of the system can swap providers without code changes.
"""

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, AsyncIterator


class ProviderStatus(Enum):
    """Health status of an AI provider."""
    HEALTHY = "healthy"
    DEGRADED = "degraded"
    UNAVAILABLE = "unavailable"


@dataclass
class ToolCall:
    """Represents a tool/function call requested by the LLM."""
    id: str
    name: str
    arguments: dict[str, Any]


@dataclass
class AIResponse:
    """Standardized response from any AI provider."""
    content: str | None = None
    tool_calls: list[ToolCall] = field(default_factory=list)
    model: str = ""
    provider: str = ""
    usage: dict[str, int] = field(default_factory=dict)
    finish_reason: str = ""

    @property
    def has_tool_calls(self) -> bool:
        return len(self.tool_calls) > 0


@dataclass
class Message:
    """A message in the conversation."""
    role: str  # "system", "user", "assistant", "tool"
    content: str | None = None
    tool_call_id: str | None = None
    tool_calls: list[ToolCall] | None = None
    name: str | None = None

    def to_dict(self) -> dict:
        """Convert to API-compatible dict."""
        d: dict[str, Any] = {"role": self.role}
        if self.content is not None:
            d["content"] = self.content
        if self.tool_call_id is not None:
            d["tool_call_id"] = self.tool_call_id
        if self.name is not None:
            d["name"] = self.name
        if self.tool_calls:
            d["tool_calls"] = [
                {
                    "id": tc.id,
                    "type": "function",
                    "function": {"name": tc.name, "arguments": str(tc.arguments)},
                }
                for tc in self.tool_calls
            ]
        return d


class AIProvider(ABC):
    """Abstract base class for AI providers."""

    @property
    @abstractmethod
    def name(self) -> str:
        """Provider name (e.g., 'groq', 'openai')."""
        ...

    @property
    @abstractmethod
    def is_available(self) -> bool:
        """Whether the provider is configured and ready."""
        ...

    @abstractmethod
    async def complete(
        self,
        messages: list[Message],
        tools: list[dict] | None = None,
        temperature: float = 0.7,
        max_tokens: int = 4096,
    ) -> AIResponse:
        """Send a completion request and return the response."""
        ...

    @abstractmethod
    async def stream(
        self,
        messages: list[Message],
        tools: list[dict] | None = None,
        temperature: float = 0.7,
        max_tokens: int = 4096,
    ) -> AsyncIterator[str]:
        """Stream a completion response, yielding text chunks."""
        ...

    def supports_tool_use(self) -> bool:
        """Whether this provider supports function calling / tool use."""
        return True

    def supports_vision(self) -> bool:
        """Whether this provider supports multimodal image input."""
        return False

    async def complete_with_vision(
        self,
        image_base64: str,
        prompt: str,
        temperature: float = 0.7,
        max_tokens: int = 4096,
    ) -> AIResponse:
        """Send a vision completion request with an image.

        Providers that support multimodal input should override this.
        """
        raise NotImplementedError(
            f"Provider '{self.name}' does not support vision / image input."
        )

    async def health_check(self) -> ProviderStatus:
        """Check if the provider is healthy."""
        if not self.is_available:
            return ProviderStatus.UNAVAILABLE
        try:
            response = await self.complete(
                [Message(role="user", content="ping")],
                max_tokens=5,
            )
            return ProviderStatus.HEALTHY if response.content else ProviderStatus.DEGRADED
        except Exception:
            return ProviderStatus.UNAVAILABLE
