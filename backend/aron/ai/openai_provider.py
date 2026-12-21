"""
OpenAI provider implementation.

Fallback provider using the OpenAI Python SDK.
Supports function calling / tool use via the Chat Completions API.
"""

import json
import logging
from typing import AsyncIterator

from openai import AsyncOpenAI, APIError, RateLimitError

from aron.ai.base_provider import AIProvider, AIResponse, Message, ToolCall
from aron.config import get_settings

logger = logging.getLogger(__name__)


class OpenAIProvider(AIProvider):
    """OpenAI API provider — reliable fallback."""

    def __init__(self):
        settings = get_settings()
        self._api_key = settings.openai_api_key
        self._model = settings.openai_model
        self._client: AsyncOpenAI | None = None

    @property
    def name(self) -> str:
        return "openai"

    @property
    def is_available(self) -> bool:
        return bool(self._api_key)

    def _get_client(self) -> AsyncOpenAI:
        if self._client is None:
            self._client = AsyncOpenAI(api_key=self._api_key)
        return self._client

    def _convert_messages(self, messages: list[Message]) -> list[dict]:
        """Convert internal Message objects to OpenAI API format."""
        result = []
        for msg in messages:
            d = {"role": msg.role}
            if msg.content is not None:
                d["content"] = msg.content
            if msg.tool_call_id is not None:
                d["tool_call_id"] = msg.tool_call_id
            if msg.name is not None:
                d["name"] = msg.name
            if msg.tool_calls:
                d["tool_calls"] = [
                    {
                        "id": tc.id,
                        "type": "function",
                        "function": {
                            "name": tc.name,
                            "arguments": json.dumps(tc.arguments),
                        },
                    }
                    for tc in msg.tool_calls
                ]
            result.append(d)
        return result

    def _parse_tool_calls(self, raw_tool_calls) -> list[ToolCall]:
        """Parse tool calls from the OpenAI response."""
        calls = []
        if raw_tool_calls:
            for tc in raw_tool_calls:
                try:
                    args = json.loads(tc.function.arguments)
                except (json.JSONDecodeError, AttributeError):
                    args = {}
                calls.append(
                    ToolCall(
                        id=tc.id,
                        name=tc.function.name,
                        arguments=args,
                    )
                )
        return calls

    async def complete(
        self,
        messages: list[Message],
        tools: list[dict] | None = None,
        temperature: float = 0.7,
        max_tokens: int = 4096,
    ) -> AIResponse:
        """Send a completion request to OpenAI."""
        client = self._get_client()

        kwargs = {
            "model": self._model,
            "messages": self._convert_messages(messages),
            "temperature": temperature,
            "max_tokens": max_tokens,
        }
        if tools:
            kwargs["tools"] = tools
            kwargs["tool_choice"] = "auto"

        try:
            response = await client.chat.completions.create(**kwargs)
            choice = response.choices[0]
            message = choice.message

            return AIResponse(
                content=message.content,
                tool_calls=self._parse_tool_calls(message.tool_calls),
                model=response.model,
                provider=self.name,
                usage={
                    "prompt_tokens": response.usage.prompt_tokens if response.usage else 0,
                    "completion_tokens": response.usage.completion_tokens if response.usage else 0,
                    "total_tokens": response.usage.total_tokens if response.usage else 0,
                },
                finish_reason=choice.finish_reason or "",
            )

        except RateLimitError as e:
            logger.warning("OpenAI rate limit hit: %s", e)
            raise
        except APIError as e:
            logger.error("OpenAI API error: %s", e)
            raise

    async def stream(
        self,
        messages: list[Message],
        tools: list[dict] | None = None,
        temperature: float = 0.7,
        max_tokens: int = 4096,
    ) -> AsyncIterator[str]:
        """Stream a completion response from OpenAI."""
        client = self._get_client()

        kwargs = {
            "model": self._model,
            "messages": self._convert_messages(messages),
            "temperature": temperature,
            "max_tokens": max_tokens,
            "stream": True,
        }

        try:
            stream = await client.chat.completions.create(**kwargs)
            async for chunk in stream:
                if chunk.choices and chunk.choices[0].delta.content:
                    yield chunk.choices[0].delta.content

        except RateLimitError as e:
            logger.warning("OpenAI rate limit during stream: %s", e)
            raise
        except APIError as e:
            logger.error("OpenAI API error during stream: %s", e)
            raise
