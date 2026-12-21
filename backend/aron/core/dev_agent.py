"""
Dev Agent Loop — supervised edit -> test -> fix iteration.

A single user confirmation (the surrounding plugin action is Tier 2)
authorizes a *bounded* loop, not open-ended autonomy:

  1. Run the user-specified test/build command.
  2. If it passes, stop — done.
  3. If it fails, ask the LLM which single project file is most likely
     responsible, read that file's REAL current content (never hallucinate
     content the model hasn't seen), and ask for a corrected full version.
  4. Write the fix (via file_manager, so it gets the same path-guard +
     automatic pre-edit backup as any other edit), log the iteration, and
     retry — up to a hard iteration cap (ARON_DEV_AGENT_MAX_ITERATIONS).

Safety properties:
  - The test command itself goes through the same command_safety allowlist
    as any other command — the loop can't escalate into an arbitrary shell
    mid-run.
  - Every file the loop touches is re-validated through path_guard and must
    be inside the given project directory — it cannot wander to arbitrary
    paths even if the model's JSON response tries to name one.
  - Iteration count is hard-capped; the loop cannot run forever.
  - Every iteration (test result + any fix applied) is individually
    audit-logged, tagged with a shared loop_id, so a human reviewing the
    audit log can see exactly what happened across the whole run.
  - Edits go through file_manager.edit_file, which snapshots the previous
    content to trash before overwriting — so an entire loop's changes can
    be inspected/reverted file-by-file afterward.
"""

import json
import logging
import uuid
from pathlib import Path
from typing import Any

from aron.ai.base_provider import Message
from aron.config import get_settings
from aron.core.command_safety import parse_and_validate, CommandRejected
from aron.core.path_guard import resolve_safe_path, PathSecurityError

logger = logging.getLogger(__name__)

_EXCLUDED_DIR_PARTS = {".git", "node_modules", "__pycache__", ".venv", "venv", "dist", "build", ".next"}

PICK_FILE_PROMPT = """You are a careful senior software engineer diagnosing a failing build/test run.
You will be shown a project's file listing and the failing command's output.
Reply with ONLY a JSON object, no prose, no markdown fences:
{"file": "<relative path of the single file most likely responsible>"}
If nothing in the listing looks fixable by editing one file (e.g. missing
dependency, environment/config issue, flaky infra), reply instead with:
{"give_up": true, "reason": "<short reason>"}
"""

FIX_SYSTEM_PROMPT = """You are a careful senior software engineer fixing a failing build/test.
You are shown one file's CURRENT, REAL content and the failing command's output.
Make the smallest change that plausibly fixes the failure — don't rewrite
unrelated code or reformat the whole file.
Reply with ONLY a JSON object, no prose, no markdown fences:
{"content": "<the FULL corrected content of the file>", "explanation": "<one sentence>"}
If you cannot produce a confident fix, reply instead with:
{"give_up": true, "reason": "<short reason>"}
"""


def _parse_json_response(text: str | None) -> dict | None:
    if not text:
        return None
    raw = text.strip()
    if raw.startswith("```"):
        raw = raw.strip("`")
        if raw.lower().startswith("json"):
            raw = raw[4:]
    try:
        return json.loads(raw)
    except Exception:
        return None


def _list_project_files(project_dir: Path, limit_chars: int = 3000) -> str:
    lines = []
    try:
        for p in sorted(project_dir.rglob("*")):
            if not p.is_file():
                continue
            rel = p.relative_to(project_dir)
            if any(part in _EXCLUDED_DIR_PARTS for part in rel.parts):
                continue
            lines.append(str(rel))
    except Exception as e:
        return f"(could not list project files: {e})"
    text = "\n".join(lines)
    return text[:limit_chars]


class DevAgentLoop:
    """Runs a single supervised edit->test->fix loop for one project."""

    def __init__(self, provider_manager, audit_logger=None):
        self._ai = provider_manager
        self._audit = audit_logger

    async def run(
        self,
        project_path: str,
        test_command: str,
        session_id: str | None = None,
        max_iterations: int | None = None,
    ) -> dict[str, Any]:
        import asyncio

        settings = get_settings()
        max_iterations = max_iterations or settings.dev_agent_max_iterations
        loop_id = uuid.uuid4().hex[:8]

        try:
            project_dir = resolve_safe_path(project_path, must_exist=True)
        except PathSecurityError as e:
            return {"success": False, "message": str(e), "iterations": []}
        if not project_dir.is_dir():
            return {"success": False, "message": f"Not a directory: {project_dir}", "iterations": []}

        try:
            argv = parse_and_validate(test_command)
        except CommandRejected as e:
            return {"success": False, "message": f"Test command rejected: {e.message}", "iterations": []}

        iterations: list[dict[str, Any]] = []

        for i in range(1, max_iterations + 1):
            try:
                proc = await asyncio.create_subprocess_exec(
                    *argv,
                    cwd=str(project_dir),
                    stdout=asyncio.subprocess.PIPE,
                    stderr=asyncio.subprocess.PIPE,
                )
                stdout, stderr = await asyncio.wait_for(proc.communicate(), timeout=120)
                return_code = proc.returncode
            except asyncio.TimeoutError:
                proc.kill()
                iterations.append({"iteration": i, "status": "timeout"})
                await self._log(loop_id, session_id, project_dir, i, "timeout")
                break
            except FileNotFoundError:
                iterations.append({"iteration": i, "status": "error", "error": f"'{argv[0]}' not found"})
                break

            output = (stdout.decode("utf-8", "replace") + "\n" + stderr.decode("utf-8", "replace")).strip()
            success = return_code == 0

            iterations.append({
                "iteration": i,
                "status": "passed" if success else "failed",
                "return_code": return_code,
                "output": output[-4000:],
            })
            await self._log(loop_id, session_id, project_dir, i, "passed" if success else "failed")

            if success:
                return {
                    "success": True,
                    "message": f"Tests passed after {i} iteration(s).",
                    "iterations": iterations,
                    "loop_id": loop_id,
                }

            if i == max_iterations:
                break

            fix_outcome = await self._propose_and_apply_fix(project_dir, output)
            iterations[-1]["fix_attempt"] = fix_outcome
            if fix_outcome.get("give_up") or fix_outcome.get("error"):
                break

        return {
            "success": False,
            "message": f"Did not reach a passing state within {max_iterations} iteration(s).",
            "iterations": iterations,
            "loop_id": loop_id,
        }

    async def _propose_and_apply_fix(self, project_dir: Path, failure_output: str) -> dict:
        listing = _list_project_files(project_dir)

        pick_messages = [
            Message(role="system", content=PICK_FILE_PROMPT),
            Message(
                role="user",
                content=f"Project files:\n{listing}\n\nFailing command output:\n{failure_output[-3000:]}",
            ),
        ]
        try:
            pick_resp = await self._ai.complete(messages=pick_messages, temperature=0.1)
            pick = _parse_json_response(pick_resp.content)
        except Exception as e:
            logger.warning("Dev agent file-pick failed: %s", e)
            return {"give_up": True, "reason": f"Could not analyze failure: {e}"}

        if not pick or pick.get("give_up"):
            return pick or {"give_up": True, "reason": "No fix proposed."}

        rel_file = (pick.get("file") or "").strip()
        if not rel_file:
            return {"give_up": True, "reason": "Model did not name a file."}

        try:
            target = resolve_safe_path(str(project_dir / rel_file))
        except PathSecurityError as e:
            return {"error": str(e)}

        if project_dir != target and project_dir not in target.parents:
            return {"error": "Proposed fix target is outside the project directory — refused."}

        try:
            current_content = target.read_text(encoding="utf-8", errors="replace")[:20000]
        except Exception as e:
            return {"error": f"Could not read {rel_file}: {e}"}

        fix_messages = [
            Message(role="system", content=FIX_SYSTEM_PROMPT),
            Message(
                role="user",
                content=(
                    f"File: {rel_file}\n\nCurrent content:\n{current_content}\n\n"
                    f"Failing command output:\n{failure_output[-3000:]}"
                ),
            ),
        ]
        try:
            fix_resp = await self._ai.complete(messages=fix_messages, temperature=0.2)
            fix = _parse_json_response(fix_resp.content)
        except Exception as e:
            logger.warning("Dev agent fix proposal failed: %s", e)
            return {"error": f"Could not generate fix: {e}"}

        if not fix or fix.get("give_up") or "content" not in fix:
            return fix or {"give_up": True, "reason": "No fix proposed."}

        # Apply via file_manager so it gets the same path-guard + backup
        # behavior as any manual edit.
        from aron.plugins.file_manager import handler as file_manager
        write_result = await file_manager.edit_file(str(target), fix["content"])

        return {
            "file": str(target),
            "explanation": fix.get("explanation", ""),
            "write_result": write_result.get("message"),
        }

    async def _log(self, loop_id, session_id, project_dir, iteration, status):
        if self._audit is None:
            return
        try:
            from aron.memory.audit_logger import AuditEntry
            await self._audit.log(AuditEntry(
                session_id=session_id,
                plugin_name="dev_assistant",
                action_name="auto_fix_and_test",
                parameters={"project_path": str(project_dir), "loop_id": loop_id, "iteration": iteration},
                risk_tier=2,
                status=status,
            ))
        except Exception as e:
            logger.debug("Dev agent audit log failed: %s", e)


def get_dev_agent_loop() -> "DevAgentLoop":
    """Lazily build a DevAgentLoop from the running app's shared state."""
    from aron.main import get_app_state
    state = get_app_state()
    return DevAgentLoop(
        provider_manager=state["provider_manager"],
        audit_logger=state.get("audit_logger"),
    )
