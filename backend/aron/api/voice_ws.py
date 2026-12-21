"""
Voice WebSocket endpoint.

Handles the full voice pipeline:
  1. Client sends 'voice_start' → backend starts mic recording
  2. Backend captures audio with silence detection
  3. Audio → faster-whisper STT → text
  4. Text → intent_router → response
  5. Response → edge-tts TTS → audio bytes sent back
  6. State events emitted throughout for HUD animations

Also supports receiving raw audio chunks from the frontend
for browser-based mic capture (Tauri).
"""

import asyncio
import base64
import json
import logging
import traceback

import numpy as np
from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from aron.config import get_settings

logger = logging.getLogger(__name__)

router = APIRouter()


def _get_intent_router():
    from aron.main import get_app_state
    return get_app_state()["intent_router"]


@router.websocket("/ws/voice")
async def voice_websocket(websocket: WebSocket):
    """
    Voice WebSocket endpoint.

    Client messages:
        {"type": "voice_start"}                  — Start mic recording (backend mic)
        {"type": "voice_stop"}                   — Stop mic recording
        {"type": "voice_cancel"}                 — Cancel recording
        {"type": "audio_chunk", "data": "base64"} — Send audio from browser mic

    Server messages:
        {"type": "state_changed", "state": "LISTENING"}
        {"type": "transcription", "text": "...", "language": "en"}
        {"type": "state_changed", "state": "THINKING"}
        {"type": "state_changed", "state": "SPEAKING"}
        {"type": "tts_audio", "data": "base64", "format": "mp3"}
        {"type": "state_changed", "state": "IDLE"}
        {"type": "response", "content": "...", ...}
        {"type": "error", "content": "..."}
    """
    from aron.api.ws_auth import authenticate_websocket
    if not await authenticate_websocket(websocket):
        await websocket.close(code=4401)
        return

    await websocket.accept()
    logger.info("Voice WebSocket connected")

    settings = get_settings()
    audio_capture = None
    browser_audio_chunks: list[bytes] = []

    try:
        while True:
            raw = await websocket.receive_text()
            try:
                data = json.loads(raw)
            except json.JSONDecodeError:
                await websocket.send_json({"type": "error", "content": "Invalid JSON"})
                continue

            msg_type = data.get("type", "")

            # ── Start backend mic recording ─────────────────────────────
            if msg_type == "voice_start":
                try:
                    from aron.voice.audio_capture import AudioCapture, wait_for_recording_end

                    # Emit LISTENING state
                    await websocket.send_json({
                        "type": "state_changed",
                        "state": "LISTENING",
                        "content": "listening",
                    })

                    audio_capture = AudioCapture(
                        sample_rate=settings.audio_sample_rate,
                        silence_duration=settings.silence_duration,
                    )

                    # Audio level callback (send to frontend for waveform)
                    async def send_level(level: float):
                        try:
                            await websocket.send_json({
                                "type": "audio_level",
                                "level": round(level, 3),
                            })
                        except Exception:
                            pass

                    started = audio_capture.start(auto_stop=True)
                    if not started:
                        await websocket.send_json({
                            "type": "error",
                            "content": "Failed to start microphone. Check audio device.",
                        })
                        continue

                    # Wait for recording to finish (silence auto-stop)
                    await wait_for_recording_end(audio_capture)

                    # Get captured audio
                    audio_data = audio_capture.stop()
                    audio_capture = None

                    if audio_data is None or len(audio_data) < settings.audio_sample_rate * 0.3:
                        await websocket.send_json({
                            "type": "state_changed",
                            "state": "IDLE",
                            "content": "no_speech",
                        })
                        continue

                    # Process the captured audio
                    await _process_voice_input(
                        websocket, audio_data, settings
                    )

                except Exception as e:
                    logger.error("Voice start error: %s\n%s", e, traceback.format_exc())
                    await websocket.send_json({
                        "type": "error",
                        "content": f"Voice error: {str(e)}",
                    })
                    await websocket.send_json({
                        "type": "state_changed",
                        "state": "ERROR",
                        "content": "error",
                    })

            # ── Stop recording manually ─────────────────────────────────
            elif msg_type == "voice_stop":
                if audio_capture and audio_capture.is_recording:
                    audio_data = audio_capture.stop()
                    audio_capture = None

                    if audio_data is not None and len(audio_data) > settings.audio_sample_rate * 0.3:
                        await _process_voice_input(websocket, audio_data, settings)
                    else:
                        await websocket.send_json({
                            "type": "state_changed",
                            "state": "IDLE",
                            "content": "no_speech",
                        })

            # ── Cancel recording ────────────────────────────────────────
            elif msg_type == "voice_cancel":
                if audio_capture:
                    audio_capture.cancel()
                    audio_capture = None
                browser_audio_chunks.clear()
                await websocket.send_json({
                    "type": "state_changed",
                    "state": "IDLE",
                    "content": "cancelled",
                })

            # ── Receive audio chunk from browser mic ────────────────────
            elif msg_type == "audio_chunk":
                audio_b64 = data.get("data", "")
                if audio_b64:
                    browser_audio_chunks.append(base64.b64decode(audio_b64))

            # ── Process accumulated browser audio ───────────────────────
            elif msg_type == "audio_complete":
                if browser_audio_chunks:
                    raw_audio = b"".join(browser_audio_chunks)
                    browser_audio_chunks.clear()

                    audio_data = np.frombuffer(raw_audio, dtype=np.float32)
                    if len(audio_data) > settings.audio_sample_rate * 0.3:
                        await _process_voice_input(websocket, audio_data, settings)
                    else:
                        await websocket.send_json({
                            "type": "state_changed",
                            "state": "IDLE",
                            "content": "no_speech",
                        })
                else:
                    await websocket.send_json({
                        "type": "error",
                        "content": "No audio data received",
                    })

    except WebSocketDisconnect:
        logger.info("Voice WebSocket disconnected")
        if audio_capture:
            audio_capture.cancel()
    except Exception as e:
        logger.error("Voice WebSocket error: %s\n%s", e, traceback.format_exc())
        if audio_capture:
            audio_capture.cancel()


async def _process_voice_input(
    websocket: WebSocket,
    audio_data: np.ndarray,
    settings,
) -> None:
    """
    Full voice pipeline:
    1. STT (audio → text)
    2. Intent routing (text → tool execution → response)
    3. TTS (response → audio)
    """

    # ── Step 1: Transcribe ──────────────────────────────────────────────
    await websocket.send_json({
        "type": "state_changed",
        "state": "UNDERSTANDING",
        "content": "transcribing",
    })

    from aron.voice.stt import transcribe_audio
    loop = asyncio.get_running_loop()
    result = await loop.run_in_executor(
        None,
        transcribe_audio,
        audio_data,
        settings.audio_sample_rate,
    )

    if not result.get("text"):
        await websocket.send_json({
            "type": "state_changed",
            "state": "IDLE",
            "content": "no_speech",
        })
        return

    user_text = result["text"]

    # Send transcription to frontend
    await websocket.send_json({
        "type": "transcription",
        "text": user_text,
        "language": result.get("language", "en"),
        "confidence": result.get("language_probability", 0),
    })

    # ── Step 2: Process through intent router ───────────────────────────
    await websocket.send_json({
        "type": "state_changed",
        "state": "THINKING",
        "content": "thinking",
    })

    try:
        intent_router = _get_intent_router()
        response = await intent_router.process(user_input=user_text)

        response_text = response.get("response", "")

        # Check for confirmation
        if response.get("confirm_required"):
            cr = response["confirm_required"]
            await websocket.send_json({
                "type": "state_changed",
                "state": "IDLE",
                "content": "awaiting_confirmation",
            })
            await websocket.send_json({
                "type": "confirm_request",
                "content": cr["message"],
                "session_id": response["session_id"],
                "plugin_name": cr.get("plugin_name", ""),
                "action_name": cr.get("action_name", ""),
                "parameters": cr.get("parameters", {}),
                "risk_tier": cr.get("risk_tier", 2),
            })
            return

        # Send text response
        await websocket.send_json({
            "type": "response",
            "content": response_text,
            "session_id": response.get("session_id", ""),
            "actions": response.get("actions", []),
            "provider": response.get("provider", ""),
            "model": response.get("model", ""),
        })

        # ── Step 3: TTS ─────────────────────────────────────────────────
        await websocket.send_json({
            "type": "state_changed",
            "state": "SPEAKING",
            "content": "speaking",
        })

        from aron.voice.tts import speak
        audio_bytes = await speak(
            text=response_text,
            engine=settings.tts_engine,
            voice=settings.tts_voice,
        )

        if audio_bytes:
            # Send audio back to frontend for playback
            audio_b64 = base64.b64encode(audio_bytes).decode("ascii")
            await websocket.send_json({
                "type": "tts_audio",
                "data": audio_b64,
                "format": "mp3",
            })

        # Done
        await websocket.send_json({
            "type": "state_changed",
            "state": "IDLE",
            "content": "complete",
        })

    except Exception as e:
        logger.error("Voice processing error: %s\n%s", e, traceback.format_exc())
        await websocket.send_json({
            "type": "state_changed",
            "state": "ERROR",
            "content": "error",
        })
        await websocket.send_json({
            "type": "error",
            "content": f"Processing error: {str(e)}",
        })
