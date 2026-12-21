"""
Persistent memory store.

Stores durable facts about the user: preferences, project paths, known settings.
Rule: only store facts that are (a) stated by the user, (b) durable, (c) not sensitive.
"""

import json
import logging
from datetime import datetime

from aron.memory.database import get_database

logger = logging.getLogger(__name__)


class MemoryStore:
    """CRUD operations for persistent user memories."""

    async def save(self, key: str, value: str, category: str = "general", source: str = "user") -> None:
        """Save or update a memory."""
        db = await get_database()
        conn = await db.get_connection()
        await conn.execute(
            """
            INSERT INTO memories (key, value, category, source, updated_at)
            VALUES (?, ?, ?, ?, datetime('now'))
            ON CONFLICT(key) DO UPDATE SET
                value = excluded.value,
                category = excluded.category,
                source = excluded.source,
                updated_at = datetime('now')
            """,
            (key, value, category, source),
        )
        await conn.commit()
        logger.debug("Memory saved: %s = %s", key, value)

    async def get(self, key: str) -> str | None:
        """Get a memory by key."""
        db = await get_database()
        conn = await db.get_connection()
        cursor = await conn.execute(
            "SELECT value FROM memories WHERE key = ?", (key,)
        )
        row = await cursor.fetchone()
        return row["value"] if row else None

    async def get_by_category(self, category: str) -> list[dict]:
        """Get all memories in a category."""
        db = await get_database()
        conn = await db.get_connection()
        cursor = await conn.execute(
            "SELECT key, value, category, source, created_at, updated_at FROM memories WHERE category = ? ORDER BY updated_at DESC",
            (category,),
        )
        rows = await cursor.fetchall()
        return [dict(row) for row in rows]

    async def get_all(self) -> list[dict]:
        """Get all memories."""
        db = await get_database()
        conn = await db.get_connection()
        cursor = await conn.execute(
            "SELECT key, value, category, source, created_at, updated_at FROM memories ORDER BY updated_at DESC"
        )
        rows = await cursor.fetchall()
        return [dict(row) for row in rows]

    async def delete(self, key: str) -> bool:
        """Delete a memory. Returns True if it existed."""
        db = await get_database()
        conn = await db.get_connection()
        cursor = await conn.execute("DELETE FROM memories WHERE key = ?", (key,))
        await conn.commit()
        return cursor.rowcount > 0

    async def search(self, query: str) -> list[dict]:
        """Search memories by key or value (simple LIKE search)."""
        db = await get_database()
        conn = await db.get_connection()
        pattern = f"%{query}%"
        cursor = await conn.execute(
            """
            SELECT key, value, category, source, created_at, updated_at
            FROM memories
            WHERE key LIKE ? OR value LIKE ?
            ORDER BY updated_at DESC
            """,
            (pattern, pattern),
        )
        rows = await cursor.fetchall()
        return [dict(row) for row in rows]

    async def get_context_summary(self) -> str:
        """
        Get a concise summary of user memories for injecting into AI context.
        This helps the AI 'remember' user preferences and known facts.
        """
        memories = await self.get_all()
        if not memories:
            return ""

        lines = ["Known user facts:"]
        for mem in memories[:20]:  # Cap at 20 to avoid context bloat
            lines.append(f"- {mem['key']}: {mem['value']}")
        return "\n".join(lines)
