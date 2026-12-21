"""
Microphone audio capture using sounddevice.

Captures audio in chunks, detects silence for automatic stop,
and returns raw PCM float32 arrays ready for Whisper.

Privacy: Audio is held in memory only and never written to disk.
"""

import asyncio
import logging
import threading
from collections import deque
from typing import Callable, Optional

import numpy as np

logger = logging.getLogger(__name__)

# Default settings
DEFAULT_SAMPLE_RATE = 16000
DEFAULT_CHANNELS = 1
DEFAULT_BLOCK_SIZE = 1024  # ~64ms at 16kHz
SILENCE_THRESHOLD = 0.01  # RMS amplitude threshold for silence
DEFAULT_SILENCE_DURATION = 1.5  # Seconds of silence before auto-stop
MAX_RECORDING_SECONDS = 30  # Safety limit


class AudioCapture:
    """
    Captures audio from the microphone.

    Usage:
        capture = AudioCapture()
        capture.start()
        ...
        audio_data = capture.stop()  # Returns np.ndarray
    """

    def __init__(
        self,
        sample_rate: int = DEFAULT_SAMPLE_RATE,
        channels: int = DEFAULT_CHANNELS,
        silence_duration: float = DEFAULT_SILENCE_DURATION,
    ):
        self.sample_rate = sample_rate
        self.channels = channels
        self.silence_duration = silence_duration
        self._stream = None
        self._buffer: list[np.ndarray] = []
        self._is_recording = False
        self._silence_counter = 0.0
        self._has_speech = False  # Track if any speech was detected
        self._on_audio_level: Optional[Callable[[float], None]] = None
        self._lock = threading.Lock()

    @property
    def is_recording(self) -> bool:
        return self._is_recording

    def start(
        self,
        auto_stop: bool = True,
        on_audio_level: Optional[Callable[[float], None]] = None,
    ) -> bool:
        """
        Start recording from the microphone.

        Args:
            auto_stop: If True, automatically stop after silence is detected.
            on_audio_level: Callback receiving RMS level (0.0–1.0) per block.

        Returns:
            True if recording started successfully.
        """
        if self._is_recording:
            logger.warning("Already recording")
            return False

        try:
            import sounddevice as sd
        except ImportError:
            logger.error("sounddevice not installed")
            return False

        self._buffer = []
        self._is_recording = True
        self._silence_counter = 0.0
        self._has_speech = False
        self._on_audio_level = on_audio_level
        self._auto_stop = auto_stop

        def callback(indata, frames, time_info, status):
            if status:
                logger.warning("Audio stream status: %s", status)

            if not self._is_recording:
                return

            # Copy the data
            chunk = indata[:, 0].copy() if self.channels == 1 else indata.copy()

            with self._lock:
                self._buffer.append(chunk)

            # Calculate RMS level
            rms = float(np.sqrt(np.mean(chunk ** 2)))

            # Report audio level
            if self._on_audio_level:
                try:
                    self._on_audio_level(min(rms * 10, 1.0))  # Scale for visibility
                except Exception:
                    pass

            # Silence detection
            if auto_stop:
                if rms > SILENCE_THRESHOLD:
                    self._has_speech = True
                    self._silence_counter = 0.0
                else:
                    block_duration = frames / self.sample_rate
                    self._silence_counter += block_duration

                    # Auto-stop if speech was heard and silence exceeds threshold
                    if self._has_speech and self._silence_counter >= self.silence_duration:
                        logger.info("Auto-stop: silence detected (%.1fs)", self._silence_counter)
                        self._is_recording = False

            # Safety: max recording length
            total_samples = sum(len(b) for b in self._buffer)
            if total_samples / self.sample_rate > MAX_RECORDING_SECONDS:
                logger.warning("Auto-stop: max recording length reached")
                self._is_recording = False

        try:
            self._stream = sd.InputStream(
                samplerate=self.sample_rate,
                channels=self.channels,
                dtype="float32",
                blocksize=DEFAULT_BLOCK_SIZE,
                callback=callback,
            )
            self._stream.start()
            logger.info("Microphone recording started (rate=%d, silence=%.1fs)",
                       self.sample_rate, self.silence_duration)
            return True

        except Exception as e:
            logger.error("Failed to start recording: %s", e)
            self._is_recording = False
            return False

    def stop(self) -> Optional[np.ndarray]:
        """
        Stop recording and return the captured audio.

        Returns:
            NumPy array of float32 audio samples, or None if no audio.
        """
        self._is_recording = False

        if self._stream:
            try:
                self._stream.stop()
                self._stream.close()
            except Exception:
                pass
            self._stream = None

        with self._lock:
            if not self._buffer:
                return None

            audio = np.concatenate(self._buffer)
            self._buffer = []

        duration = len(audio) / self.sample_rate
        logger.info("Recording stopped: %.2fs of audio captured", duration)

        return audio

    def cancel(self) -> None:
        """Cancel recording and discard audio."""
        self._is_recording = False
        if self._stream:
            try:
                self._stream.stop()
                self._stream.close()
            except Exception:
                pass
            self._stream = None
        self._buffer = []
        logger.info("Recording cancelled")


async def wait_for_recording_end(capture: AudioCapture, poll_interval: float = 0.1) -> None:
    """Async helper: wait until recording stops (auto-stop or manual stop)."""
    while capture.is_recording:
        await asyncio.sleep(poll_interval)


def list_audio_devices() -> list[dict]:
    """List available audio input devices."""
    try:
        import sounddevice as sd
        devices = sd.query_devices()
        inputs = []
        for i, dev in enumerate(devices):
            if dev["max_input_channels"] > 0:
                inputs.append({
                    "id": i,
                    "name": dev["name"],
                    "channels": dev["max_input_channels"],
                    "sample_rate": dev["default_samplerate"],
                    "is_default": i == sd.default.device[0],
                })
        return inputs
    except Exception as e:
        logger.error("Failed to list audio devices: %s", e)
        return []
