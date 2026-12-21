"""
WebSocket authentication.

THIS CLOSES THE "UNAUTHENTICATED LOCALHOST WEBSOCKET" HOLE.

Previously, the chat WebSocket had no authentication at all — any process
(including JavaScript running in a browser tab, since WebSocket upgrade
requests aren't subject to the same CORS restrictions as fetch/XHR) could
connect to ws://127.0.0.1:<port>/ws and, combined with the confirm-bypass
bug, execute arbitrary tools with no user interaction. See
core/confirmation_store.py and core/plugin_executor.py for the other half
of that fix.

A random token is generated once per backend process launch and written to
a local-only file under the user's data directory (never served over
HTTP/WS). Only the native Tauri shell — which has direct filesystem access,
unlike a web page — can read that file and pass the token back on connect.
A browser tab visiting an arbitrary website has no way to obtain it.

This is defense specific to "this is a personal desktop app talking to its
own local backend" — it is deliberately simple (a shared secret, not a full
auth system) because the threat model is drive-by/cross-origin abuse of a
localhost port, not multi-user access control.
"""

import hmac
import logging

from fastapi import WebSocket

from aron.config import get_settings

logger = logging.getLogger(__name__)

# Origins that are allowed to open a WebSocket at all, in addition to the
# token check below (defense in depth). Tauri's webview typically sends no
# Origin header (or a custom scheme) for local connections; browsers visiting
# a real website always send an http(s):// Origin, which is rejected here
# regardless of whether a valid token is somehow also present.
_ALLOWED_ORIGIN_PREFIXES = ("tauri://", "https://tauri.localhost")
_ALLOWED_DEV_ORIGINS = {"http://localhost:5173", "http://127.0.0.1:5173"}


def _origin_allowed(origin: str | None) -> bool:
    if origin is None:
        # No Origin header at all — normal for native app webviews and
        # non-browser clients. Allowed; the token check still applies.
        return True
    if origin in _ALLOWED_DEV_ORIGINS:
        return True
    return any(origin.startswith(p) for p in _ALLOWED_ORIGIN_PREFIXES)


async def authenticate_websocket(websocket: WebSocket) -> bool:
    """
    Call before `websocket.accept()`. Returns True if the connection should
    be allowed. If False, the caller must close the connection without
    ever accepting it (accepting first would let a rejected client still
    exchange a message or two).
    """
    settings = get_settings()
    expected = settings.ws_auth_token

    if not expected:
        # Should never happen in a normal run — main.py generates this at
        # startup. Fail closed: refuse all connections rather than silently
        # running unauthenticated.
        logger.error("No ws_auth_token configured — refusing WebSocket connection.")
        return False

    origin = websocket.headers.get("origin")
    if not _origin_allowed(origin):
        logger.warning("Rejected WebSocket connection from disallowed origin: %s", origin)
        return False

    supplied = websocket.query_params.get("auth", "")
    if not supplied or not hmac.compare_digest(supplied, expected):
        logger.warning("Rejected WebSocket connection with invalid/missing auth token.")
        return False

    return True
