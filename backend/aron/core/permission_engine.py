"""
Risk-Tiered Permission Engine.

Implements the 4-tier security model from the architecture doc:
  Tier 0 — Read-only: execute immediately
  Tier 1 — Reversible: execute + log + undo
  Tier 2 — Destructive: require user confirmation
  Tier 3 — Blocked: reject unless user opted in via config
"""

import logging
from dataclasses import dataclass
from enum import Enum
from typing import Any

from aron.config import get_settings

logger = logging.getLogger(__name__)


class PermissionDecision(Enum):
    """The decision for a given action."""
    ALLOW = "allow"
    CONFIRM = "confirm"
    BLOCK = "block"


@dataclass
class PermissionCheck:
    """Result of a permission check."""
    decision: PermissionDecision
    risk_tier: int
    reason: str
    action_description: str = ""


class PermissionEngine:
    """
    Evaluates whether an action should be allowed, needs confirmation, or is blocked.

    The risk tier comes from the plugin manifest (per-action or per-plugin default).
    The confirm/block thresholds come from app config.
    """

    def __init__(self):
        settings = get_settings()
        self._confirm_tier = settings.confirm_tier  # Default: 2
        self._block_tier = settings.block_tier       # Default: 3

        # User-granted overrides (Tier 3 actions the user has explicitly allowed)
        self._tier3_allowlist: set[str] = set()

        # Session-level "remember my choice" for Tier 2 confirmations
        self._session_approvals: set[str] = set()

    def check(
        self,
        plugin_name: str,
        action_name: str,
        risk_tier: int,
        parameters: dict[str, Any] | None = None,
    ) -> PermissionCheck:
        """
        Check whether an action is allowed.

        Returns a PermissionCheck with the decision and reasoning.
        """
        action_key = f"{plugin_name}__{action_name}"
        param_desc = ", ".join(f"{k}={v}" for k, v in (parameters or {}).items())
        action_desc = f"{plugin_name}.{action_name}({param_desc})"

        # Tier 3 — blocked by default
        if risk_tier >= self._block_tier:
            if action_key in self._tier3_allowlist:
                logger.info("Tier 3 action %s allowed via allowlist", action_key)
                return PermissionCheck(
                    decision=PermissionDecision.ALLOW,
                    risk_tier=risk_tier,
                    reason="Allowed via user-configured allowlist",
                    action_description=action_desc,
                )
            return PermissionCheck(
                decision=PermissionDecision.BLOCK,
                risk_tier=risk_tier,
                reason=(
                    f"This action ({action_desc}) is classified as Tier {risk_tier} "
                    f"(blocked by default). It touches sensitive system resources and "
                    f"cannot be executed without explicit opt-in in your configuration."
                ),
                action_description=action_desc,
            )

        # Tier 2 — needs confirmation
        if risk_tier >= self._confirm_tier:
            if action_key in self._session_approvals:
                return PermissionCheck(
                    decision=PermissionDecision.ALLOW,
                    risk_tier=risk_tier,
                    reason="Previously approved in this session",
                    action_description=action_desc,
                )
            return PermissionCheck(
                decision=PermissionDecision.CONFIRM,
                risk_tier=risk_tier,
                reason=(
                    f"This action ({action_desc}) is classified as Tier {risk_tier} "
                    f"(destructive/irreversible). Please confirm before proceeding."
                ),
                action_description=action_desc,
            )

        # Tier 0-1 — auto-allow
        return PermissionCheck(
            decision=PermissionDecision.ALLOW,
            risk_tier=risk_tier,
            reason=f"Auto-allowed (Tier {risk_tier})",
            action_description=action_desc,
        )

    def grant_session_approval(self, plugin_name: str, action_name: str) -> None:
        """Remember that the user approved this action for the current session."""
        action_key = f"{plugin_name}__{action_name}"
        self._session_approvals.add(action_key)
        logger.info("Session approval granted for %s", action_key)

    def add_tier3_allowlist(self, plugin_name: str, action_name: str) -> None:
        """Add an action to the Tier 3 allowlist (persisted per-session for now)."""
        action_key = f"{plugin_name}__{action_name}"
        self._tier3_allowlist.add(action_key)
        logger.info("Tier 3 allowlist entry added: %s", action_key)

    def clear_session(self) -> None:
        """Clear session-level approvals."""
        self._session_approvals.clear()
