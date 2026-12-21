"""
Aron Autonomous Agent Runtime.

Implements the multi-step Plan -> Act -> Observe -> Verify agent loop.
Allows Aron to iteratively inspect files, execute commands, analyze output,
self-correct, and complete complex multi-step tasks autonomously.

Enhanced with:
  - Execution trace logging (learning loop)
  - EventBus integration (decoupled telemetry)
  - MCP tool support (external tool servers)
  - Agent preset overrides (specialized modes)
"""

import json
import logging
import time
from typing import Any, Callable, Coroutine, Optional

from aron.ai.base_provider import AIResponse, Message, ToolCall
from aron.ai.provider_manager import ProviderManager
from aron.core.plugin_executor import PluginExecutor
from aron.core.plugin_registry import PluginRegistry
from aron.core.session_manager import Session, SessionManager

logger = logging.getLogger(__name__)

AGENT_SYSTEM_PROMPT = """You are Aron, an elite autonomous AI copilot and developer agent with direct access to desktop tools, code editor, terminal, browser, and system capabilities.

Core Principles:
1. AUTONOMOUS PROBLEM SOLVER: When the user gives you a task (e.g. build a feature, find a bug, scrape information, send a message, run git workflows), take multi-step initiative using your available tools.
2. ITERATIVE REASONING:
   - Step 1: Inspect the workspace, relevant files, or environment state.
   - Step 2: Form a targeted plan and apply changes / execute actions.
   - Step 3: Observe tool output, stdout, error traces, or web results.
   - Step 4: If an error or test failure occurs, self-correct by inspecting the failure and trying a fix.
   - Step 5: When the goal is completely finished, provide a clear, concise final summary.
3. CONCISENESS: Keep intermediate steps focused on tool actions. Save long explanations for the final summary.
"""


class AgentRuntime:
    """
    General-purpose Autonomous Agent Runtime supporting iterative tool execution loops.
    """

    def __init__(
        self,
        provider_manager: ProviderManager,
        plugin_registry: PluginRegistry,
        plugin_executor: PluginExecutor,
        session_manager: SessionManager,
        max_steps: int = 15,
        trace_logger=None,
        event_bus=None,
        mcp_client=None,
    ):
        self._ai = provider_manager
        self._registry = plugin_registry
        self._executor = plugin_executor
        self._sessions = session_manager
        self._max_steps = max_steps
        self._trace_logger = trace_logger
        self._event_bus = event_bus
        self._mcp_client = mcp_client

    async def _publish_event(self, event_type, data: dict, source: str = "agent_runtime") -> None:
        """Publish an event to the event bus if available."""
        if self._event_bus:
            try:
                from aron.core.event_bus import Event
                await self._event_bus.publish(Event(
                    type=event_type,
                    data=data,
                    source=source,
                ))
            except Exception as e:
                logger.debug("Event publish failed: %s", e)

    async def execute_agent_loop(
        self,
        user_input: str,
        session_id: str | None = None,
        on_step_callback: Optional[Callable[[dict[str, Any]], Coroutine[Any, Any, None]]] = None,
        on_stream_token: Optional[Callable[[str], Coroutine[Any, Any, None]]] = None,
        *,
        max_steps_override: int | None = None,
        temperature_override: float | None = None,
        system_prompt_override: str | None = None,
        tool_filter: list[str] | None = None,
    ) -> dict[str, Any]:
        """
        Run the full autonomous agent loop for a user request.

        Args:
            user_input: User natural language request / goal
            session_id: Optional session identifier
            on_step_callback: Async callback invoked on each tool call / observation for live streaming
            on_stream_token: Async callback invoked for each token of the final streamed response
            max_steps_override: Override the default max steps (from agent preset)
            temperature_override: Override the default temperature (from agent preset)
            system_prompt_override: Override the system prompt (from agent preset)
            tool_filter: List of plugin names to allow (None = all, [] = none)

        Returns:
            Dictionary containing final response text, actions taken, and confirmation state.
        """
        effective_max_steps = max_steps_override or self._max_steps
        effective_temperature = temperature_override if temperature_override is not None else 0.2

        session = await self._sessions.get_or_create_session(session_id)
        messages = await self._sessions.build_messages(session, user_input)

        # Override system prompt if preset provides one
        if system_prompt_override:
            messages = [
                Message(role="system", content=system_prompt_override) if m.role == "system" else m
                for m in messages
            ]

        # Inject system instructions for the agent loop (fallback)
        if not any(m.role == "system" for m in messages):
            messages.insert(0, Message(role="system", content=AGENT_SYSTEM_PROMPT))

        # Build tool list from native plugins + MCP tools
        tools = self._registry.get_all_tool_schemas()
        if self._mcp_client:
            tools = tools + self._mcp_client.get_all_tool_schemas()

        # Apply tool filter from agent preset
        if tool_filter is not None:
            if tool_filter:
                tools = [
                    t for t in tools
                    if t["function"]["name"].split("__")[0] in tool_filter
                    or t["function"]["name"].startswith("mcp_")
                ]
            else:
                tools = []  # Preset wants no tools (e.g. chat-simple)

        actions_taken: list[dict[str, Any]] = []
        confirm_required: dict[str, Any] | None = None
        final_text = ""
        last_provider = ""
        last_model = ""
        _prev_tool_calls: set[str] = set()  # duplicate detection

        current_messages = list(messages)

        # ── Start execution trace ───────────────────────────────────────
        trace_id = None
        if self._trace_logger:
            trace_id = self._trace_logger.start_trace(user_input, session.id)

        from aron.core.event_bus import EventType
        await self._publish_event(EventType.REQUEST_STARTED, {
            "user_input": user_input,
            "session_id": session.id,
        })

        loop_start = time.time()

        for step in range(1, effective_max_steps + 1):
            logger.info("Agent loop step %d/%d for session %s", step, effective_max_steps, session.id)

            try:
                ai_response: AIResponse = await self._ai.complete(
                    messages=current_messages,
                    tools=tools if tools else None,
                    temperature=effective_temperature,
                )
            except Exception as e:
                logger.error("Agent loop AI error at step %d: %s", step, e)
                error_msg = f"Error communicating with AI engine: {str(e)}"
                await self._sessions.add_assistant_message(session, error_msg)

                # Record error in trace
                if self._trace_logger and trace_id:
                    self._trace_logger.record_error(trace_id, str(e))
                    await self._trace_logger.finish_trace(trace_id)

                await self._publish_event(EventType.REQUEST_FAILED, {
                    "error": str(e), "session_id": session.id,
                })

                return {
                    "response": error_msg,
                    "session_id": session.id,
                    "actions": actions_taken,
                    "confirm_required": None,
                }

            last_provider = ai_response.provider
            last_model = ai_response.model

            # Record routing decision in trace (first step only)
            if step == 1 and self._trace_logger and trace_id:
                self._trace_logger.record_routing(
                    trace_id,
                    provider=last_provider,
                    model=last_model,
                )

            # Case A: Model produced final text and no further tool calls
            if not ai_response.has_tool_calls:
                if on_stream_token and ai_response.content:
                    # Stream the already-obtained final text token-by-token
                    # to the client for a live typing effect.
                    try:
                        final_text = ""
                        async for token in self._ai.stream(
                            messages=current_messages,
                            temperature=effective_temperature,
                        ):
                            final_text += token
                            await on_stream_token(token)
                    except Exception as stream_err:
                        logger.warning("Streaming fallback to full text: %s", stream_err)
                        final_text = ai_response.content
                else:
                    final_text = ai_response.content or "Task completed."
                break

            # Case B: Model requested one or more tool calls
            # ── Duplicate tool-call breaker ──────────────────────────────
            # If the model is requesting the exact same tool(s) with the
            # exact same arguments that already succeeded, it's stuck in a
            # loop.  Inject a nudge and let it produce a final text reply.
            call_sigs = frozenset(
                f"{tc.name}::{json.dumps(tc.arguments, sort_keys=True)}"
                for tc in ai_response.tool_calls
            )
            if call_sigs and call_sigs.issubset(_prev_tool_calls):
                logger.warning(
                    "Duplicate tool calls detected at step %d — breaking loop", step
                )
                current_messages.append(
                    Message(
                        role="user",
                        content=(
                            "[SYSTEM] The tools you just called have already been "
                            "executed successfully.  Do NOT call them again.  "
                            "Summarise what was done and reply to the user."
                        ),
                    )
                )
                continue  # let the model try again without tools
            _prev_tool_calls.update(call_sigs)

            # Append the assistant's tool-call message to working context
            assistant_msg = Message(
                role="assistant",
                content=ai_response.content,
                tool_calls=ai_response.tool_calls,
            )
            current_messages.append(assistant_msg)

            # Execute each requested tool call
            for tc in ai_response.tool_calls:
                tool_name = tc.name

                # ── MCP tool call routing ────────────────────────────────
                if self._mcp_client and tool_name.startswith("mcp_"):
                    resolved_mcp = self._mcp_client.resolve_tool_call(tool_name)
                    if resolved_mcp:
                        server_name, real_tool_name = resolved_mcp

                        await self._publish_event(EventType.TOOL_CALL_STARTED, {
                            "tool_name": tool_name, "mcp_server": server_name,
                        })

                        try:
                            mcp_result = await self._mcp_client.call_tool(
                                server_name, real_tool_name, tc.arguments
                            )
                            result_str = json.dumps(mcp_result, default=str)
                            status = "success"
                        except Exception as mcp_err:
                            result_str = json.dumps({"error": str(mcp_err)})
                            status = "error"

                        actions_taken.append({
                            "status": status,
                            "tool_name": tool_name,
                            "mcp_server": server_name,
                            "result": result_str[:500],
                        })

                        if self._trace_logger and trace_id:
                            self._trace_logger.record_tool_call(trace_id, tool_name, tc.arguments)
                            self._trace_logger.record_tool_result(
                                trace_id, tool_name, status, result_str[:500]
                            )

                        await self._publish_event(EventType.TOOL_CALL_COMPLETED, {
                            "tool_name": tool_name, "status": status,
                        })

                        tool_result_msg = Message(
                            role="tool",
                            content=result_str,
                            tool_call_id=tc.id,
                            name=tool_name,
                        )
                        current_messages.append(tool_result_msg)
                        await self._sessions.add_tool_result(
                            session, tc.id, tool_name, result_str
                        )
                        continue

                # ── Native plugin tool call routing ──────────────────────
                if "__" not in tool_name:
                    logger.warning("Invalid tool format: %s", tool_name)
                    continue

                plugin_name, action_name = tool_name.split("__", 1)

                if on_step_callback:
                    try:
                        await on_step_callback({
                            "type": "agent_step",
                            "step": step,
                            "phase": "executing",
                            "tool_name": tool_name,
                            "plugin_name": plugin_name,
                            "action_name": action_name,
                            "arguments": tc.arguments,
                        })
                    except Exception as cb_err:
                        logger.warning("Step callback failed: %s", cb_err)

                # Record tool call in trace
                tool_start = time.time()
                if self._trace_logger and trace_id:
                    self._trace_logger.record_tool_call(trace_id, tool_name, tc.arguments)

                await self._publish_event(EventType.TOOL_CALL_STARTED, {
                    "tool_name": tool_name,
                    "plugin": plugin_name,
                    "action": action_name,
                })

                # Execute action through the permission and safety layer
                exec_result = await self._executor.execute(
                    plugin_name=plugin_name,
                    action_name=action_name,
                    parameters=tc.arguments,
                    session_id=session.id,
                )
                actions_taken.append(exec_result)

                tool_duration_ms = (time.time() - tool_start) * 1000

                # Record tool result in trace
                if self._trace_logger and trace_id:
                    self._trace_logger.record_tool_result(
                        trace_id, tool_name, exec_result["status"],
                        str(exec_result.get("result", ""))[:500],
                    )

                await self._publish_event(EventType.TOOL_CALL_COMPLETED, {
                    "tool_name": tool_name,
                    "status": exec_result["status"],
                    "duration_ms": tool_duration_ms,
                })

                # Format the tool observation
                if exec_result["status"] == "success":
                    result_str = json.dumps(exec_result.get("result", {}), default=str)
                elif exec_result["status"] == "confirm_required":
                    confirm_required = exec_result
                    result_str = json.dumps({
                        "status": "confirm_required",
                        "message": exec_result.get("message", "Confirmation needed"),
                    })
                elif exec_result["status"] == "blocked":
                    result_str = json.dumps({
                        "status": "blocked",
                        "message": exec_result.get("message", "Action blocked by security policy"),
                    })
                else:
                    result_str = json.dumps({
                        "status": "error",
                        "message": exec_result.get("message", "Execution error"),
                    })

                # Append tool observation to context
                tool_result_msg = Message(
                    role="tool",
                    content=result_str,
                    tool_call_id=tc.id,
                    name=tool_name,
                )
                current_messages.append(tool_result_msg)

                # Save tool result to session history
                await self._sessions.add_tool_result(session, tc.id, tool_name, result_str)

                if on_step_callback:
                    try:
                        await on_step_callback({
                            "type": "agent_step",
                            "step": step,
                            "phase": "observed",
                            "tool_name": tool_name,
                            "status": exec_result["status"],
                            "message": exec_result.get("message", ""),
                        })
                    except Exception as cb_err:
                        logger.warning("Step callback failed: %s", cb_err)

                # If confirmation is required, halt the loop and return the request to the user
                if confirm_required:
                    final_text = confirm_required.get("message", "Action requires confirmation.")
                    break

            if confirm_required:
                break

        if not final_text:
            final_text = "Completed all planned steps."

        # Save assistant final message to session
        await self._sessions.add_assistant_message(session, final_text)

        # ── Finish execution trace ──────────────────────────────────────
        if self._trace_logger and trace_id:
            self._trace_logger.record_ai_response(trace_id, final_text)
            await self._trace_logger.finish_trace(trace_id)

        # Publish request completed event
        total_duration = (time.time() - loop_start) * 1000
        await self._publish_event(EventType.REQUEST_COMPLETED, {
            "session_id": session.id,
            "provider": last_provider,
            "model": last_model,
            "actions_count": len(actions_taken),
            "duration_ms": total_duration,
        })

        return {
            "response": final_text,
            "session_id": session.id,
            "actions": actions_taken,
            "confirm_required": confirm_required,
            "provider": last_provider,
            "model": last_model,
        }
