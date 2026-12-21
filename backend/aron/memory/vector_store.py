"""
Vector Memory Store — Semantic search over memories and documents.

Uses sentence-transformers for local embeddings and a simple
numpy-based nearest-neighbor search (no external vector DB required).
Falls back to keyword search if sentence-transformers is unavailable.
"""

import json
import logging
import hashlib
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

import numpy as np

from aron.memory.database import get_database

logger = logging.getLogger(__name__)

# Embedding model — small, fast, runs on CPU
_DEFAULT_EMBEDDING_MODEL = "all-MiniLM-L6-v2"
_EMBEDDING_DIM = 384  # Dimension for all-MiniLM-L6-v2


@dataclass
class VectorEntry:
    """An entry in the vector store."""
    id: str
    text: str
    embedding: np.ndarray | None = None
    metadata: dict[str, Any] = field(default_factory=dict)
    source: str = ""  # "memory", "file", "document", "conversation"
    created_at: str = ""


@dataclass
class SearchResult:
    """A result from semantic search."""
    text: str
    score: float  # Cosine similarity (0–1)
    metadata: dict[str, Any] = field(default_factory=dict)
    source: str = ""
    id: str = ""


class VectorStore:
    """
    In-memory vector store with SQLite persistence for embeddings.
    Uses sentence-transformers for encoding text into embeddings.
    """

    def __init__(self):
        self._entries: dict[str, VectorEntry] = {}
        self._model = None
        self._model_name = _DEFAULT_EMBEDDING_MODEL
        self._model_available = None  # Lazy check

    def _load_model(self):
        """Lazy-load the embedding model."""
        if self._model is not None:
            return True
        if self._model_available is False:
            return False

        try:
            from sentence_transformers import SentenceTransformer
            self._model = SentenceTransformer(self._model_name)
            self._model_available = True
            logger.info("Loaded embedding model: %s", self._model_name)
            return True
        except ImportError:
            logger.warning(
                "sentence-transformers not installed. Vector search unavailable. "
                "Install with: pip install sentence-transformers"
            )
            self._model_available = False
            return False
        except Exception as e:
            logger.error("Failed to load embedding model: %s", e)
            self._model_available = False
            return False

    def _embed(self, texts: list[str]) -> np.ndarray | None:
        """Encode texts into embeddings."""
        if not self._load_model():
            return None
        return self._model.encode(texts, normalize_embeddings=True)

    def _text_hash(self, text: str) -> str:
        """Generate a stable ID from text content."""
        return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]

    async def add(
        self,
        text: str,
        metadata: dict[str, Any] | None = None,
        source: str = "memory",
        entry_id: str | None = None,
    ) -> str:
        """Add a text entry to the vector store."""
        entry_id = entry_id or self._text_hash(text)

        embedding = None
        embeddings = self._embed([text])
        if embeddings is not None:
            embedding = embeddings[0]

        entry = VectorEntry(
            id=entry_id,
            text=text,
            embedding=embedding,
            metadata=metadata or {},
            source=source,
            created_at=datetime.now().isoformat(),
        )
        self._entries[entry_id] = entry

        # Persist to SQLite
        await self._persist_entry(entry)
        return entry_id

    async def add_batch(
        self,
        texts: list[str],
        metadatas: list[dict] | None = None,
        source: str = "document",
    ) -> list[str]:
        """Add multiple entries efficiently in one batch."""
        if not texts:
            return []

        metadatas = metadatas or [{}] * len(texts)
        ids = [self._text_hash(t) for t in texts]

        # Batch encode
        embeddings = self._embed(texts)

        entries = []
        for i, (text, entry_id) in enumerate(zip(texts, ids)):
            embedding = embeddings[i] if embeddings is not None else None
            entry = VectorEntry(
                id=entry_id,
                text=text,
                embedding=embedding,
                metadata=metadatas[i],
                source=source,
                created_at=datetime.now().isoformat(),
            )
            self._entries[entry_id] = entry
            entries.append(entry)

        # Batch persist
        for entry in entries:
            await self._persist_entry(entry)

        logger.info("Added %d entries to vector store", len(entries))
        return ids

    async def search(
        self,
        query: str,
        top_k: int = 5,
        source_filter: str | None = None,
        min_score: float = 0.3,
    ) -> list[SearchResult]:
        """
        Search for entries similar to the query.
        Uses cosine similarity when embeddings are available,
        falls back to keyword matching otherwise.
        """
        query_embedding = self._embed([query])

        if query_embedding is not None:
            return self._vector_search(
                query_embedding[0], top_k, source_filter, min_score
            )
        else:
            return self._keyword_search(query, top_k, source_filter)

    def _vector_search(
        self,
        query_embedding: np.ndarray,
        top_k: int,
        source_filter: str | None,
        min_score: float,
    ) -> list[SearchResult]:
        """Semantic search using cosine similarity."""
        candidates = [
            e for e in self._entries.values()
            if e.embedding is not None
            and (source_filter is None or e.source == source_filter)
        ]

        if not candidates:
            return []

        # Stack embeddings and compute cosine similarity
        embeddings = np.array([e.embedding for e in candidates])
        similarities = embeddings @ query_embedding  # Dot product (normalized = cosine)

        # Sort by similarity
        scored = list(zip(candidates, similarities))
        scored.sort(key=lambda x: x[1], reverse=True)

        results = []
        for entry, score in scored[:top_k]:
            if score >= min_score:
                results.append(SearchResult(
                    text=entry.text,
                    score=float(score),
                    metadata=entry.metadata,
                    source=entry.source,
                    id=entry.id,
                ))

        return results

    def _keyword_search(
        self,
        query: str,
        top_k: int,
        source_filter: str | None,
    ) -> list[SearchResult]:
        """Fallback keyword search when embeddings are unavailable."""
        query_lower = query.lower()
        query_words = set(query_lower.split())

        scored = []
        for entry in self._entries.values():
            if source_filter and entry.source != source_filter:
                continue

            text_lower = entry.text.lower()
            # Simple scoring: count matching words
            text_words = set(text_lower.split())
            matching = query_words & text_words
            if matching:
                score = len(matching) / max(len(query_words), 1)
                # Boost for exact substring match
                if query_lower in text_lower:
                    score = min(score + 0.3, 1.0)
                scored.append((entry, score))

        scored.sort(key=lambda x: x[1], reverse=True)

        return [
            SearchResult(
                text=e.text,
                score=s,
                metadata=e.metadata,
                source=e.source,
                id=e.id,
            )
            for e, s in scored[:top_k]
        ]

    async def delete(self, entry_id: str) -> bool:
        """Remove an entry from the store."""
        if entry_id in self._entries:
            del self._entries[entry_id]
            # Remove from DB
            db = await get_database()
            conn = await db.get_connection()
            await conn.execute(
                "DELETE FROM vector_entries WHERE id = ?", (entry_id,)
            )
            await conn.commit()
            return True
        return False

    async def clear(self, source: str | None = None) -> int:
        """Clear entries, optionally by source."""
        if source:
            to_remove = [
                eid for eid, e in self._entries.items()
                if e.source == source
            ]
        else:
            to_remove = list(self._entries.keys())

        for eid in to_remove:
            del self._entries[eid]

        db = await get_database()
        conn = await db.get_connection()
        if source:
            await conn.execute(
                "DELETE FROM vector_entries WHERE source = ?", (source,)
            )
        else:
            await conn.execute("DELETE FROM vector_entries")
        await conn.commit()

        return len(to_remove)

    async def get_context_for_query(self, query: str, max_tokens: int = 2000) -> str:
        """
        Get relevant context for a query, formatted for injection into AI prompts.
        This is the main RAG entry point.
        """
        results = await self.search(query, top_k=5)
        if not results:
            return ""

        lines = ["Relevant context from memory and documents:"]
        total_chars = 0
        char_limit = max_tokens * 4  # Rough char-to-token ratio

        for r in results:
            entry_text = f"- [{r.source}] (relevance: {r.score:.2f}) {r.text}"
            if total_chars + len(entry_text) > char_limit:
                break
            lines.append(entry_text)
            total_chars += len(entry_text)

        return "\n".join(lines)

    # ── Persistence ──────────────────────────────────────────────────────

    async def _persist_entry(self, entry: VectorEntry) -> None:
        """Save an entry to SQLite."""
        db = await get_database()
        conn = await db.get_connection()

        embedding_blob = entry.embedding.tobytes() if entry.embedding is not None else None

        await conn.execute(
            """
            INSERT OR REPLACE INTO vector_entries
            (id, text, embedding, metadata, source, created_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                entry.id,
                entry.text,
                embedding_blob,
                json.dumps(entry.metadata),
                entry.source,
                entry.created_at,
            ),
        )
        await conn.commit()

    async def load_from_db(self) -> int:
        """Load all entries from SQLite into memory."""
        db = await get_database()
        conn = await db.get_connection()

        # Create table if it doesn't exist
        await conn.execute("""
            CREATE TABLE IF NOT EXISTS vector_entries (
                id TEXT PRIMARY KEY,
                text TEXT NOT NULL,
                embedding BLOB,
                metadata TEXT DEFAULT '{}',
                source TEXT DEFAULT 'memory',
                created_at TEXT NOT NULL DEFAULT (datetime('now'))
            )
        """)
        await conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_vector_source ON vector_entries(source)"
        )
        await conn.commit()

        cursor = await conn.execute(
            "SELECT id, text, embedding, metadata, source, created_at FROM vector_entries"
        )
        rows = await cursor.fetchall()

        count = 0
        for row in rows:
            embedding = None
            if row["embedding"]:
                try:
                    embedding = np.frombuffer(row["embedding"], dtype=np.float32)
                except Exception:
                    pass

            entry = VectorEntry(
                id=row["id"],
                text=row["text"],
                embedding=embedding,
                metadata=json.loads(row["metadata"] or "{}"),
                source=row["source"],
                created_at=row["created_at"],
            )
            self._entries[entry.id] = entry
            count += 1

        logger.info("Loaded %d vector entries from database", count)
        return count

    def get_stats(self) -> dict[str, Any]:
        """Get store statistics."""
        by_source: dict[str, int] = {}
        with_embeddings = 0
        for e in self._entries.values():
            by_source[e.source] = by_source.get(e.source, 0) + 1
            if e.embedding is not None:
                with_embeddings += 1

        return {
            "total_entries": len(self._entries),
            "with_embeddings": with_embeddings,
            "by_source": by_source,
            "embedding_model": self._model_name if self._model_available else "unavailable",
        }
