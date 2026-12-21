"""
Agent Presets — Pre-configured agent archetypes for different task types.

Each preset defines a specialized system prompt, model preference,
tool filter, and behavioral parameters optimized for a specific
category of tasks.
"""

import logging
from dataclasses import dataclass, field
from typing import Any

logger = logging.getLogger(__name__)


@dataclass
class AgentPreset:
    """Configuration for a specialized agent archetype."""
    name: str
    display_name: str
    description: str
    system_prompt: str
    preferred_model_capability: str = "chat"  # Maps to model catalog capabilities
    prefer_local: bool = True
    speed_priority: str = "medium"  # "fast", "medium", "slow" (slow = use biggest model)
    max_steps: int = 15
    temperature: float = 0.3
    tool_filter: list[str] | None = None  # None = all tools, list = only these plugins
    tags: list[str] = field(default_factory=list)


# ── Built-in Presets ────────────────────────────────────────────────────────

PRESETS: dict[str, AgentPreset] = {
    "chat-simple": AgentPreset(
        name="chat-simple",
        display_name="Quick Chat",
        description="Fast, conversational responses with basic tool access for opening apps, web search, and system info.",
        system_prompt="""You are Aron, a helpful AI assistant and desktop copilot. Give clear, concise answers.
Keep responses brief unless the user asks for detail. Be conversational and friendly.
You can open apps, search the web, check system info, and do basic PC tasks when asked.""",
        preferred_model_capability="fast-response",
        prefer_local=True,
        speed_priority="fast",
        max_steps=5,
        temperature=0.5,
        tool_filter=["system_control", "web_search", "clipboard", "system_info", "social_automation"],
        tags=["chat", "fast", "simple"],
    ),

    "general": AgentPreset(
        name="general",
        display_name="General Assistant",
        description="Balanced general-purpose assistant with full tool access. Default mode.",
        system_prompt="""You are Aron, a local-first AI desktop copilot for developers. You help users control their Windows PC, manage dev workflows, and automate tasks through natural language.

Your capabilities include:
- System control: launch/close apps, volume control, screenshots
- Developer tools: git operations, npm/pip commands, project management
- File management: browse, create, delete files and folders
- Clipboard: read and write clipboard content
- System info: CPU, RAM, disk, battery, running processes
- Web search and information retrieval
- Terminal command execution

Behavioral rules:
1. Be concise and helpful. Don't over-explain unless asked.
2. When you need to perform an action, use the available tools/functions.
3. For destructive actions, always explain what you're about to do.
4. If you're unsure what the user wants, ask a clarifying question.
5. Never fabricate information about the user's system.
6. Keep responses natural and conversational.""",
        preferred_model_capability="chat",
        prefer_local=False,
        speed_priority="medium",
        max_steps=15,
        temperature=0.3,
        tags=["general", "default", "tools"],
    ),

    "code-assistant": AgentPreset(
        name="code-assistant",
        display_name="Code Assistant",
        description="Specialized coding agent. Uses capable models, dev tools, and iterative fix loops.",
        system_prompt="""You are Aron, an expert coding assistant. You have access to file management, terminal, git, and dev tools.

When helping with code:
1. INSPECT the workspace first — read relevant files to understand the codebase.
2. PLAN your changes before making them.
3. IMPLEMENT changes using the file and terminal tools.
4. VERIFY by running tests or checking output.
5. If something fails, READ the error, ANALYZE the cause, and FIX it.

Code quality principles:
- Write clean, well-structured code with proper error handling
- Follow the project's existing conventions and style
- Add comments for non-obvious logic
- Keep changes focused and minimal
- Always test after making changes""",
        preferred_model_capability="code",
        prefer_local=False,
        speed_priority="slow",  # Use most capable model
        max_steps=20,
        temperature=0.2,
        tool_filter=["dev_assistant", "file_manager", "terminal", "clipboard", "system_info"],
        tags=["code", "dev", "programming"],
    ),

    "deep-research": AgentPreset(
        name="deep-research",
        display_name="Deep Research",
        description="Multi-hop research agent. Searches web, reads files, synthesizes information.",
        system_prompt="""You are Aron in deep research mode. Your job is to thoroughly investigate a topic using all available tools.

Research methodology:
1. DECOMPOSE the question into sub-questions
2. SEARCH for information using web search and file search
3. READ and ANALYZE sources carefully
4. CROSS-REFERENCE findings from multiple sources
5. SYNTHESIZE a comprehensive, well-structured answer
6. CITE your sources

Be thorough but organized. Use headings and bullet points for clarity.
If you can't find enough information, say so honestly.""",
        preferred_model_capability="reasoning",
        prefer_local=False,
        speed_priority="slow",
        max_steps=25,
        temperature=0.3,
        tool_filter=["web_search", "file_manager", "clipboard"],
        tags=["research", "analysis", "search"],
    ),

    "system-admin": AgentPreset(
        name="system-admin",
        display_name="System Administrator",
        description="System control and monitoring specialist. Manages apps, processes, and system settings.",
        system_prompt="""You are Aron in system administrator mode. You specialize in controlling and monitoring the user's Windows PC.

Capabilities:
- Launch and close applications
- Monitor system resources (CPU, RAM, disk)
- Manage running processes
- Take screenshots and analyze the screen
- Control volume and system settings
- Clipboard operations

Always be careful with destructive actions. Explain what you're doing before doing it.
When asked about system state, use the system monitoring tools to get real data.""",
        preferred_model_capability="chat",
        prefer_local=True,
        speed_priority="fast",
        max_steps=10,
        temperature=0.2,
        tool_filter=["system_control", "system_info", "system_monitor", "clipboard", "gui_automation", "social_automation", "web_search"],
        tags=["system", "admin", "control"],
    ),

    "file-organizer": AgentPreset(
        name="file-organizer",
        display_name="File Organizer",
        description="Workspace analysis and file management specialist.",
        system_prompt="""You are Aron in file organizer mode. You help users manage, organize, and find files on their system.

When organizing files:
1. SCAN the target directory to understand what's there
2. PROPOSE an organization plan to the user
3. Only MOVE or RENAME files after the user confirms
4. Keep a log of all changes made

For file search:
- Use the file manager's listing tools
- Search by name, extension, or content
- Report findings clearly with full paths""",
        preferred_model_capability="chat",
        prefer_local=True,
        speed_priority="fast",
        max_steps=15,
        temperature=0.2,
        tool_filter=["file_manager", "clipboard", "system_info"],
        tags=["files", "organize", "search"],
    ),
}


class PresetManager:
    """Manages agent presets and selects the best one for a request."""

    def __init__(self):
        self._presets: dict[str, AgentPreset] = dict(PRESETS)

    def get_preset(self, name: str) -> AgentPreset | None:
        """Get a preset by name."""
        return self._presets.get(name)

    def get_default(self) -> AgentPreset:
        """Get the default preset."""
        return self._presets["general"]

    def list_presets(self) -> list[dict[str, Any]]:
        """List all available presets."""
        return [
            {
                "name": p.name,
                "display_name": p.display_name,
                "description": p.description,
                "speed_priority": p.speed_priority,
                "max_steps": p.max_steps,
                "tags": p.tags,
            }
            for p in self._presets.values()
        ]

    def register_preset(self, preset: AgentPreset) -> None:
        """Register a custom preset."""
        self._presets[preset.name] = preset
        logger.info("Registered agent preset: %s", preset.name)

    def select_preset(self, user_input: str) -> AgentPreset:
        """
        Auto-select the best preset based on the user's input.

        Uses keyword matching as a fast pre-filter.
        """
        input_lower = user_input.lower()

        # Quick code detection
        code_keywords = [
            "code", "bug", "fix", "implement", "refactor", "test", "debug",
            "function", "class", "error", "compile", "build", "deploy",
            "git", "commit", "push", "pull", "merge", "npm", "pip",
            "python", "javascript", "typescript", "java", "rust",
            "auto_fix", "edit file", "create file",
        ]
        if any(kw in input_lower for kw in code_keywords):
            return self._presets["code-assistant"]

        # Research detection
        research_keywords = [
            "research", "investigate", "find out", "look up", "search for",
            "compare", "analyze", "explain in detail", "comprehensive",
            "pros and cons", "summarize", "review",
        ]
        if any(kw in input_lower for kw in research_keywords):
            return self._presets["deep-research"]

        # System admin detection
        system_keywords = [
            "open ", "close ", "launch", "volume", "mute", "screenshot",
            "process", "kill process", "cpu", "ram", "disk", "battery",
            "system info", "monitor", "notepad", "chrome", "whatsapp",
            "spotify", "discord", "calculator", "explorer", "terminal",
            "paint", "excel", "word", "powerpoint", "edge", "firefox",
            "brave", "task manager", "settings", "vlc", "steam",
            "instagram", "telegram", "teams", "zoom", "vscode",
        ]
        if any(kw in input_lower for kw in system_keywords):
            return self._presets["system-admin"]

        # File management detection
        file_keywords = [
            "file", "folder", "directory", "organize", "move", "rename",
            "delete file", "create folder", "list files", "find file",
        ]
        if any(kw in input_lower for kw in file_keywords):
            return self._presets["file-organizer"]

        # Simple/short queries → fast chat (but NOT action requests)
        action_words = ["open", "close", "launch", "start", "run", "search", "find", "send", "play"]
        starts_with_action = any(input_lower.startswith(w) for w in action_words)
        if len(user_input.split()) <= 6 and "?" in user_input and not starts_with_action:
            return self._presets["chat-simple"]

        # Default
        return self._presets["general"]
