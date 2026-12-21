"""
Speech-to-Text engine using faster-whisper.

Uses CTranslate2 backend for ~4x faster inference than OpenAI's whisper.
Supports GPU (CUDA) and CPU. Model is loaded once and reused.

Privacy: Audio is transcribed in-memory and never persisted.
"""

import io
import logging
import time
from pathlib import Path
from typing import Optional

import numpy as np

logger = logging.getLogger(__name__)

# Singleton model instance
_model = None
_model_name: str = ""


def _resolve_device(device_pref: str) -> str:
    """Resolve 'auto' device to 'cuda' or 'cpu'."""
    if device_pref == "auto":
        try:
            import torch
            return "cuda" if torch.cuda.is_available() else "cpu"
        except ImportError:
            return "cpu"
    return device_pref


def _get_compute_type(device: str) -> str:
    """Choose optimal compute type for the device."""
    if device == "cuda":
        return "float16"  # Fast on GPU
    return "int8"  # Fast on CPU with quantization


def load_model(model_name: str = "large-v3", device: str = "auto") -> None:
    """
    Load the Whisper model. Called once at startup.

    Args:
        model_name: One of tiny, base, small, medium, large-v3
        device: 'auto', 'cpu', or 'cuda'
    """
    global _model, _model_name
    if _model is not None and _model_name == model_name:
        logger.info("Whisper model already loaded: %s", model_name)
        return

    resolved_device = _resolve_device(device)
    compute_type = _get_compute_type(resolved_device)

    logger.info(
        "Loading Whisper model: %s (device=%s, compute=%s)...",
        model_name, resolved_device, compute_type,
    )

    try:
        from faster_whisper import WhisperModel

        start = time.time()
        _model = WhisperModel(
            model_name,
            device=resolved_device,
            compute_type=compute_type,
        )
        elapsed = time.time() - start
        _model_name = model_name
        logger.info("Whisper model loaded in %.1fs", elapsed)

    except Exception as e:
        logger.error("Failed to load Whisper model: %s", e)
        _model = None
        raise


def transcribe_audio(
    audio_data: np.ndarray,
    sample_rate: int = 16000,
    language: Optional[str] = None,
) -> dict:
    """
    Transcribe audio data to text.

    Args:
        audio_data: NumPy array of audio samples (float32, mono)
        sample_rate: Sample rate of the audio (default 16000)
        language: Optional language code (e.g., 'en'). None = auto-detect.

    Returns:
        {
            "text": "transcribed text",
            "language": "en",
            "confidence": 0.95,
            "duration_seconds": 3.2,
            "segments": [...]
        }
    """
    if _model is None:
        return {
            "text": "",
            "error": "Whisper model not loaded. Call load_model() first.",
        }

    # Ensure float32 mono
    if audio_data.dtype != np.float32:
        audio_data = audio_data.astype(np.float32)

    # Normalize if needed
    if audio_data.max() > 1.0:
        audio_data = audio_data / 32768.0

    start = time.time()

    try:
        segments, info = _model.transcribe(
            audio_data,
            beam_size=5,
            language=language,
            vad_filter=True,         # Filter out silence
            vad_parameters=dict(
                min_silence_duration_ms=500,
                speech_pad_ms=200,
            ),
        )

        # Collect segments
        text_parts = []
        segment_list = []
        for segment in segments:
            text_parts.append(segment.text.strip())
            segment_list.append({
                "start": round(segment.start, 2),
                "end": round(segment.end, 2),
                "text": segment.text.strip(),
                "avg_logprob": round(segment.avg_logprob, 3),
            })

        full_text = " ".join(text_parts).strip()
        elapsed = time.time() - start

        logger.info(
            "Transcribed %.1fs audio → '%s' (%.2fs, lang=%s)",
            info.duration, full_text[:60], elapsed, info.language,
        )

        return {
            "text": full_text,
            "language": info.language,
            "language_probability": round(info.language_probability, 3),
            "duration_seconds": round(info.duration, 2),
            "processing_time": round(elapsed, 2),
            "segments": segment_list,
        }

    except Exception as e:
        logger.error("Transcription error: %s", e)
        return {
            "text": "",
            "error": str(e),
        }


def transcribe_file(filepath: str, language: Optional[str] = None) -> dict:
    """Transcribe an audio file."""
    if _model is None:
        return {"text": "", "error": "Whisper model not loaded."}

    try:
        start = time.time()
        segments, info = _model.transcribe(
            filepath,
            beam_size=5,
            language=language,
            vad_filter=True,
        )

        text_parts = [seg.text.strip() for seg in segments]
        full_text = " ".join(text_parts).strip()
        elapsed = time.time() - start

        return {
            "text": full_text,
            "language": info.language,
            "duration_seconds": round(info.duration, 2),
            "processing_time": round(elapsed, 2),
        }

    except Exception as e:
        return {"text": "", "error": str(e)}


def is_loaded() -> bool:
    """Check if the Whisper model is loaded."""
    return _model is not None


def get_model_info() -> dict:
    """Get info about the loaded model."""
    return {
        "loaded": _model is not None,
        "model_name": _model_name if _model else None,
    }
