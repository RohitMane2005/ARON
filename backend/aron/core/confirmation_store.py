"""
Pending Confirmation Store.

THIS IS THE FIX FOR THE CONFIRM-BYPASS VULNERABILITY.

Previously, a Tier-2+ action's plugin_name/action_name/parameters were sent
to the client as part of the confirmation request, and the client was
trusted to send them back unchanged on approval — with the server executing
whatever the client sent, and skipping the permission check entirely on
that path. That meant any process that could reach the WebSocket (including
a browser tab, given how open CORS/auth were) could execute any tool at any
risk tier by fabricating a "confirm" message, without ever having a real
confirmation proposed.

The fix: when an action needs confirmation, the server generates an opaque,
single-use, short-lived, session-bound token and stores the *actual*
proposed action server-side, keyed by that token. The client is only ever
trusted to echo the token back with approved=true/false — never the
plugin/action/parameters. On approval, the server re-derives everything to
execute from its own stored state, and re-runs the full permission check
before executing (in case policy changed between proposal and approval).
"""

import time
import uuid
from dataclasses import dataclass
from typing import Any

from aron.config import get_settings


@dataclass
class PendingConfirmation:
    token: str
    session_id: str
    plugin_name: str
    action_name: str
    parameters: dict[str, Any]
    risk_tier: int
    action_description: str
    created_at: float


class ConfirmationStore:
    """In-memory store of pending confirmations. Single-use, TTL-bound,
    session-bound."""

    def __init__(self):
        self._pending: dict[str, PendingConfirmation] = {}
        self._ttl = get_settings().confirm_token_ttl_seconds

    def create(
        self,
        *,
        session_id: str,
        plugin_name: str,
        action_name: str,
        parameters: dict[str, Any],
        risk_tier: int,
        action_description: str,
    ) -> PendingConfirmation:
        self._gc()
        token = uuid.uuid4().hex
        entry = PendingConfirmation(
            token=token,
            session_id=session_id,
            plugin_name=plugin_name,
            action_name=action_name,
            parameters=parameters,
            risk_tier=risk_tier,
            action_description=action_description,
            created_at=time.monotonic(),
        )
        self._pending[token] = entry
        return entry

    def pop(self, token: str, session_id: str) -> PendingConfirmation | None:
        """Consume a pending confirmation (single-use). Returns None if the
        token is missing, expired, or was proposed for a different session.
        A session mismatch burns the token rather than leaving it valid —
        an unsolicited claim on someone else's token is itself suspicious."""
        self._gc()
        entry = self._pending.pop(token, None)
        if entry is None:
            return None
        if entry.session_id != session_id:
            return None
        return entry

    def _gc(self) -> None:
        now = time.monotonic()
        expired = [t for t, e in self._pending.items() if now - e.created_at > self._ttl]
        for t in expired:
            self._pending.pop(t, None)
