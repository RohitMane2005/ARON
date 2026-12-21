"""
Terminal plugin handler.

Action: run_command

SECURITY: commands are validated against an allowlist of specific program
names (core.command_safety) and executed via argv — never `shell=True` /
a shell string. This means shell metacharacters (`;`, `&&`, `|`, backticks,
`$()`, redirection) in arguments are inert, not interpreted.

The previous implementation used `asyncio.create_subprocess_shell` with a
regex denylist of known-dangerous patterns. That approach is fundamentally
bypassable (flag-splitting, PowerShell aliases like `ri` for Remove-Item,
encoded commands, or simply picking a dangerous program not covered by the
list) — allowlisting the small set of programs Aron actually needs is the
only approach that fails closed by construction.

A general PowerShell/cmd "run anything" action is intentionally NOT
provided (see core.command_safety for the rationale) — there is no safe
way to allowlist an entire scripting language.
"""

import asyncio
import logging
from pathlib import Path

from aron.core.command_safety import parse_and_validate, CommandRejected
from aron.core.path_guard import resolve_safe_path, PathSecurityError

logger = logging.getLogger(__name__)

MAX_OUTPUT_BYTES = 8192
MAX_TIMEOUT_SECONDS = 30


async def run_command(command: str, cwd: str | None = None) -> dict:
    """Execute an allowlisted command directly (no shell)."""
    try:
        argv = parse_and_validate(command)
    except CommandRejected as e:
        return {"success": False, "message": e.message, "blocked": True}

    if cwd:
        try:
            work_dir = resolve_safe_path(cwd, must_exist=True)
        except PathSecurityError as e:
            return {"success": False, "message": str(e), "blocked": True}
    else:
        work_dir = Path.home()

    try:
        process = await asyncio.create_subprocess_exec(
            *argv,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            cwd=str(work_dir),
        )

        try:
            stdout, stderr = await asyncio.wait_for(
                process.communicate(), timeout=MAX_TIMEOUT_SECONDS
            )
        except asyncio.TimeoutError:
            process.kill()
            return {
                "success": False,
                "message": f"Command timed out after {MAX_TIMEOUT_SECONDS}s: {command}",
            }

        stdout_text = stdout.decode("utf-8", errors="replace")[:MAX_OUTPUT_BYTES]
        stderr_text = stderr.decode("utf-8", errors="replace")[:MAX_OUTPUT_BYTES]

        logger.info("Executed command: %s (exit=%d)", argv, process.returncode)

        return {
            "success": process.returncode == 0,
            "message": f"Command exited with code {process.returncode}",
            "stdout": stdout_text,
            "stderr": stderr_text,
            "exit_code": process.returncode,
            "command": command,
            "cwd": str(work_dir),
        }

    except FileNotFoundError:
        return {
            "success": False,
            "message": f"'{argv[0]}' is not installed or not on PATH.",
        }
    except Exception as e:
        return {
            "success": False,
            "message": f"Error running command: {str(e)}",
        }
