"""
Aron — Main application entry point.

FastAPI app factory with startup/shutdown lifecycle.
Initializes all subsystems: AI providers, plugin registry,
permission engine, session manager, memory, and audit logging.
"""

import logging
import sys
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from aron.config import get_settings

# Global app state — accessible by API handlers
_app_state: dict = {}


def get_app_state() -> dict:
    """Get the shared application state."""
    return _app_state


def _ensure_ws_auth_token(settings, logger) -> None:
    """
    Generate (or load) the WebSocket auth token and write it to a
    local-only file. This file is the ONLY place the token is exposed —
    it is never served over HTTP/WS. The native Tauri shell reads it
    directly from disk (a web page cannot) and passes it back as a query
    param when opening the WebSocket. See api/ws_auth.py.
    """
    import secrets
    import stat

    if settings.ws_auth_token:
        # Explicitly configured (e.g. ARON_WS_AUTH_TOKEN for advanced/dev
        # setups) — respect it, still write the file so the frontend can
        # discover it the same way.
        token = settings.ws_auth_token
    else:
        token = secrets.token_urlsafe(32)
        settings.ws_auth_token = token

    token_path = settings.data_dir / "ws_token"
    token_path.write_text(token, encoding="utf-8")
    try:
        # Restrict to the owning user where the OS supports it (no-op on
        # Windows, which uses ACLs instead — the file still lives under the
        # user's own profile directory, not a world-readable location).
        token_path.chmod(stat.S_IRUSR | stat.S_IWUSR)
    except (NotImplementedError, OSError):
        pass

    logger.info("WebSocket auth token ready (%s)", token_path)


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Application startup and shutdown lifecycle."""
    settings = get_settings()

    # ── Configure logging ───────────────────────────────────────────────
    logging.basicConfig(
        level=getattr(logging, settings.log_level.upper(), logging.INFO),
        format="%(asctime)s | %(levelname)-7s | %(name)-30s | %(message)s",
        datefmt="%H:%M:%S",
        stream=sys.stdout,
    )
    logger = logging.getLogger("aron")
    logger.info("=" * 60)
    logger.info("  Aron — Local-First AI Desktop Copilot")
    logger.info("  Starting up...")
    logger.info("=" * 60)

    # ── Generate WebSocket auth token (local-file-only, never served) ───
    _ensure_ws_auth_token(settings, logger)

    # ── Initialize Database ─────────────────────────────────────────────
    from aron.memory.database import get_database
    db = await get_database()
    logger.info("Database ready: %s", settings.db_path)

    # ── Initialize Memory Store ─────────────────────────────────────────
    from aron.memory.memory_store import MemoryStore
    memory_store = MemoryStore()

    # ── Initialize Event Bus ────────────────────────────────────────────
    from aron.core.event_bus import get_event_bus
    event_bus = get_event_bus()
    logger.info("EventBus initialized")

    # ── Initialize Vector Store ─────────────────────────────────────────
    from aron.memory.vector_store import VectorStore
    vector_store = VectorStore()
    try:
        vec_count = await vector_store.load_from_db()
        logger.info("Vector store ready: %d entries", vec_count)
    except Exception as e:
        logger.warning("Vector store initialization error (non-fatal): %s", e)

    # ── Initialize Audit Logger ─────────────────────────────────────────
    from aron.memory.audit_logger import AuditLogger
    audit_logger = AuditLogger()

    # ── Initialize AI Providers ─────────────────────────────────────────
    from aron.ai.provider_manager import ProviderManager
    provider_manager = ProviderManager()
    logger.info("AI providers: %s", provider_manager.available_providers)

    # ── Initialize Hardware Detector & Model Catalog ─────────────────────
    from aron.ai.hardware_detector import HardwareDetector
    from aron.ai.model_catalog import ModelCatalog
    from aron.ai.smart_router import SmartRouter

    hardware_detector = HardwareDetector()
    hw_profile = hardware_detector.detect()
    logger.info("Hardware: %s", hardware_detector.get_summary().replace('\n', ' | '))

    model_catalog = ModelCatalog()

    # Auto-discover Ollama models if available
    ollama_provider = provider_manager.get_provider("ollama")
    if ollama_provider is not None:
        try:
            from aron.ai.ollama_provider import OllamaProvider
            if isinstance(ollama_provider, OllamaProvider):
                ollama_models = await ollama_provider.list_models()
                if ollama_models:
                    count = model_catalog.register_ollama_models(ollama_models)
                    logger.info("Discovered %d Ollama models", count)
        except Exception as e:
            logger.warning("Ollama model discovery failed: %s", e)

    smart_router = SmartRouter(
        catalog=model_catalog,
        hardware_detector=hardware_detector,
        available_providers=provider_manager.available_providers,
        prefer_local=settings.prefer_local,
        max_cost_per_request=settings.max_cost_per_request,
    )

    # ── Initialize MCP Client ───────────────────────────────────────────
    from aron.core.mcp_client import MCPClient, load_mcp_configs
    mcp_client = MCPClient()
    mcp_configs = load_mcp_configs()
    for mcp_cfg in mcp_configs:
        try:
            discovered = await mcp_client.connect_server(mcp_cfg)
            logger.info("MCP server '%s': %d tools", mcp_cfg.name, len(discovered))
        except Exception as e:
            logger.warning("MCP server '%s' failed: %s", mcp_cfg.name, e)

    # ── Initialize Plugin Registry ──────────────────────────────────────
    from aron.core.plugin_registry import PluginRegistry
    plugin_registry = PluginRegistry()
    await plugin_registry.discover_plugins(settings.plugins_dir)

    # ── Initialize Permission Engine ────────────────────────────────────
    from aron.core.permission_engine import PermissionEngine
    permission_engine = PermissionEngine()

    # ── Initialize Confirmation Store + Rate Limiter ─────────────────────
    from aron.core.confirmation_store import ConfirmationStore
    from aron.core.rate_limiter import RateLimiter
    confirmation_store = ConfirmationStore()
    rate_limiter = RateLimiter()

    # ── Initialize Plugin Executor ──────────────────────────────────────
    from aron.core.plugin_executor import PluginExecutor
    plugin_executor = PluginExecutor(
        registry=plugin_registry,
        permission_engine=permission_engine,
        audit_logger=audit_logger,
        confirmation_store=confirmation_store,
        rate_limiter=rate_limiter,
    )

    # ── Initialize Trace Logger ─────────────────────────────────────────
    from aron.core.trace_logger import TraceLogger
    trace_logger = TraceLogger()
    logger.info("Trace logger ready")

    # ── Initialize Agent Presets ────────────────────────────────────────
    from aron.core.agent_presets import PresetManager
    preset_manager = PresetManager()
    logger.info("Agent presets: %d loaded", len(preset_manager.list_presets()))

    # ── Initialize Session Manager ──────────────────────────────────────
    from aron.core.session_manager import SessionManager
    session_manager = SessionManager(
        memory_store=memory_store,
        vector_store=vector_store,
    )

    # ── Initialize Intent Router ────────────────────────────────────────
    from aron.core.intent_router import IntentRouter
    intent_router = IntentRouter(
        provider_manager=provider_manager,
        plugin_registry=plugin_registry,
        plugin_executor=plugin_executor,
        session_manager=session_manager,
        preset_manager=preset_manager,
        trace_logger=trace_logger,
        event_bus=event_bus,
        mcp_client=mcp_client,
    )

    # ── Initialize Voice Pipeline (STT) in Background ───────────────────
    async def _async_load_whisper():
        import asyncio
        loop = asyncio.get_running_loop()
        try:
            from aron.voice.stt import load_model as load_whisper
            await loop.run_in_executor(
                None,
                load_whisper,
                settings.whisper_model,
                settings.whisper_device,
            )
            logger.info("Voice STT ready: %s", settings.whisper_model)
        except Exception as e:
            logger.warning("Voice STT background load error: %s", e)

    import asyncio
    asyncio.create_task(_async_load_whisper())

    # ── Store in global state ───────────────────────────────────────────
    _app_state.update({
        "provider_manager": provider_manager,
        "plugin_registry": plugin_registry,
        "permission_engine": permission_engine,
        "confirmation_store": confirmation_store,
        "rate_limiter": rate_limiter,
        "plugin_executor": plugin_executor,
        "session_manager": session_manager,
        "intent_router": intent_router,
        "memory_store": memory_store,
        "audit_logger": audit_logger,
        "hardware_detector": hardware_detector,
        "model_catalog": model_catalog,
        "smart_router": smart_router,
        "event_bus": event_bus,
        "vector_store": vector_store,
        "mcp_client": mcp_client,
        "trace_logger": trace_logger,
        "preset_manager": preset_manager,
    })

    logger.info("=" * 60)
    logger.info("  Aron is ready!")
    logger.info("  API:       http://%s:%d", settings.host, settings.port)
    logger.info("  Chat WS:   ws://%s:%d/ws", settings.host, settings.port)
    logger.info("  Voice WS:  ws://%s:%d/ws/voice", settings.host, settings.port)
    logger.info("  Plugins:   %d loaded", len(plugin_registry.plugins))
    logger.info("  Providers: %s", ", ".join(provider_manager.available_providers))
    logger.info("  Models:    %d in catalog", len(model_catalog._models))
    logger.info("  MCP:       %d servers", len(mcp_client.get_connected_servers()))
    logger.info("  Vector:    %d entries", len(vector_store._entries))
    logger.info("  Presets:   %d loaded", len(preset_manager.list_presets()))
    logger.info("  Local GPU: %s", hw_profile.gpu_name or "None (CPU-only)")
    logger.info("  Whisper:   %s", settings.whisper_model)
    logger.info("  TTS:       %s", settings.tts_engine)
    logger.info("=" * 60)

    yield  # App is running

    # ── Shutdown ────────────────────────────────────────────────────────
    logger.info("Shutting down Aron...")
    await mcp_client.disconnect_all()
    db = await get_database()
    await db.close()
    logger.info("Goodbye!")


def create_app() -> FastAPI:
    """Create and configure the FastAPI application."""
    settings = get_settings()

    app = FastAPI(
        title="Aron",
        description="Local-first AI Desktop Copilot for Developers",
        version="1.0.0",
        lifespan=lifespan,
    )

    # ── CORS ──────────────────────────────────────────────────────────────
    # SECURITY: previously allow_origins=["*"] with allow_credentials=True —
    # combined with the unauthenticated WebSocket, this let ANY website's
    # JavaScript reach the local backend. Tauri's webview uses a fixed
    # custom-scheme origin, so we can allowlist it explicitly instead of
    # opening this to the whole web. The Vite dev server origin is included
    # only for local development.
    allowed_origins = [
        "tauri://localhost",
        "https://tauri.localhost",
    ]
    if settings.debug:
        allowed_origins += ["http://localhost:5173", "http://127.0.0.1:5173"]

    app.add_middleware(
        CORSMiddleware,
        allow_origins=allowed_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    # ── Mount routers ───────────────────────────────────────────────────
    from aron.api.rest import router as rest_router
    from aron.api.websocket import router as ws_router
    from aron.api.voice_ws import router as voice_router

    app.include_router(rest_router)
    app.include_router(ws_router)
    app.include_router(voice_router)

    return app


# ── Entry point ─────────────────────────────────────────────────────────────

app = create_app()

if __name__ == "__main__":
    import uvicorn
    settings = get_settings()
    uvicorn.run(
        "aron.main:app",
        host=settings.host,
        port=settings.port,
        reload=settings.debug,
    )
