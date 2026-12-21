"""
Plugin Registry — manifest-based plugin discovery and loading.

Scans the plugins directory for plugin.json manifests, dynamically imports
handler modules, and builds the tool schemas for the LLM intent router.
"""

import importlib
import json
import logging
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Awaitable

logger = logging.getLogger(__name__)


@dataclass
class PluginAction:
    """A single action that a plugin can perform."""
    name: str
    description: str
    parameters: dict[str, Any]
    risk_tier: int = 0
    handler: Callable[..., Awaitable[Any]] | None = None

    def to_tool_schema(self, plugin_name: str) -> dict:
        """Convert to OpenAI/Groq-compatible tool schema for function calling."""
        # Build properties from parameter definitions
        properties = {}
        required = []
        for param_name, param_def in self.parameters.items():
            if isinstance(param_def, dict):
                # Copy the param dict so we don't mutate the original
                clean_def = {k: v for k, v in param_def.items() if k != "required"}
                properties[param_name] = clean_def
                # If parameter has 'required' field, respect it; else assume required
                if param_def.get("required", True):
                    required.append(param_name)
            else:
                properties[param_name] = {
                    "type": "string",
                    "description": str(param_def),
                }
                required.append(param_name)

        schema = {
            "type": "function",
            "function": {
                "name": f"{plugin_name}__{self.name}",
                "description": self.description,
                "parameters": {
                    "type": "object",
                    "properties": properties,
                    "additionalProperties": False,
                },
            },
        }
        # Only include 'required' if there are required params
        if required:
            schema["function"]["parameters"]["required"] = required
        return schema


@dataclass
class Plugin:
    """A loaded plugin with its manifest and handler."""
    name: str
    display_name: str
    description: str
    version: str
    risk_tier: int  # Default risk tier for the plugin
    actions: list[PluginAction] = field(default_factory=list)
    path: Path | None = None

    def get_action(self, action_name: str) -> PluginAction | None:
        """Get an action by name."""
        for action in self.actions:
            if action.name == action_name:
                return action
        return None

    def get_tool_schemas(self) -> list[dict]:
        """Get all tool schemas for this plugin's actions."""
        return [action.to_tool_schema(self.name) for action in self.actions]


class PluginRegistry:
    """Discovers, loads, and manages plugins."""

    def __init__(self):
        self._plugins: dict[str, Plugin] = {}

    @property
    def plugins(self) -> dict[str, Plugin]:
        return self._plugins

    def get_plugin(self, name: str) -> Plugin | None:
        """Get a plugin by name."""
        return self._plugins.get(name)

    def resolve_tool_call(self, tool_name: str) -> tuple[Plugin, PluginAction] | None:
        """
        Resolve a tool call name (format: 'plugin_name__action_name') to its
        plugin and action.
        """
        if "__" not in tool_name:
            return None
        plugin_name, action_name = tool_name.split("__", 1)
        plugin = self._plugins.get(plugin_name)
        if plugin is None:
            return None
        action = plugin.get_action(action_name)
        if action is None:
            return None
        return (plugin, action)

    def get_all_tool_schemas(self) -> list[dict]:
        """Get tool schemas from all registered plugins for the LLM."""
        schemas = []
        for plugin in self._plugins.values():
            schemas.extend(plugin.get_tool_schemas())
        return schemas

    async def discover_plugins(self, plugins_dir: Path) -> None:
        """
        Scan a directory for plugin subdirectories containing plugin.json manifests.
        Dynamically import each plugin's handler module.
        """
        if not plugins_dir.exists():
            logger.warning("Plugins directory does not exist: %s", plugins_dir)
            return

        for plugin_path in sorted(plugins_dir.iterdir()):
            if not plugin_path.is_dir():
                continue

            manifest_path = plugin_path / "plugin.json"
            if not manifest_path.exists():
                logger.debug("Skipping %s — no plugin.json", plugin_path.name)
                continue

            try:
                await self._load_plugin(plugin_path, manifest_path)
            except Exception as e:
                logger.error("Failed to load plugin %s: %s", plugin_path.name, e)

        logger.info(
            "Discovered %d plugins: %s",
            len(self._plugins),
            ", ".join(self._plugins.keys()),
        )

    async def _load_plugin(self, plugin_path: Path, manifest_path: Path) -> None:
        """Load a single plugin from its manifest and handler module."""
        with open(manifest_path, "r", encoding="utf-8") as f:
            manifest = json.load(f)

        plugin_name = manifest["name"]

        # Import the handler module
        handler_module = None
        handler_path = plugin_path / "handler.py"
        if handler_path.exists():
            # Convert filesystem path to Python module path
            module_name = f"aron.plugins.{plugin_name}.handler"
            try:
                handler_module = importlib.import_module(module_name)
            except ImportError as e:
                logger.error("Could not import handler for %s: %s", plugin_name, e)

        # Build actions.
        #
        # SECURITY: risk_tier must be explicitly declared — either on the
        # action itself or (as a fallback) on the plugin manifest. There is
        # no silent default to Tier 0 (auto-allow). An action missing an
        # explicit risk classification is refused registration entirely
        # rather than defaulting to the least-restrictive tier — a manifest
        # typo should never silently disable a security control ("fail
        # closed", not "fail open").
        actions = []
        for action_def in manifest.get("actions", []):
            risk_tier = action_def.get("risk_tier", manifest.get("risk_tier"))
            if risk_tier is None:
                logger.error(
                    "Refusing to register %s.%s — no risk_tier declared on the action "
                    "or the plugin manifest. Add an explicit risk_tier (0-3) to plugin.json.",
                    plugin_name, action_def.get("name", "?"),
                )
                continue

            action = PluginAction(
                name=action_def["name"],
                description=action_def["description"],
                parameters=action_def.get("parameters", {}),
                risk_tier=risk_tier,
            )

            # Bind handler function if available
            if handler_module:
                handler_fn = getattr(handler_module, action.name, None)
                if handler_fn and callable(handler_fn):
                    action.handler = handler_fn
                else:
                    logger.warning(
                        "Plugin %s action %s has no handler function",
                        plugin_name, action.name,
                    )

            actions.append(action)

        plugin = Plugin(
            name=plugin_name,
            display_name=manifest.get("display_name", plugin_name),
            description=manifest.get("description", ""),
            version=manifest.get("version", "0.0.0"),
            risk_tier=manifest.get("risk_tier", 0),
            actions=actions,
            path=plugin_path,
        )

        self._plugins[plugin_name] = plugin
        logger.info(
            "Loaded plugin: %s (%s) with %d actions",
            plugin.display_name, plugin.version, len(actions),
        )
