"""
Developer Assistant plugin handler.

Actions: open_project, run_command, git_status, git_commit, git_pull,
git_push, auto_fix_and_test

SECURITY: run_command and git operations use core.command_safety /
core.path_guard rather than raw `shell=True` execution or unvalidated
paths (see terminal/handler.py for the rationale).
"""

import asyncio
import logging
import subprocess
from pathlib import Path

from aron.core.command_safety import parse_and_validate, CommandRejected
from aron.core.path_guard import resolve_safe_path, PathSecurityError

logger = logging.getLogger(__name__)

MAX_OUTPUT_LENGTH = 3000


async def _run_argv(argv: list[str], cwd: str, timeout: int = 60) -> dict:
    try:
        process = await asyncio.create_subprocess_exec(
            *argv,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            cwd=cwd,
        )
        stdout_b, stderr_b = await asyncio.wait_for(process.communicate(), timeout=timeout)
        stdout = stdout_b.decode("utf-8", "replace").strip()
        stderr = stderr_b.decode("utf-8", "replace").strip()
        if len(stdout) > MAX_OUTPUT_LENGTH:
            stdout = stdout[:MAX_OUTPUT_LENGTH] + "\n... (output truncated)"
        if len(stderr) > MAX_OUTPUT_LENGTH:
            stderr = stderr[:MAX_OUTPUT_LENGTH] + "\n... (output truncated)"
        return {"success": process.returncode == 0, "stdout": stdout, "stderr": stderr, "return_code": process.returncode}
    except asyncio.TimeoutError:
        return {"success": False, "stdout": "", "stderr": f"Timed out after {timeout}s", "return_code": -1}
    except FileNotFoundError:
        return {"success": False, "stdout": "", "stderr": f"'{argv[0]}' not found", "return_code": -1}
    except Exception as e:
        return {"success": False, "stdout": "", "stderr": str(e), "return_code": -1}


async def open_project(path: str) -> dict:
    """Open a project folder in VS Code."""
    try:
        project_path = resolve_safe_path(path, must_exist=True)
    except PathSecurityError as e:
        return {"success": False, "message": str(e)}

    try:
        subprocess.Popen(["code", str(project_path)])
        return {"success": True, "message": f"Opened {project_path.name} in VS Code", "path": str(project_path)}
    except FileNotFoundError:
        subprocess.Popen(["explorer", str(project_path)])
        return {
            "success": True,
            "message": f"Opened {project_path.name} in File Explorer (VS Code not found in PATH)",
            "path": str(project_path),
        }


async def run_command(command: str, cwd: str | None = None) -> dict:
    """Run an allowlisted command in a specified (path-guarded) directory."""
    try:
        argv = parse_and_validate(command)
    except CommandRejected as e:
        return {"success": False, "message": e.message, "blocked": True}

    try:
        work_dir = resolve_safe_path(cwd, must_exist=True) if cwd else Path.home()
    except PathSecurityError as e:
        return {"success": False, "message": str(e), "blocked": True}

    logger.info("Running command: %s (in %s)", argv, work_dir)
    result = await _run_argv(argv, cwd=str(work_dir))

    output_parts = []
    if result["stdout"]:
        output_parts.append(result["stdout"])
    if result["stderr"]:
        output_parts.append(f"STDERR: {result['stderr']}")

    return {
        "success": result["success"],
        "message": f"Command {'completed' if result['success'] else 'failed'}: {command}",
        "output": "\n".join(output_parts) if output_parts else "(no output)",
        "return_code": result["return_code"],
    }


async def git_status(repo_path: str) -> dict:
    try:
        repo = resolve_safe_path(repo_path, must_exist=True)
    except PathSecurityError as e:
        return {"success": False, "message": str(e)}

    branch_result = await _run_argv(["git", "branch", "--show-current"], cwd=str(repo))
    status_result = await _run_argv(["git", "status", "--short"], cwd=str(repo))
    log_result = await _run_argv(["git", "log", "--oneline", "-5"], cwd=str(repo))

    branch = branch_result["stdout"] if branch_result["success"] else "unknown"
    status = status_result["stdout"] if status_result["success"] else status_result["stderr"]
    recent_commits = log_result["stdout"] if log_result["success"] else ""

    return {
        "success": True,
        "branch": branch,
        "status": status if status else "Working tree clean",
        "recent_commits": recent_commits,
        "message": f"Branch: {branch} | {'Clean' if not status else f'{len(status.splitlines())} changes'}",
    }


async def git_commit(repo_path: str, message: str) -> dict:
    try:
        repo = resolve_safe_path(repo_path, must_exist=True)
    except PathSecurityError as e:
        return {"success": False, "message": str(e)}

    add_result = await _run_argv(["git", "add", "-A"], cwd=str(repo))
    if not add_result["success"]:
        return {"success": False, "message": f"Failed to stage changes: {add_result['stderr']}"}

    commit_result = await _run_argv(["git", "commit", "-m", message], cwd=str(repo))
    if commit_result["success"]:
        return {"success": True, "message": f"Committed with message: '{message}'", "output": commit_result["stdout"]}
    return {"success": False, "message": f"Commit failed: {commit_result['stderr'] or commit_result['stdout']}"}


async def git_pull(repo_path: str) -> dict:
    try:
        repo = resolve_safe_path(repo_path, must_exist=True)
    except PathSecurityError as e:
        return {"success": False, "message": str(e)}

    result = await _run_argv(["git", "pull"], cwd=str(repo))
    return {
        "success": result["success"],
        "message": f"Git pull {'succeeded' if result['success'] else 'failed'}",
        "output": result["stdout"] or result["stderr"],
    }


async def git_push(repo_path: str) -> dict:
    try:
        repo = resolve_safe_path(repo_path, must_exist=True)
    except PathSecurityError as e:
        return {"success": False, "message": str(e)}

    result = await _run_argv(["git", "push"], cwd=str(repo))
    return {
        "success": result["success"],
        "message": f"Git push {'succeeded' if result['success'] else 'failed'}",
        "output": result["stdout"] or result["stderr"],
    }


async def auto_fix_and_test(project_path: str, test_command: str, max_iterations: int | None = None) -> dict:
    """
    Supervised edit->test->fix loop: run `test_command` in `project_path`,
    and if it fails, ask the AI to fix the most likely file and retry — up
    to a hard iteration cap. See core/dev_agent.py for the full behavior
    and safety properties. This single action is Tier 2 (one confirmation
    authorizes the whole bounded loop; each iteration is still individually
    audited).
    """
    from aron.core.dev_agent import get_dev_agent_loop
    loop = get_dev_agent_loop()
    result = await loop.run(
        project_path=project_path,
        test_command=test_command,
        max_iterations=max_iterations,
    )
    return result
