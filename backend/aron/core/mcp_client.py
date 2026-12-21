"""
MCP (Model Context Protocol) Client.

Connects to external MCP servers to dynamically discover and register
their tools alongside ARON's native plugin system. This bridges the
broader AI tool ecosystem into ARON's unified tool registry.

Protocol: JSON-RPC 2.0 over stdio (subprocess) or SSE (HTTP).
"""

import asyncio
import json
import logging
import subprocess
import sys
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)


@dataclass
class MCPServerConfig:
    """Configuration for a single MCP server."""
    name: str
    command: list[str]  # e.g. ["npx", "@modelcontextprotocol/server-filesystem"]
    args: list[str] = field(default_factory=list)
    env: dict[str, str] = field(default_factory=dict)
    enabled: bool = True
    description: str = ""


@dataclass
class MCPTool:
    """A tool discovered from an MCP server."""
    name: str
    description: str
    input_schema: dict[str, Any]
    server_name: str


@dataclass
class MCPResource:
    """A resource exposed by an MCP server."""
    uri: str
    name: str
    description: str
    mime_type: str = ""
    server_name: str = ""


class MCPStdioTransport:
    """Communicates with an MCP server via JSON-RPC over stdin/stdout."""

    def __init__(self, command: list[str], env: dict[str, str] | None = None):
        self._command = command
        self._env = env
        self._process: subprocess.Popen | None = None
        self._request_id = 0
        self._pending: dict[int, asyncio.Future] = {}
        self._reader_task: asyncio.Task | None = None

    async def start(self) -> None:
        """Start the MCP server subprocess."""
        merged_env = dict(__import__("os").environ)
        if self._env:
            merged_env.update(self._env)

        self._process = subprocess.Popen(
            self._command,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            env=merged_env,
            bufsize=0,
        )
        self._reader_task = asyncio.create_task(self._read_loop())
        logger.info("MCP server started: %s (PID %d)", self._command[0], self._process.pid)

    async def _read_loop(self) -> None:
        """Read JSON-RPC responses from the server's stdout."""
        loop = asyncio.get_running_loop()
        while self._process and self._process.poll() is None:
            try:
                line = await loop.run_in_executor(
                    None, self._process.stdout.readline
                )
                if not line:
                    break

                line = line.decode("utf-8", errors="replace").strip()
                if not line:
                    continue

                # Handle Content-Length header (LSP-style framing)
                if line.startswith("Content-Length:"):
                    content_length = int(line.split(":")[1].strip())
                    # Read blank line separator
                    await loop.run_in_executor(None, self._process.stdout.readline)
                    # Read exact content
                    data = await loop.run_in_executor(
                        None, self._process.stdout.read, content_length
                    )
                    line = data.decode("utf-8", errors="replace").strip()

                try:
                    msg = json.loads(line)
                except json.JSONDecodeError:
                    continue

                # Match response to pending request
                if "id" in msg and msg["id"] in self._pending:
                    future = self._pending.pop(msg["id"])
                    if not future.done():
                        if "error" in msg:
                            future.set_exception(
                                RuntimeError(f"MCP error: {msg['error']}")
                            )
                        else:
                            future.set_result(msg.get("result"))

            except Exception as e:
                logger.debug("MCP read error: %s", e)
                break

    async def send(self, method: str, params: dict | None = None) -> Any:
        """Send a JSON-RPC request and wait for the response."""
        if not self._process or self._process.poll() is not None:
            raise RuntimeError("MCP server is not running")

        self._request_id += 1
        request_id = self._request_id

        request = {
            "jsonrpc": "2.0",
            "id": request_id,
            "method": method,
        }
        if params:
            request["params"] = params

        future: asyncio.Future = asyncio.get_running_loop().create_future()
        self._pending[request_id] = future

        payload = json.dumps(request)
        # Send with Content-Length header (LSP-style)
        header = f"Content-Length: {len(payload)}\r\n\r\n"
        message = (header + payload).encode("utf-8")

        try:
            self._process.stdin.write(message)
            self._process.stdin.flush()
        except (BrokenPipeError, OSError) as e:
            self._pending.pop(request_id, None)
            raise RuntimeError(f"MCP server pipe broken: {e}") from e

        try:
            return await asyncio.wait_for(future, timeout=30.0)
        except asyncio.TimeoutError:
            self._pending.pop(request_id, None)
            raise RuntimeError("MCP request timed out")

    async def stop(self) -> None:
        """Stop the MCP server subprocess."""
        if self._reader_task and not self._reader_task.done():
            self._reader_task.cancel()
        if self._process:
            try:
                self._process.terminate()
                self._process.wait(timeout=5)
            except Exception:
                self._process.kill()
            self._process = None
            logger.info("MCP server stopped")


class MCPClient:
    """
    Manages connections to multiple MCP servers and provides a unified
    interface for tool discovery and execution.
    """

    def __init__(self):
        self._servers: dict[str, MCPStdioTransport] = {}
        self._tools: dict[str, MCPTool] = {}  # tool_name -> MCPTool
        self._resources: dict[str, MCPResource] = {}  # uri -> MCPResource
        self._configs: dict[str, MCPServerConfig] = {}

    async def connect_server(self, config: MCPServerConfig) -> list[MCPTool]:
        """Connect to an MCP server and discover its tools."""
        if not config.enabled:
            logger.info("MCP server '%s' is disabled, skipping", config.name)
            return []

        transport = MCPStdioTransport(
            command=config.command + config.args,
            env=config.env,
        )

        try:
            await transport.start()

            # Initialize the connection
            init_result = await transport.send("initialize", {
                "protocolVersion": "2024-11-05",
                "capabilities": {},
                "clientInfo": {
                    "name": "aron",
                    "version": "1.0.0",
                },
            })
            logger.info(
                "MCP server '%s' initialized: %s",
                config.name,
                init_result.get("serverInfo", {}).get("name", "unknown"),
            )

            # Send initialized notification
            await transport.send("notifications/initialized")

            # Discover tools
            tools_result = await transport.send("tools/list")
            tools = []
            for t in tools_result.get("tools", []):
                tool = MCPTool(
                    name=t["name"],
                    description=t.get("description", ""),
                    input_schema=t.get("inputSchema", {}),
                    server_name=config.name,
                )
                # Namespace tool names to avoid collisions
                namespaced_name = f"mcp_{config.name}__{tool.name}"
                self._tools[namespaced_name] = tool
                tools.append(tool)

            # Discover resources
            try:
                res_result = await transport.send("resources/list")
                for r in res_result.get("resources", []):
                    resource = MCPResource(
                        uri=r["uri"],
                        name=r.get("name", ""),
                        description=r.get("description", ""),
                        mime_type=r.get("mimeType", ""),
                        server_name=config.name,
                    )
                    self._resources[resource.uri] = resource
            except Exception:
                pass  # Resources are optional

            self._servers[config.name] = transport
            self._configs[config.name] = config
            logger.info(
                "MCP server '%s': discovered %d tools, %d resources",
                config.name, len(tools),
                len([r for r in self._resources.values() if r.server_name == config.name]),
            )
            return tools

        except Exception as e:
            logger.error("Failed to connect MCP server '%s': %s", config.name, e)
            await transport.stop()
            return []

    async def call_tool(
        self, server_name: str, tool_name: str, arguments: dict[str, Any]
    ) -> Any:
        """Execute a tool on a connected MCP server."""
        transport = self._servers.get(server_name)
        if not transport:
            raise RuntimeError(f"MCP server '{server_name}' is not connected")

        result = await transport.send("tools/call", {
            "name": tool_name,
            "arguments": arguments,
        })
        return result

    async def read_resource(self, server_name: str, uri: str) -> Any:
        """Read a resource from an MCP server."""
        transport = self._servers.get(server_name)
        if not transport:
            raise RuntimeError(f"MCP server '{server_name}' is not connected")

        result = await transport.send("resources/read", {"uri": uri})
        return result

    def get_all_tool_schemas(self) -> list[dict]:
        """Get OpenAI-compatible tool schemas for all MCP tools."""
        schemas = []
        for namespaced_name, tool in self._tools.items():
            schema = {
                "type": "function",
                "function": {
                    "name": namespaced_name,
                    "description": f"[MCP:{tool.server_name}] {tool.description}",
                    "parameters": tool.input_schema or {
                        "type": "object",
                        "properties": {},
                    },
                },
            }
            schemas.append(schema)
        return schemas

    def get_connected_servers(self) -> list[str]:
        """List names of connected MCP servers."""
        return list(self._servers.keys())

    def get_tools_for_server(self, server_name: str) -> list[MCPTool]:
        """Get tools from a specific server."""
        return [
            t for t in self._tools.values()
            if t.server_name == server_name
        ]

    async def disconnect_server(self, server_name: str) -> None:
        """Disconnect a specific MCP server."""
        transport = self._servers.pop(server_name, None)
        if transport:
            await transport.stop()
        # Remove tools from this server
        to_remove = [n for n, t in self._tools.items() if t.server_name == server_name]
        for name in to_remove:
            del self._tools[name]
        self._configs.pop(server_name, None)
        logger.info("Disconnected MCP server: %s", server_name)

    async def disconnect_all(self) -> None:
        """Disconnect all MCP servers."""
        for name in list(self._servers.keys()):
            await self.disconnect_server(name)

    def resolve_tool_call(self, namespaced_name: str) -> tuple[str, str] | None:
        """
        Resolve a namespaced MCP tool name to (server_name, tool_name).
        Tool names look like: mcp_servername__toolname
        """
        tool = self._tools.get(namespaced_name)
        if tool:
            return (tool.server_name, tool.name)
        return None


def load_mcp_configs(config_path: Path | None = None) -> list[MCPServerConfig]:
    """Load MCP server configurations from a JSON file."""
    if config_path is None:
        from aron.config import get_settings
        config_path = get_settings().data_dir / "mcp_servers.json"

    if not config_path.exists():
        return []

    try:
        with open(config_path, "r", encoding="utf-8") as f:
            data = json.load(f)

        configs = []
        for entry in data.get("servers", []):
            configs.append(MCPServerConfig(
                name=entry["name"],
                command=entry["command"],
                args=entry.get("args", []),
                env=entry.get("env", {}),
                enabled=entry.get("enabled", True),
                description=entry.get("description", ""),
            ))
        return configs
    except Exception as e:
        logger.error("Failed to load MCP config from %s: %s", config_path, e)
        return []
