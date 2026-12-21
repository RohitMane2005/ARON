"""
Audit logger.

Records every action Aron executes: plugin, action, parameters, result, risk tier.
Enables the "recent actions" UI and supports debugging/trust.
"""

import json
import logging
import time
from contextlib import asynccontextmanager
from dataclasses import dataclass
from typing import Any

from aron.memory.database import get_database

logger = logging.getLogger(__name__)


@dataclass
class AuditEntry:
    """A single audit log entry."""
    session_id: str | None
    plugin_name: str
    action_name: str
    parameters: dict[str, Any]
    risk_tier: int
    result: Any = None
    status: str = "success"
    error_message: str | None = None
    duration_ms: float | None = None


class AuditLogger:
    """Records all plugin actions for transparency and debugging."""

    async def log(self, entry: AuditEntry) -> int:
        """Log an action. Returns the audit entry ID."""
        db = await get_database()
        conn = await db.get_connection()

        cursor = await conn.execute(
            """
            INSERT INTO audit_log (session_id, plugin_name, action_name, parameters,
                                   result, risk_tier, status, error_message, duration_ms)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                entry.session_id,
                entry.plugin_name,
                entry.action_name,
                json.dumps(entry.parameters),
                json.dumps(entry.result) if entry.result is not None else None,
                entry.risk_tier,
                entry.status,
                entry.error_message,
                entry.duration_ms,
            ),
        )
        await conn.commit()
        entry_id = cursor.lastrowid

        log_msg = f"[AUDIT] {entry.status.upper()} | {entry.plugin_name}.{entry.action_name} | tier={entry.risk_tier}"
        if entry.status == "error":
            logger.warning("%s | error=%s", log_msg, entry.error_message)
        else:
            logger.info(log_msg)

        return entry_id

    @asynccontextmanager
    async def track_action(
        self,
        session_id: str | None,
        plugin_name: str,
        action_name: str,
        parameters: dict[str, Any],
        risk_tier: int,
    ):
        """
        Context manager that tracks an action's execution and logs it.

        Usage:
            async with audit.track_action(...) as tracker:
                result = do_something()
                tracker.set_result(result)
        """
        tracker = _ActionTracker(
            session_id=session_id,
            plugin_name=plugin_name,
            action_name=action_name,
            parameters=parameters,
            risk_tier=risk_tier,
        )
        start_time = time.perf_counter()

        try:
            yield tracker
            duration = (time.perf_counter() - start_time) * 1000
            entry = AuditEntry(
                session_id=session_id,
                plugin_name=plugin_name,
                action_name=action_name,
                parameters=parameters,
                risk_tier=risk_tier,
                result=tracker.result,
                status="success",
                duration_ms=duration,
            )
            await self.log(entry)

        except Exception as e:
            duration = (time.perf_counter() - start_time) * 1000
            entry = AuditEntry(
                session_id=session_id,
                plugin_name=plugin_name,
                action_name=action_name,
                parameters=parameters,
                risk_tier=risk_tier,
                status="error",
                error_message=str(e),
                duration_ms=duration,
            )
            await self.log(entry)
            raise

    async def get_recent(self, limit: int = 50) -> list[dict]:
        """Get recent audit entries."""
        db = await get_database()
        conn = await db.get_connection()
        cursor = await conn.execute(
            """
            SELECT id, session_id, plugin_name, action_name, parameters,
                   result, risk_tier, status, error_message, duration_ms, created_at
            FROM audit_log
            ORDER BY created_at DESC
            LIMIT ?
            """,
            (limit,),
        )
        rows = await cursor.fetchall()
        entries = []
        for row in rows:
            entry = dict(row)
            # Parse JSON fields
            if entry.get("parameters"):
                try:
                    entry["parameters"] = json.loads(entry["parameters"])
                except json.JSONDecodeError:
                    pass
            if entry.get("result"):
                try:
                    entry["result"] = json.loads(entry["result"])
                except json.JSONDecodeError:
                    pass
            entries.append(entry)
        return entries

    async def get_by_session(self, session_id: str) -> list[dict]:
        """Get all audit entries for a session."""
        db = await get_database()
        conn = await db.get_connection()
        cursor = await conn.execute(
            """
            SELECT id, plugin_name, action_name, parameters, result,
                   risk_tier, status, error_message, duration_ms, created_at
            FROM audit_log
            WHERE session_id = ?
            ORDER BY created_at ASC
            """,
            (session_id,),
        )
        rows = await cursor.fetchall()
        return [dict(row) for row in rows]


class _ActionTracker:
    """Helper for the track_action context manager."""

    def __init__(self, **kwargs):
        self._kwargs = kwargs
        self.result: Any = None

    def set_result(self, result: Any) -> None:
        """Set the action result."""
        self.result = result
