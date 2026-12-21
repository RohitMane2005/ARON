"""
Plugin Executor.

Runs plugin actions with:
  - Rate limiting
  - Permission checking
  - Audit logging
  - Timeout handling
  - Error capture

SECURITY: the confirmed-execution path (`execute_pending`) re-derives the
plugin/action/parameters to run from the server-side ConfirmationStore, and
re-runs the FULL permission check before executing. It never trusts
plugin_name/action_name/parameters supplied directly by a caller for a
"confirmed" execution — see core/confirmation_store.py for why.
"""

import asyncio
import logging
from typing import Any

from aron.core.confirmation_store import ConfirmationStore
from aron.core.permission_engine import PermissionEngine, PermissionDecision
from aron.core.plugin_registry import PluginRegistry, Plugin, PluginAction
from aron.core.rate_limiter import RateLimiter
from aron.memory.audit_logger import AuditLogger, AuditEntry

logger = logging.getLogger(__name__)

# Maximum execution time for a single plugin action (seconds)
ACTION_TIMEOUT = 30


class PluginExecutor:
    """Executes plugin actions with permission checks, rate limiting, and
    audit logging."""

    def __init__(
        self,
        registry: PluginRegistry,
        permission_engine: PermissionEngine,
        audit_logger: AuditLogger,
        confirmation_store: ConfirmationStore,
        rate_limiter: RateLimiter,
        event_bus=None,
    ):
        self._registry = registry
        self._permissions = permission_engine
        self._audit = audit_logger
        self._confirmations = confirmation_store
        self._rate_limiter = rate_limiter
        self._event_bus = event_bus

    def _resolve(self, plugin_name: str, action_name: str) -> tuple[Plugin, PluginAction] | None:
        return self._registry.resolve_tool_call(f"{plugin_name}__{action_name}")

    async def _run_handler(self, action: PluginAction, parameters: dict[str, Any]) -> Any:
        return await asyncio.wait_for(
            action.handler(**parameters),
            timeout=ACTION_TIMEOUT,
        )

    async def execute(
        self,
        plugin_name: str,
        action_name: str,
        parameters: dict[str, Any] | None = None,
        session_id: str | None = None,
    ) -> dict[str, Any]:
        """
        Execute (or propose) a plugin action.

        Returns a result dict with keys:
          - status: 'success', 'error', 'blocked', 'confirm_required', 'rate_limited'
          - result: the action's return value (if success)
          - message: human-readable status message
          - risk_tier: the action's risk tier
          - token: (confirm_required only) opaque confirmation token — the
            ONLY thing the client should send back to approve/deny.
        """
        parameters = parameters or {}

        if not self._rate_limiter.check(session_id):
            return {
                "status": "rate_limited",
                "message": "Too many actions requested in a short time. Please slow down.",
                "result": None,
                "risk_tier": 0,
            }

        resolved = self._resolve(plugin_name, action_name)
        if resolved is None:
            return {
                "status": "error",
                "message": f"Unknown plugin action: {plugin_name}.{action_name}",
                "result": None,
                "risk_tier": 0,
            }

        plugin, action = resolved

        perm_check = self._permissions.check(
            plugin_name=plugin.name,
            action_name=action.name,
            risk_tier=action.risk_tier,
            parameters=parameters,
        )

        if perm_check.decision == PermissionDecision.BLOCK:
            await self._audit.log(AuditEntry(
                session_id=session_id,
                plugin_name=plugin.name,
                action_name=action.name,
                parameters=parameters,
                risk_tier=action.risk_tier,
                status="denied",
                error_message=perm_check.reason,
            ))
            return {
                "status": "blocked",
                "message": perm_check.reason,
                "result": None,
                "risk_tier": action.risk_tier,
            }

        if perm_check.decision == PermissionDecision.CONFIRM:
            pending = self._confirmations.create(
                session_id=session_id or "",
                plugin_name=plugin.name,
                action_name=action.name,
                parameters=parameters,
                risk_tier=action.risk_tier,
                action_description=perm_check.action_description,
            )
            await self._audit.log(AuditEntry(
                session_id=session_id,
                plugin_name=plugin.name,
                action_name=action.name,
                parameters=parameters,
                risk_tier=action.risk_tier,
                status="confirmation_requested",
            ))
            return {
                "status": "confirm_required",
                "message": perm_check.reason,
                "result": None,
                "risk_tier": action.risk_tier,
                "token": pending.token,
                "action_description": perm_check.action_description,
                # Included for display purposes only — the client must send
                # `token` back, not these, to approve.
                "plugin_name": plugin.name,
                "action_name": action.name,
                "parameters": parameters,
            }

        # ALLOW — execute now.
        return await self._run_and_record(plugin, action, parameters, session_id)

    async def execute_pending(
        self,
        token: str,
        session_id: str,
        approved: bool,
    ) -> dict[str, Any]:
        """
        Resolve a user's response to a pending (token-based) confirmation.

        Re-runs the full permission check against the server-stored action
        before executing — a confirmation never bypasses the gateway, it
        just supplies the missing human-authorization signal.
        """
        pending = self._confirmations.pop(token, session_id or "")
        if pending is None:
            return {
                "status": "error",
                "message": "This confirmation has expired, was already used, or is invalid. "
                            "Please ask again.",
                "result": None,
                "risk_tier": 0,
            }

        if not approved:
            await self._audit.log(AuditEntry(
                session_id=session_id,
                plugin_name=pending.plugin_name,
                action_name=pending.action_name,
                parameters=pending.parameters,
                risk_tier=pending.risk_tier,
                status="cancelled",
            ))
            return {
                "status": "cancelled",
                "message": f"Cancelled: {pending.action_description}",
                "result": None,
                "risk_tier": pending.risk_tier,
            }

        resolved = self._resolve(pending.plugin_name, pending.action_name)
        if resolved is None:
            return {
                "status": "error",
                "message": f"Unknown action: {pending.plugin_name}.{pending.action_name}",
                "result": None,
                "risk_tier": 0,
            }
        plugin, action = resolved

        # Re-check permission against the server-stored parameters/risk —
        # never the caller's. Policy may have changed since proposal, or
        # (defense in depth) this closes any path where a stale/forged
        # token could otherwise skip authorization.
        perm_check = self._permissions.check(
            plugin_name=plugin.name,
            action_name=action.name,
            risk_tier=action.risk_tier,
            parameters=pending.parameters,
        )
        if perm_check.decision == PermissionDecision.BLOCK:
            await self._audit.log(AuditEntry(
                session_id=session_id,
                plugin_name=plugin.name,
                action_name=action.name,
                parameters=pending.parameters,
                risk_tier=action.risk_tier,
                status="denied",
                error_message=perm_check.reason,
            ))
            return {
                "status": "blocked",
                "message": perm_check.reason,
                "result": None,
                "risk_tier": action.risk_tier,
            }

        self._permissions.grant_session_approval(plugin.name, action.name)
        return await self._run_and_record(plugin, action, pending.parameters, session_id)

    async def _run_and_record(
        self,
        plugin: Plugin,
        action: PluginAction,
        parameters: dict[str, Any],
        session_id: str | None,
    ) -> dict[str, Any]:
        if action.handler is None:
            return {
                "status": "error",
                "message": f"No handler implemented for {plugin.name}.{action.name}",
                "result": None,
                "risk_tier": action.risk_tier,
            }

        async with self._audit.track_action(
            session_id=session_id,
            plugin_name=plugin.name,
            action_name=action.name,
            parameters=parameters,
            risk_tier=action.risk_tier,
        ) as tracker:
            try:
                result = await self._run_handler(action, parameters)
                tracker.set_result(result)
                return {
                    "status": "success",
                    "result": result,
                    "message": f"Successfully executed {plugin.display_name} → {action.name}",
                    "risk_tier": action.risk_tier,
                }
            except asyncio.TimeoutError:
                return {
                    "status": "error",
                    "message": f"Action {plugin.name}.{action.name} timed out after {ACTION_TIMEOUT}s",
                    "result": None,
                    "risk_tier": action.risk_tier,
                }
            except Exception as e:
                logger.error("Plugin execution error: %s.%s — %s", plugin.name, action.name, e)
                raise  # Re-raise so audit tracker captures it
