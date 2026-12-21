"""
Rate Limiter — sliding-window cap on plugin action execution per session.

Independent of the auth/confirmation fixes: even a legitimately-authorized
session (or a compromised one) shouldn't be able to hammer tool execution
indefinitely. This is deliberately simple (in-memory, per-process) — it's a
blunt instrument against automated abuse, not a substitute for the
permission/confirmation layers.
"""

import time
from collections import defaultdict, deque

from aron.config import get_settings


class RateLimiter:
    def __init__(self):
        settings = get_settings()
        self._max_actions = settings.rate_limit_max_actions
        self._window = settings.rate_limit_window_seconds
        self._hits: dict[str, deque] = defaultdict(deque)

    def check(self, session_id: str | None) -> bool:
        """Returns True if the action may proceed, False if rate-limited."""
        key = session_id or "__anonymous__"
        now = time.monotonic()
        q = self._hits[key]
        while q and now - q[0] > self._window:
            q.popleft()
        if len(q) >= self._max_actions:
            return False
        q.append(now)
        return True
