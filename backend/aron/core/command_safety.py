"""
Command Safety — allowlist-based command validation.

Replaces the previous regex denylist approach (fragile — trivially bypassed
by flag-splitting, PowerShell aliases, encoded commands, or simply picking
a dangerous program not on the list) with:

  1. An allowlist of specific program names Aron is permitted to run at all.
  2. Execution via argv (subprocess exec), never `shell=True` / a shell
     string. This means shell metacharacters in arguments (`;`, `&&`, `|`,
     backticks, `$()`, redirection) are inert — they're passed through as
     literal argument text, never interpreted by a shell.

A general-purpose shell/PowerShell "run anything" tool is intentionally
NOT provided, because no denylist over natural-language-adjacent shell
syntax can be made complete. If a task genuinely needs a shell built-in
(pipes, redirection, globbing), it needs a dedicated, narrowly-scoped tool
for that specific operation instead.
"""

import shlex

# Programs Aron may invoke directly. Keep this list narrow and intentional —
# every entry is something that can run with attacker-influenced arguments
# and still not escape into an interpreter or the filesystem outside of what
# path_guard already permits.
ALLOWED_PROGRAMS = {
    # dev tooling
    "git", "gh", "npm", "npx", "pip", "pip3", "python", "python3", "node",
    "yarn", "pnpm", "poetry", "pytest", "cargo", "go", "mvn", "gradle",
    "dotnet", "make", "tsc", "eslint", "black", "ruff", "mypy",
    # read-only inspection
    "dir", "ls", "cat", "type", "where", "which", "whoami", "echo",
    "pwd", "find", "tree",
}

# Never allowed, even if a future config change accidentally adds them to
# ALLOWED_PROGRAMS — defense in depth against configuration mistakes.
HARD_BLOCKED_PROGRAMS = {
    "powershell", "pwsh", "cmd", "cmd.exe", "bash", "sh", "zsh",
    "wscript", "cscript", "reg", "regedit", "diskpart", "bcdedit",
    "sfc", "takeown", "icacls", "format", "shutdown", "net", "netsh",
    "sc", "runas", "rundll32", "mshta", "certutil", "curl", "wget",
}


class CommandRejected(Exception):
    """Raised when a command fails validation. The message is safe to show
    to the user/UI directly."""

    def __init__(self, message: str):
        self.message = message
        super().__init__(message)


# Programs that are themselves general-purpose interpreters. Allowlisting
# the program isn't enough for these — an inline-eval flag (`-c`, `-e`,
# `--eval`) turns "run python" into "run arbitrary code", which defeats the
# entire point of allowlisting. These specific flags are blocked even
# though the program itself is allowed.
_INTERPRETER_DANGEROUS_FLAGS = {
    "python": {"-c", "--command"},
    "python3": {"-c", "--command"},
    "node": {"-e", "--eval", "-p", "--print"},
}


def _base_program_name(token: str) -> str:
    name = token.replace("\\", "/").rsplit("/", 1)[-1].lower()
    if name.endswith(".exe"):
        name = name[:-4]
    return name


def parse_and_validate(command: str) -> list[str]:
    """
    Tokenize and validate a command string.

    Returns the argv list to pass to `subprocess`/`asyncio.create_subprocess_exec`
    directly (never `shell=True`). Raises CommandRejected if the command's
    program isn't allowlisted, uses a blocked inline-eval flag, or the
    command can't be safely tokenized.
    """
    command = (command or "").strip()
    if not command:
        raise CommandRejected("Empty command.")

    try:
        tokens = shlex.split(command, posix=True)
    except ValueError as e:
        raise CommandRejected(f"Could not parse command safely: {e}")

    if not tokens:
        raise CommandRejected("Empty command.")

    program = _base_program_name(tokens[0])

    if program in HARD_BLOCKED_PROGRAMS:
        raise CommandRejected(
            f"'{tokens[0]}' is always blocked by security policy and cannot be run, "
            f"even with confirmation."
        )

    if program not in ALLOWED_PROGRAMS:
        raise CommandRejected(
            f"'{tokens[0]}' is not on Aron's allowed command list. Only a fixed set of "
            f"dev-tooling commands may run (git, npm, pip, python, node, pytest, etc.). "
            f"General shell/PowerShell execution is not supported."
        )

    dangerous_flags = _INTERPRETER_DANGEROUS_FLAGS.get(program)
    if dangerous_flags:
        for tok in tokens[1:]:
            flag = tok.split("=", 1)[0]
            if flag in dangerous_flags:
                raise CommandRejected(
                    f"'{flag}' is not permitted with '{program}' — inline code-execution "
                    f"flags defeat the command allowlist. Run a script file instead."
                )

    return tokens
