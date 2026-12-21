"""
File Indexer — Index workspace files for semantic search and RAG.

Scans workspace directories, extracts text content from supported
file types, chunks them, and stores in the VectorStore for retrieval.
"""

import logging
import mimetypes
import os
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

# File types we can index
_TEXT_EXTENSIONS = {
    ".py", ".js", ".ts", ".tsx", ".jsx", ".java", ".kt", ".go", ".rs",
    ".c", ".cpp", ".h", ".hpp", ".cs", ".rb", ".php", ".swift",
    ".md", ".txt", ".rst", ".yaml", ".yml", ".toml", ".json", ".xml",
    ".html", ".css", ".scss", ".sql", ".sh", ".ps1", ".bat", ".cmd",
    ".env", ".cfg", ".ini", ".conf", ".gitignore", ".dockerfile",
    ".r", ".R", ".m", ".lua", ".vim", ".el",
}

# Directories to skip
_SKIP_DIRS = {
    "node_modules", ".git", "__pycache__", ".venv", "venv", ".env",
    "dist", "build", ".next", ".nuxt", "target", ".gradle",
    ".idea", ".vscode", ".vs", "coverage", ".tox", ".mypy_cache",
    ".pytest_cache", ".ruff_cache", "egg-info", ".eggs",
}

# Max file size to index (1 MB)
_MAX_FILE_SIZE = 1_048_576

# Chunk size for splitting files
_CHUNK_SIZE = 500  # characters
_CHUNK_OVERLAP = 100


@dataclass
class IndexedFile:
    """Record of an indexed file."""
    path: str
    size: int
    modified_at: str
    chunks: int
    file_type: str


class FileIndexer:
    """Indexes workspace files for semantic search."""

    def __init__(self, vector_store):
        """
        Args:
            vector_store: VectorStore instance for storing embeddings
        """
        self._vector_store = vector_store
        self._indexed_files: dict[str, IndexedFile] = {}

    async def index_directory(
        self,
        directory: str | Path,
        extensions: set[str] | None = None,
        max_files: int = 500,
    ) -> dict[str, Any]:
        """
        Recursively index all supported files in a directory.

        Returns summary statistics.
        """
        directory = Path(directory)
        if not directory.exists():
            return {"error": f"Directory not found: {directory}", "files_indexed": 0}

        allowed_ext = extensions or _TEXT_EXTENSIONS
        files_found = 0
        files_indexed = 0
        chunks_created = 0
        errors = []

        for root, dirs, files in os.walk(directory):
            # Skip ignored directories
            dirs[:] = [d for d in dirs if d not in _SKIP_DIRS]

            for filename in files:
                if files_found >= max_files:
                    break

                filepath = Path(root) / filename
                ext = filepath.suffix.lower()

                if ext not in allowed_ext:
                    continue

                if filepath.stat().st_size > _MAX_FILE_SIZE:
                    continue

                files_found += 1

                try:
                    new_chunks = await self._index_file(filepath)
                    if new_chunks > 0:
                        files_indexed += 1
                        chunks_created += new_chunks
                except Exception as e:
                    errors.append(f"{filepath}: {e}")

            if files_found >= max_files:
                break

        logger.info(
            "Indexed %d/%d files from %s (%d chunks)",
            files_indexed, files_found, directory, chunks_created,
        )

        return {
            "directory": str(directory),
            "files_found": files_found,
            "files_indexed": files_indexed,
            "chunks_created": chunks_created,
            "errors": errors[:10],  # Cap error list
        }

    async def _index_file(self, filepath: Path) -> int:
        """Index a single file, returning the number of chunks created."""
        path_str = str(filepath)
        stat = filepath.stat()
        modified = datetime.fromtimestamp(stat.st_mtime).isoformat()

        # Skip if already indexed and not modified
        existing = self._indexed_files.get(path_str)
        if existing and existing.modified_at == modified:
            return 0

        # Read file content
        try:
            content = filepath.read_text(encoding="utf-8", errors="replace")
        except Exception as e:
            logger.debug("Cannot read %s: %s", filepath, e)
            return 0

        if not content.strip():
            return 0

        # Chunk the content
        chunks = self._chunk_text(content, filepath.name)

        # Store chunks in vector store
        texts = [c["text"] for c in chunks]
        metadatas = [c["metadata"] for c in chunks]

        await self._vector_store.add_batch(
            texts=texts,
            metadatas=metadatas,
            source="file",
        )

        # Record
        self._indexed_files[path_str] = IndexedFile(
            path=path_str,
            size=stat.st_size,
            modified_at=modified,
            chunks=len(chunks),
            file_type=filepath.suffix,
        )

        return len(chunks)

    def _chunk_text(
        self,
        content: str,
        filename: str,
    ) -> list[dict[str, Any]]:
        """Split text into overlapping chunks with metadata."""
        chunks = []
        lines = content.split("\n")

        current_chunk: list[str] = []
        current_len = 0
        chunk_start_line = 1

        for i, line in enumerate(lines, 1):
            current_chunk.append(line)
            current_len += len(line) + 1  # +1 for newline

            if current_len >= _CHUNK_SIZE:
                chunk_text = "\n".join(current_chunk)
                chunks.append({
                    "text": f"[{filename}:{chunk_start_line}-{i}]\n{chunk_text}",
                    "metadata": {
                        "filename": filename,
                        "start_line": chunk_start_line,
                        "end_line": i,
                        "type": "file_chunk",
                    },
                })

                # Overlap: keep last few lines
                overlap_lines = max(1, _CHUNK_OVERLAP // 50)
                current_chunk = current_chunk[-overlap_lines:]
                current_len = sum(len(l) + 1 for l in current_chunk)
                chunk_start_line = i - overlap_lines + 1

        # Final chunk
        if current_chunk:
            chunk_text = "\n".join(current_chunk)
            chunks.append({
                "text": f"[{filename}:{chunk_start_line}-{len(lines)}]\n{chunk_text}",
                "metadata": {
                    "filename": filename,
                    "start_line": chunk_start_line,
                    "end_line": len(lines),
                    "type": "file_chunk",
                },
            })

        return chunks

    async def reindex_file(self, filepath: str | Path) -> int:
        """Force reindex a specific file."""
        filepath = Path(filepath)
        # Remove old entry
        path_str = str(filepath)
        self._indexed_files.pop(path_str, None)
        return await self._index_file(filepath)

    def get_indexed_files(self) -> list[dict[str, Any]]:
        """Get list of all indexed files."""
        return [
            {
                "path": f.path,
                "size": f.size,
                "modified_at": f.modified_at,
                "chunks": f.chunks,
                "file_type": f.file_type,
            }
            for f in self._indexed_files.values()
        ]

    def get_stats(self) -> dict[str, Any]:
        """Get indexing statistics."""
        by_type: dict[str, int] = {}
        total_chunks = 0
        for f in self._indexed_files.values():
            by_type[f.file_type] = by_type.get(f.file_type, 0) + 1
            total_chunks += f.chunks

        return {
            "total_files": len(self._indexed_files),
            "total_chunks": total_chunks,
            "by_file_type": by_type,
        }
