"""
EventBus — Thread-safe pub/sub event system for decoupled communication.

Replaces direct function calls between subsystems with an event-driven
architecture. Components publish events; other components subscribe to
event types they care about.

This enables:
  - Decoupled subsystems (memory doesn't need to import plugins)
  - Real-time telemetry streaming
  - Trace capture without modifying execution paths
  - Future extensibility (add new subscribers without changing publishers)
"""

import asyncio
import logging
import time
import threading
from collections import defaultdict
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Callable, Coroutine

logger = logging.getLogger(__name__)


class EventType(str, Enum):
    """Known event types in the ARON system."""
    # Request lifecycle
    REQUEST_STARTED = "request.started"
    REQUEST_COMPLETED = "request.completed"
    REQUEST_FAILED = "request.failed"

    # Routing
    ROUTE_DECIDED = "route.decided"

    # Tool execution
    TOOL_CALL_STARTED = "tool.call.started"
    TOOL_CALL_COMPLETED = "tool.call.completed"
    TOOL_CALL_FAILED = "tool.call.failed"

    # AI provider
    AI_RESPONSE_RECEIVED = "ai.response.received"
    AI_STREAM_TOKEN = "ai.stream.token"
    PROVIDER_FAILOVER = "provider.failover"

    # Memory
    MEMORY_SAVED = "memory.saved"
    MEMORY_SEARCHED = "memory.searched"

    # Security
    CONFIRMATION_REQUESTED = "security.confirmation.requested"
    CONFIRMATION_RESOLVED = "security.confirmation.resolved"
    ACTION_BLOCKED = "security.action.blocked"
    RATE_LIMITED = "security.rate.limited"

    # Voice
    VOICE_INPUT_RECEIVED = "voice.input.received"
    VOICE_OUTPUT_STARTED = "voice.output.started"

    # System
    PLUGIN_LOADED = "system.plugin.loaded"
    MCP_SERVER_CONNECTED = "system.mcp.connected"
    MCP_SERVER_DISCONNECTED = "system.mcp.disconnected"

    # Learning
    TRACE_COMPLETED = "learning.trace.completed"


@dataclass
class Event:
    """An event in the system."""
    type: EventType | str
    data: dict[str, Any] = field(default_factory=dict)
    timestamp: float = field(default_factory=time.time)
    source: str = ""  # Component that emitted the event


# Type for event handlers
EventHandler = Callable[[Event], Coroutine[Any, Any, None]]
SyncEventHandler = Callable[[Event], None]


class EventBus:
    """
    Thread-safe async event bus with pub/sub pattern.

    Usage:
        bus = EventBus()

        # Subscribe
        async def on_request(event: Event):
            print(f"Request: {event.data}")
        bus.subscribe(EventType.REQUEST_STARTED, on_request)

        # Publish
        await bus.publish(Event(
            type=EventType.REQUEST_STARTED,
            data={"user_input": "Hello"},
            source="intent_router",
        ))
    """

    def __init__(self):
        self._async_handlers: dict[str, list[EventHandler]] = defaultdict(list)
        self._sync_handlers: dict[str, list[SyncEventHandler]] = defaultdict(list)
        self._wildcard_async: list[EventHandler] = []
        self._wildcard_sync: list[SyncEventHandler] = []
        self._lock = threading.Lock()
        self._event_history: list[Event] = []
        self._max_history = 500

    def subscribe(
        self,
        event_type: EventType | str,
        handler: EventHandler,
    ) -> None:
        """Subscribe an async handler to an event type."""
        with self._lock:
            key = event_type.value if isinstance(event_type, EventType) else event_type
            self._async_handlers[key].append(handler)
            logger.debug("Subscribed async handler to %s", key)

    def subscribe_sync(
        self,
        event_type: EventType | str,
        handler: SyncEventHandler,
    ) -> None:
        """Subscribe a synchronous handler (called in a thread executor)."""
        with self._lock:
            key = event_type.value if isinstance(event_type, EventType) else event_type
            self._sync_handlers[key].append(handler)

    def subscribe_all(self, handler: EventHandler) -> None:
        """Subscribe to ALL events (wildcard)."""
        with self._lock:
            self._wildcard_async.append(handler)

    def unsubscribe(
        self,
        event_type: EventType | str,
        handler: EventHandler,
    ) -> None:
        """Remove a handler subscription."""
        with self._lock:
            key = event_type.value if isinstance(event_type, EventType) else event_type
            handlers = self._async_handlers.get(key, [])
            if handler in handlers:
                handlers.remove(handler)

    async def publish(self, event: Event) -> None:
        """
        Publish an event to all subscribed handlers.
        Async handlers run concurrently; sync handlers run in executor.
        """
        key = event.type.value if isinstance(event.type, EventType) else event.type

        # Store in history
        self._event_history.append(event)
        if len(self._event_history) > self._max_history:
            self._event_history = self._event_history[-self._max_history:]

        # Gather handlers
        with self._lock:
            async_handlers = list(self._async_handlers.get(key, []))
            sync_handlers = list(self._sync_handlers.get(key, []))
            async_handlers.extend(self._wildcard_async)
            sync_handlers.extend(self._wildcard_sync)

        # Run async handlers
        if async_handlers:
            tasks = []
            for handler in async_handlers:
                tasks.append(self._safe_call_async(handler, event))
            await asyncio.gather(*tasks)

        # Run sync handlers in executor
        if sync_handlers:
            loop = asyncio.get_running_loop()
            for handler in sync_handlers:
                try:
                    await loop.run_in_executor(None, handler, event)
                except Exception as e:
                    logger.error("Sync event handler error: %s", e)

    async def _safe_call_async(self, handler: EventHandler, event: Event) -> None:
        """Call an async handler, catching exceptions."""
        try:
            await handler(event)
        except Exception as e:
            logger.error(
                "Event handler error for %s: %s",
                event.type, e,
            )

    def publish_sync(self, event: Event) -> None:
        """
        Publish an event from synchronous code.
        Creates a task in the event loop if one is running.
        """
        try:
            loop = asyncio.get_running_loop()
            loop.create_task(self.publish(event))
        except RuntimeError:
            # No event loop running — just call sync handlers
            key = event.type.value if isinstance(event.type, EventType) else event.type
            with self._lock:
                handlers = list(self._sync_handlers.get(key, []))
                handlers.extend(self._wildcard_sync)
            for handler in handlers:
                try:
                    handler(event)
                except Exception as e:
                    logger.error("Sync event handler error: %s", e)

    def get_recent_events(
        self,
        event_type: EventType | str | None = None,
        limit: int = 50,
    ) -> list[dict[str, Any]]:
        """Get recent events, optionally filtered by type."""
        events = self._event_history
        if event_type:
            key = event_type.value if isinstance(event_type, EventType) else event_type
            events = [e for e in events if (
                (e.type.value if isinstance(e.type, EventType) else e.type) == key
            )]

        return [
            {
                "type": e.type.value if isinstance(e.type, EventType) else e.type,
                "data": e.data,
                "timestamp": e.timestamp,
                "source": e.source,
            }
            for e in events[-limit:]
        ]

    def get_stats(self) -> dict[str, Any]:
        """Get event bus statistics."""
        handler_counts: dict[str, int] = {}
        with self._lock:
            for key, handlers in self._async_handlers.items():
                handler_counts[key] = len(handlers)

        return {
            "total_events": len(self._event_history),
            "subscriptions": handler_counts,
            "wildcard_subscribers": len(self._wildcard_async),
        }


# ── Global singleton ────────────────────────────────────────────────────────

_event_bus: EventBus | None = None


def get_event_bus() -> EventBus:
    """Get the global EventBus singleton."""
    global _event_bus
    if _event_bus is None:
        _event_bus = EventBus()
    return _event_bus
