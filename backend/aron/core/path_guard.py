"""
Path Guard — filesystem path scoping and traversal protection.

Every plugin that touches the filesystem must resolve user/AI-supplied paths
through `resolve_safe_path()` before doing anything with them. This is a
security boundary, not a convenience helper — it must fail closed.

Two layers of protection:
  1. A hard-coded, always-on blocklist of OS/system directories and
     credential/secret file patterns. This applies regardless of config and
     cannot be disabled via settings.
  2. A configurable workspace allowlist (ARON_WORKSPACE_DIRS). If set
     (non-empty), only paths inside one of these roots are permitted at all.

Symlinks and `..` traversal are neutralized by resolving to a real,
canonical path before any containment check — the check is performed on
the resolved path, not the string the caller supplied.
"""

import os
import platform
from pathlib import Path

from aron.config import get_settings


class PathSecurityError(Exception):
    """Raised when a path fails security validation. Always treat as a
    hard stop — never retried, never partially honored."""


def _windows_env_roots() -> list[Path]:
    roots = []
    for env_name in ("WINDIR", "SystemRoot", "ProgramFiles", "ProgramFiles(x86)", "ProgramData"):
        value = os.environ.get(env_name)
        if value:
            roots.append(Path(value))
    return roots


def _blocked_roots() -> list[Path]:
    """Absolute directories that are always off-limits, regardless of
    workspace configuration."""
    home = Path.home()
    roots: list[Path] = []

    if platform.system() == "Windows":
        roots.extend(_windows_env_roots())
    else:
        for p in ("/etc", "/usr", "/bin", "/sbin", "/boot", "/System", "/Library", "/root", "/var/db", "/opt"):
            roots.append(Path(p))

    # Universally sensitive locations under the user's home directory,
    # regardless of OS.
    for sub in (
        ".ssh", ".aws", ".gnupg", ".azure", ".kube",
        "AppData/Roaming/Microsoft/Credentials",
        "AppData/Local/Microsoft/Credentials",
    ):
        roots.append(home / sub)

    return roots


# Filename/path fragments that flag a credential-shaped target even if it's
# not under one of the blocked roots above (e.g. a stray private key copied
# into a project folder).
_SENSITIVE_NAME_FRAGMENTS = (
    "id_rsa", "id_ed25519", "id_ecdsa", ".pem", ".ppk",
    "login data", "cookies.sqlite", "known_hosts",
    ".git/config", "credentials.json", ".npmrc", ".pypirc",
)


def _is_within(path: Path, root: Path) -> bool:
    return path == root or root in path.parents


def resolve_safe_path(raw_path: str, *, must_exist: bool = False) -> Path:
    """
    Validate and canonicalize a path supplied by the user or the model.

    Raises PathSecurityError on any violation. Returns the resolved,
    absolute Path on success — callers should use the returned Path, not
    re-derive one from `raw_path`.
    """
    if not raw_path or not raw_path.strip():
        raise PathSecurityError("No path provided.")

    try:
        candidate = Path(raw_path).expanduser()
        resolved = candidate.resolve(strict=False)
    except Exception as e:
        raise PathSecurityError(f"Invalid path: {raw_path!r} ({e})") from e

    # ── Layer 1: always-blocked system/credential locations ─────────────
    for blocked in _blocked_roots():
        try:
            blocked_resolved = blocked.resolve(strict=False)
        except Exception:
            continue
        if _is_within(resolved, blocked_resolved):
            raise PathSecurityError(
                f"'{resolved}' is a protected system/credential location and cannot be accessed."
            )

    lowered = str(resolved).lower()
    for fragment in _SENSITIVE_NAME_FRAGMENTS:
        if fragment in lowered:
            raise PathSecurityError(
                f"'{resolved}' matches a protected credential/secret pattern and cannot be accessed."
            )

    # ── Layer 2: configurable workspace allowlist ────────────────────────
    settings = get_settings()
    allowed_roots_raw = settings.workspace_dirs or []
    if allowed_roots_raw:
        allowed_roots = []
        for p in allowed_roots_raw:
            try:
                allowed_roots.append(Path(p).expanduser().resolve(strict=False))
            except Exception:
                continue
        if not any(_is_within(resolved, root) for root in allowed_roots):
            allowed_str = ", ".join(str(r) for r in allowed_roots) or "(none configured)"
            raise PathSecurityError(
                f"'{resolved}' is outside Aron's allowed workspace ({allowed_str}). "
                f"Add it via ARON_WORKSPACE_DIRS to allow access."
            )

    if must_exist and not resolved.exists():
        raise PathSecurityError(f"Path does not exist: {resolved}")

    return resolved
