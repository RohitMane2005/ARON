"""
Groq AI provider implementation.

Uses the Groq Python SDK for fast inference with Llama models.
Supports function calling / tool use.
"""

import json
import logging
from typing import AsyncIterator

from groq import AsyncGroq, APIError, RateLimitError

from aron.ai.base_provider import AIProvider, AIResponse, Message, ToolCall
from aron.config import get_settings

logger = logging.getLogger(__name__)


class GroqProvider(AIProvider):
    """Groq API provider — primary provider for fast inference."""

    def __init__(self):
        settings = get_settings()
        self._api_key = settings.groq_api_key
        self._model = settings.groq_model
        self._client: AsyncGroq | None = None

    @property
    def name(self) -> str:
        return "groq"

    @property
    def is_available(self) -> bool:
        return bool(self._api_key)

    def _get_client(self) -> AsyncGroq:
        if self._client is None:
            self._client = AsyncGroq(api_key=self._api_key)
        return self._client

    def _convert_messages(self, messages: list[Message]) -> list[dict]:
        """Convert internal Message objects to Groq API format."""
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
        """Parse tool calls from the Groq response."""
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
        """Send a completion request to Groq."""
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

        except APIError as e:
            # Handle model not found (404) -> auto-fallback to available model
            if e.status_code == 404 or "model_not_found" in str(e) or "does not exist" in str(e):
                logger.warning("Groq model '%s' not found, searching for available alternative...", self._model)
                try:
                    models_list = await client.models.list()
                    available_ids = [m.id for m in models_list.data if not m.id.startswith("whisper")]
                    # Prioritized candidates
                    candidates = ["openai/gpt-oss-120b", "openai/gpt-oss-20b", "qwen/qwen3.6-27b", "llama-3.3-70b-versatile", "llama-3.1-8b-instant"]
                    chosen = next((c for c in candidates if c in available_ids), available_ids[0] if available_ids else None)
                    if chosen and chosen != self._model:
                        logger.info("Auto-switching Groq model from '%s' to '%s'", self._model, chosen)
                        self._model = chosen
                        kwargs["model"] = chosen
                        response = await client.chat.completions.create(**kwargs)
                        choice = response.choices[0]
                        return AIResponse(
                            content=choice.message.content,
                            tool_calls=self._parse_tool_calls(choice.message.tool_calls),
                            model=response.model,
                            provider=self.name,
                            usage={
                                "prompt_tokens": response.usage.prompt_tokens if response.usage else 0,
                                "completion_tokens": response.usage.completion_tokens if response.usage else 0,
                                "total_tokens": response.usage.total_tokens if response.usage else 0,
                            },
                            finish_reason=choice.finish_reason or "",
                        )
                except Exception as fallback_err:
                    logger.error("Auto model fallback failed: %s", fallback_err)

            # Handle "tool_use_failed" — model generated malformed function call
            # Retry without tools to get a text response instead of crashing
            if e.status_code == 400 and "tool_use_failed" in str(e):
                logger.warning(
                    "Groq model produced malformed tool call, retrying without tools: %s", e
                )
                retry_kwargs = {
                    "model": self._model,
                    "messages": self._convert_messages(messages),
                    "temperature": temperature,
                    "max_tokens": max_tokens,
                }
                response = await client.chat.completions.create(**retry_kwargs)
                choice = response.choices[0]
                return AIResponse(
                    content=choice.message.content,
                    tool_calls=[],
                    model=response.model,
                    provider=self.name,
                    usage={
                        "prompt_tokens": response.usage.prompt_tokens if response.usage else 0,
                        "completion_tokens": response.usage.completion_tokens if response.usage else 0,
                        "total_tokens": response.usage.total_tokens if response.usage else 0,
                    },
                    finish_reason=choice.finish_reason or "",
                )
            logger.error("Groq API error: %s", e)
            raise
        except RateLimitError as e:
            logger.warning("Groq rate limit hit: %s", e)
            raise

    async def stream(
        self,
        messages: list[Message],
        tools: list[dict] | None = None,
        temperature: float = 0.7,
        max_tokens: int = 4096,
    ) -> AsyncIterator[str]:
        """Stream a completion response from Groq."""
        client = self._get_client()

        kwargs = {
            "model": self._model,
            "messages": self._convert_messages(messages),
            "temperature": temperature,
            "max_tokens": max_tokens,
            "stream": True,
        }
        # Note: streaming with tools is complex; disable tools during streaming
        # and fall back to non-streaming for tool-use calls.

        try:
            stream = await client.chat.completions.create(**kwargs)
            async for chunk in stream:
                if chunk.choices and chunk.choices[0].delta.content:
                    yield chunk.choices[0].delta.content

        except RateLimitError as e:
            logger.warning("Groq rate limit during stream: %s", e)
            raise
        except APIError as e:
            logger.error("Groq API error during stream: %s", e)
            raise

    # ── Vision ──────────────────────────────────────────────────────────

    def supports_vision(self) -> bool:
        return True

    async def complete_with_vision(
        self,
        image_base64: str,
        prompt: str,
        temperature: float = 0.7,
        max_tokens: int = 4096,
    ) -> "AIResponse":
        """Send a multimodal completion with an image to Groq."""
        from aron.ai.base_provider import AIResponse

        client = self._get_client()
        settings = get_settings()
        vision_model = settings.groq_vision_model

        messages = [
            {
                "role": "user",
                "content": [
                    {
                        "type": "image_url",
                        "image_url": {
                            "url": f"data:image/jpeg;base64,{image_base64}",
                        },
                    },
                    {
                        "type": "text",
                        "text": prompt,
                    },
                ],
            },
        ]

        try:
            response = await client.chat.completions.create(
                model=vision_model,
                messages=messages,
                temperature=temperature,
                max_tokens=max_tokens,
            )
            choice = response.choices[0]
            return AIResponse(
                content=choice.message.content,
                tool_calls=[],
                model=response.model,
                provider=self.name,
                usage={
                    "prompt_tokens": response.usage.prompt_tokens if response.usage else 0,
                    "completion_tokens": response.usage.completion_tokens if response.usage else 0,
                    "total_tokens": response.usage.total_tokens if response.usage else 0,
                },
                finish_reason=choice.finish_reason or "",
            )
        except APIError as e:
            # Auto-discover a vision-capable model if the configured one isn't available
            if e.status_code == 404 or "model_not_found" in str(e):
                logger.warning(
                    "Vision model '%s' not found, searching for alternative...",
                    vision_model,
                )
                try:
                    models_list = await client.models.list()
                    available_ids = [m.id for m in models_list.data]
                    # Prefer known vision-capable models
                    vision_candidates = [
                        "qwen/qwen3.6-27b",
                        "qwen/qwen3.8-27b",
                        "meta-llama/llama-4-scout-17b-16e-instruct",
                    ]
                    chosen = next(
                        (c for c in vision_candidates if c in available_ids),
                        None,
                    )
                    if chosen and chosen != vision_model:
                        logger.info(
                            "Auto-switching vision model from '%s' to '%s'",
                            vision_model,
                            chosen,
                        )
                        response = await client.chat.completions.create(
                            model=chosen,
                            messages=messages,
                            temperature=temperature,
                            max_tokens=max_tokens,
                        )
                        choice = response.choices[0]
                        return AIResponse(
                            content=choice.message.content,
                            tool_calls=[],
                            model=response.model,
                            provider=self.name,
                            usage={
                                "prompt_tokens": response.usage.prompt_tokens if response.usage else 0,
                                "completion_tokens": response.usage.completion_tokens if response.usage else 0,
                                "total_tokens": response.usage.total_tokens if response.usage else 0,
                            },
                            finish_reason=choice.finish_reason or "",
                        )
                except Exception as fb_err:
                    logger.error("Vision model fallback failed: %s", fb_err)

            logger.error("Groq vision API error: %s", e)
            raise

