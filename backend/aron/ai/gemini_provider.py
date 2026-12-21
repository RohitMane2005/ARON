"""
Gemini provider implementation.

Uses raw HTTP via httpx (no Google SDK) against the Generative Language API.
Supports tool use (function calling) and streaming via SSE.
"""

import json
import logging
import uuid
from typing import Any, AsyncIterator

import httpx

from aron.ai.base_provider import AIProvider, AIResponse, Message, ToolCall
from aron.config import get_settings

logger = logging.getLogger(__name__)

_API_BASE = "https://generativelanguage.googleapis.com/v1beta"


class GeminiProvider(AIProvider):
    """Google Gemini provider — raw HTTP via httpx."""

    def __init__(self) -> None:
        settings = get_settings()
        self._api_key: str = getattr(settings, "gemini_api_key", "")
        self._model: str = getattr(settings, "gemini_model", "gemini-2.0-flash")

    # ── AIProvider interface ────────────────────────────────────────────────

    @property
    def name(self) -> str:
        return "gemini"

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
        """Convert internal Messages to Gemini ``contents`` format.

        Returns ``(system_instruction_text, contents_list)``.

        Gemini uses ``user`` / ``model`` roles (not ``assistant``).
        System instructions are a separate top-level field.
        """
        system: str | None = None
        contents: list[dict[str, Any]] = []

        for msg in messages:
            if msg.role == "system":
                system = msg.content if system is None else f"{system}\n\n{msg.content}"
                continue

            # Map roles
            if msg.role in ("assistant",):
                role = "model"
            elif msg.role == "tool":
                # Tool results go as a user turn with functionResponse parts
                contents.append({
                    "role": "user",
                    "parts": [
                        {
                            "functionResponse": {
                                "name": msg.name or "",
                                "response": {
                                    "content": msg.content or "",
                                },
                            }
                        }
                    ],
                })
                continue
            else:
                role = "user"

            parts: list[dict[str, Any]] = []

            # Assistant messages with tool calls → functionCall parts
            if msg.tool_calls:
                if msg.content:
                    parts.append({"text": msg.content})
                for tc in msg.tool_calls:
                    parts.append({
                        "functionCall": {
                            "name": tc.name,
                            "args": tc.arguments,
                        }
                    })
            else:
                parts.append({"text": msg.content or ""})

            contents.append({"role": role, "parts": parts})

        return system, contents

    # ── Tool schema conversion ──────────────────────────────────────────────

    @staticmethod
    def _convert_tools(tools: list[dict] | None) -> list[dict[str, Any]] | None:
        """Convert OpenAI-style tool definitions to Gemini format.

        OpenAI format::

            {"type": "function", "function": {"name": ..., "description": ..., "parameters": ...}}

        Gemini format::

            {"function_declarations": [{"name": ..., "description": ..., "parameters": ...}]}
        """
        if not tools:
            return None
        declarations: list[dict[str, Any]] = []
        for tool in tools:
            fn = tool.get("function", tool)
            decl: dict[str, Any] = {
                "name": fn["name"],
                "description": fn.get("description", ""),
            }
            params = fn.get("parameters")
            if params:
                decl["parameters"] = params
            declarations.append(decl)
        return [{"function_declarations": declarations}]

    # ── Response parsing ────────────────────────────────────────────────────

    @staticmethod
    def _parse_tool_calls(parts: list[dict]) -> list[ToolCall]:
        """Extract ToolCall objects from Gemini response parts."""
        calls: list[ToolCall] = []
        for part in parts:
            fc = part.get("functionCall")
            if fc:
                args = fc.get("args", {})
                if isinstance(args, str):
                    try:
                        args = json.loads(args)
                    except json.JSONDecodeError:
                        args = {}
                calls.append(
                    ToolCall(
                        id=f"call_{uuid.uuid4().hex[:24]}",
                        name=fc["name"],
                        arguments=args,
                    )
                )
        return calls

    # ── URLs ────────────────────────────────────────────────────────────────

    def _generate_url(self) -> str:
        return (
            f"{_API_BASE}/models/{self._model}:generateContent"
            f"?key={self._api_key}"
        )

    def _stream_url(self) -> str:
        return (
            f"{_API_BASE}/models/{self._model}:streamGenerateContent"
            f"?alt=sse&key={self._api_key}"
        )

    # ── Complete ────────────────────────────────────────────────────────────

    async def complete(
        self,
        messages: list[Message],
        tools: list[dict] | None = None,
        temperature: float = 0.7,
        max_tokens: int = 4096,
    ) -> AIResponse:
        """Send a completion request to Gemini generateContent."""
        system_text, contents = self._convert_messages(messages)

        body: dict[str, Any] = {
            "contents": contents,
            "generationConfig": {
                "temperature": temperature,
                "maxOutputTokens": max_tokens,
            },
        }
        if system_text:
            body["system_instruction"] = {
                "parts": [{"text": system_text}]
            }

        gemini_tools = self._convert_tools(tools)
        if gemini_tools:
            body["tools"] = gemini_tools

        try:
            async with httpx.AsyncClient(timeout=120.0) as client:
                resp = await client.post(
                    self._generate_url(),
                    headers={"content-type": "application/json"},
                    json=body,
                )
                resp.raise_for_status()
                data = resp.json()

            # Gemini response: candidates[0].content.parts
            candidates = data.get("candidates", [])
            if not candidates:
                return AIResponse(
                    content=None,
                    model=self._model,
                    provider=self.name,
                    finish_reason="error",
                )

            candidate = candidates[0]
            parts: list[dict] = candidate.get("content", {}).get("parts", [])

            text_parts: list[str] = []
            for part in parts:
                if "text" in part:
                    text_parts.append(part["text"])

            tool_calls = self._parse_tool_calls(parts)

            usage_meta = data.get("usageMetadata", {})

            return AIResponse(
                content="\n".join(text_parts) if text_parts else None,
                tool_calls=tool_calls,
                model=self._model,
                provider=self.name,
                usage={
                    "prompt_tokens": usage_meta.get("promptTokenCount", 0),
                    "completion_tokens": usage_meta.get("candidatesTokenCount", 0),
                    "total_tokens": usage_meta.get("totalTokenCount", 0),
                },
                finish_reason=candidate.get("finishReason", ""),
            )

        except httpx.HTTPStatusError as e:
            logger.error("Gemini API HTTP error %s: %s", e.response.status_code, e.response.text)
            raise
        except httpx.RequestError as e:
            logger.error("Gemini request error: %s", e)
            raise

    # ── Stream ──────────────────────────────────────────────────────────────

    async def stream(
        self,
        messages: list[Message],
        tools: list[dict] | None = None,
        temperature: float = 0.7,
        max_tokens: int = 4096,
    ) -> AsyncIterator[str]:
        """Stream a completion response from Gemini using SSE."""
        system_text, contents = self._convert_messages(messages)

        body: dict[str, Any] = {
            "contents": contents,
            "generationConfig": {
                "temperature": temperature,
                "maxOutputTokens": max_tokens,
            },
        }
        if system_text:
            body["system_instruction"] = {
                "parts": [{"text": system_text}]
            }

        gemini_tools = self._convert_tools(tools)
        if gemini_tools:
            body["tools"] = gemini_tools

        try:
            async with httpx.AsyncClient(timeout=120.0) as client:
                async with client.stream(
                    "POST",
                    self._stream_url(),
                    headers={"content-type": "application/json"},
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

                        # Each SSE chunk is a generateContent response
                        candidates = event.get("candidates", [])
                        if not candidates:
                            continue
                        parts = candidates[0].get("content", {}).get("parts", [])
                        for part in parts:
                            text = part.get("text", "")
                            if text:
                                yield text

        except httpx.HTTPStatusError as e:
            logger.error(
                "Gemini stream HTTP error %s: %s",
                e.response.status_code,
                e.response.text,
            )
            raise
        except httpx.RequestError as e:
            logger.error("Gemini stream request error: %s", e)
            raise
