"""
Aron CLI — Command-line interface for the Aron AI Copilot.

Usage:
    aron ask "What time is it?"
    aron status
    aron models
    aron hardware
    aron serve
    aron init
"""

import argparse
import asyncio
import json
import sys
from pathlib import Path


def get_base_url() -> str:
    """Get the backend URL."""
    return "http://127.0.0.1:8420"


async def cmd_ask(args):
    """Send a question/command to Aron."""
    import httpx

    query = " ".join(args.query)
    if not query:
        print("Usage: aron ask <your question>")
        return 1

    base_url = get_base_url()

    async with httpx.AsyncClient(timeout=120.0) as client:
        # Check if backend is running
        try:
            await client.get(f"{base_url}/api/health")
        except httpx.ConnectError:
            print("❌ Aron backend is not running.")
            print(f"   Start it with: python -m aron.main")
            print(f"   Or run: start.bat")
            return 1

        # Send via WebSocket is complex from CLI; use REST approach
        # We'll use a simple synchronous request
        print(f"🤖 Aron is thinking...")

        try:
            # Use the REST endpoint for simple ask
            resp = await client.post(
                f"{base_url}/api/ask",
                json={"message": query},
                timeout=120.0,
            )
            if resp.status_code == 404:
                # Fallback: direct WebSocket isn't available, show message
                print("💡 The /api/ask endpoint is not available yet.")
                print("   Use the ARON HUD interface or WebSocket for full interaction.")
                return 1

            resp.raise_for_status()
            data = resp.json()

            response = data.get("response", "No response.")
            print(f"\n{response}")

            # Show actions taken
            actions = data.get("actions", [])
            if actions:
                print(f"\n📋 Actions taken:")
                for a in actions:
                    status = "✅" if a.get("status") == "success" else "❌"
                    print(f"   {status} {a.get('plugin_name', '?')}.{a.get('action_name', '?')}")

            return 0

        except httpx.HTTPStatusError as e:
            print(f"❌ Error: {e}")
            return 1


async def cmd_status(args):
    """Show Aron backend status."""
    import httpx

    base_url = get_base_url()

    async with httpx.AsyncClient(timeout=10.0) as client:
        try:
            resp = await client.get(f"{base_url}/api/health")
            resp.raise_for_status()
            data = resp.json()

            print("🟢 Aron is running")
            print(f"   Version: {data.get('version', '?')}")
            print(f"   Plugins: {data.get('plugins_loaded', 0)} loaded")
            print(f"   Plugin list: {', '.join(data.get('plugin_names', []))}")
            print(f"   Providers:")
            for name, status in data.get("providers", {}).items():
                icon = "🟢" if status == "healthy" else "🟡" if status == "degraded" else "🔴"
                print(f"     {icon} {name}: {status}")

        except httpx.ConnectError:
            print("🔴 Aron backend is not running")
            print(f"   Start it with: python -m aron.main")
            return 1

    return 0


async def cmd_models(args):
    """List available AI models."""
    import httpx

    base_url = get_base_url()

    async with httpx.AsyncClient(timeout=10.0) as client:
        try:
            resp = await client.get(f"{base_url}/api/models")
            resp.raise_for_status()
            data = resp.json()

            models = data.get("models", [])
            summary = data.get("summary", {})

            print(f"📦 Model Catalog ({summary.get('total_models', 0)} models)")
            print(f"   Local: {summary.get('local_models', 0)} | Cloud: {summary.get('cloud_models', 0)}")
            print()

            # Group by provider
            by_provider: dict[str, list] = {}
            for m in models:
                provider = m["provider"]
                by_provider.setdefault(provider, []).append(m)

            for provider, provider_models in by_provider.items():
                icon = "🏠" if provider_models[0].get("is_local") else "☁️"
                print(f"  {icon} {provider.upper()}")
                for m in provider_models:
                    tools = "🔧" if m.get("supports_tools") else "  "
                    vision = "👁️" if m.get("supports_vision") else "  "
                    speed = m.get("speed_tier", "?")
                    cost = m.get("cost_per_1k_input", 0)
                    cost_str = f"${cost:.4f}/1K" if cost > 0 else "free"
                    print(f"    {tools}{vision} {m['id']:40s} {speed:8s} {cost_str}")
                print()

        except httpx.ConnectError:
            print("🔴 Aron backend not running. Start it first.")
            return 1

    return 0


async def cmd_hardware(args):
    """Show detected hardware."""
    import httpx

    base_url = get_base_url()

    async with httpx.AsyncClient(timeout=10.0) as client:
        try:
            resp = await client.get(f"{base_url}/api/hardware")
            resp.raise_for_status()
            data = resp.json()

            hw = data.get("hardware", {})
            print("🖥️  Hardware Profile")
            print(f"   CPU: {hw.get('cpu_name', '?')} ({hw.get('cpu_cores', 0)} cores)")
            print(f"   RAM: {hw.get('ram_gb', 0):.1f} GB")

            if hw.get("gpu_available"):
                print(f"   GPU: {hw.get('gpu_name', '?')} ({hw.get('gpu_vram_gb', 0):.1f} GB VRAM)")
                print(f"        {hw.get('gpu_driver', '')}")
            else:
                print("   GPU: None detected (CPU-only inference)")

            print(f"\n   Recommended quantization: {hw.get('recommended_quantization', '?')}")
            print(f"   Recommended max model:    {hw.get('recommended_max_params', '?')} parameters")

            recs = data.get("recommended_models", [])
            if recs:
                print(f"\n📋 Recommended Models:")
                for r in recs:
                    print(f"   • {r['name']} ({r['parameter_count']}) — {r['reason']}")
                    print(f"     Install: ollama pull {r['model_id']}")

        except httpx.ConnectError:
            # Try direct detection without backend
            print("⚠️  Backend not running. Detecting hardware directly...\n")
            try:
                from aron.ai.hardware_detector import HardwareDetector
                hw = HardwareDetector()
                print(hw.get_summary())
                recs = hw.recommend_models()
                if recs:
                    print(f"\n📋 Recommended Models:")
                    for r in recs:
                        print(f"   • {r.name} ({r.parameter_count}) — {r.reason}")
            except Exception as e:
                print(f"❌ Error: {e}")
                return 1

    return 0


async def cmd_stats(args):
    """Show request statistics."""
    import httpx

    base_url = get_base_url()

    async with httpx.AsyncClient(timeout=10.0) as client:
        try:
            resp = await client.get(f"{base_url}/api/stats")
            resp.raise_for_status()
            data = resp.json()

            agg = data.get("aggregate", {})
            print("📊 Request Statistics")
            print(f"   Total requests:  {agg.get('total_requests', 0)}")
            print(f"   Total tokens:    {agg.get('total_tokens', 0):,}")
            print(f"   Total cost:      ${agg.get('total_cost_usd', 0):.4f}")
            print(f"   Avg latency:     {agg.get('avg_latency_ms', 0):.0f} ms")
            print(f"   Local %:         {agg.get('local_pct', 0):.1f}%")
            print(f"   Success rate:    {agg.get('success_rate', 0):.1f}%")

            by_provider = agg.get("by_provider", {})
            if by_provider:
                print(f"\n   By Provider:")
                for name, stats in by_provider.items():
                    print(f"     {name}: {stats['requests']} requests, "
                          f"{stats['tokens']:,} tokens, ${stats['cost']:.4f}")

        except httpx.ConnectError:
            print("🔴 Aron backend not running.")
            return 1

    return 0


async def cmd_serve(args):
    """Start the Aron backend server."""
    print("🚀 Starting Aron backend server...")
    import uvicorn
    from aron.config import get_settings
    settings = get_settings()

    uvicorn.run(
        "aron.main:app",
        host=settings.host,
        port=settings.port,
        reload=settings.debug,
    )
    return 0


def cmd_init(args):
    """Initialize Aron for first use."""
    from aron.config import get_settings
    settings = get_settings()

    print("🔧 Initializing Aron...")
    print(f"   Data directory: {settings.data_dir}")

    # Create data dir
    settings.data_dir.mkdir(parents=True, exist_ok=True)

    # Create .env if missing
    env_path = Path(__file__).resolve().parent.parent / ".env"
    env_example = Path(__file__).resolve().parent.parent / ".env.example"

    if not env_path.exists() and env_example.exists():
        import shutil
        shutil.copy(env_example, env_path)
        print(f"   Created .env from .env.example")
        print(f"   ⚠️  Edit {env_path} and add your API keys")
    elif env_path.exists():
        print(f"   .env already exists")

    # Check Ollama
    import shutil
    if shutil.which("ollama"):
        print("   ✅ Ollama is installed")
    else:
        print("   ⚠️  Ollama not found. Install from: https://ollama.ai")

    print("\n✅ Aron initialized!")
    print("   Start with: python -m aron.cli serve")
    print("   Or ask:     python -m aron.cli ask 'Hello Aron'")
    return 0


def main():
    parser = argparse.ArgumentParser(
        prog="aron",
        description="Aron — Local-First AI Desktop Copilot",
    )
    subparsers = parser.add_subparsers(dest="command", help="Available commands")

    # ask
    ask_parser = subparsers.add_parser("ask", help="Ask Aron a question or give a command")
    ask_parser.add_argument("query", nargs="+", help="Your question or command")

    # status
    subparsers.add_parser("status", help="Show backend status")

    # models
    subparsers.add_parser("models", help="List available AI models")

    # hardware
    subparsers.add_parser("hardware", help="Show detected hardware")

    # stats
    subparsers.add_parser("stats", help="Show request statistics")

    # serve
    subparsers.add_parser("serve", help="Start the backend server")

    # init
    subparsers.add_parser("init", help="Initialize Aron for first use")

    args = parser.parse_args()

    if not args.command:
        parser.print_help()
        return 0

    # Dispatch
    commands = {
        "ask": cmd_ask,
        "status": cmd_status,
        "models": cmd_models,
        "hardware": cmd_hardware,
        "stats": cmd_stats,
        "serve": cmd_serve,
        "init": cmd_init,
    }

    handler = commands.get(args.command)
    if handler is None:
        parser.print_help()
        return 1

    if args.command == "init":
        return handler(args)

    if asyncio.iscoroutinefunction(handler):
        return asyncio.run(handler(args))
    else:
        return handler(args)


if __name__ == "__main__":
    sys.exit(main() or 0)
