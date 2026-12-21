
"""
Ollama AI provider implementation.

Uses httpx.AsyncClient to communicate with Ollama's OpenAI-compatible
``/v1/chat/completions`` endpoint for chat, and native ``/api/*``
endpoints for model management.

Designed for local inference — Ollama must be running on the host
(default: http://localhost:11434).
"""

import json
import logging
from typing import Any, AsyncIterator

import httpx

from aron.ai.base_provider import AIProvider, AIResponse, Message, ToolCall
from aron.config import get_settings

logger = logging.getLogger(__name__)

_DEFAULT_BASE_URL = "http://localhost:11434"
_DEFAULT_MODEL = "llama3.1:8b"
_CONNECT_TIMEOUT = 5.0
_READ_TIMEOUT = 120.0  # local inference can be slow


class OllamaProvider(AIProvider):
    """Ollama provider — local LLM inference via the Ollama server."""

    def __init__(self) -> None:
        settings = get_settings()
        self._base_url: str = getattr(settings, "ollama_base_url", _DEFAULT_BASE_URL)
        self._model: str = getattr(settings, "ollama_model", _DEFAULT_MODEL)
        self._vision_model: str = getattr(
            settings, "ollama_vision_model", "llava:latest"
        )
        self._client: httpx.AsyncClient | None = None

    # ── AIProvider interface ────────────────────────────────────────────

    @property
    def name(self) -> str:
        return "ollama"

    @property
    def is_available(self) -> bool:
        """True when the Ollama server is reachable (non-blocking best-effort)."""
        try:
            with httpx.Client(timeout=2.0) as c:
                r = c.get(f"{self._base_url}/api/tags")
                return r.status_code == 200
        except (httpx.ConnectError, httpx.TimeoutException, OSError):
            return False

    # ── HTTP client ─────────────────────────────────────────────────────

    def _get_client(self) -> httpx.AsyncClient:
        if self._client is None or self._client.is_closed:
            self._client = httpx.AsyncClient(
                base_url=self._base_url,
                timeout=httpx.Timeout(
                    connect=_CONNECT_TIMEOUT, read=_READ_TIMEOUT, write=10.0, pool=10.0
                ),
            )
        return self._client

    # ── Message / tool-call helpers ─────────────────────────────────────

    def _convert_messages(self, messages: list[Message]) -> list[dict]:
        """Convert internal Message objects to OpenAI-compatible dicts."""
        result: list[dict[str, Any]] = []
        for msg in messages:
            d: dict[str, Any] = {"role": msg.role}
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

    @staticmethod
    def _parse_tool_calls(raw_tool_calls: list[dict] | None) -> list[ToolCall]:
        """Parse tool calls from the OpenAI-compatible response."""
        calls: list[ToolCall] = []
        if not raw_tool_calls:
            return calls
        for tc in raw_tool_calls:
            try:
                func = tc.get("function", tc)
                raw_args = func.get("arguments", "{}")
                args = json.loads(raw_args) if isinstance(raw_args, str) else raw_args
            except (json.JSONDecodeError, AttributeError):
                args = {}
            calls.append(
                ToolCall(
                    id=tc.get("id", ""),
                    name=func.get("name", ""),
                    arguments=args,
                )
            )
        return calls

    # ── Completions ─────────────────────────────────────────────────────

    async def complete(
        self,
        messages: list[Message],
        tools: list[dict] | None = None,
        temperature: float = 0.7,
        max_tokens: int = 4096,
    ) -> AIResponse:
        """Send a chat completion request to Ollama (non-streaming)."""
        client = self._get_client()

        payload: dict[str, Any] = {
            "model": self._model,
            "messages": self._convert_messages(messages),
            "temperature": temperature,
            "max_tokens": max_tokens,
            "stream": False,
        }
        if tools:
            payload["tools"] = tools
            payload["tool_choice"] = "auto"

        try:
            resp = await client.post("/v1/chat/completions", json=payload)
            resp.raise_for_status()
            data = resp.json()

            choice = data["choices"][0]
            message = choice["message"]
            usage = data.get("usage", {})

            return AIResponse(
                content=message.get("content"),
                tool_calls=self._parse_tool_calls(message.get("tool_calls")),
                model=data.get("model", self._model),
                provider=self.name,
                usage={
                    "prompt_tokens": usage.get("prompt_tokens", 0),
                    "completion_tokens": usage.get("completion_tokens", 0),
                    "total_tokens": usage.get("total_tokens", 0),
                },
                finish_reason=choice.get("finish_reason", ""),
            )

        except httpx.ConnectError:
            logger.error(
                "Cannot connect to Ollama at %s — is it running?", self._base_url
            )
            raise
        except httpx.TimeoutException:
            logger.error("Ollama request timed out (model=%s)", self._model)
            raise
        except httpx.HTTPStatusError as e:
            logger.error("Ollama API error %s: %s", e.response.status_code, e.response.text)
            raise

    async def stream(
        self,
        messages: list[Message],
        tools: list[dict] | None = None,
        temperature: float = 0.7,
        max_tokens: int = 4096,
    ) -> AsyncIterator[str]:
        """Stream a completion response from Ollama, yielding text chunks."""
        client = self._get_client()

        payload: dict[str, Any] = {
            "model": self._model,
            "messages": self._convert_messages(messages),
            "temperature": temperature,
            "max_tokens": max_tokens,
            "stream": True,
        }
        # Streaming + tools is not reliably supported — omit tools for streams.

        try:
            async with client.stream(
                "POST", "/v1/chat/completions", json=payload
            ) as resp:
                resp.raise_for_status()
                async for line in resp.aiter_lines():
                    if not line or not line.startswith("data: "):
                        continue
                    data_str = line[len("data: "):]
                    if data_str.strip() == "[DONE]":
                        break
                    try:
                        chunk = json.loads(data_str)
                        delta = chunk["choices"][0].get("delta", {})
                        content = delta.get("content")
                        if content:
                            yield content
                    except (json.JSONDecodeError, KeyError, IndexError):
                        continue

        except httpx.ConnectError:
            logger.error(
                "Cannot connect to Ollama at %s — is it running?", self._base_url
            )
            raise
        except httpx.TimeoutException:
            logger.error("Ollama stream timed out (model=%s)", self._model)
            raise
        except httpx.HTTPStatusError as e:
            logger.error("Ollama stream error %s: %s", e.response.status_code, e.response.text)
            raise

    # ── Vision ──────────────────────────────────────────────────────────

    def supports_tool_use(self) -> bool:
        return True

    def supports_vision(self) -> bool:
        return True

    async def complete_with_vision(
        self,
        image_base64: str,
        prompt: str,
        temperature: float = 0.7,
        max_tokens: int = 4096,
    ) -> AIResponse:
        """Send an image + text prompt to a vision-capable Ollama model."""
        client = self._get_client()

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
            resp = await client.post(
                "/v1/chat/completions",
                json={
                    "model": self._vision_model,
                    "messages": messages,
                    "temperature": temperature,
                    "max_tokens": max_tokens,
                    "stream": False,
                },
            )
            resp.raise_for_status()
            data = resp.json()

            choice = data["choices"][0]
            usage = data.get("usage", {})

            return AIResponse(
                content=choice["message"].get("content"),
                tool_calls=[],
                model=data.get("model", self._vision_model),
                provider=self.name,
                usage={
                    "prompt_tokens": usage.get("prompt_tokens", 0),
                    "completion_tokens": usage.get("completion_tokens", 0),
                    "total_tokens": usage.get("total_tokens", 0),
                },
                finish_reason=choice.get("finish_reason", ""),
            )

        except httpx.ConnectError:
            logger.error(
                "Cannot connect to Ollama at %s for vision — is it running?",
                self._base_url,
            )
            raise
        except httpx.TimeoutException:
            logger.error(
                "Ollama vision request timed out (model=%s)", self._vision_model
            )
            raise
        except httpx.HTTPStatusError as e:
            logger.error(
                "Ollama vision API error %s: %s",
                e.response.status_code,
                e.response.text,
            )
            raise

    # ── Ollama-specific management endpoints ────────────────────────────

    async def health(self) -> bool:
        """Return True if the Ollama server is reachable."""
        try:
            client = self._get_client()
            resp = await client.get("/api/tags")
            return resp.status_code == 200
        except (httpx.ConnectError, httpx.TimeoutException, OSError):
            return False

    async def list_models(self) -> list[dict[str, Any]]:
        """Discover locally-available models via ``GET /api/tags``.

        Returns a list of model info dicts, e.g.::

            [{"name": "llama3.1:8b", "size": 4661224676, ...}, ...]
        """
        try:
            client = self._get_client()
            resp = await client.get("/api/tags")
            resp.raise_for_status()
            data = resp.json()
            return data.get("models", [])
        except (httpx.ConnectError, httpx.TimeoutException) as exc:
            logger.warning("Could not list Ollama models: %s", exc)
            return []
        except httpx.HTTPStatusError as e:
            logger.error(
                "Ollama /api/tags returned %s: %s",
                e.response.status_code,
                e.response.text,
            )
            return []

    async def pull_model(self, model_name: str) -> AsyncIterator[dict[str, Any]]:
        """Pull (download) a model via ``POST /api/pull``.

        Yields progress dicts as they stream from Ollama, e.g.::

            {"status": "pulling manifest"}
            {"status": "downloading ...", "completed": 1234, "total": 56789}
            {"status": "success"}
        """
        client = self._get_client()
        try:
            async with client.stream(
                "POST",
                "/api/pull",
                json={"name": model_name, "stream": True},
                timeout=httpx.Timeout(connect=5.0, read=600.0, write=10.0, pool=10.0),
            ) as resp:
                resp.raise_for_status()
                async for line in resp.aiter_lines():
                    if not line:
                        continue
                    try:
                        yield json.loads(line)
                    except json.JSONDecodeError:
                        continue
        except httpx.ConnectError:
            logger.error("Cannot connect to Ollama to pull model '%s'", model_name)
            raise
        except httpx.HTTPStatusError as e:
            logger.error(
                "Ollama pull error %s: %s", e.response.status_code, e.response.text
            )
            raise
