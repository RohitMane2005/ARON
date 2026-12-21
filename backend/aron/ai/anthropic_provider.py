"""
Anthropic provider implementation.

Uses raw HTTP via httpx (no Anthropic SDK) against the Messages API.
Supports tool use and streaming via SSE.
"""

import json
import logging
from typing import Any, AsyncIterator

import httpx

from aron.ai.base_provider import AIProvider, AIResponse, Message, ToolCall
from aron.config import get_settings

logger = logging.getLogger(__name__)

_API_URL = "https://api.anthropic.com/v1/messages"
_ANTHROPIC_VERSION = "2023-06-01"


class AnthropicProvider(AIProvider):
    """Anthropic (Claude) provider — raw HTTP via httpx."""

    def __init__(self) -> None:
        settings = get_settings()
        self._api_key: str = getattr(settings, "anthropic_api_key", "")
        self._model: str = getattr(settings, "anthropic_model", "claude-sonnet-4-20250514")

    # ── AIProvider interface ────────────────────────────────────────────────

    @property
    def name(self) -> str:
        return "anthropic"

    @property
    def is_available(self) -> bool:
        return bool(self._api_key)

    def supports_vision(self) -> bool:
        return True

    # ── Message conversion ──────────────────────────────────────────────────

    @staticmethod
    def _convert_messages(
        messages: list[Message],
    ) -> tuple[str | None, list[dict[str, Any]]]:
        """Convert internal Messages to Anthropic format.

        Returns (system_prompt, messages_list).  Anthropic requires the
        system prompt as a top-level ``system`` parameter, not as a message
        with ``role: "system"``.
        """
        system: str | None = None
        converted: list[dict[str, Any]] = []

        for msg in messages:
            if msg.role == "system":
                # Concatenate multiple system messages (rare but possible).
                system = msg.content if system is None else f"{system}\n\n{msg.content}"
                continue

            role = "assistant" if msg.role == "assistant" else "user"

            # Tool-result messages → user message with tool_result content block
            if msg.role == "tool":
                converted.append({
                    "role": "user",
                    "content": [
                        {
                            "type": "tool_result",
                            "tool_use_id": msg.tool_call_id,
                            "content": msg.content or "",
                        }
                    ],
                })
                continue

            # Assistant message that contains tool calls
            if role == "assistant" and msg.tool_calls:
                content_blocks: list[dict[str, Any]] = []
                if msg.content:
                    content_blocks.append({"type": "text", "text": msg.content})
                for tc in msg.tool_calls:
                    content_blocks.append({
                        "type": "tool_use",
                        "id": tc.id,
                        "name": tc.name,
                        "input": tc.arguments,
                    })
                converted.append({"role": "assistant", "content": content_blocks})
                continue

            # Normal text message
            converted.append({"role": role, "content": msg.content or ""})

        return system, converted

    # ── Tool schema conversion ──────────────────────────────────────────────

    @staticmethod
    def _convert_tools(tools: list[dict] | None) -> list[dict[str, Any]] | None:
        """Convert OpenAI-style tool definitions to Anthropic format.

        OpenAI format::

            {"type": "function", "function": {"name": ..., "description": ..., "parameters": ...}}

        Anthropic format::

            {"name": ..., "description": ..., "input_schema": ...}
        """
        if not tools:
            return None
        converted: list[dict[str, Any]] = []
        for tool in tools:
            fn = tool.get("function", tool)
            converted.append({
                "name": fn["name"],
                "description": fn.get("description", ""),
                "input_schema": fn.get("parameters", {"type": "object", "properties": {}}),
            })
        return converted

    # ── Response parsing ────────────────────────────────────────────────────

    @staticmethod
    def _parse_tool_calls(content_blocks: list[dict]) -> list[ToolCall]:
        """Extract ToolCall objects from Anthropic content blocks."""
        calls: list[ToolCall] = []
        for block in content_blocks:
            if block.get("type") == "tool_use":
                args = block.get("input", {})
                if isinstance(args, str):
                    try:
                        args = json.loads(args)
                    except json.JSONDecodeError:
                        args = {}
                calls.append(
                    ToolCall(
                        id=block["id"],
                        name=block["name"],
                        arguments=args,
                    )
                )
        return calls

    # ── Headers ─────────────────────────────────────────────────────────────

    def _headers(self) -> dict[str, str]:
        return {
            "x-api-key": self._api_key,
            "anthropic-version": _ANTHROPIC_VERSION,
            "content-type": "application/json",
        }

    # ── Complete ────────────────────────────────────────────────────────────

    async def complete(
        self,
        messages: list[Message],
        tools: list[dict] | None = None,
        temperature: float = 0.7,
        max_tokens: int = 4096,
    ) -> AIResponse:
        """Send a completion request to Anthropic Messages API."""
        system_prompt, api_messages = self._convert_messages(messages)

        body: dict[str, Any] = {
            "model": self._model,
            "messages": api_messages,
            "temperature": temperature,
            "max_tokens": max_tokens,
        }
        if system_prompt:
            body["system"] = system_prompt

        anthropic_tools = self._convert_tools(tools)
        if anthropic_tools:
            body["tools"] = anthropic_tools

        try:
            async with httpx.AsyncClient(timeout=120.0) as client:
                resp = await client.post(
                    _API_URL,
                    headers=self._headers(),
                    json=body,
                )
                resp.raise_for_status()
                data = resp.json()

            # Extract text content and tool calls from content blocks
            content_blocks: list[dict] = data.get("content", [])
            text_parts: list[str] = []
            for block in content_blocks:
                if block.get("type") == "text":
                    text_parts.append(block.get("text", ""))

            tool_calls = self._parse_tool_calls(content_blocks)

            usage_data = data.get("usage", {})

            return AIResponse(
                content="\n".join(text_parts) if text_parts else None,
                tool_calls=tool_calls,
                model=data.get("model", self._model),
                provider=self.name,
                usage={
                    "prompt_tokens": usage_data.get("input_tokens", 0),
                    "completion_tokens": usage_data.get("output_tokens", 0),
                    "total_tokens": (
                        usage_data.get("input_tokens", 0)
                        + usage_data.get("output_tokens", 0)
                    ),
                },
                finish_reason=data.get("stop_reason", ""),
            )

        except httpx.HTTPStatusError as e:
            logger.error("Anthropic API HTTP error %s: %s", e.response.status_code, e.response.text)
            raise
        except httpx.RequestError as e:
            logger.error("Anthropic request error: %s", e)
            raise

    # ── Stream ──────────────────────────────────────────────────────────────

    async def stream(
        self,
        messages: list[Message],
        tools: list[dict] | None = None,
        temperature: float = 0.7,
        max_tokens: int = 4096,
    ) -> AsyncIterator[str]:
        """Stream a completion response from Anthropic using SSE."""
        system_prompt, api_messages = self._convert_messages(messages)

        body: dict[str, Any] = {
            "model": self._model,
            "messages": api_messages,
            "temperature": temperature,
            "max_tokens": max_tokens,
            "stream": True,
        }
        if system_prompt:
            body["system"] = system_prompt

        anthropic_tools = self._convert_tools(tools)
        if anthropic_tools:
            body["tools"] = anthropic_tools

        try:
            async with httpx.AsyncClient(timeout=120.0) as client:
                async with client.stream(
                    "POST",
                    _API_URL,
                    headers=self._headers(),
                    json=body,
                ) as resp:
                    resp.raise_for_status()
                    async for line in resp.aiter_lines():
                        if not line or not line.startswith("data: "):
                            continue
                        payload = line[len("data: "):]
                        if payload.strip() == "[DONE]":
                            break
                        try:
                            event = json.loads(payload)
                        except json.JSONDecodeError:
                            continue

                        event_type = event.get("type", "")

                        # Text deltas arrive in content_block_delta events
                        if event_type == "content_block_delta":
                            delta = event.get("delta", {})
                            if delta.get("type") == "text_delta":
                                text = delta.get("text", "")
                                if text:
                                    yield text

        except httpx.HTTPStatusError as e:
            logger.error(
                "Anthropic stream HTTP error %s: %s",
                e.response.status_code,
                e.response.text,
            )
            raise
        except httpx.RequestError as e:
            logger.error("Anthropic stream request error: %s", e)
            raise
