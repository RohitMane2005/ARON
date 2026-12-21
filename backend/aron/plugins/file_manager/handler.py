"""
File Manager plugin handler.

Actions: list_files, read_file, create_file, create_folder, delete_file,
delete_folder, edit_file, replace_in_file, append_to_file, restore_file,
list_trash, empty_trash

SECURITY / SAFETY:
  - Every path is validated through core.path_guard.resolve_safe_path
    before use — no operation touches an unresolved/unvalidated path.
  - Deletes are SOFT deletes: the file/folder is moved into Aron's trash
    directory (never permanently removed) with a manifest entry recording
    where it came from, so it can be restored. Only `empty_trash` performs
    a real, irreversible delete, and it's a separate, higher-friction
    action from delete_file/delete_folder.
  - Overwriting edits (create_file on an existing file, edit_file,
    replace_in_file, append_to_file) snapshot the PRIOR content into trash
    first, so an AI-made edit can always be undone the same way a delete
    can.
"""

import json
import logging
import shutil
import uuid
from datetime import datetime
from pathlib import Path

from aron.config import get_settings
from aron.core.path_guard import resolve_safe_path, PathSecurityError

logger = logging.getLogger(__name__)

MAX_FILE_SIZE = 100 * 1024  # 100 KB max for reading file content
MAX_LIST_ITEMS = 100


def _format_bytes(b: int) -> str:
    for unit in ["B", "KB", "MB", "GB"]:
        if b < 1024.0:
            return f"{b:.1f} {unit}"
        b /= 1024.0
    return f"{b:.1f} TB"


def _err(e: PathSecurityError) -> dict:
    return {"success": False, "message": str(e), "blocked": True}


# ── Trash manifest helpers ───────────────────────────────────────────────

def _trash_dir() -> Path:
    d = get_settings().trash_dir
    d.mkdir(parents=True, exist_ok=True)
    return d


def _manifest_path() -> Path:
    return _trash_dir() / "manifest.json"


def _load_manifest() -> list[dict]:
    p = _manifest_path()
    if not p.exists():
        return []
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return []


def _save_manifest(entries: list[dict]) -> None:
    _manifest_path().write_text(json.dumps(entries, indent=2), encoding="utf-8")


def _trash_item(original: Path, kind: str, note: str = "") -> dict:
    """Move `original` into trash and record a manifest entry. Returns the
    manifest entry."""
    trash_id = uuid.uuid4().hex[:12]
    dest = _trash_dir() / f"{trash_id}__{original.name}"
    shutil.move(str(original), str(dest))

    entry = {
        "id": trash_id,
        "original_path": str(original),
        "trashed_path": str(dest),
        "kind": kind,  # "file", "folder", "edit-backup"
        "note": note,
        "trashed_at": datetime.now().isoformat(timespec="seconds"),
    }
    manifest = _load_manifest()
    manifest.append(entry)
    _save_manifest(manifest)
    return entry


def _backup_before_overwrite(path: Path, note: str) -> dict | None:
    """If `path` currently exists, snapshot it into trash before it gets
    overwritten. Returns the manifest entry, or None if there was nothing
    to back up."""
    if not path.exists() or not path.is_file():
        return None
    trash_id = uuid.uuid4().hex[:12]
    dest = _trash_dir() / f"{trash_id}__{path.name}"
    shutil.copy2(str(path), str(dest))
    entry = {
        "id": trash_id,
        "original_path": str(path),
        "trashed_path": str(dest),
        "kind": "edit-backup",
        "note": note,
        "trashed_at": datetime.now().isoformat(timespec="seconds"),
    }
    manifest = _load_manifest()
    manifest.append(entry)
    _save_manifest(manifest)
    return entry


# ── Browsing / reading ───────────────────────────────────────────────────

async def list_files(path: str) -> dict:
    """List files and folders in a directory."""
    try:
        dir_path = resolve_safe_path(path, must_exist=True)
    except PathSecurityError as e:
        return _err(e)

    if not dir_path.is_dir():
        return {"success": False, "message": f"Not a directory: {path}"}

    items = []
    try:
        for entry in sorted(dir_path.iterdir()):
            try:
                stat = entry.stat()
                items.append({
                    "name": entry.name,
                    "type": "folder" if entry.is_dir() else "file",
                    "size": _format_bytes(stat.st_size) if entry.is_file() else None,
                    "modified": datetime.fromtimestamp(stat.st_mtime).strftime("%Y-%m-%d %H:%M"),
                })
            except (PermissionError, OSError):
                items.append({"name": entry.name, "type": "unknown", "size": None, "modified": None})
            if len(items) >= MAX_LIST_ITEMS:
                break
    except PermissionError:
        return {"success": False, "message": f"Permission denied: {path}"}

    return {
        "success": True,
        "path": str(dir_path),
        "items": items,
        "message": f"Listed {len(items)} items in {dir_path.name}/",
    }


async def read_file(path: str) -> dict:
    """Read the contents of a text file."""
    try:
        file_path = resolve_safe_path(path, must_exist=True)
    except PathSecurityError as e:
        return _err(e)

    if not file_path.is_file():
        return {"success": False, "message": f"Not a file: {path}"}

    size = file_path.stat().st_size
    if size > MAX_FILE_SIZE:
        return {
            "success": False,
            "message": f"File too large to read ({_format_bytes(size)}, max {_format_bytes(MAX_FILE_SIZE)})",
        }

    try:
        content = file_path.read_text(encoding="utf-8", errors="replace")
    except Exception as e:
        return {"success": False, "message": f"Could not read file: {e}"}

    return {
        "success": True,
        "path": str(file_path),
        "content": content,
        "message": f"Read {file_path.name} ({_format_bytes(size)}, {len(content.splitlines())} lines)",
    }


# ── Creating ──────────────────────────────────────────────────────────────

async def create_file(path: str, content: str) -> dict:
    try:
        file_path = resolve_safe_path(path)
    except PathSecurityError as e:
        return _err(e)

    backup = _backup_before_overwrite(file_path, note="overwritten by create_file")

    try:
        file_path.parent.mkdir(parents=True, exist_ok=True)
        file_path.write_text(content, encoding="utf-8")
    except Exception as e:
        return {"success": False, "message": f"Could not create file: {e}"}

    return {
        "success": True,
        "path": str(file_path),
        "message": f"Created file: {file_path.name} ({_format_bytes(len(content.encode()))})"
                   + (" (previous content backed up to trash)" if backup else ""),
        "backup_id": backup["id"] if backup else None,
    }


async def create_folder(path: str) -> dict:
    try:
        folder_path = resolve_safe_path(path)
    except PathSecurityError as e:
        return _err(e)

    try:
        folder_path.mkdir(parents=True, exist_ok=True)
    except Exception as e:
        return {"success": False, "message": f"Could not create folder: {e}"}

    return {"success": True, "path": str(folder_path), "message": f"Created folder: {folder_path.name}"}


# ── Editing (with automatic backup) ──────────────────────────────────────

async def edit_file(path: str, content: str) -> dict:
    """Overwrite an existing file with new content. Prior content is
    snapshotted to trash first."""
    try:
        file_path = resolve_safe_path(path, must_exist=True)
    except PathSecurityError as e:
        return _err(e)

    if not file_path.is_file():
        return {"success": False, "message": f"Not a file: {path}"}

    backup = _backup_before_overwrite(file_path, note="overwritten by edit_file")

    try:
        file_path.write_text(content, encoding="utf-8")
    except Exception as e:
        return {"success": False, "message": f"Could not write file: {e}"}

    return {
        "success": True,
        "path": str(file_path),
        "message": f"Updated {file_path.name}" + (f" (previous version saved, backup_id={backup['id']})" if backup else ""),
        "backup_id": backup["id"] if backup else None,
    }


async def replace_in_file(path: str, target: str, replacement: str) -> dict:
    try:
        file_path = resolve_safe_path(path, must_exist=True)
    except PathSecurityError as e:
        return _err(e)

    try:
        current = file_path.read_text(encoding="utf-8", errors="replace")
    except Exception as e:
        return {"success": False, "message": f"Could not read file: {e}"}

    if target not in current:
        return {"success": False, "message": f"Target text not found in {file_path.name}"}

    backup = _backup_before_overwrite(file_path, note="modified by replace_in_file")

    updated = current.replace(target, replacement)
    try:
        file_path.write_text(updated, encoding="utf-8")
    except Exception as e:
        return {"success": False, "message": f"Could not write file: {e}"}

    return {
        "success": True,
        "path": str(file_path),
        "message": f"Replaced text in {file_path.name}" + (f" (backup_id={backup['id']})" if backup else ""),
        "backup_id": backup["id"] if backup else None,
    }


async def append_to_file(path: str, content: str) -> dict:
    try:
        file_path = resolve_safe_path(path, must_exist=True)
    except PathSecurityError as e:
        return _err(e)

    backup = _backup_before_overwrite(file_path, note="appended to by append_to_file")

    try:
        with open(file_path, "a", encoding="utf-8") as f:
            f.write(content)
    except Exception as e:
        return {"success": False, "message": f"Could not append to file: {e}"}

    return {
        "success": True,
        "path": str(file_path),
        "message": f"Appended to {file_path.name}" + (f" (backup_id={backup['id']})" if backup else ""),
        "backup_id": backup["id"] if backup else None,
    }


# ── Deleting (soft delete) ──────────────────────────────────────────────

async def delete_file(path: str) -> dict:
    """Move a file to Aron's trash. Not permanent — use restore_file to
    undo, or empty_trash to permanently remove."""
    try:
        file_path = resolve_safe_path(path, must_exist=True)
    except PathSecurityError as e:
        return _err(e)

    if not file_path.is_file():
        return {"success": False, "message": f"Not a file: {path}"}

    entry = _trash_item(file_path, kind="file")
    return {
        "success": True,
        "message": f"Moved {file_path.name} to trash (recoverable). trash_id={entry['id']}",
        "trash_id": entry["id"],
    }


async def delete_folder(path: str) -> dict:
    """Move a folder to Aron's trash. Not permanent — use restore_file to
    undo, or empty_trash to permanently remove."""
    try:
        folder_path = resolve_safe_path(path, must_exist=True)
    except PathSecurityError as e:
        return _err(e)

    if not folder_path.is_dir():
        return {"success": False, "message": f"Not a folder: {path}"}

    entry = _trash_item(folder_path, kind="folder")
    return {
        "success": True,
        "message": f"Moved folder {folder_path.name} to trash (recoverable). trash_id={entry['id']}",
        "trash_id": entry["id"],
    }


# ── Trash management ──────────────────────────────────────────────────────

async def list_trash() -> dict:
    manifest = _load_manifest()
    return {
        "success": True,
        "items": sorted(manifest, key=lambda e: e["trashed_at"], reverse=True),
        "message": f"{len(manifest)} item(s) in trash",
    }


async def restore_file(trash_id: str) -> dict:
    """Restore a soft-deleted or backed-up item to its original location."""
    manifest = _load_manifest()
    entry = next((e for e in manifest if e["id"] == trash_id), None)
    if entry is None:
        return {"success": False, "message": f"No trash item with id {trash_id}"}

    try:
        original = resolve_safe_path(entry["original_path"])
    except PathSecurityError as e:
        return _err(e)

    trashed_path = Path(entry["trashed_path"])
    if not trashed_path.exists():
        return {"success": False, "message": "Trashed item is missing on disk — cannot restore."}

    if original.exists():
        return {
            "success": False,
            "message": f"Cannot restore — something already exists at {original}. Move or delete it first.",
        }

    try:
        original.parent.mkdir(parents=True, exist_ok=True)
        if entry["kind"] == "edit-backup":
            shutil.copy2(str(trashed_path), str(original))
        else:
            shutil.move(str(trashed_path), str(original))
    except Exception as e:
        return {"success": False, "message": f"Could not restore: {e}"}

    if entry["kind"] != "edit-backup":
        manifest = [e for e in manifest if e["id"] != trash_id]
        _save_manifest(manifest)

    return {"success": True, "path": str(original), "message": f"Restored {original.name} to {original}"}


async def empty_trash(trash_id: str | None = None) -> dict:
    """PERMANENTLY delete one trash item (if trash_id given) or everything
    in trash (if omitted). This is the only irreversible delete path."""
    manifest = _load_manifest()

    if trash_id:
        entry = next((e for e in manifest if e["id"] == trash_id), None)
        if entry is None:
            return {"success": False, "message": f"No trash item with id {trash_id}"}
        targets = [entry]
    else:
        targets = manifest

    removed = 0
    for entry in targets:
        p = Path(entry["trashed_path"])
        try:
            if p.is_dir():
                shutil.rmtree(p, ignore_errors=True)
            elif p.exists():
                p.unlink()
            removed += 1
        except Exception as e:
            logger.warning("Could not permanently remove trash item %s: %s", entry["id"], e)

    remaining_ids = {e["id"] for e in targets}
    manifest = [e for e in manifest if e["id"] not in remaining_ids] if trash_id else []
    _save_manifest(manifest)

    return {"success": True, "message": f"Permanently removed {removed} item(s) from trash."}
