"""
Response Composer.

Utility for composing natural language responses from raw action results.
Used as a standalone helper when the intent router's built-in composition
is insufficient (e.g., for error recovery, multi-action summaries).
"""

import logging
from typing import Any

from aron.ai.base_provider import Message
from aron.ai.provider_manager import ProviderManager

logger = logging.getLogger(__name__)


class ResponseComposer:
    """Composes natural language responses from raw data."""

    def __init__(self, provider_manager: ProviderManager):
        self._ai = provider_manager

    async def compose_error(self, action: str, error: str) -> str:
        """Generate a friendly error message."""
        try:
            response = await self._ai.complete(
                messages=[
                    Message(
                        role="system",
                        content="You are Aron, a helpful AI assistant. Generate a brief, friendly error message explaining what went wrong. Be concise.",
                    ),
                    Message(
                        role="user",
                        content=f"I tried to {action} but got this error: {error}. Explain this to the user in a helpful way.",
                    ),
                ],
                temperature=0.5,
                max_tokens=200,
            )
            return response.content or f"Sorry, I encountered an error while trying to {action}: {error}"
        except Exception:
            return f"Sorry, I encountered an error while trying to {action}: {error}"

    async def compose_blocked(self, action_description: str, reason: str) -> str:
        """Generate a message explaining why an action was blocked."""
        return (
            f"🚫 I can't do that. {reason}\n\n"
            f"If you need this capability, you can enable it in your Aron configuration."
        )

    async def compose_summary(self, results: list[dict[str, Any]]) -> str:
        """Summarize multiple action results into a single response."""
        if not results:
            return "No actions were performed."

        if len(results) == 1:
            r = results[0]
            if r["status"] == "success":
                return r.get("message", "Done!")
            return r.get("message", "Something went wrong.")

        # Multiple results — compose a summary
        lines = []
        for r in results:
            status_icon = "✅" if r["status"] == "success" else "❌"
            lines.append(f"{status_icon} {r.get('message', 'Unknown action')}")
        return "\n".join(lines)
