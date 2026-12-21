"""
Smart Router — Intelligent request routing across providers and models.

Routes each request to the optimal provider/model based on:
  - Task type (chat, code, reasoning, vision)
  - User preference (local vs cloud)
  - Hardware capabilities
  - Cost constraints
  - Provider availability and health

Also tracks per-request stats for the telemetry dashboard.
"""

import logging
import time
from dataclasses import dataclass, field
from typing import Any

from aron.ai.hardware_detector import HardwareDetector, HardwareProfile
from aron.ai.model_catalog import ModelCatalog, ModelInfo

logger = logging.getLogger(__name__)


@dataclass
class RoutingDecision:
    """Result of a routing decision."""
    provider_name: str
    model_id: str
    model_info: ModelInfo | None = None
    reason: str = ""
    is_local: bool = False
    estimated_cost: float = 0.0  # USD estimate for this request


@dataclass
class RequestStats:
    """Stats for a single completed request."""
    timestamp: float = 0.0
    provider: str = ""
    model: str = ""
    task_type: str = ""
    is_local: bool = False
    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_tokens: int = 0
    latency_ms: float = 0.0
    cost_usd: float = 0.0
    success: bool = True
    error: str = ""


class SmartRouter:
    """Routes requests to the optimal provider/model combination."""

    def __init__(
        self,
        catalog: ModelCatalog,
        hardware_detector: HardwareDetector,
        available_providers: list[str] | None = None,
        prefer_local: bool = True,
        max_cost_per_request: float | None = None,
    ):
        self._catalog = catalog
        self._hardware = hardware_detector
        self._available_providers = available_providers or []
        self._prefer_local = prefer_local
        self._max_cost = max_cost_per_request
        self._request_stats: list[RequestStats] = []
        self._max_stats_history = 1000

    def route(
        self,
        task_type: str = "chat",
        prefer_local: bool | None = None,
        max_cost: float | None = None,
        require_tools: bool = False,
        require_vision: bool = False,
        required_provider: str | None = None,
    ) -> RoutingDecision:
        """
        Determine the best provider and model for a request.

        Args:
            task_type: "chat", "code", "reasoning", "vision", "fast-response"
            prefer_local: Override the default local preference
            max_cost: Maximum USD cost per 1K tokens
            require_tools: Must support function calling
            require_vision: Must support image input
            required_provider: Force a specific provider

        Returns:
            RoutingDecision with provider_name and model_id
        """
        use_local = prefer_local if prefer_local is not None else self._prefer_local
        cost_limit = max_cost if max_cost is not None else self._max_cost
        hw = self._hardware.detect()

        # Get all models matching the task
        candidates = self._catalog.list_models()

        # Filter by task capability
        candidates = [m for m in candidates if task_type in m.capabilities]

        # Filter by provider availability
        if required_provider:
            candidates = [m for m in candidates if m.provider == required_provider]
        elif self._available_providers:
            candidates = [m for m in candidates if m.provider in self._available_providers]

        # Filter by tool support
        if require_tools:
            candidates = [m for m in candidates if m.supports_tools]

        # Filter by vision support
        if require_vision:
            candidates = [m for m in candidates if m.supports_vision]

        # Filter by VRAM constraint for local models
        if hw.gpu_available:
            candidates = [
                m for m in candidates
                if not m.is_local or m.vram_required_gb <= hw.gpu_vram_gb
            ]
        else:
            # No GPU: only allow small local models (CPU inference) or cloud
            candidates = [
                m for m in candidates
                if not m.is_local or m.vram_required_gb <= 0
            ]

        # Filter by cost constraint
        if cost_limit is not None:
            candidates = [
                m for m in candidates
                if m.is_local or m.cost_per_1k_input <= cost_limit
            ]

        if not candidates:
            # Fallback: return a sensible default
            logger.warning("No model matches routing criteria, using fallback")
            return RoutingDecision(
                provider_name="groq",
                model_id="llama-3.1-8b-instant",
                reason="Fallback: no model matched all criteria",
            )

        # Score and sort candidates
        scored = [(self._score_model(m, task_type, use_local, hw), m) for m in candidates]
        scored.sort(key=lambda x: x[0], reverse=True)

        best = scored[0][1]
        reason = self._explain_choice(best, task_type, use_local)

        logger.info(
            "Routed %s request → %s/%s (%s)",
            task_type, best.provider, best.id, reason,
        )

        return RoutingDecision(
            provider_name=best.provider,
            model_id=best.id,
            model_info=best,
            reason=reason,
            is_local=best.is_local,
            estimated_cost=best.cost_per_1k_input,
        )

    def _score_model(
        self,
        model: ModelInfo,
        task_type: str,
        prefer_local: bool,
        hw: HardwareProfile,
    ) -> float:
        """Score a model for routing (higher = better)."""
        score = 0.0

        # Local preference bonus
        if prefer_local and model.is_local:
            score += 50.0
        elif not prefer_local and not model.is_local:
            score += 20.0

        # Speed bonus
        speed_scores = {"fast": 30.0, "medium": 15.0, "slow": 5.0}
        score += speed_scores.get(model.speed_tier, 10.0)

        # Capability match bonus
        if task_type in model.capabilities:
            score += 20.0
        score += len(model.capabilities) * 2.0  # More capable = slightly better

        # Cost efficiency (free/local models get max bonus)
        if model.cost_per_1k_input == 0:
            score += 25.0
        else:
            # Cheaper = better (inverse cost scoring)
            score += max(0, 20.0 - (model.cost_per_1k_input * 1000))

        # Context length bonus for reasoning tasks
        if task_type in ("reasoning", "analysis", "code"):
            if model.context_length >= 100000:
                score += 10.0
            elif model.context_length >= 32000:
                score += 5.0

        # Vision bonus when needed
        if model.supports_vision:
            score += 5.0

        # Tool support is critical
        if model.supports_tools:
            score += 15.0

        return score

    def _explain_choice(self, model: ModelInfo, task_type: str, prefer_local: bool) -> str:
        """Generate a human-readable reason for the choice."""
        parts: list[str] = []

        if model.is_local:
            parts.append("local/private")
        else:
            parts.append(f"cloud ({model.provider})")

        parts.append(model.speed_tier)

        if model.cost_per_1k_input == 0:
            parts.append("free")
        else:
            parts.append(f"${model.cost_per_1k_input:.4f}/1K tokens")

        return f"Best for {task_type}: {', '.join(parts)}"

    # ── Stats Tracking ───────────────────────────────────────────────────

    def record_request(
        self,
        provider: str,
        model: str,
        task_type: str,
        usage: dict[str, int],
        latency_ms: float,
        success: bool = True,
        error: str = "",
    ) -> None:
        """Record stats for a completed request."""
        model_info = self._catalog.get_model(model)
        cost = 0.0
        if model_info and not model_info.is_local:
            prompt_tokens = usage.get("prompt_tokens", 0)
            completion_tokens = usage.get("completion_tokens", 0)
            cost = (
                (prompt_tokens / 1000) * model_info.cost_per_1k_input +
                (completion_tokens / 1000) * model_info.cost_per_1k_output
            )

        stat = RequestStats(
            timestamp=time.time(),
            provider=provider,
            model=model,
            task_type=task_type,
            is_local=model_info.is_local if model_info else False,
            prompt_tokens=usage.get("prompt_tokens", 0),
            completion_tokens=usage.get("completion_tokens", 0),
            total_tokens=usage.get("total_tokens", 0),
            latency_ms=latency_ms,
            cost_usd=cost,
            success=success,
            error=error,
        )
        self._request_stats.append(stat)

        # Trim history
        if len(self._request_stats) > self._max_stats_history:
            self._request_stats = self._request_stats[-self._max_stats_history:]

    def get_stats(self) -> dict[str, Any]:
        """Get aggregated request statistics for the dashboard."""
        if not self._request_stats:
            return {
                "total_requests": 0,
                "total_cost_usd": 0.0,
                "total_tokens": 0,
                "avg_latency_ms": 0.0,
                "by_provider": {},
                "local_pct": 0.0,
                "success_rate": 0.0,
            }

        total = len(self._request_stats)
        total_cost = sum(s.cost_usd for s in self._request_stats)
        total_tokens = sum(s.total_tokens for s in self._request_stats)
        avg_latency = sum(s.latency_ms for s in self._request_stats) / total
        local_count = sum(1 for s in self._request_stats if s.is_local)
        success_count = sum(1 for s in self._request_stats if s.success)

        by_provider: dict[str, dict] = {}
        for s in self._request_stats:
            if s.provider not in by_provider:
                by_provider[s.provider] = {"requests": 0, "tokens": 0, "cost": 0.0}
            by_provider[s.provider]["requests"] += 1
            by_provider[s.provider]["tokens"] += s.total_tokens
            by_provider[s.provider]["cost"] += s.cost_usd

        return {
            "total_requests": total,
            "total_cost_usd": round(total_cost, 6),
            "total_tokens": total_tokens,
            "avg_latency_ms": round(avg_latency, 1),
            "by_provider": by_provider,
            "local_pct": round((local_count / total) * 100, 1) if total else 0.0,
            "success_rate": round((success_count / total) * 100, 1) if total else 0.0,
        }

    def get_recent_stats(self, count: int = 20) -> list[dict]:
        """Get the most recent N request stats."""
        recent = self._request_stats[-count:]
        return [
            {
                "provider": s.provider,
                "model": s.model,
                "task_type": s.task_type,
                "is_local": s.is_local,
                "tokens": s.total_tokens,
                "latency_ms": round(s.latency_ms, 1),
                "cost_usd": round(s.cost_usd, 6),
                "success": s.success,
            }
            for s in reversed(recent)
        ]
