"""
SQLite database setup and schema management.

Handles database initialization, table creation, and provides
an async connection factory for all database operations.
"""

import aiosqlite
import logging
from pathlib import Path

logger = logging.getLogger(__name__)

# ── Schema ──────────────────────────────────────────────────────────────────

SCHEMA_SQL = """
-- Conversation sessions
CREATE TABLE IF NOT EXISTS sessions (
    id              TEXT PRIMARY KEY,
    created_at      TEXT NOT NULL DEFAULT (datetime('now')),
    updated_at      TEXT NOT NULL DEFAULT (datetime('now')),
    title           TEXT DEFAULT 'New Conversation'
);

-- Messages within sessions
CREATE TABLE IF NOT EXISTS messages (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id      TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
    role            TEXT NOT NULL,  -- 'user', 'assistant', 'system', 'tool'
    content         TEXT,
    tool_call_id    TEXT,
    tool_name       TEXT,
    metadata        TEXT,  -- JSON blob for extra info
    created_at      TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX IF NOT EXISTS idx_messages_session ON messages(session_id, created_at);

-- Persistent user memories
CREATE TABLE IF NOT EXISTS memories (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    key             TEXT NOT NULL UNIQUE,
    value           TEXT NOT NULL,
    category        TEXT DEFAULT 'general',  -- 'preference', 'project', 'general'
    source          TEXT DEFAULT 'user',      -- who created: 'user', 'inferred'
    created_at      TEXT NOT NULL DEFAULT (datetime('now')),
    updated_at      TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX IF NOT EXISTS idx_memories_category ON memories(category);

-- Audit log for all actions
CREATE TABLE IF NOT EXISTS audit_log (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id      TEXT,
    plugin_name     TEXT NOT NULL,
    action_name     TEXT NOT NULL,
    parameters      TEXT,  -- JSON blob
    result          TEXT,  -- JSON blob
    risk_tier       INTEGER NOT NULL DEFAULT 0,
    status          TEXT NOT NULL DEFAULT 'success',  -- 'success', 'error', 'denied', 'confirmed'
    error_message   TEXT,
    duration_ms     REAL,
    created_at      TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX IF NOT EXISTS idx_audit_created ON audit_log(created_at);
CREATE INDEX IF NOT EXISTS idx_audit_plugin ON audit_log(plugin_name);
"""


class Database:
    """Async SQLite database manager."""

    def __init__(self, db_path: Path):
        self._db_path = db_path
        self._db: aiosqlite.Connection | None = None

    async def initialize(self) -> None:
        """Create database and tables if they don't exist."""
        self._db_path.parent.mkdir(parents=True, exist_ok=True)
        self._db = await aiosqlite.connect(str(self._db_path))
        self._db.row_factory = aiosqlite.Row

        # Enable WAL mode for better concurrent read performance
        await self._db.execute("PRAGMA journal_mode=WAL")
        await self._db.execute("PRAGMA foreign_keys=ON")

        # Create schema
        await self._db.executescript(SCHEMA_SQL)
        await self._db.commit()

        logger.info("Database initialized at %s", self._db_path)

    async def get_connection(self) -> aiosqlite.Connection:
        """Get the database connection."""
        if self._db is None:
            await self.initialize()
        return self._db  # type: ignore

    async def close(self) -> None:
        """Close the database connection."""
        if self._db:
            await self._db.close()
            self._db = None
            logger.info("Database connection closed")


# Singleton
_database: Database | None = None


async def get_database() -> Database:
    """Get the database singleton, initializing if needed."""
    global _database
    if _database is None:
        from aron.config import get_settings
        settings = get_settings()
        _database = Database(settings.db_path)
        await _database.initialize()
    return _database
