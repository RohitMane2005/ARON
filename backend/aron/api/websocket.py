"""
WebSocket endpoint for real-time chat communication.

Handles:
  - User text messages
  - Streamed AI responses
  - Permission confirmation requests/responses
  - Action progress updates

SECURITY: connections must present a valid auth token (see api/ws_auth.py)
before being accepted, and confirmation responses are resolved purely by
opaque token — never by client-supplied plugin/action/parameters. See
core/confirmation_store.py and core/plugin_executor.py for why.
"""

import json
import logging
import traceback
from typing import Any

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from aron.api.ws_auth import authenticate_websocket

logger = logging.getLogger(__name__)

router = APIRouter()


class ConnectionManager:
    """Manages active WebSocket connections."""

    def __init__(self):
        self.active_connections: list[WebSocket] = []

    async def connect(self, websocket: WebSocket):
        await websocket.accept()
        self.active_connections.append(websocket)
        logger.info("WebSocket client connected. Total: %d", len(self.active_connections))

    def disconnect(self, websocket: WebSocket):
        if websocket in self.active_connections:
            self.active_connections.remove(websocket)
        logger.info("WebSocket client disconnected. Total: %d", len(self.active_connections))

    async def send_json(self, websocket: WebSocket, data: dict):
        """Send JSON message to a specific client."""
        await websocket.send_json(data)

    async def broadcast(self, data: dict):
        """Send to all connected clients."""
        for connection in self.active_connections:
            try:
                await connection.send_json(data)
            except Exception:
                pass


# Singleton connection manager
manager = ConnectionManager()


def _get_intent_router():
    """Lazy import to avoid circular imports."""
    from aron.main import get_app_state
    return get_app_state()["intent_router"]


@router.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket):
    """
    Main WebSocket endpoint for chat.

    Message format (client → server):
    {
        "type": "message",
        "content": "user's message text",
        "session_id": "optional session ID"
    }

    {
        "type": "confirm",
        "session_id": "...",
        "token": "...",
        "approved": true/false
    }

    Response format (server → client):
    {
        "type": "response" | "confirm_request" | "error" | "status",
        "content": "...",
        "session_id": "...",
        "actions": [...],
        "provider": "groq",
        "model": "llama-3.3-70b"
    }
    """
    if not await authenticate_websocket(websocket):
        # Reject WITHOUT accepting — accepting first would let a rejected
        # client still exchange messages before the close takes effect.
        await websocket.close(code=4401)
        return

    await manager.connect(websocket)

    try:
        while True:
            # Receive message from client
            raw = await websocket.receive_text()

            try:
                data = json.loads(raw)
            except json.JSONDecodeError:
                await manager.send_json(websocket, {
                    "type": "error",
                    "content": "Invalid JSON message",
                })
                continue

            msg_type = data.get("type", "message")

            if msg_type == "message":
                await _handle_message(websocket, data)
            elif msg_type == "confirm":
                await _handle_confirmation(websocket, data)
            elif msg_type == "stop":
                await _handle_stop(websocket, data)
            elif msg_type == "vision_analyze":
                await _handle_vision_analyze(websocket, data)
            elif msg_type == "ping":
                await manager.send_json(websocket, {"type": "pong"})
            else:
                await manager.send_json(websocket, {
                    "type": "error",
                    "content": f"Unknown message type: {msg_type}",
                })

    except WebSocketDisconnect:
        manager.disconnect(websocket)
    except Exception as e:
        logger.error("WebSocket error: %s\n%s", e, traceback.format_exc())
        manager.disconnect(websocket)


async def _handle_message(websocket: WebSocket, data: dict):
    """Handle a user text message."""
    content = data.get("content", "").strip()
    session_id = data.get("session_id")

    if not content:
        await manager.send_json(websocket, {
            "type": "error",
            "content": "Empty message",
        })
        return

    # ── State: THINKING ──────────────────────────────────────────────────
    await manager.send_json(websocket, {
        "type": "state_changed",
        "content": "thinking",
        "state": "THINKING",
    })
    await manager.send_json(websocket, {
        "type": "status",
        "content": "thinking",
    })

    try:
        intent_router = _get_intent_router()

        # Track whether we started streaming tokens
        streaming_started = False
        streamed_text = ""

        async def _on_agent_step(step_event: dict):
            phase = step_event.get("phase")
            if phase == "executing":
                tool_label = step_event.get("action_name") or step_event.get("tool_name", "tool")
                await manager.send_json(websocket, {
                    "type": "state_changed",
                    "content": f"executing_{tool_label}",
                    "state": "EXECUTING",
                })
                await manager.send_json(websocket, {
                    "type": "status",
                    "content": f"Executing: {tool_label.replace('_', ' ').title()}...",
                })
            elif phase == "observed":
                await manager.send_json(websocket, {
                    "type": "state_changed",
                    "content": "thinking",
                    "state": "THINKING",
                })

        async def _on_stream_token(token: str):
            nonlocal streaming_started, streamed_text
            if not streaming_started:
                streaming_started = True
                await manager.send_json(websocket, {
                    "type": "stream_start",
                    "session_id": session_id,
                })
                await manager.send_json(websocket, {
                    "type": "state_changed",
                    "content": "speaking",
                    "state": "SPEAKING",
                })
            streamed_text += token
            await manager.send_json(websocket, {
                "type": "stream_token",
                "content": token,
                "session_id": session_id,
            })

        result = await intent_router.process(
            user_input=content,
            session_id=session_id,
            on_step_callback=_on_agent_step,
            on_stream_token=_on_stream_token,
            preset_name=data.get("preset"),
        )

        # Check if confirmation is needed
        if result.get("confirm_required"):
            cr = result["confirm_required"]
            # ── State: IDLE (waiting for user confirmation) ───────────
            await manager.send_json(websocket, {
                "type": "state_changed",
                "content": "awaiting_confirmation",
                "state": "IDLE",
            })
            await manager.send_json(websocket, {
                "type": "confirm_request",
                "content": cr["message"],
                "session_id": result["session_id"],
                "token": cr.get("token", ""),
                "plugin_name": cr.get("plugin_name", ""),
                "action_name": cr.get("action_name", ""),
                "parameters": cr.get("parameters", {}),
                "risk_tier": cr.get("risk_tier", 2),
                "action_description": cr.get("action_description", ""),
            })
        elif streaming_started:
            # ── Streaming completed — send stream_end with full text ──
            await manager.send_json(websocket, {
                "type": "stream_end",
                "content": result["response"],
                "session_id": result["session_id"],
                "actions": result.get("actions", []),
                "provider": result.get("provider", ""),
                "model": result.get("model", ""),
            })

            # ── Generate & Stream TTS Audio ──────────────────────────
            try:
                import base64
                import re
                from aron.voice.tts import speak
                from aron.config import get_settings
                settings = get_settings()
                clean_text = re.sub(r'[*_`#\[\]]', '', result["response"]).strip()
                if clean_text:
                    audio_bytes = await speak(
                        text=clean_text,
                        engine=settings.tts_engine,
                        voice=settings.tts_voice,
                    )
                    if audio_bytes:
                        audio_b64 = base64.b64encode(audio_bytes).decode("ascii")
                        await manager.send_json(websocket, {
                            "type": "tts_audio",
                            "data": audio_b64,
                            "format": "mp3",
                        })
            except Exception as tts_err:
                logger.warning("TTS generation error: %s", tts_err)
        else:
            # ── Non-streaming response (tool-use results, etc.) ──────
            # ── State: SPEAKING ──────────────────────────────────────
            await manager.send_json(websocket, {
                "type": "state_changed",
                "content": "speaking",
                "state": "SPEAKING",
            })
            await manager.send_json(websocket, {
                "type": "response",
                "content": result["response"],
                "session_id": result["session_id"],
                "actions": result.get("actions", []),
                "provider": result.get("provider", ""),
                "model": result.get("model", ""),
            })

            # ── Generate & Stream TTS Audio ──────────────────────────
            try:
                import base64
                import re
                from aron.voice.tts import speak
                from aron.config import get_settings
                settings = get_settings()
                clean_text = re.sub(r'[*_`#\[\]]', '', result["response"]).strip()
                if clean_text:
                    audio_bytes = await speak(
                        text=clean_text,
                        engine=settings.tts_engine,
                        voice=settings.tts_voice,
                    )
                    if audio_bytes:
                        audio_b64 = base64.b64encode(audio_bytes).decode("ascii")
                        await manager.send_json(websocket, {
                            "type": "tts_audio",
                            "data": audio_b64,
                            "format": "mp3",
                        })
            except Exception as tts_err:
                logger.warning("TTS generation error: %s", tts_err)

    except Exception as e:
        logger.error("Error processing message: %s\n%s", e, traceback.format_exc())
        # ── State: ERROR ─────────────────────────────────────────────
        await manager.send_json(websocket, {
            "type": "state_changed",
            "content": "error",
            "state": "ERROR",
        })
        await manager.send_json(websocket, {
            "type": "error",
            "content": f"Sorry, something went wrong: {str(e)}",
        })


async def _handle_stop(websocket: WebSocket, data: dict):
    """
    Kill-switch: cancel any pending confirmation for this session so a
    stale confirm_request the user no longer intends to approve can't be
    actioned later, and tell the UI to reset to idle. This does not
    interrupt an action already mid-execution (those are individually
    timeout-bounded), but it does close the main outstanding risk — an old
    confirmation sitting in the UI getting approved after the user meant
    to stop.
    """
    session_id = data.get("session_id")
    try:
        from aron.main import get_app_state
        state = get_app_state()
        confirmation_store = state.get("confirmation_store")
        if confirmation_store and session_id:
            stale_tokens = [
                t for t, e in list(confirmation_store._pending.items())
                if e.session_id == session_id
            ]
            for t in stale_tokens:
                confirmation_store._pending.pop(t, None)
    except Exception as e:
        logger.warning("Stop handler error: %s", e)

    await manager.send_json(websocket, {
        "type": "state_changed",
        "content": "stopped",
        "state": "IDLE",
    })


async def _handle_confirmation(websocket: WebSocket, data: dict):
    """
    Handle a user's confirmation response.

    SECURITY: only `token` (opaque, server-issued) identifies which pending
    action is being approved/denied. plugin_name/action_name/parameters are
    never accepted here even if a client sends them — see
    core/confirmation_store.py.
    """
    session_id = data.get("session_id")
    token = data.get("token", "")
    approved = bool(data.get("approved", False))

    if not token:
        await manager.send_json(websocket, {
            "type": "error",
            "content": "Missing confirmation token.",
        })
        return

    try:
        intent_router = _get_intent_router()
        result = await intent_router.handle_confirmation(
            session_id=session_id,
            token=token,
            approved=approved,
        )

        await manager.send_json(websocket, {
            "type": "response",
            "content": result["response"],
            "session_id": result["session_id"],
            "actions": result.get("actions", []),
        })

        try:
            import base64
            import re
            from aron.voice.tts import speak
            from aron.config import get_settings
            settings = get_settings()
            clean_text = re.sub(r'[*_`#\[\]]', '', result["response"]).strip()
            if clean_text:
                audio_bytes = await speak(
                    text=clean_text,
                    engine=settings.tts_engine,
                    voice=settings.tts_voice,
                )
                if audio_bytes:
                    audio_b64 = base64.b64encode(audio_bytes).decode("ascii")
                    await manager.send_json(websocket, {
                        "type": "tts_audio",
                        "data": audio_b64,
                        "format": "mp3",
                    })
        except Exception as tts_err:
            logger.warning("TTS audio generation error on confirmation: %s", tts_err)

    except Exception as e:
        logger.error("Error handling confirmation: %s", e)
        await manager.send_json(websocket, {
            "type": "error",
            "content": f"Error processing confirmation: {str(e)}",
        })


async def _handle_vision_analyze(websocket: WebSocket, data: dict):
    """
    Handle a screen capture + vision analysis request.

    Message format (client → server):
    {
        "type": "vision_analyze",
        "image": "<base64 JPEG string>",
        "prompt": "What's on my screen?",
        "session_id": "optional"
    }
    """
    image_b64 = data.get("image", "")
    prompt = data.get("prompt", "Describe what you see on this screen and suggest what I might want to do next.")
    session_id = data.get("session_id")

    if not image_b64:
        await manager.send_json(websocket, {
            "type": "error",
            "content": "No image data provided for vision analysis.",
        })
        return

    # ── Validate image size ──────────────────────────────────────────────
    from aron.config import get_settings
    settings = get_settings()
    image_size_mb = len(image_b64) * 3 / 4 / (1024 * 1024)  # approx decoded size
    if image_size_mb > settings.vision_max_image_size_mb:
        await manager.send_json(websocket, {
            "type": "error",
            "content": f"Image too large ({image_size_mb:.1f}MB). Max is {settings.vision_max_image_size_mb}MB.",
        })
        return

    # ── State: THINKING ──────────────────────────────────────────────────
    await manager.send_json(websocket, {
        "type": "state_changed",
        "content": "thinking",
        "state": "THINKING",
    })
    await manager.send_json(websocket, {
        "type": "status",
        "content": "thinking",
    })

    try:
        from aron.main import get_app_state
        state = get_app_state()
        provider_manager = state["provider_manager"]

        # Get a vision-capable provider
        provider = provider_manager.get_provider()
        if not provider.supports_vision():
            # Try the primary provider explicitly (Groq supports vision)
            from aron.ai.groq_provider import GroqProvider
            for p in [provider_manager.get_provider("groq"), provider_manager.get_provider()]:
                if p and p.supports_vision():
                    provider = p
                    break

        if not provider.supports_vision():
            await manager.send_json(websocket, {
                "type": "error",
                "content": "No vision-capable AI provider is available. Please configure a Groq API key.",
            })
            return

        result = await provider.complete_with_vision(
            image_base64=image_b64,
            prompt=prompt,
            max_tokens=4096,
        )

        # ── State: SPEAKING ──────────────────────────────────────────────
        await manager.send_json(websocket, {
            "type": "state_changed",
            "content": "speaking",
            "state": "SPEAKING",
        })
        await manager.send_json(websocket, {
            "type": "response",
            "content": result.content or "I couldn't analyze the screen image.",
            "session_id": session_id or "",
            "provider": result.provider,
            "model": result.model,
        })

    except Exception as e:
        logger.error("Vision analysis error: %s\n%s", e, traceback.format_exc())
        await manager.send_json(websocket, {
            "type": "state_changed",
            "content": "error",
            "state": "ERROR",
        })
        await manager.send_json(websocket, {
            "type": "error",
            "content": f"Vision analysis failed: {str(e)}",
        })
