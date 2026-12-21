"""
Trace Logger — Captures full execution traces for the learning loop.

Records every request's journey: input → routing → tools → output,
along with timing, cost, and success/failure data. This feeds the
prompt optimizer and route learner.
"""

import json
import logging
import time
import uuid
from dataclasses import dataclass, field, asdict
from datetime import datetime
from pathlib import Path
from typing import Any

from aron.memory.database import get_database

logger = logging.getLogger(__name__)


@dataclass
class TraceStep:
    """A single step in an execution trace."""
    step_type: str  # "input", "routing", "tool_call", "tool_result", "ai_response", "error"
    timestamp: float = 0.0
    duration_ms: float = 0.0
    data: dict[str, Any] = field(default_factory=dict)


@dataclass
class ExecutionTrace:
    """Complete trace of a single request's execution."""
    trace_id: str = ""
    session_id: str = ""
    created_at: str = ""

    # Input
    user_input: str = ""
    task_type: str = ""  # Classified task type

    # Routing
    provider: str = ""
    model: str = ""
    is_local: bool = False
    routing_reason: str = ""

    # Execution
    steps: list[TraceStep] = field(default_factory=list)
    total_tool_calls: int = 0
    tools_used: list[str] = field(default_factory=list)

    # Output
    response_text: str = ""
    success: bool = True
    error_message: str = ""

    # Metrics
    total_duration_ms: float = 0.0
    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_tokens: int = 0
    estimated_cost_usd: float = 0.0

    # Learning signals
    user_feedback: str = ""  # "positive", "negative", "none"
    was_retry: bool = False
    confirmation_required: bool = False


class TraceLogger:
    """Records and persists execution traces for the learning loop."""

    def __init__(self):
        self._active_traces: dict[str, ExecutionTrace] = {}
        self._max_traces = 5000  # Keep in-memory limit

    def start_trace(
        self,
        user_input: str,
        session_id: str = "",
    ) -> str:
        """Begin a new execution trace. Returns trace_id."""
        trace_id = str(uuid.uuid4())[:12]
        trace = ExecutionTrace(
            trace_id=trace_id,
            session_id=session_id,
            created_at=datetime.now().isoformat(),
            user_input=user_input,
        )
        trace.steps.append(TraceStep(
            step_type="input",
            timestamp=time.time(),
            data={"text": user_input, "session_id": session_id},
        ))
        self._active_traces[trace_id] = trace
        return trace_id

    def record_routing(
        self,
        trace_id: str,
        provider: str,
        model: str,
        is_local: bool = False,
        reason: str = "",
        task_type: str = "",
    ) -> None:
        """Record the routing decision."""
        trace = self._active_traces.get(trace_id)
        if not trace:
            return

        trace.provider = provider
        trace.model = model
        trace.is_local = is_local
        trace.routing_reason = reason
        trace.task_type = task_type

        trace.steps.append(TraceStep(
            step_type="routing",
            timestamp=time.time(),
            data={
                "provider": provider,
                "model": model,
                "is_local": is_local,
                "reason": reason,
                "task_type": task_type,
            },
        ))

    def record_tool_call(
        self,
        trace_id: str,
        tool_name: str,
        arguments: dict[str, Any],
        duration_ms: float = 0.0,
    ) -> None:
        """Record a tool call."""
        trace = self._active_traces.get(trace_id)
        if not trace:
            return

        trace.total_tool_calls += 1
        if tool_name not in trace.tools_used:
            trace.tools_used.append(tool_name)

        trace.steps.append(TraceStep(
            step_type="tool_call",
            timestamp=time.time(),
            duration_ms=duration_ms,
            data={"tool_name": tool_name, "arguments": arguments},
        ))

    def record_tool_result(
        self,
        trace_id: str,
        tool_name: str,
        status: str,
        result_summary: str = "",
    ) -> None:
        """Record a tool result."""
        trace = self._active_traces.get(trace_id)
        if not trace:
            return

        trace.steps.append(TraceStep(
            step_type="tool_result",
            timestamp=time.time(),
            data={
                "tool_name": tool_name,
                "status": status,
                "result_summary": result_summary[:500],
            },
        ))

    def record_ai_response(
        self,
        trace_id: str,
        response_text: str,
        usage: dict[str, int] | None = None,
    ) -> None:
        """Record the AI's final response."""
        trace = self._active_traces.get(trace_id)
        if not trace:
            return

        trace.response_text = response_text[:2000]  # Cap stored text
        if usage:
            trace.prompt_tokens = usage.get("prompt_tokens", 0)
            trace.completion_tokens = usage.get("completion_tokens", 0)
            trace.total_tokens = usage.get("total_tokens", 0)

        trace.steps.append(TraceStep(
            step_type="ai_response",
            timestamp=time.time(),
            data={
                "response_length": len(response_text),
                "tokens": usage or {},
            },
        ))

    def record_error(self, trace_id: str, error: str) -> None:
        """Record an error in the trace."""
        trace = self._active_traces.get(trace_id)
        if not trace:
            return

        trace.success = False
        trace.error_message = error

        trace.steps.append(TraceStep(
            step_type="error",
            timestamp=time.time(),
            data={"error": error},
        ))

    async def finish_trace(self, trace_id: str) -> ExecutionTrace | None:
        """Finish and persist a trace."""
        trace = self._active_traces.pop(trace_id, None)
        if not trace:
            return None

        # Calculate total duration
        if trace.steps:
            start = trace.steps[0].timestamp
            end = trace.steps[-1].timestamp
            trace.total_duration_ms = (end - start) * 1000

        # Persist to SQLite
        await self._persist_trace(trace)
        return trace

    async def _persist_trace(self, trace: ExecutionTrace) -> None:
        """Save a trace to the database."""
        db = await get_database()
        conn = await db.get_connection()

        # Ensure table exists
        await conn.execute("""
            CREATE TABLE IF NOT EXISTS execution_traces (
                trace_id TEXT PRIMARY KEY,
                session_id TEXT,
                created_at TEXT NOT NULL,
                user_input TEXT,
                task_type TEXT,
                provider TEXT,
                model TEXT,
                is_local INTEGER DEFAULT 0,
                routing_reason TEXT,
                total_tool_calls INTEGER DEFAULT 0,
                tools_used TEXT,
                response_text TEXT,
                success INTEGER DEFAULT 1,
                error_message TEXT,
                total_duration_ms REAL DEFAULT 0,
                prompt_tokens INTEGER DEFAULT 0,
                completion_tokens INTEGER DEFAULT 0,
                total_tokens INTEGER DEFAULT 0,
                estimated_cost_usd REAL DEFAULT 0,
                user_feedback TEXT DEFAULT 'none',
                steps TEXT
            )
        """)
        await conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_traces_session ON execution_traces(session_id)"
        )
        await conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_traces_created ON execution_traces(created_at)"
        )

        steps_json = json.dumps([asdict(s) for s in trace.steps], default=str)

        await conn.execute(
            """
            INSERT OR REPLACE INTO execution_traces
            (trace_id, session_id, created_at, user_input, task_type,
             provider, model, is_local, routing_reason,
             total_tool_calls, tools_used, response_text,
             success, error_message, total_duration_ms,
             prompt_tokens, completion_tokens, total_tokens,
             estimated_cost_usd, user_feedback, steps)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                trace.trace_id, trace.session_id, trace.created_at,
                trace.user_input, trace.task_type,
                trace.provider, trace.model, int(trace.is_local),
                trace.routing_reason,
                trace.total_tool_calls, json.dumps(trace.tools_used),
                trace.response_text,
                int(trace.success), trace.error_message,
                trace.total_duration_ms,
                trace.prompt_tokens, trace.completion_tokens, trace.total_tokens,
                trace.estimated_cost_usd, trace.user_feedback,
                steps_json,
            ),
        )
        await conn.commit()

    async def get_recent_traces(self, limit: int = 50) -> list[dict]:
        """Get recent traces for analysis."""
        db = await get_database()
        conn = await db.get_connection()

        try:
            cursor = await conn.execute(
                """
                SELECT trace_id, session_id, created_at, user_input, task_type,
                       provider, model, is_local, total_tool_calls, tools_used,
                       success, error_message, total_duration_ms,
                       total_tokens, estimated_cost_usd, user_feedback
                FROM execution_traces
                ORDER BY created_at DESC
                LIMIT ?
                """,
                (limit,),
            )
            rows = await cursor.fetchall()
            return [dict(row) for row in rows]
        except Exception:
            return []

    async def get_trace(self, trace_id: str) -> dict | None:
        """Get a specific trace with full details."""
        db = await get_database()
        conn = await db.get_connection()

        try:
            cursor = await conn.execute(
                "SELECT * FROM execution_traces WHERE trace_id = ?",
                (trace_id,),
            )
            row = await cursor.fetchone()
            return dict(row) if row else None
        except Exception:
            return None

    async def get_stats(self) -> dict[str, Any]:
        """Get aggregate trace statistics for the learning loop."""
        db = await get_database()
        conn = await db.get_connection()

        try:
            cursor = await conn.execute("""
                SELECT
                    COUNT(*) as total_traces,
                    AVG(total_duration_ms) as avg_duration_ms,
                    SUM(total_tokens) as total_tokens,
                    SUM(estimated_cost_usd) as total_cost,
                    AVG(CASE WHEN success = 1 THEN 1.0 ELSE 0.0 END) as success_rate,
                    AVG(total_tool_calls) as avg_tool_calls
                FROM execution_traces
            """)
            row = await cursor.fetchone()
            if row:
                return dict(row)
        except Exception:
            pass

        return {
            "total_traces": 0,
            "avg_duration_ms": 0,
            "total_tokens": 0,
            "total_cost": 0,
            "success_rate": 0,
            "avg_tool_calls": 0,
        }
