"""
Session Manager — SQLite-Backed Persistent Sessions.

Manages conversation context with full persistence:
  - Working memory: per-request (current intent + params)
  - Session memory: conversation history stored in SQLite
  - Persistent memory injection from the MemoryStore
  - Sessions survive app restarts
"""

import json
import logging
import uuid
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from aron.ai.base_provider import Message
from aron.config import get_settings
from aron.memory.database import get_database
from aron.memory.memory_store import MemoryStore

logger = logging.getLogger(__name__)

# System prompt that defines Aron's personality and behavior
SYSTEM_PROMPT = """You are Aron, a local-first AI desktop copilot for developers. You help users control their Windows PC, manage dev workflows, and automate tasks through natural language.

Your capabilities include:
- System control: launch/close apps, volume control, screenshots
- Developer tools: git operations, npm/pip commands, project management
- File management: browse, create, delete files and folders
- Clipboard: read and write clipboard content
- System info: CPU, RAM, disk, battery, running processes

Behavioral rules:
1. Be concise and helpful. Don't over-explain unless asked.
2. When you need to perform an action, use the available tools/functions.
3. For destructive actions (deleting files, killing processes), always explain what you're about to do.
4. If you're unsure what the user wants, ask a clarifying question.
5. Never fabricate information about the user's system — if you don't know, say so.
6. Keep responses natural and conversational, not robotic.

{memory_context}
"""


@dataclass
class Session:
    """A conversation session."""
    id: str = field(default_factory=lambda: str(uuid.uuid4()))
    messages: list[Message] = field(default_factory=list)
    created_at: datetime = field(default_factory=datetime.now)
    updated_at: datetime = field(default_factory=datetime.now)
    title: str = "New Conversation"


class SessionManager:
    """Manages conversation sessions with SQLite persistence."""

    def __init__(self, memory_store: MemoryStore, vector_store=None):
        self._sessions_cache: dict[str, Session] = {}
        self._memory_store = memory_store
        self._vector_store = vector_store
        self._max_messages = get_settings().max_session_messages

    async def create_session(self) -> Session:
        """Create a new conversation session and persist it."""
        session = Session()
        self._sessions_cache[session.id] = session

        # Persist to SQLite
        db = await get_database()
        conn = await db.get_connection()
        await conn.execute(
            "INSERT INTO sessions (id, created_at, updated_at, title) VALUES (?, ?, ?, ?)",
            (session.id, session.created_at.isoformat(), session.updated_at.isoformat(), session.title),
        )
        await conn.commit()

        logger.info("Created session: %s", session.id)
        return session

    async def get_session(self, session_id: str) -> Session | None:
        """Get a session by ID, loading from DB if not cached."""
        # Check cache first
        if session_id in self._sessions_cache:
            return self._sessions_cache[session_id]

        # Load from database
        db = await get_database()
        conn = await db.get_connection()
        cursor = await conn.execute(
            "SELECT id, created_at, updated_at, title FROM sessions WHERE id = ?",
            (session_id,),
        )
        row = await cursor.fetchone()
        if not row:
            return None

        # Load messages for this session
        msg_cursor = await conn.execute(
            """
            SELECT role, content, tool_call_id, tool_name, metadata
            FROM messages
            WHERE session_id = ?
            ORDER BY created_at ASC
            """,
            (session_id,),
        )
        msg_rows = await msg_cursor.fetchall()

        messages = []
        for mr in msg_rows:
            messages.append(Message(
                role=mr["role"],
                content=mr["content"],
                tool_call_id=mr["tool_call_id"],
                name=mr["tool_name"],
            ))

        session = Session(
            id=row["id"],
            messages=messages,
            created_at=datetime.fromisoformat(row["created_at"]),
            updated_at=datetime.fromisoformat(row["updated_at"]),
            title=row["title"],
        )
        self._sessions_cache[session_id] = session
        return session

    async def get_or_create_session(self, session_id: str | None = None) -> Session:
        """Get an existing session or create a new one."""
        if session_id:
            session = await self.get_session(session_id)
            if session:
                return session
        return await self.create_session()

    async def _persist_message(
        self,
        session: Session,
        role: str,
        content: str | None,
        tool_call_id: str | None = None,
        tool_name: str | None = None,
        metadata: dict | None = None,
    ) -> None:
        """Persist a message to the database."""
        db = await get_database()
        conn = await db.get_connection()
        await conn.execute(
            """
            INSERT INTO messages (session_id, role, content, tool_call_id, tool_name, metadata)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                session.id,
                role,
                content,
                tool_call_id,
                tool_name,
                json.dumps(metadata) if metadata else None,
            ),
        )
        # Update session timestamp
        await conn.execute(
            "UPDATE sessions SET updated_at = datetime('now') WHERE id = ?",
            (session.id,),
        )
        session.updated_at = datetime.now()
        await conn.commit()

    async def build_messages(self, session: Session, user_input: str) -> list[Message]:
        """
        Build the full message list for an LLM call.

        Includes:
          1. System prompt (with persistent memory context)
          2. Conversation history (trimmed to max_messages)
          3. Current user message
        """
        # Get persistent memory context
        memory_context = await self._memory_store.get_context_summary()

        # Get RAG context from vector store (semantic search)
        rag_context = ""
        if self._vector_store:
            try:
                rag_context = await self._vector_store.get_context_for_query(user_input)
            except Exception as e:
                logger.warning("Vector store context retrieval failed: %s", e)

        # Build system message with memory + RAG injection
        combined_context = memory_context if memory_context else "No stored memories yet."
        if rag_context:
            combined_context += "\n\n" + rag_context

        system_content = SYSTEM_PROMPT.format(memory_context=combined_context)
        system_msg = Message(role="system", content=system_content)

        # Trim conversation history to stay within limits
        history = session.messages[-self._max_messages:]

        # Current user message
        user_msg = Message(role="user", content=user_input)

        # Add user message to session history and persist
        session.messages.append(user_msg)
        await self._persist_message(session, role="user", content=user_input)

        return [system_msg] + history + [user_msg]

    async def add_assistant_message(self, session: Session, content: str) -> None:
        """Record an assistant response in the session and persist it."""
        session.messages.append(Message(role="assistant", content=content))
        await self._persist_message(session, role="assistant", content=content)

        # Auto-title: if this is the first exchange, generate a title
        user_msgs = [m for m in session.messages if m.role == "user"]
        assistant_msgs = [m for m in session.messages if m.role == "assistant"]
        if len(user_msgs) == 1 and len(assistant_msgs) == 1 and session.title == "New Conversation":
            await self._auto_title_session(session, user_msgs[0].content or "")

    async def add_tool_result(
        self, session: Session, tool_call_id: str, tool_name: str, result: str
    ) -> None:
        """Record a tool call result in the session and persist it."""
        session.messages.append(
            Message(role="tool", content=result, tool_call_id=tool_call_id, name=tool_name)
        )
        await self._persist_message(
            session,
            role="tool",
            content=result,
            tool_call_id=tool_call_id,
            tool_name=tool_name,
        )

    async def _auto_title_session(self, session: Session, first_message: str) -> None:
        """Generate a short title from the first user message."""
        # Simple heuristic: take the first 40 chars of the user message
        title = first_message.strip()
        if len(title) > 40:
            title = title[:37] + "..."
        if not title:
            title = "New Conversation"

        session.title = title
        db = await get_database()
        conn = await db.get_connection()
        await conn.execute(
            "UPDATE sessions SET title = ? WHERE id = ?",
            (title, session.id),
        )
        await conn.commit()
        logger.debug("Auto-titled session %s: %s", session.id, title)

    async def get_history(self, session_id: str) -> list[dict]:
        """Get message history for a session (for API/UI)."""
        session = await self.get_session(session_id)
        if not session:
            return []
        return [
            {
                "role": msg.role,
                "content": msg.content,
                "tool_call_id": msg.tool_call_id,
                "name": msg.name,
            }
            for msg in session.messages
            if msg.role in ("user", "assistant")
        ]

    async def list_sessions(self) -> list[dict]:
        """List all sessions from the database."""
        db = await get_database()
        conn = await db.get_connection()
        cursor = await conn.execute(
            """
            SELECT s.id, s.title, s.created_at, s.updated_at,
                   (SELECT COUNT(*) FROM messages WHERE session_id = s.id) as message_count
            FROM sessions s
            ORDER BY s.updated_at DESC
            LIMIT 100
            """
        )
        rows = await cursor.fetchall()
        return [
            {
                "id": row["id"],
                "title": row["title"],
                "created_at": row["created_at"],
                "updated_at": row["updated_at"],
                "message_count": row["message_count"],
            }
            for row in rows
        ]

    async def delete_session(self, session_id: str) -> bool:
        """Delete a session and all its messages."""
        db = await get_database()
        conn = await db.get_connection()
        cursor = await conn.execute(
            "DELETE FROM sessions WHERE id = ?", (session_id,)
        )
        await conn.commit()

        # Remove from cache
        self._sessions_cache.pop(session_id, None)

        deleted = cursor.rowcount > 0
        if deleted:
            logger.info("Deleted session: %s", session_id)
        return deleted

    async def rename_session(self, session_id: str, new_title: str) -> bool:
        """Rename a session."""
        db = await get_database()
        conn = await db.get_connection()
        cursor = await conn.execute(
            "UPDATE sessions SET title = ?, updated_at = datetime('now') WHERE id = ?",
            (new_title, session_id),
        )
        await conn.commit()

        # Update cache
        if session_id in self._sessions_cache:
            self._sessions_cache[session_id].title = new_title

        return cursor.rowcount > 0
