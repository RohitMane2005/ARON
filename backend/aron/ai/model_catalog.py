"""
Model Catalog — Central registry of known AI models with metadata.

Tracks model capabilities, costs, and hardware requirements.
Supports dynamic registration from running inference engines.
"""

import logging
from dataclasses import dataclass, field
from typing import Any

logger = logging.getLogger(__name__)


@dataclass
class ModelInfo:
    """Metadata for a single AI model."""
    id: str                          # Unique identifier (e.g., "llama3.1:8b", "gpt-4o")
    name: str                        # Human-readable name
    provider: str                    # Provider name ("ollama", "groq", "openai", etc.)
    parameter_count: str = ""        # e.g., "8B", "70B", "unknown"
    context_length: int = 4096       # Max context window in tokens
    supports_tools: bool = True      # Function calling / tool use
    supports_vision: bool = False    # Multimodal image input
    supports_streaming: bool = True  # Streaming responses
    vram_required_gb: float = 0.0    # Estimated VRAM for local models
    cost_per_1k_input: float = 0.0   # USD per 1K input tokens (0 = free/local)
    cost_per_1k_output: float = 0.0  # USD per 1K output tokens
    speed_tier: str = "medium"       # "fast", "medium", "slow"
    capabilities: list[str] = field(default_factory=list)  # ["chat", "code", "reasoning", ...]
    is_local: bool = False           # True if runs locally (Ollama, llama.cpp)
    source: str = "builtin"          # "builtin", "discovered", "user"


# ── Built-in Model Catalog ──────────────────────────────────────────────────

BUILTIN_MODELS: dict[str, ModelInfo] = {
    # ── Ollama (local) ──────────────────────────────────────────────────
    "llama3.1:8b": ModelInfo(
        id="llama3.1:8b", name="Llama 3.1 8B", provider="ollama",
        parameter_count="8B", context_length=131072,
        supports_tools=True, supports_vision=False,
        vram_required_gb=5.0, speed_tier="fast",
        capabilities=["chat", "code", "reasoning"],
        is_local=True,
    ),
    "llama3.1:70b": ModelInfo(
        id="llama3.1:70b", name="Llama 3.1 70B", provider="ollama",
        parameter_count="70B", context_length=131072,
        supports_tools=True, supports_vision=False,
        vram_required_gb=42.0, speed_tier="slow",
        capabilities=["chat", "code", "reasoning", "analysis"],
        is_local=True,
    ),
    "qwen2.5-coder:7b": ModelInfo(
        id="qwen2.5-coder:7b", name="Qwen 2.5 Coder 7B", provider="ollama",
        parameter_count="7B", context_length=32768,
        supports_tools=True, supports_vision=False,
        vram_required_gb=4.5, speed_tier="fast",
        capabilities=["code", "chat"],
        is_local=True,
    ),
    "qwen2.5-coder:14b": ModelInfo(
        id="qwen2.5-coder:14b", name="Qwen 2.5 Coder 14B", provider="ollama",
        parameter_count="14B", context_length=32768,
        supports_tools=True, supports_vision=False,
        vram_required_gb=9.0, speed_tier="medium",
        capabilities=["code", "chat", "reasoning"],
        is_local=True,
    ),
    "deepseek-coder-v2:16b": ModelInfo(
        id="deepseek-coder-v2:16b", name="DeepSeek Coder V2", provider="ollama",
        parameter_count="16B", context_length=65536,
        supports_tools=True, supports_vision=False,
        vram_required_gb=10.0, speed_tier="medium",
        capabilities=["code", "reasoning"],
        is_local=True,
    ),
    "phi3:mini": ModelInfo(
        id="phi3:mini", name="Phi-3 Mini", provider="ollama",
        parameter_count="3.8B", context_length=4096,
        supports_tools=True, supports_vision=False,
        vram_required_gb=2.5, speed_tier="fast",
        capabilities=["chat", "code", "fast-response"],
        is_local=True,
    ),
    "llava:7b": ModelInfo(
        id="llava:7b", name="LLaVA 7B", provider="ollama",
        parameter_count="7B", context_length=4096,
        supports_tools=False, supports_vision=True,
        vram_required_gb=5.0, speed_tier="medium",
        capabilities=["vision", "chat"],
        is_local=True,
    ),

    # ── Groq (cloud — fast inference) ───────────────────────────────────
    "llama-3.3-70b-versatile": ModelInfo(
        id="llama-3.3-70b-versatile", name="Llama 3.3 70B Versatile", provider="groq",
        parameter_count="70B", context_length=131072,
        supports_tools=True, supports_vision=False,
        cost_per_1k_input=0.00059, cost_per_1k_output=0.00079,
        speed_tier="fast",
        capabilities=["chat", "code", "reasoning", "analysis"],
    ),
    "llama-3.1-8b-instant": ModelInfo(
        id="llama-3.1-8b-instant", name="Llama 3.1 8B Instant", provider="groq",
        parameter_count="8B", context_length=131072,
        supports_tools=True, supports_vision=False,
        cost_per_1k_input=0.00005, cost_per_1k_output=0.00008,
        speed_tier="fast",
        capabilities=["chat", "code", "fast-response"],
    ),

    # ── OpenAI (cloud) ──────────────────────────────────────────────────
    "gpt-4o": ModelInfo(
        id="gpt-4o", name="GPT-4o", provider="openai",
        parameter_count="unknown", context_length=128000,
        supports_tools=True, supports_vision=True,
        cost_per_1k_input=0.0025, cost_per_1k_output=0.01,
        speed_tier="medium",
        capabilities=["chat", "code", "reasoning", "analysis", "vision"],
    ),
    "gpt-4o-mini": ModelInfo(
        id="gpt-4o-mini", name="GPT-4o Mini", provider="openai",
        parameter_count="unknown", context_length=128000,
        supports_tools=True, supports_vision=True,
        cost_per_1k_input=0.00015, cost_per_1k_output=0.0006,
        speed_tier="fast",
        capabilities=["chat", "code", "fast-response", "vision"],
    ),

    # ── Anthropic (cloud) ───────────────────────────────────────────────
    "claude-sonnet-4-20250514": ModelInfo(
        id="claude-sonnet-4-20250514", name="Claude Sonnet 4", provider="anthropic",
        parameter_count="unknown", context_length=200000,
        supports_tools=True, supports_vision=True,
        cost_per_1k_input=0.003, cost_per_1k_output=0.015,
        speed_tier="medium",
        capabilities=["chat", "code", "reasoning", "analysis", "vision"],
    ),
    "claude-haiku-3-5-20241022": ModelInfo(
        id="claude-haiku-3-5-20241022", name="Claude 3.5 Haiku", provider="anthropic",
        parameter_count="unknown", context_length=200000,
        supports_tools=True, supports_vision=True,
        cost_per_1k_input=0.0008, cost_per_1k_output=0.004,
        speed_tier="fast",
        capabilities=["chat", "code", "fast-response", "vision"],
    ),

    # ── Google Gemini (cloud) ───────────────────────────────────────────
    "gemini-2.0-flash": ModelInfo(
        id="gemini-2.0-flash", name="Gemini 2.0 Flash", provider="gemini",
        parameter_count="unknown", context_length=1048576,
        supports_tools=True, supports_vision=True,
        cost_per_1k_input=0.0001, cost_per_1k_output=0.0004,
        speed_tier="fast",
        capabilities=["chat", "code", "fast-response", "vision"],
    ),
    "gemini-2.5-pro": ModelInfo(
        id="gemini-2.5-pro", name="Gemini 2.5 Pro", provider="gemini",
        parameter_count="unknown", context_length=1048576,
        supports_tools=True, supports_vision=True,
        cost_per_1k_input=0.00125, cost_per_1k_output=0.01,
        speed_tier="medium",
        capabilities=["chat", "code", "reasoning", "analysis", "vision"],
    ),
}


class ModelCatalog:
    """Registry of known models with dynamic discovery support."""

    def __init__(self):
        self._models: dict[str, ModelInfo] = dict(BUILTIN_MODELS)

    def get_model(self, model_id: str) -> ModelInfo | None:
        """Get a model by its ID."""
        return self._models.get(model_id)

    def list_models(self, provider: str | None = None) -> list[ModelInfo]:
        """List all models, optionally filtered by provider."""
        models = list(self._models.values())
        if provider:
            models = [m for m in models if m.provider == provider]
        return sorted(models, key=lambda m: (m.provider, m.name))

    def list_local_models(self) -> list[ModelInfo]:
        """List only locally-available models."""
        return [m for m in self._models.values() if m.is_local]

    def list_cloud_models(self) -> list[ModelInfo]:
        """List only cloud-based models."""
        return [m for m in self._models.values() if not m.is_local]

    def register_model(self, info: ModelInfo) -> None:
        """Register a dynamically discovered model."""
        self._models[info.id] = info
        logger.debug("Registered model: %s (%s)", info.id, info.provider)

    def register_ollama_models(self, ollama_models: list[dict]) -> int:
        """
        Register models discovered from a running Ollama instance.
        Returns the count of newly registered models.
        """
        count = 0
        for m in ollama_models:
            model_id = m.get("id", m.get("name", ""))
            if not model_id or model_id in self._models:
                continue

            # Determine capabilities from model family/name
            name_lower = model_id.lower()
            capabilities = ["chat"]
            if any(k in name_lower for k in ("code", "coder", "deepseek", "starcoder")):
                capabilities.append("code")
            if any(k in name_lower for k in ("llava", "vision", "bakllava")):
                capabilities.append("vision")

            info = ModelInfo(
                id=model_id,
                name=m.get("name", model_id),
                provider="ollama",
                parameter_count=m.get("parameter_size", ""),
                supports_tools=True,
                supports_vision="vision" in capabilities,
                capabilities=capabilities,
                is_local=True,
                source="discovered",
            )
            self._models[model_id] = info
            count += 1
            logger.info("Discovered Ollama model: %s", model_id)

        return count

    def get_best_model_for(
        self,
        task_type: str,
        prefer_local: bool = True,
        max_vram_gb: float = 0.0,
        available_providers: list[str] | None = None,
    ) -> ModelInfo | None:
        """
        Find the best model for a given task type.

        Task types: "chat", "code", "reasoning", "vision", "fast-response"
        """
        candidates = [
            m for m in self._models.values()
            if task_type in m.capabilities
        ]

        # Filter by available providers
        if available_providers:
            candidates = [m for m in candidates if m.provider in available_providers]

        # Filter by VRAM constraint for local models
        if max_vram_gb > 0:
            candidates = [
                m for m in candidates
                if not m.is_local or m.vram_required_gb <= max_vram_gb
            ]

        if not candidates:
            return None

        # Sort: prefer local if requested, then by capability breadth, then speed
        speed_order = {"fast": 0, "medium": 1, "slow": 2}

        def sort_key(m: ModelInfo) -> tuple:
            local_pref = 0 if (prefer_local and m.is_local) else 1
            speed = speed_order.get(m.speed_tier, 1)
            capability_count = -len(m.capabilities)  # More capabilities = better
            return (local_pref, speed, capability_count)

        candidates.sort(key=sort_key)
        return candidates[0]

    def get_summary(self) -> dict[str, Any]:
        """Get a summary of the catalog for display."""
        by_provider: dict[str, int] = {}
        for m in self._models.values():
            by_provider[m.provider] = by_provider.get(m.provider, 0) + 1

        return {
            "total_models": len(self._models),
            "by_provider": by_provider,
            "local_models": len([m for m in self._models.values() if m.is_local]),
            "cloud_models": len([m for m in self._models.values() if not m.is_local]),
        }
