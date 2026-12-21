"""
REST API endpoints.

Provides HTTP endpoints for:
  - Health check
  - Plugin listing
  - Conversation history
  - Audit log
  - Settings / configuration
  - Memory management
"""

import logging
from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api")


def _get_app_state():
    """Lazy import to avoid circular imports."""
    from aron.main import get_app_state
    return get_app_state()


# ── Health ──────────────────────────────────────────────────────────────────


@router.get("/health")
async def health_check():
    """Server health check."""
    state = _get_app_state()
    provider_status = await state["provider_manager"].get_status()
    plugins = list(state["plugin_registry"].plugins.keys())
    return {
        "status": "ok",
        "version": "1.0.0",
        "providers": provider_status,
        "plugins_loaded": len(plugins),
        "plugin_names": plugins,
    }


# ── Plugins ─────────────────────────────────────────────────────────────────


@router.get("/plugins")
async def list_plugins():
    """List all loaded plugins and their actions."""
    state = _get_app_state()
    registry = state["plugin_registry"]
    plugins = []
    for name, plugin in registry.plugins.items():
        plugins.append({
            "name": plugin.name,
            "display_name": plugin.display_name,
            "description": plugin.description,
            "version": plugin.version,
            "risk_tier": plugin.risk_tier,
            "actions": [
                {
                    "name": a.name,
                    "description": a.description,
                    "risk_tier": a.risk_tier,
                }
                for a in plugin.actions
            ],
        })
    return {"plugins": plugins, "total": len(plugins)}


# ── History ─────────────────────────────────────────────────────────────────


@router.get("/sessions")
async def list_sessions():
    """List all active conversation sessions."""
    state = _get_app_state()
    return {"sessions": state["session_manager"].list_sessions()}


@router.get("/sessions/{session_id}/history")
async def get_session_history(session_id: str):
    """Get message history for a session."""
    state = _get_app_state()
    history = state["session_manager"].get_history(session_id)
    return {"session_id": session_id, "messages": history}


# ── Audit Log ───────────────────────────────────────────────────────────────


@router.get("/audit")
async def get_audit_log(limit: int = 50):
    """Get recent audit log entries."""
    state = _get_app_state()
    entries = await state["audit_logger"].get_recent(limit=limit)
    return {"entries": entries, "total": len(entries)}


@router.get("/audit/{session_id}")
async def get_session_audit(session_id: str):
    """Get audit log for a specific session."""
    state = _get_app_state()
    entries = await state["audit_logger"].get_by_session(session_id)
    return {"session_id": session_id, "entries": entries}


# ── Memories ────────────────────────────────────────────────────────────────


@router.get("/memories")
async def list_memories():
    """List all persistent memories."""
    state = _get_app_state()
    memories = await state["memory_store"].get_all()
    return {"memories": memories, "total": len(memories)}


class MemoryCreate(BaseModel):
    key: str
    value: str
    category: str = "general"


@router.post("/memories")
async def create_memory(memory: MemoryCreate):
    """Create or update a memory."""
    state = _get_app_state()
    await state["memory_store"].save(
        key=memory.key, value=memory.value, category=memory.category
    )
    return {"status": "ok", "key": memory.key}


@router.delete("/memories/{key}")
async def delete_memory(key: str):
    """Delete a memory."""
    state = _get_app_state()
    deleted = await state["memory_store"].delete(key)
    if not deleted:
        raise HTTPException(status_code=404, detail=f"Memory '{key}' not found")
    return {"status": "ok", "key": key}


# ── Settings ────────────────────────────────────────────────────────────────


@router.get("/settings")
async def get_settings():
    """Get current settings (sanitized — no API keys)."""
    from aron.config import get_settings as _get_settings
    settings = _get_settings()
    return {
        "primary_provider": settings.primary_provider,
        "fallback_provider": settings.fallback_provider,
        "groq_model": settings.groq_model,
        "openai_model": settings.openai_model,
        "ollama_model": settings.ollama_model,
        "anthropic_model": settings.anthropic_model,
        "gemini_model": settings.gemini_model,
        "ollama_base_url": settings.ollama_base_url,
        "prefer_local": settings.prefer_local,
        "groq_configured": bool(settings.groq_api_key),
        "openai_configured": bool(settings.openai_api_key),
        "ollama_configured": True,  # Ollama needs no key
        "anthropic_configured": bool(settings.anthropic_api_key),
        "gemini_configured": bool(settings.gemini_api_key),
        "confirm_tier": settings.confirm_tier,
        "block_tier": settings.block_tier,
        "data_dir": str(settings.data_dir),
    }


# ── Provider Status ─────────────────────────────────────────────────────────


@router.get("/providers")
async def get_provider_status():
    """Get AI provider health status."""
    state = _get_app_state()
    status = await state["provider_manager"].get_status()
    return {"providers": status}


# ── Model Catalog & Hardware ────────────────────────────────────────────────


@router.get("/models")
async def list_models(provider: str | None = None):
    """List all known models in the catalog."""
    state = _get_app_state()
    catalog = state["model_catalog"]
    models = catalog.list_models(provider=provider)
    return {
        "models": [
            {
                "id": m.id,
                "name": m.name,
                "provider": m.provider,
                "parameter_count": m.parameter_count,
                "context_length": m.context_length,
                "supports_tools": m.supports_tools,
                "supports_vision": m.supports_vision,
                "is_local": m.is_local,
                "speed_tier": m.speed_tier,
                "cost_per_1k_input": m.cost_per_1k_input,
                "cost_per_1k_output": m.cost_per_1k_output,
                "capabilities": m.capabilities,
            }
            for m in models
        ],
        "total": len(models),
        "summary": catalog.get_summary(),
    }


@router.get("/hardware")
async def get_hardware_info():
    """Get detected hardware capabilities."""
    state = _get_app_state()
    hw = state["hardware_detector"]
    profile = hw.detect()
    recommendations = hw.recommend_models(profile)
    return {
        "hardware": {
            "gpu_available": profile.gpu_available,
            "gpu_name": profile.gpu_name,
            "gpu_vram_gb": profile.gpu_vram_gb,
            "gpu_driver": profile.gpu_driver,
            "ram_gb": profile.ram_gb,
            "cpu_cores": profile.cpu_cores,
            "cpu_name": profile.cpu_name,
            "recommended_quantization": profile.recommended_quantization,
            "recommended_max_params": profile.recommended_max_params,
        },
        "recommended_models": [
            {
                "model_id": r.model_id,
                "name": r.name,
                "parameter_count": r.parameter_count,
                "quantization": r.quantization,
                "estimated_vram_gb": r.estimated_vram_gb,
                "reason": r.reason,
            }
            for r in recommendations
        ],
    }


@router.get("/stats")
async def get_request_stats():
    """Get AI request statistics and cost tracking."""
    state = _get_app_state()
    router = state["smart_router"]
    return {
        "aggregate": router.get_stats(),
        "recent": router.get_recent_stats(20),
    }


@router.get("/ollama/models")
async def list_ollama_models():
    """List models available in the local Ollama instance."""
    state = _get_app_state()
    provider = state["provider_manager"].get_provider("ollama")
    if provider is None:
        return {"models": [], "error": "Ollama provider not available"}

    from aron.ai.ollama_provider import OllamaProvider
    if not isinstance(provider, OllamaProvider):
        return {"models": [], "error": "Unexpected provider type"}

    is_running = await provider.health()
    if not is_running:
        return {"models": [], "error": "Ollama is not running. Start it with: ollama serve"}

    models = await provider.list_models()
    return {"models": models, "total": len(models)}


# ── System Metrics ──────────────────────────────────────────────────────────


@router.get("/system")
async def get_system_metrics():
    """Get real-time system metrics for the HUD."""
    try:
        import psutil
        cpu = psutil.cpu_percent(interval=0.3)
        mem = psutil.virtual_memory()
        disk = psutil.disk_usage("/")
        return {
            "cpu": cpu,
            "memory": mem.percent,
            "disk": disk.percent,
            "network": True,
        }
    except Exception:
        return {
            "cpu": 0,
            "memory": 0,
            "disk": 0,
            "network": False,
        }



# ── Ask (CLI / SDK) ─────────────────────────────────────────────────────────


class AskRequest(BaseModel):
    message: str
    session_id: str | None = None
    preset: str | None = None


@router.post("/ask")
async def ask(request: AskRequest):
    """Process a message synchronously. Used by CLI and SDK."""
    state = _get_app_state()
    result = await state["intent_router"].process(
        user_input=request.message,
        session_id=request.session_id,
        preset_name=request.preset,
    )
    return {
        "response": result["response"],
        "session_id": result["session_id"],
        "actions": result.get("actions", []),
        "provider": result.get("provider", ""),
        "model": result.get("model", ""),
        "preset": result.get("preset", ""),
    }


# ── MCP Servers ─────────────────────────────────────────────────────────────


@router.get("/mcp/servers")
async def list_mcp_servers():
    """List connected MCP servers and their tools."""
    state = _get_app_state()
    mcp = state.get("mcp_client")
    if not mcp:
        return {"servers": [], "total": 0}

    servers = []
    for name in mcp.get_connected_servers():
        tools = mcp.get_tools_for_server(name)
        servers.append({
            "name": name,
            "tools": [{"name": t.name, "description": t.description} for t in tools],
            "tool_count": len(tools),
        })
    return {"servers": servers, "total": len(servers)}


# ── Vector Store ────────────────────────────────────────────────────────────


class VectorSearchRequest(BaseModel):
    query: str
    top_k: int = 5
    source: str | None = None


@router.post("/vector/search")
async def vector_search(request: VectorSearchRequest):
    """Search the vector memory store."""
    state = _get_app_state()
    vs = state.get("vector_store")
    if not vs:
        return {"results": [], "error": "Vector store not available"}

    results = await vs.search(
        query=request.query,
        top_k=request.top_k,
        source_filter=request.source,
    )
    return {
        "results": [
            {
                "text": r.text,
                "score": r.score,
                "source": r.source,
                "id": r.id,
                "metadata": r.metadata,
            }
            for r in results
        ],
        "total": len(results),
    }


@router.get("/vector/stats")
async def vector_stats():
    """Get vector store statistics."""
    state = _get_app_state()
    vs = state.get("vector_store")
    if not vs:
        return {"error": "Vector store not available"}
    return vs.get_stats()


class FileIndexRequest(BaseModel):
    directory: str


@router.post("/vector/index")
async def trigger_file_indexing(request: FileIndexRequest):
    """Trigger file indexing for a directory into the vector store."""
    from pathlib import Path
    from aron.memory.file_indexer import FileIndexer

    state = _get_app_state()
    vs = state.get("vector_store")
    if not vs:
        raise HTTPException(status_code=503, detail="Vector store not available")

    target_dir = Path(request.directory)
    if not target_dir.exists():
        raise HTTPException(status_code=404, detail=f"Directory not found: {request.directory}")

    indexer = FileIndexer(vector_store=vs)
    result = await indexer.index_directory(target_dir)
    return result


# ── Execution Traces ────────────────────────────────────────────────────────


@router.get("/traces")
async def list_traces(limit: int = 50):
    """List recent execution traces."""
    state = _get_app_state()
    tl = state.get("trace_logger")
    if not tl:
        return {"traces": [], "error": "Trace logger not available"}

    traces = await tl.get_recent_traces(limit=limit)
    return {"traces": traces, "total": len(traces)}


@router.get("/traces/stats")
async def trace_stats():
    """Get aggregate trace statistics for the learning loop."""
    state = _get_app_state()
    tl = state.get("trace_logger")
    if not tl:
        return {"error": "Trace logger not available"}
    return await tl.get_stats()


@router.get("/traces/{trace_id}")
async def get_trace(trace_id: str):
    """Get a specific trace with full details."""
    state = _get_app_state()
    tl = state.get("trace_logger")
    if not tl:
        raise HTTPException(status_code=503, detail="Trace logger not available")

    trace = await tl.get_trace(trace_id)
    if not trace:
        raise HTTPException(status_code=404, detail=f"Trace {trace_id} not found")
    return trace


# ── Agent Presets ───────────────────────────────────────────────────────────


@router.get("/presets")
async def list_presets():
    """List available agent presets."""
    state = _get_app_state()
    pm = state.get("preset_manager")
    if not pm:
        return {"presets": [], "error": "Preset manager not available"}
    return {"presets": pm.list_presets()}


# ── Event Bus ───────────────────────────────────────────────────────────────


@router.get("/events")
async def list_events(event_type: str | None = None, limit: int = 50):
    """Get recent events from the event bus."""
    state = _get_app_state()
    eb = state.get("event_bus")
    if not eb:
        return {"events": [], "error": "Event bus not available"}

    events = eb.get_recent_events(event_type=event_type, limit=limit)
    return {"events": events, "total": len(events), "stats": eb.get_stats()}


# ── Session Management (extended) ───────────────────────────────────────────


@router.delete("/sessions/{session_id}")
async def delete_session(session_id: str):
    """Delete a conversation session."""
    state = _get_app_state()
    deleted = await state["session_manager"].delete_session(session_id)
    if not deleted:
        raise HTTPException(status_code=404, detail=f"Session {session_id} not found")
    return {"status": "ok", "session_id": session_id}


class RenameSessionRequest(BaseModel):
    title: str


@router.patch("/sessions/{session_id}")
async def rename_session(session_id: str, request: RenameSessionRequest):
    """Rename a conversation session."""
    state = _get_app_state()
    renamed = await state["session_manager"].rename_session(session_id, request.title)
    if not renamed:
        raise HTTPException(status_code=404, detail=f"Session {session_id} not found")
    return {"status": "ok", "session_id": session_id, "title": request.title}
