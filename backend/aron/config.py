"""
Aron configuration management.

Uses pydantic-settings to load configuration from environment variables
and .env file. API keys, paths, and runtime settings.
"""

from pathlib import Path
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings loaded from environment variables / .env file."""

    model_config = SettingsConfigDict(
        env_file=str(Path(__file__).resolve().parent.parent / ".env"),
        env_file_encoding="utf-8",
        env_prefix="ARON_",
        case_sensitive=False,
        extra="ignore",
    )

    # ── Server ──────────────────────────────────────────────────────────────
    host: str = "127.0.0.1"
    port: int = 8420
    debug: bool = False
    log_level: str = "INFO"

    # ── AI Providers ────────────────────────────────────────────────────────
    groq_api_key: str = ""
    openai_api_key: str = ""

    # Provider selection
    primary_provider: Literal["groq", "openai", "ollama", "anthropic", "gemini"] = "groq"
    fallback_provider: Literal["groq", "openai", "ollama", "anthropic", "gemini"] = "openai"

    # Model selection
    groq_model: str = "openai/gpt-oss-120b"
    openai_model: str = "gpt-4o-mini"
    ollama_model: str = "llama3.1:8b"
    anthropic_model: str = "claude-sonnet-4-20250514"
    gemini_model: str = "gemini-2.0-flash"

    # Ollama local inference
    ollama_base_url: str = "http://localhost:11434"
    ollama_vision_model: str = ""  # Leave empty to use ollama_model

    # Cloud API keys (new providers)
    anthropic_api_key: str = ""
    gemini_api_key: str = ""

    # Vision model for screen analysis (must support image input)
    groq_vision_model: str = "qwen/qwen3.6-27b"
    vision_max_image_size_mb: float = 4.0

    # Smart routing
    prefer_local: bool = True  # Prefer Ollama/local models when available
    max_cost_per_request: float | None = None  # USD limit per request (None = no limit)

    # ── Paths ───────────────────────────────────────────────────────────────
    data_dir: Path = Field(default_factory=lambda: Path.home() / ".aron")
    db_path: Path | None = None
    plugins_dir: Path | None = None

    # ── Memory ──────────────────────────────────────────────────────────────
    max_session_messages: int = 50
    max_persistent_memories: int = 1000

    # ── Security ────────────────────────────────────────────────────────────
    # Actions at or above this tier require confirmation
    confirm_tier: int = 2
    # Actions at or above this tier are blocked by default
    block_tier: int = 3

    # WebSocket connections must present this token (query param `?auth=`) to
    # be accepted. Generated at startup and written to a local-only file that
    # only the native Tauri shell reads — never served over HTTP/WS itself.
    # Overridable via ARON_WS_AUTH_TOKEN for advanced/dev setups.
    ws_auth_token: str | None = None

    # How long a pending confirmation token stays valid before it must be
    # re-proposed. Confirmations are single-use and session-bound regardless.
    confirm_token_ttl_seconds: int = 300

    # Simple sliding-window rate limit on plugin action execution, per
    # session — blunts scripted/automated abuse independent of the
    # confirmation and auth layers.
    rate_limit_max_actions: int = 20
    rate_limit_window_seconds: int = 60

    # Directories Aron's file tools are allowed to touch. Empty list = no
    # workspace restriction (NOT recommended). Sensitive OS/system locations
    # (see aron.core.path_guard) are blocked unconditionally regardless of
    # this setting.
    workspace_dirs: list[str] = Field(default_factory=lambda: [str(Path.home())])

    # Where soft-deleted files/folders and pre-edit backups are moved instead
    # of being permanently destroyed.
    trash_dir: Path | None = None

    # Hard cap on iterations for the supervised edit→test→fix dev-agent loop.
    dev_agent_max_iterations: int = 6

    # ── Voice Pipeline ──────────────────────────────────────────────────
    # Whisper model: tiny, base, small, medium, large-v3
    whisper_model: str = "large-v3"
    # Compute device: auto, cpu, cuda
    whisper_device: str = "auto"
    # TTS engine: edge-tts (best quality), pyttsx3 (offline fallback)
    tts_engine: str = "edge-tts"
    # Edge-TTS voice (see: edge-tts --list-voices)
    tts_voice: str = "en-US-GuyNeural"
    # Audio sample rate
    audio_sample_rate: int = 16000
    # Silence threshold (seconds) before stopping recording
    silence_duration: float = 1.5

    def model_post_init(self, __context) -> None:
        """Ensure data directory and derived paths exist."""
        self.data_dir.mkdir(parents=True, exist_ok=True)
        if self.db_path is None:
            self.db_path = self.data_dir / "aron.db"
        if self.plugins_dir is None:
            self.plugins_dir = Path(__file__).parent / "plugins"
        if self.trash_dir is None:
            self.trash_dir = self.data_dir / "trash"
        self.trash_dir.mkdir(parents=True, exist_ok=True)


# Singleton settings instance
_settings: Settings | None = None


def get_settings() -> Settings:
    """Get the application settings singleton."""
    global _settings
    if _settings is None:
        _settings = Settings()
    return _settings
