"""
Text-to-Speech engine.

Primary: edge-tts (Microsoft Edge neural voices — best quality, free)
Fallback: pyttsx3 (Windows SAPI5 — fully offline)

Privacy: Generated audio is played immediately and not stored.
"""

import asyncio
import io
import logging
import tempfile
import os
from pathlib import Path
from typing import Optional

logger = logging.getLogger(__name__)


# ── Edge-TTS (Primary — high quality neural voices) ─────────────────────────


async def speak_edge_tts(
    text: str,
    voice: str = "en-US-GuyNeural",
    rate: str = "+0%",
    volume: str = "+0%",
) -> Optional[bytes]:
    """
    Generate speech audio using edge-tts.

    Args:
        text: Text to speak
        voice: Edge TTS voice name (e.g., en-US-GuyNeural, en-US-JennyNeural)
        rate: Speed adjustment (e.g., "+10%", "-20%")
        volume: Volume adjustment

    Returns:
        MP3 audio bytes, or None on error.
    """
    if not text.strip():
        return None

    try:
        import edge_tts

        communicate = edge_tts.Communicate(text, voice, rate=rate, volume=volume)

        audio_chunks = []
        async for chunk in communicate.stream():
            if chunk["type"] == "audio":
                audio_chunks.append(chunk["data"])

        if audio_chunks:
            audio_data = b"".join(audio_chunks)
            logger.info("Edge-TTS generated %d bytes for: '%s...'", len(audio_data), text[:40])
            return audio_data
        else:
            logger.warning("Edge-TTS produced no audio for: '%s...'", text[:40])
            return None

    except Exception as e:
        logger.error("Edge-TTS error: %s", e)
        return None


async def speak_edge_tts_to_file(
    text: str,
    output_path: str,
    voice: str = "en-US-GuyNeural",
) -> bool:
    """Generate speech and save to file."""
    audio = await speak_edge_tts(text, voice=voice)
    if audio:
        Path(output_path).write_bytes(audio)
        return True
    return False


# ── pyttsx3 (Fallback — fully offline via Windows SAPI5) ────────────────────


def speak_pyttsx3(text: str, rate: int = 175) -> bool:
    """
    Speak text using pyttsx3 (Windows SAPI5).
    Synchronous — blocks until speech is complete.

    Args:
        text: Text to speak
        rate: Words per minute (default 175)

    Returns:
        True on success, False on error.
    """
    if not text.strip():
        return False

    try:
        import pyttsx3

        engine = pyttsx3.init()
        engine.setProperty("rate", rate)
        engine.setProperty("volume", 0.9)

        # Try to use a better voice if available
        voices = engine.getProperty("voices")
        for v in voices:
            if "zira" in v.name.lower() or "david" in v.name.lower():
                engine.setProperty("voice", v.id)
                break

        engine.say(text)
        engine.runAndWait()
        engine.stop()

        logger.info("pyttsx3 spoke: '%s...'", text[:40])
        return True

    except Exception as e:
        logger.error("pyttsx3 error: %s", e)
        return False


# ── Unified TTS interface ───────────────────────────────────────────────────


async def speak(
    text: str,
    engine: str = "edge-tts",
    voice: str = "en-US-GuyNeural",
) -> Optional[bytes]:
    """
    Speak text using the configured TTS engine.

    Args:
        text: Text to speak
        engine: 'edge-tts' or 'pyttsx3'
        voice: Voice name for edge-tts

    Returns:
        Audio bytes (for edge-tts) or None (pyttsx3 plays directly).
    """
    if engine == "edge-tts":
        audio = await speak_edge_tts(text, voice=voice)
        if audio:
            return audio
        # Fallback to pyttsx3 if edge-tts fails
        logger.warning("Edge-TTS failed, falling back to pyttsx3")

    # pyttsx3 plays directly (no audio bytes returned)
    loop = asyncio.get_event_loop()
    await loop.run_in_executor(None, speak_pyttsx3, text)
    return None


async def play_audio_bytes(audio_data: bytes) -> None:
    """
    Play MP3 audio bytes through the system speaker.
    Uses a temp file + system player approach.
    """
    tmp_path = None
    try:
        # Write to temp file
        with tempfile.NamedTemporaryFile(suffix=".mp3", delete=False) as tmp:
            tmp.write(audio_data)
            tmp_path = tmp.name

        # Play using Windows media player
        import subprocess
        proc = await asyncio.create_subprocess_exec(
            "powershell",
            "-NoProfile", "-NonInteractive", "-Command",
            f'(New-Object Media.SoundPlayer "{tmp_path}").PlaySync()',
            stdout=asyncio.subprocess.DEVNULL,
            stderr=asyncio.subprocess.DEVNULL,
        )
        await proc.wait()

    except Exception as e:
        # Fallback: try ffplay or any available player
        logger.warning("Primary audio player failed (%s), trying alternative...", e)
        try:
            if tmp_path:
                os.startfile(tmp_path)
                await asyncio.sleep(2)  # Give time to play
        except Exception:
            logger.error("No audio player available")
    finally:
        # Clean up temp file
        if tmp_path:
            try:
                os.unlink(tmp_path)
            except Exception:
                pass


# ── Voice listing ───────────────────────────────────────────────────────────


async def list_edge_voices(language: str = "en") -> list[dict]:
    """List available edge-tts voices for a language."""
    try:
        import edge_tts
        voices = await edge_tts.list_voices()
        filtered = [
            {"name": v["ShortName"], "gender": v["Gender"], "locale": v["Locale"]}
            for v in voices
            if v["Locale"].startswith(language)
        ]
        return filtered
    except Exception as e:
        logger.error("Failed to list voices: %s", e)
        return []
