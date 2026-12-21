"""
Intent Router — Multi-Step Autonomous Agent Routing for Aron.

Routes user input through the multi-step AgentRuntime, enabling iterative tool execution,
observation reasoning, self-correction, and natural language response composition.

Enhanced with:
  - Agent preset auto-selection (code, research, system, chat modes)
  - EventBus integration for decoupled telemetry
  - Confirmation handling for the security tier system
"""

import logging
from typing import Any, Callable, Coroutine, Optional

from aron.ai.provider_manager import ProviderManager
from aron.core.agent_runtime import AgentRuntime
from aron.core.plugin_executor import PluginExecutor
from aron.core.plugin_registry import PluginRegistry
from aron.core.session_manager import SessionManager

logger = logging.getLogger(__name__)


class IntentRouter:
    """
    Routes user input through the Autonomous AgentRuntime.
    Selects the appropriate agent preset and applies its configuration.
    """

    def __init__(
        self,
        provider_manager: ProviderManager,
        plugin_registry: PluginRegistry,
        plugin_executor: PluginExecutor,
        session_manager: SessionManager,
        preset_manager=None,
        trace_logger=None,
        event_bus=None,
        mcp_client=None,
    ):
        self._ai = provider_manager
        self._registry = plugin_registry
        self._executor = plugin_executor
        self._sessions = session_manager
        self._preset_manager = preset_manager
        self._trace_logger = trace_logger
        self._event_bus = event_bus
        self._runtime = AgentRuntime(
            provider_manager=provider_manager,
            plugin_registry=plugin_registry,
            plugin_executor=plugin_executor,
            session_manager=session_manager,
            max_steps=15,
            trace_logger=trace_logger,
            event_bus=event_bus,
            mcp_client=mcp_client,
        )

    async def process(
        self,
        user_input: str,
        session_id: str | None = None,
        on_step_callback: Optional[Callable[[dict[str, Any]], Coroutine[Any, Any, None]]] = None,
        on_stream_token: Optional[Callable[[str], Coroutine[Any, Any, None]]] = None,
        preset_name: str | None = None,
    ) -> dict[str, Any]:
        """
        Process a user message using the autonomous agent runtime.

        If a preset_name is given, uses that preset. Otherwise auto-selects
        the best preset based on the user's input.

        Returns:
          {
            "response": str,           # Final text response for the user
            "session_id": str,         # Session ID for continuity
            "actions": [...],          # List of actions taken across the loop
            "confirm_required": {...}  # If a Tier 2 confirmation is needed
            "provider": str,
            "model": str,
            "preset": str,             # Name of the preset used
          }
        """
        # Select agent preset
        preset = None
        if self._preset_manager:
            if preset_name:
                preset = self._preset_manager.get_preset(preset_name)
            if not preset:
                preset = self._preset_manager.select_preset(user_input)
            logger.info("Selected preset: %s", preset.name if preset else "none")

        # Build overrides from preset
        kwargs: dict[str, Any] = {}
        if preset:
            kwargs["max_steps_override"] = preset.max_steps
            kwargs["temperature_override"] = preset.temperature
            kwargs["system_prompt_override"] = preset.system_prompt
            kwargs["tool_filter"] = preset.tool_filter

        result = await self._runtime.execute_agent_loop(
            user_input=user_input,
            session_id=session_id,
            on_step_callback=on_step_callback,
            on_stream_token=on_stream_token,
            **kwargs,
        )

        result["preset"] = preset.name if preset else "default"
        return result

    async def handle_confirmation(
        self,
        session_id: str,
        token: str,
        approved: bool,
    ) -> dict[str, Any]:
        """
        Handle a user's confirmation response for a pending action.

        SECURITY: resolution is entirely by opaque server-issued token —
        plugin_name / action_name / parameters are never accepted from the
        client here.
        """
        exec_result = await self._executor.execute_pending(
            token=token,
            session_id=session_id,
            approved=approved,
        )

        return {
            "response": exec_result.get("message", "Action processed."),
            "session_id": session_id,
            "actions": [exec_result],
            "confirm_required": None,
        }
