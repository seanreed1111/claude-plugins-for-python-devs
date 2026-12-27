"""Hooks for the python-dev-toolkit plugin: the user's standing rules at the start of each session
and subagent, checks after each Python edit, and a review before Claude stops.

`gate.py context` runs on SessionStart and SubagentStart. It adds `standing-rules.md` (next to this
file) to Claude's context. Turn it off in one repo with `PYTHON_DEV_TOOLKIT_RULES_IS_ON=false`.

`gate.py edit` runs on PostToolUse for Edit and Write. For a `.py` file it runs ruff, ty and the
file's tests with the project's own tools, and feeds any failure back to Claude. It also records
the file as edited in this session. For a `.sh`, `.bash`, `.ps1`, `.psm1` or `.psd1` file it scans for
dangerous code with `script_scan.py` (rules in `script-danger-rules.toml`), plus ShellCheck or
PSScriptAnalyzer when installed: a high or critical finding fails the check, medium findings and linter
warnings are a note for Claude. SECURITY.md describes the rules and the inline suppression. For a
`.md`, `.mdx` or `.mmd` file that holds a Mermaid diagram it runs `diagram_check.py` (plus the render
check when a `mermaid` CLI is on PATH) and hands any finding to Claude as a note: it never blocks, and
it does not record the file for the Stop review.

`gate.py stop` runs on Stop. If Python files edited in this session still differ from HEAD and
haven't been reviewed in their current state, it blocks the stop once and asks Claude to run the
`python-dev-toolkit:ai-code-validator` subagent on them. Files reviewed earlier in the session are a
"re-check": the message and the `validate` report say so, and the validator spends less on them.

`gate.py review-start` and `gate.py review-stop` run on SubagentStart and SubagentStop for that
validator. While one is running, the Stop hook does not block (Claude starts it in the background and
ends its turn, so a block would only cost a turn), and the review is recorded when the validator stops.

`gate.py approve` runs on PreToolUse for MCP tools and the built-in Artifact tool. It allows a call,
with no permission prompt, when `approved-mcp-servers.json` lists the tool (apart from that file's
`always_ask` tools) or the user allowed it for this session. Otherwise it returns no decision.
SECURITY.md at the repository root is the policy behind the list.

`gate.py session-allow` runs on UserPromptExpansion for `/python-dev-toolkit:allow-for-session`, which
only the user can type. It records, lists or clears the MCP servers and tools allowed for the rest of
this session, in the session's state folder, and shows the user what changed.

`gate.py secret-scan` runs on PreToolUse for Bash. When the command runs `git commit`, it scans what
the commit would take in with gitleaks first: staged changes, other changes to tracked files (for
`commit -a`), and new files when the same command also runs `git add`. A finding blocks the commit;
a secret whose value contains FAKEFAKEFAKE is a test fake and passes. It uses the repo's own
`.gitleaks.toml`, else the ci-checks template's. Without gitleaks on PATH it asks the user before the
commit goes ahead. It has its own switch, so turning the other hooks off keeps it: skip it in one repo
with `PYTHON_DEV_TOOLKIT_SKIPS_SECRET_SCAN=true`.

`gate.py session-prompt` is not a Claude Code hook event: the plugin's mod (`register.mjs`) runs it
when Claude Code is about to ask the user about an MCP tool or Artifact. It says which answers the
mod's question offers (Yes, Yes for this session and No, or only Yes and No for a tool the approved
list keeps asking about) and records a "Yes, for this session" in the same file as
`/python-dev-toolkit:allow-for-session`.

`gate.py pre-run` runs on PreToolUse for Bash, PowerShell, Edit and Write. It scans the command, and the
shell scripts it runs, for dangerous code before it runs. With
`PYTHON_DEV_TOOLKIT_ASKS_BEFORE_SKILL_CODE=true` it also asks before a command runs code from an installed
skill or plugin folder that the user hasn't approved as it is now (`skill_code.py`). That switch is off by
default, and is read from the user's own settings, so a project can't turn it off.

`gate.py skill-load` runs on PreSkillShellCommand, for the commands a skill runs while it loads. Behind the
same switch, it blocks what pre-run would deny or ask about, since that event can't ask. It is registered in
`skill-load.json`, apart from `hooks.json`, because a Claude Code that doesn't know the event can reject the
whole file that names it.

`gate.py approve-skill` runs on UserPromptExpansion for `/python-dev-toolkit:approve-skill`, which only the
user can type. It approves a skill or plugin folder until its files change, or lists or removes approvals.

All but the question about skill code are on by default and return at once when there is nothing to check. Turn them off in one
repo with `PYTHON_DEV_TOOLKIT_HOOKS_IS_ON=false`. The script scan has its own switch:
`PYTHON_DEV_TOOLKIT_SKIPS_SCRIPT_SCAN=true` turns it off, and `PYTHON_DEV_TOOLKIT_HOOKS_IS_ON=false`
does not (a change from before the scan existed, when that switch turned off every check). Each switch is read from the environment or from the
`env` block of the repo's `.claude/settings.json` or `.claude/settings.local.json`. On/off switches
take `true` or `false`; the older names without `_IS_ON` (`PYTHON_DEV_TOOLKIT_HOOKS=off`,
`PYTHON_DEV_TOOLKIT_RULES=off`, `PYTHON_DEV_TOOLKIT_MUTMUT=1`) are still read when the new one is unset.

Standard library only; Python 3.11+.
"""

from __future__ import annotations

import argparse
import concurrent.futures
import difflib
import hashlib
import importlib.util
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import time
import tomllib
import urllib.error
import urllib.request
from collections.abc import Callable
from pathlib import Path
from typing import Any, NamedTuple

OFF_VALUES = {"0", "off", "false", "no"}
SKIP_DIRS = {
    ".git",
    ".venv",
    "venv",
    "node_modules",
    "mutants",
    "__pycache__",
    ".tox",
    ".nox",
}
STATE_MAX_AGE = 7 * 24 * 3600
OUTPUT_LIMIT = 3000
STEP_TIMEOUT = 60
DEFAULT_REVIEW_MIN_LINES = 5
INFLIGHT_MAX_AGE = 15 * 60
VALIDATOR_AGENT = "ai-code-validator"
HANDBACK_TOOL = "SubagentHandback"
TRANSCRIPT_TAIL = 4 * 1024 * 1024
DIFF_LIMIT = 20000
REPORT_VERSION = "gate validate report v1"
EXTRA_RUFF_RULES = "S,DTZ,ASYNC,BLE,PT,RUF006,FBT001,FBT002,ERA001"
GITLEAKS_VERSION = "8.30.1"
GITLEAKS_TEMPLATE = (
    Path(__file__).resolve().parents[1]
    / "skills"
    / "ci-checks"
    / "templates"
    / "gitleaks.toml"
)
SECRET_SCAN_TIMEOUT = 60
LEAK_EXIT_CODE = 99
UNTRACKED_FILE_LIMIT = 2000
UNTRACKED_SIZE_LIMIT = 5 * 1024 * 1024
FINDINGS_SHOWN = 20
# `git` with global options (`-C dir`, `-c key=value`, `--no-pager`, ...) and then the subcommand.
GIT_OPTIONS = r"(?P<options>(?:\s+-[Cc]\s*\S+|\s+--[\w-]+(?:=\S+)?)*)"
GIT_COMMIT = re.compile(r"(?:^|[\s;&|(])git" + GIT_OPTIONS + r"\s+commit(?![\w-])")
GIT_ADD = re.compile(r"(?:^|[\s;&|(])git" + GIT_OPTIONS + r"\s+add(?![\w-])")


def setting(project: Path, name: str) -> str | None:
    """Read a variable from the environment, else from the repo's Claude settings files."""
    if name in os.environ:
        return os.environ[name]
    for settings_file in ("settings.local.json", "settings.json"):
        try:
            data = json.loads(
                (project / ".claude" / settings_file).read_text(encoding="utf-8")
            )
        except (OSError, ValueError):
            continue
        env = data.get("env") if isinstance(data, dict) else None
        if isinstance(env, dict) and name in env:
            return str(env[name])
    return None


def is_on(project: Path, name: str, *, default: bool) -> bool:
    """An on/off switch. `<name>_IS_ON` set to `true` or `false` decides; any other value is ignored.

    Unset, the older `<name>` still counts, as it did before the switches were booleans: for a switch
    that is on by default (HOOKS, RULES), one of OFF_VALUES turns it off; for one that is off by
    default (MUTMUT), `1` turns it on.
    """
    new = setting(project, f"{name}_IS_ON")
    if new is not None and new.strip().lower() in ("true", "false"):
        return new.strip().lower() == "true"
    old = setting(project, name)
    if old is None:
        return default
    if default:
        return old.strip().lower() not in OFF_VALUES
    return old.strip() == "1"


def context(payload: dict, project: Path) -> int:
    """Add the user's standing rules to the context of a new session or subagent."""
    if not is_on(project, "PYTHON_DEV_TOOLKIT_RULES", default=True):
        return 0
    event = payload.get("hook_event_name")
    if event not in ("SessionStart", "SubagentStart"):
        return 0
    try:
        rules = (Path(__file__).parent / "standing-rules.md").read_text(
            encoding="utf-8"
        )
    except OSError:
        return 0
    if not rules.strip():
        return 0
    output = {"hookEventName": event, "additionalContext": rules.strip()}
    print(json.dumps({"hookSpecificOutput": output}))
    return 0


def safe_session_id(session_id: str) -> str:
    return "".join(c for c in session_id if c.isalnum() or c in "-_") or "unknown"


def state_root() -> Path:
    """The folder that holds one state folder per session."""
    base = Path(
        os.environ.get("CLAUDE_PLUGIN_DATA")
        or Path(tempfile.gettempdir()) / "python-dev-toolkit"
    )
    return base / "gate"


def session_dir(session_id: str) -> Path:
    """This session's state folder. Edited files are one marker file each, so edits that run at
    the same time never overwrite each other's record."""
    folder = state_root()
    folder.mkdir(parents=True, exist_ok=True)
    now = time.time()
    for old in folder.iterdir():
        try:
            if now - old.stat().st_mtime <= STATE_MAX_AGE:
                continue
            if old.is_dir():
                shutil.rmtree(old, ignore_errors=True)
            else:
                old.unlink()
        except OSError:
            pass
    path = folder / safe_session_id(session_id)
    (path / "edited").mkdir(parents=True, exist_ok=True)
    os.utime(path)  # keeps an active session's folder from ageing out
    return path


def write_atomic(path: Path, text: str) -> None:
    """Write via a temporary file of its own, so concurrent writers never share one."""
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(text)
        os.replace(tmp, path)
    except OSError:
        Path(tmp).unlink(missing_ok=True)
        raise


def record_edit(folder: Path, path: Path) -> None:
    marker = folder / "edited" / hashlib.sha256(str(path).encode()).hexdigest()
    write_atomic(marker, str(path))


def edited_files(folder: Path) -> list[str]:
    paths = set()
    for marker in (folder / "edited").iterdir():
        if marker.name.startswith("."):
            continue
        try:
            paths.add(marker.read_text(encoding="utf-8"))
        except OSError:
            pass
    return sorted(paths)


def snapshot_file(folder: Path, path: Path, base: Path | None = None) -> Path:
    """Where a file's snapshot lives: `reviewed-files/` of the session, or another folder `base`."""
    root = base if base is not None else folder / "reviewed-files"
    return root / hashlib.sha256(str(path).encode()).hexdigest()


def read_state(path: Path) -> tuple[str | None, str | None]:
    """The sha256 and the text of a file now; (None, None) when it is gone."""
    try:
        data = path.read_bytes()
    except OSError:
        return None, None
    return hashlib.sha256(data).hexdigest(), data.decode("utf-8", errors="replace")


def write_snapshot(folder: Path, path: Path, base: Path | None = None) -> None:
    """Remember a file's content as reviewed in this session (or, with `base`, as under review)."""
    sha, text = read_state(path)
    target = snapshot_file(folder, path, base)
    target.parent.mkdir(parents=True, exist_ok=True)
    write_atomic(
        target, json.dumps({"path": str(path), "sha256": sha, "content": text})
    )


def read_snapshot(folder: Path, path: Path) -> dict | None:
    try:
        data = json.loads(snapshot_file(folder, path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def is_pending(folder: Path, path: Path) -> bool:
    """True when the file has no reviewed snapshot or has changed since it."""
    snapshot = read_snapshot(folder, path)
    return snapshot is None or snapshot.get("sha256") != read_state(path)[0]


def split_by_review(
    folder: Path | None, files: list[Path]
) -> tuple[list[Path], list[Path]]:
    """(first reviews, re-checks). A file with a snapshot was reviewed earlier in this session, so
    its next review is a re-check of what changed since."""
    if folder is None:
        return list(files), []
    rechecks = [p for p in files if read_snapshot(folder, p) is not None]
    return [p for p in files if p not in rechecks], rechecks


def review_label(first: list[Path], rechecks: list[Path]) -> str:
    if rechecks and first:
        return "mixed"
    return "re-check" if rechecks else "first review"


def is_validator(payload: dict) -> bool:
    """True for the validator, whether agent_type is `ai-code-validator` or plugin-scoped."""
    return str(payload.get("agent_type") or "").rsplit(":", 1)[-1] == VALIDATOR_AGENT


def review_in_flight(folder: Path) -> bool:
    """True when a validator started in this session and has not stopped. A record older than
    INFLIGHT_MAX_AGE is a validator that died: it is removed and ignored."""
    base = folder / "inflight"
    try:
        entries = list(base.iterdir())
    except OSError:
        return False
    now = time.time()
    running = False
    for entry in entries:
        try:
            if now - entry.stat().st_mtime <= INFLIGHT_MAX_AGE:
                running = True
            else:
                shutil.rmtree(entry, ignore_errors=True)
        except OSError:
            pass
    return running


def head_text(project: Path, path: Path) -> str:
    """The file as committed at HEAD, or "" when it is new, untracked or git can't say."""
    try:
        relative = path.relative_to(project).as_posix()
    except ValueError:
        return ""
    code, out = run(["git", "show", f"HEAD:./{relative}"], project)
    return "" if code else out


def baseline_text(project: Path, folder: Path | None, path: Path) -> str:
    """What a change to this file is measured against: the last reviewed snapshot, else HEAD."""
    snapshot = read_snapshot(folder, path) if folder else None
    if snapshot is not None:
        return snapshot.get("content") or ""
    return head_text(project, path)


def diff_lines(old: str, new: str, label: str = "") -> list[str]:
    return list(
        difflib.unified_diff(
            old.splitlines(),
            new.splitlines(),
            fromfile=f"a/{label}",
            tofile=f"b/{label}",
            lineterm="",
            n=2,
        )
    )


def changed_line_count(old: str, new: str) -> int:
    """Lines added plus lines removed between two texts."""
    return sum(
        1
        for line in diff_lines(old, new)[2:]
        if line.startswith(("+", "-")) and not line.startswith(("+++ ", "--- "))
    )


def min_review_lines(project: Path) -> int:
    """PYTHON_DEV_TOOLKIT_REVIEW_MIN_LINES: smaller changes pass without a review. 0 reviews all."""
    raw = setting(project, "PYTHON_DEV_TOOLKIT_REVIEW_MIN_LINES")
    try:
        value = int((raw or "").strip())
    except ValueError:
        return DEFAULT_REVIEW_MIN_LINES
    return value if value >= 0 else DEFAULT_REVIEW_MIN_LINES


def tool(project: Path, name: str) -> list[str] | None:
    """The project's own copy of a tool, else one on PATH. Never installs anything."""
    for scripts in ("bin", "Scripts"):
        for suffix in ("", ".exe"):
            candidate = project / ".venv" / scripts / f"{name}{suffix}"
            if candidate.is_file():
                return [str(candidate)]
    found = shutil.which(name)
    return [found] if found else None


def run(
    command: list[str],
    cwd: Path,
    *,
    timeout: float = STEP_TIMEOUT,
    env: dict[str, str] | None = None,
) -> tuple[int, str]:
    """Run a command; `env` adds variables to this process's environment for it."""
    try:
        # Fixed tool paths; the only arguments are file paths, and no shell is involved.
        done = subprocess.run(
            command,
            cwd=cwd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            check=False,
            env={**os.environ, **env} if env else None,
        )
    except subprocess.TimeoutExpired:
        return 1, f"timed out after {timeout:g}s"
    except OSError as exc:
        return 1, str(exc)
    return done.returncode, (done.stdout + done.stderr).rstrip()


def tail(text: str) -> str:
    return text if len(text) <= OUTPUT_LIMIT else "...\n" + text[-OUTPUT_LIMIT:]


def is_test_file(path: Path) -> bool:
    return path.name.startswith("test_") or path.stem.endswith("_test")


def tests_for(project: Path, path: Path) -> list[Path]:
    """Test files for a module: test_<name>.py or <name>_test.py next to it, in its own tests/ folder
    (tests live beside the code) or under the project's tests/ or test/.

    In the module's own tests/ folder, test_<name>_*.py counts too: a behaviour spec for
    contracts/llm.py is usually test_llm_contract.py.
    """
    if is_test_file(path):
        return [path]
    names = {f"test_{path.stem}.py", f"{path.stem}_test.py"}
    prefix = f"test_{path.stem}_"
    found = [path.parent / name for name in names if (path.parent / name).is_file()]
    beside = path.parent / "tests"
    for root in (beside, project / "tests", project / "test"):
        if not root.is_dir():
            continue
        for dirpath, dirnames, filenames in os.walk(root):
            dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS]
            found += [
                Path(dirpath) / name
                for name in filenames
                if name in names
                or (root == beside and name.startswith(prefix) and name.endswith(".py"))
            ]
    return sorted(set(found))


def edit(payload: dict, project: Path) -> int:
    raw = (payload.get("tool_input") or {}).get("file_path") or ""
    if not raw.endswith(".py"):
        return 0
    path = Path(raw)
    if not path.is_absolute():
        path = Path(payload.get("cwd") or project) / path
    path = path.resolve()
    if (
        not path.is_file()
        or not path.is_relative_to(project)
        or SKIP_DIRS & set(path.parts)
    ):
        return 0

    try:
        record_edit(session_dir(str(payload.get("session_id") or "")), path)
    except OSError:
        pass  # the checks below still run; only the Stop review loses this file

    failures: list[str] = []
    ruff = tool(project, "ruff")
    if ruff:
        code, out = run(
            [*ruff, "check", "--quiet", "--output-format", "concise", str(path)],
            project,
        )
        if code:
            failures.append(f"ruff check:\n{tail(out)}")
        code, out = run([*ruff, "format", "--check", "--quiet", str(path)], project)
        if code:
            failures.append(
                f"ruff format --check (run `ruff format {path}`):\n{tail(out)}"
            )
    ty = tool(project, "ty")
    if ty:
        code, out = run([*ty, "check", str(path)], project)
        if code:
            failures.append(f"ty check:\n{tail(out)}")
    tests = tests_for(project, path)
    # Many systems have python3 but no `python` (Debian and Ubuntu without python-is-python3).
    python = tool(project, "python") or tool(project, "python3")
    if tests and python:
        command = [
            *python,
            "-m",
            "pytest",
            "-q",
            "-x",
            "--no-header",
            "-p",
            "no:cacheprovider",
        ]
        code, out = run([*command, *map(str, tests)], project)
        if code == 1 and "No module named pytest" in out:
            pass  # this project's Python has no pytest: nothing to run the tests with
        elif code not in (0, 5):  # 5: no tests collected
            failures.append(f"pytest {' '.join(map(str, tests))}:\n{tail(out)}")

    if not failures:
        return 0
    print(
        f"python-dev-toolkit checks failed after editing {path}. Fix these, or say why not "
        "(failing tests are expected while you write them before the code):\n\n"
        + "\n\n".join(failures),
        file=sys.stderr,
    )
    return 2


# Script scan (PostToolUse for .sh and .ps1 edits). Its own switch: HOOKS_IS_ON=false leaves it on.

SCRIPT_SCAN_SWITCH = "PYTHON_DEV_TOOLKIT_SKIPS_SCRIPT_SCAN"
PSSA_TIMEOUT = 30
PSSA_COMMAND = (
    "$ErrorActionPreference = 'Stop'; "
    "Invoke-ScriptAnalyzer -Path $env:PDT_SCAN_PATH -Severity Warning,Error | "
    "ForEach-Object { '{0}:{1}: {2} {3}: {4}' -f $_.ScriptName, $_.Line, $_.RuleName, $_.Severity, $_.Message }"
)
SHELLCHECK_LINE = re.compile(r"^.+?:\d+:\d+: \w+: .+$")


def load_script_scan():
    """hooks/script_scan.py, loaded by path so it works however gate.py was started."""
    module = sys.modules.get("script_scan")
    if module is None:
        spec = importlib.util.spec_from_file_location(
            "script_scan", Path(__file__).with_name("script_scan.py")
        )
        if spec is None or spec.loader is None:
            raise ImportError("hooks/script_scan.py is missing")
        module = importlib.util.module_from_spec(spec)
        sys.modules["script_scan"] = module
        spec.loader.exec_module(module)
    return module


def script_scan_skipped(project: Path) -> bool:
    """True only when PYTHON_DEV_TOOLKIT_SKIPS_SCRIPT_SCAN is `true`; any other value scans."""
    return (setting(project, SCRIPT_SCAN_SWITCH) or "").strip().lower() == "true"


def is_script_edit(payload: dict) -> bool:
    """An Edit or Write of a .sh, .bash, .ps1, .psm1 or .psd1 file."""
    raw = str((payload.get("tool_input") or {}).get("file_path") or "")
    return bool(raw) and load_script_scan().shell_for(raw) is not None


def linter_warnings(project: Path, path: Path, shell: str) -> list[str]:
    """ShellCheck or PSScriptAnalyzer warnings when the tool is installed. A missing tool or module, a
    failure with no findings, or a timeout adds nothing. Never changes the hook's exit code."""
    if shell == "sh":
        shellcheck = tool(project, "shellcheck")
        if not shellcheck:
            return []
        code, out = run(
            [*shellcheck, "--severity=warning", "--format=gcc", str(path)], project
        )
        if code not in (0, 1):
            return []
        return [line for line in out.splitlines() if SHELLCHECK_LINE.match(line)]
    pwsh = tool(project, "pwsh")
    if not pwsh:
        return []
    # The path goes in through the environment, never into the command string.
    code, out = run(
        [*pwsh, "-NoProfile", "-NonInteractive", "-Command", PSSA_COMMAND],
        project,
        timeout=PSSA_TIMEOUT,
        env={"PDT_SCAN_PATH": str(path)},
    )
    if code:
        return []
    return [line for line in out.splitlines() if line.strip()]


def edit_script(payload: dict, project: Path) -> int:
    """PostToolUse for a script edit: scan it for dangerous code, then run the linters if installed.

    High or critical findings fail the check (exit 2, like a ruff failure); medium findings and
    linter warnings go to Claude as a note. A clean script gives no output.
    """
    if script_scan_skipped(project):
        return 0
    raw = str((payload.get("tool_input") or {}).get("file_path") or "")
    path = Path(raw)
    if not path.is_absolute():
        path = Path(payload.get("cwd") or project) / path
    path = path.resolve()
    if not path.is_file():
        return 0
    scanner = load_script_scan()
    shell = scanner.shell_for(path)
    try:
        findings = scanner.scan_file(path, scanner.load_rules())
    except ValueError as exc:
        print(
            f"python-dev-toolkit script scan: invalid rules file: {exc}",
            file=sys.stderr,
        )
        return 2
    active = [f for f in findings if not f.suppressed]
    lines = [scanner.format_finding(str(path), f) for f in active]
    warnings = linter_warnings(project, path, shell)
    if scanner.worst(active) in ("high", "critical"):
        print(
            f"python-dev-toolkit script scan found dangerous code in {path}. Change it, or tell the "
            "user why it is needed. If the user wants it on purpose, mark the line with "
            "`# python-dev-toolkit: allow[<id>] <reason>`; CI lists every suppression, and it doesn't count when "
            "you run the script.\n\n" + "\n".join(lines + warnings),
            file=sys.stderr,
        )
        return 2
    if not lines and not warnings:
        return 0
    note = (
        "python-dev-toolkit script scan notes for "
        + str(path)
        + ":\n"
        + "\n".join(lines + warnings)
    )
    output = {"hookEventName": "PostToolUse", "additionalContext": note}
    print(json.dumps({"hookSpecificOutput": output}))
    return 0


# Run-time script scan (PreToolUse for Bash and PowerShell commands) and the guard on the session
# allow files. Same switch as the edit-time scan: HOOKS_IS_ON=false leaves it on.

PRE_RUN_SHELLS = {"Bash": "sh", "PowerShell": "ps"}
PRE_RUN_EDIT_TOOLS = ("Edit", "Write")
SESSION_SCRIPT_FILE = "session-allowed-scripts.json"
# Either allow file by name, or a glob that starts with its name (`session-allowed-*`).
ALLOW_FILE_NAMED = re.compile(
    r"session-allowed-(?:scripts|tools)\.json|session-allowed-[^\s'\"/\\]*[*?\[{]",
    re.IGNORECASE,
)
# A redirect straight into an allow file: `> .../session-allowed-tools.json`, `>> "..."`.
ALLOW_FILE_REDIRECT = re.compile(
    r">>?\|?\s*['\"]?[^\s;|&<>]*session-allowed-", re.IGNORECASE
)
# Commands that can write a file they are given, and interpreters that can write anything, as the
# first word of a part of the command. With an allow file named anywhere in the same command, the
# command counts as a write to it.
ALLOW_FILE_WRITERS = {
    "tee", "cp", "mv", "ln", "install", "rsync", "dd", "truncate", "touch",
    "perl", "python", "python3", "py", "node", "deno", "bun", "ruby", "php", "lua", "awk",
    "gawk", "xargs", "eval", "source", ".", "bash", "sh", "zsh", "dash", "pwsh", "powershell",
    "cmd", "set-content", "add-content", "out-file", "new-item", "copy-item", "move-item",
    "rename-item", "invoke-expression", "iex", "start-process", "sc", "ac", "ni", "cpi", "mi",
    "copy", "move", "ren",
}  # fmt: skip
# Writes that can sit anywhere in a command: `sed -i`, `-OutFile`, .NET's file API.
ALLOW_FILE_WRITE_ANYWHERE = re.compile(
    r"(?<![\w-])(?:sed\s+(?:-\w*i|--in-place)|-outfile|\[(?:system\.)?io\.file\])",
    re.IGNORECASE,
)
# Subshells and groups start a new command, so their first word counts too.
GUARD_PARTS = re.compile(r"&&|\|\||[;|\n`(){}]|\$\(")
COMMAND_PARTS = re.compile(r"&&|\|\||[;|\n]")
SH_INTERPRETERS = {"bash", "sh", "zsh", "dash"}
PS_INTERPRETERS = {"pwsh", "powershell"}
# Words that run the rest of the line as a command: `sudo bash x.sh` runs x.sh.
COMMAND_PREFIXES = {
    "sudo",
    "env",
    "exec",
    "nohup",
    "time",
    "command",
    "builtin",
    "nice",
}
ENV_ASSIGNMENT = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=")
SH_OPTIONS_WITH_VALUE = {"-o", "+o", "-O", "+O"}
REASON_FINDINGS = 5
SKILL_APPROVALS_REASON = (
    "python-dev-toolkit: only the user can approve a skill's code, by typing "
    "/python-dev-toolkit:approve-skill <folder>"
)
GUARD_RULE = "SCAN004"
GUARD_REASON = (
    "Writes python-dev-toolkit's session allow files, which only the user may change "
    "with /python-dev-toolkit:allow-for-session"
)


class Flagged(NamedTuple):
    """A finding and where it was found: a script path for the reason text, or None for the command."""

    where: str | None
    finding: Any  # a script_scan.Finding


def unquote(word: str) -> str:
    """A word as shlex's non-POSIX mode leaves it, without its surrounding quotes."""
    if len(word) >= 2 and word[0] == word[-1] and word[0] in "'\"":
        return word[1:-1]
    return word


def interpreter_name(word: str) -> str:
    """`/usr/bin/bash` and `pwsh.exe` are `bash` and `pwsh`."""
    name = re.split(r"[\\/]", word)[-1].lower()
    return name.removesuffix(".exe")


def script_in_part(words: list[str]) -> tuple[str, str | None] | None:
    """The script file one simple command runs, with the shell to read it as (None: by its
    extension), or None. Never expands or runs anything."""
    words = [unquote(w) for w in words]
    while words and (
        ENV_ASSIGNMENT.match(words[0]) or interpreter_name(words[0]) in COMMAND_PREFIXES
    ):
        words = words[1:]
        while words and words[0].startswith("-"):
            words = words[1:]
    if not words:
        return None
    first, rest = words[0], words[1:]
    name = interpreter_name(first)
    if name in SH_INTERPRETERS:
        skip = False
        for word in rest:
            if skip:
                skip = False
                continue
            if word == "-c":
                return None  # the command string is part of the scanned text already
            if word in SH_OPTIONS_WITH_VALUE:
                skip = True
                continue
            if word.startswith(("-", "+")):
                continue
            return word, "sh"
        return None
    if name in PS_INTERPRETERS:
        for index, word in enumerate(rest):
            lowered = word.lower()
            if lowered in ("-file", "-f") and index + 1 < len(rest):
                return rest[index + 1], "ps"
            if lowered in ("-command", "-c", "-encodedcommand", "-enc", "-e", "-ec"):
                return None
            if not word.startswith("-") and lowered.endswith(".ps1"):
                return word, "ps"
        return None
    if name in ("source", ".", "&") and rest:
        return rest[0], None
    if load_script_scan().shell_for(first) is not None:
        return first, None
    return None


def scripts_in_command(command: str, shell: str) -> list[tuple[str, str | None]]:
    """The script files a command runs: `bash x.sh`, `sh -e x`, `source x`, `. x`, `./x.sh`,
    `pwsh -File x.ps1`, `& ./x.ps1` and `x.ps1`, also after `&&`, `||`, `;`, `|` or a new line. A
    part shlex can't split is skipped; the text scan still covers it."""
    found = []
    for part in COMMAND_PARTS.split(command):
        if not part.strip():
            continue
        try:
            words = shlex.split(part, posix=(shell == "sh"))
        except ValueError:
            continue
        script = script_in_part(words)
        if script is not None:
            found.append(script)
    return found


def resolve_script(raw: str, cwd: Path) -> Path | None:
    """The file a command names, resolved against the command's folder, or None if there is none.
    `~` is the home folder; nothing else is expanded."""
    candidates = [raw]
    if "\\" in raw and os.sep == "/":
        candidates.append(raw.replace("\\", "/"))  # .\x.ps1 written for Windows
    for candidate in candidates:
        path = Path(candidate).expanduser()
        if not path.is_absolute():
            path = cwd / path
        try:
            path = path.resolve()
        except OSError:
            continue
        if path.is_file():
            return path
    return None


def script_shell(path: Path) -> str:
    """How to read a script someone allows by name: by its extension, else by a pwsh or powershell
    #! line, else as a shell script."""
    shell = load_script_scan().shell_for(path)
    if shell:
        return shell
    try:
        with path.open("rb") as handle:
            first = handle.readline(200).decode("utf-8", errors="replace").lower()
    except OSError:
        return "sh"
    return (
        "ps"
        if first.startswith("#!") and ("pwsh" in first or "powershell" in first)
        else "sh"
    )


def file_sha256(path: Path) -> str | None:
    try:
        return hashlib.sha256(path.read_bytes()).hexdigest()
    except OSError:
        return None


def session_scripts(session_id: str) -> list[dict]:
    """Scripts allowed for this session with /python-dev-toolkit:allow-for-session script <path>:
    each a path, the SHA-256 of the file as allowed, and the rule ids allowed for it."""
    if not session_id:
        return []
    path = state_root() / safe_session_id(session_id) / SESSION_SCRIPT_FILE
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    if not isinstance(data, list):
        return []
    entries = []
    for entry in data:
        if (
            isinstance(entry, dict)
            and isinstance(entry.get("path"), str)
            and isinstance(entry.get("sha256"), str)
            and isinstance(entry.get("rules"), list)
        ):
            entries.append(
                {
                    "path": entry["path"],
                    "sha256": entry["sha256"],
                    "rules": [str(r) for r in entry["rules"]],
                }
            )
    return entries


def allowed_rules(entries: list[dict], path: Path, sha256: str | None) -> set[str]:
    """Rule ids the session allows for this file as it is now: same path and same SHA-256."""
    if sha256 is None:
        return set()
    return {
        rule
        for entry in entries
        if entry["path"] == str(path) and entry["sha256"] == sha256
        for rule in entry["rules"]
    }


def writes_allow_file(command: str) -> bool:
    """Whether a command could write a session allow file: it names one (or a `session-allowed-*`
    glob) and redirects into it, or runs anything that can write a file. Reading one, searching for
    its name or mentioning it in a commit message is not a write."""
    if not ALLOW_FILE_NAMED.search(command):
        return False
    if ALLOW_FILE_REDIRECT.search(command) or ALLOW_FILE_WRITE_ANYWHERE.search(command):
        return True
    for part in GUARD_PARTS.split(command):
        words = part.split()
        while words and (
            ENV_ASSIGNMENT.match(words[0])
            or interpreter_name(words[0]) in COMMAND_PREFIXES
            or words[0].startswith("-")
            or words[0] == "&"
        ):
            words = words[1:]
        name = interpreter_name(words[0].strip("'\"")) if words else ""
        if name in ALLOW_FILE_WRITERS or name.startswith("python"):
            return True
    return False


def guard_finding():
    scanner = load_script_scan()
    return scanner.Finding(GUARD_RULE, "critical", 1, GUARD_REASON, suppressed=False)


def in_state_root(raw: str, cwd: Path) -> bool:
    """Whether an Edit or Write path is inside the folder that holds every session's state."""
    path = Path(raw).expanduser()
    if not path.is_absolute():
        path = cwd / path
    try:
        return path.resolve().is_relative_to(state_root().resolve())
    except OSError:
        return False


def flagged_reason(flagged: list[Flagged], cwd: Path) -> str:
    """`python-dev-toolkit script scan: SH006 critical: <reason> (setup.sh:12); ...`, worst first,
    at most REASON_FINDINGS of them."""
    scanner = load_script_scan()
    ordered = sorted(
        enumerate(flagged),
        key=lambda item: (-scanner.rank(item[1].finding.severity), item[0]),
    )
    parts = []
    for _, item in ordered[:REASON_FINDINGS]:
        f = item.finding
        if item.where is None:
            where = "command"
        else:
            where = f"{item.where}:{f.line}"
        parts.append(f"{f.rule} {f.severity}: {f.reason} ({where})")
    text = "python-dev-toolkit script scan: " + "; ".join(parts)
    more = len(flagged) - REASON_FINDINGS
    if more > 0:
        text += f", and {more} more"
    return text


def pre_run_findings(payload: dict, project: Path) -> list[Flagged]:
    """Findings for a Bash or PowerShell command and the scripts it runs, after the session's script
    allows; the SCAN004 guard for any tool. Raises ValueError on a bad rules file."""
    tool_name = str(payload.get("tool_name") or "")
    tool_input = payload.get("tool_input")
    tool_input = tool_input if isinstance(tool_input, dict) else {}
    cwd = Path(str(payload.get("cwd") or project))
    if tool_name in PRE_RUN_EDIT_TOOLS:
        raw = str(tool_input.get("file_path") or "")
        if raw and in_state_root(raw, cwd):
            return [Flagged(None, guard_finding())]
        return []
    shell = PRE_RUN_SHELLS.get(tool_name)
    command = tool_input.get("command")
    if shell is None or not isinstance(command, str) or not command.strip():
        return []
    if writes_allow_file(command):
        return [Flagged(None, guard_finding())]
    scanner = load_script_scan()
    rules = scanner.load_rules()
    # Nothing that is about to run can carry its own allow: an inline suppression in the command, or
    # in a script file someone else may have written, counts for nothing here. Only the user can let
    # a script through, with /python-dev-toolkit:allow-for-session script <path>.
    flagged = [
        Flagged(None, finding)
        for finding in scanner.scan_text(
            command, shell, rules, ignore_suppressions=True
        )
    ]
    entries = session_scripts(str(payload.get("session_id") or ""))
    seen: set[Path] = set()
    for raw, script_shell_name in scripts_in_command(command, shell):
        path = resolve_script(raw, cwd)
        if path is None or path in seen:
            continue
        seen.add(path)
        read_as = script_shell_name or scanner.shell_for(path) or shell
        findings = scanner.scan_file(
            path, rules, shell=read_as, ignore_suppressions=True
        )
        allowed = allowed_rules(entries, path, file_sha256(path)) if entries else set()
        try:
            where = path.relative_to(cwd.resolve()).as_posix()
        except ValueError:
            where = str(path)
        flagged += [Flagged(where, f) for f in findings if f.rule not in allowed]
    return flagged


def load_skill_code():
    """hooks/skill_code.py, loaded by path."""
    module = sys.modules.get("skill_code")
    if module is None:
        spec = importlib.util.spec_from_file_location(
            "skill_code", Path(__file__).with_name("skill_code.py")
        )
        if spec is None or spec.loader is None:
            raise ImportError("hooks/skill_code.py is missing")
        module = importlib.util.module_from_spec(spec)
        sys.modules["skill_code"] = module
        spec.loader.exec_module(module)
    return module


def skill_code_decision(payload: dict, project: Path) -> tuple[str, str] | None:
    """With the user's switch on: `deny` for a write to the skill approvals, or `ask` for a command that
    runs code from a skill the user hasn't approved. It doesn't follow the script scan's switch, which a
    project can set."""
    skill_code = load_skill_code()
    if not skill_code.is_on():
        return None
    tool_name = str(payload.get("tool_name") or "")
    tool_input = payload.get("tool_input")
    tool_input = tool_input if isinstance(tool_input, dict) else {}
    cwd = Path(str(payload.get("cwd") or project))
    if tool_name in PRE_RUN_EDIT_TOOLS:
        raw = str(tool_input.get("file_path") or "")
        written = bool(raw) and skill_code.in_approvals(raw, cwd)
        return ("deny", SKILL_APPROVALS_REASON) if written else None
    command = tool_input.get("command")
    if tool_name not in PRE_RUN_SHELLS or not isinstance(command, str):
        return None
    if tool_name == "PowerShell":
        command = command.replace("\\", "/")
    reading = skill_code.read_command(command, cwd, project)
    if reading.writes_approvals:
        return "deny", SKILL_APPROVALS_REASON
    can_ask = payload.get("hook_event_name") != "PreSkillShellCommand"
    reason = skill_code.question(reading, can_ask=can_ask)
    return ("ask", reason) if reason else None


def pre_run(payload: dict, project: Path) -> int:
    """PreToolUse for Bash, PowerShell, Edit and Write: scan a command and the scripts it runs.

    A critical finding denies the call, a high one asks the user, a medium one is a note for Claude,
    and nothing flagged prints nothing. It never allows, so it can only add caution to the user's own
    permission rules. Edit and Write get only the guard that keeps Claude out of the session allow
    files. If the scan itself fails, it asks, so a broken scanner neither blocks every command nor
    lets one through unseen.
    """
    if payload.get("hook_event_name") != "PreToolUse":
        return 0
    decision, reason = check_command(payload, project)
    if decision in ("deny", "ask"):
        pre_tool_decision(decision, reason)
    elif reason:
        output = {"hookEventName": "PreToolUse", "additionalContext": reason}
        print(json.dumps({"hookSpecificOutput": output}))
    return 0


def skill_load(payload: dict, project: Path) -> int:
    """PreSkillShellCommand: block a command a skill runs while it loads when `pre_run` would deny it or
    ask about it. This event can't ask, so a block is all there is. Only with the user's switch on, and
    never for a skill that comes with Claude Code or from managed settings."""
    if payload.get("hook_event_name") != "PreSkillShellCommand":
        return 0
    try:
        if not load_skill_code().is_on():
            return 0
        if payload.get("command_source") in ("builtin", "policySettings"):
            return 0
        decision, reason = check_command(payload, project)
    except Exception as exc:  # noqa: BLE001  # nobody can be asked here, so it doesn't run
        decision = "deny"
        reason = f"python-dev-toolkit couldn't check this command ({exc})"
    if decision in ("deny", "ask"):
        pre_tool_decision("deny", reason, event="PreSkillShellCommand")
    return 0


def approve_skill(payload: dict, project: Path) -> int:
    """UserPromptExpansion for /python-dev-toolkit:approve-skill: record, list or remove an approval, then
    block the expansion with a message for the user. Claude calling the command doesn't fire this event."""
    if payload.get("hook_event_name") != "UserPromptExpansion":
        return 0
    if payload.get("expansion_type") != "slash_command":
        return 0
    if not APPROVE_SKILL_COMMAND.fullmatch(str(payload.get("command_name") or "")):
        return 0

    def write(path: Path, text: str) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        write_atomic(path, text)

    message = load_skill_code().approve(
        str(payload.get("command_args") or ""),
        Path(str(payload.get("cwd") or project)),
        project,
        write,
    )
    output = {"hookEventName": "UserPromptExpansion"}
    print(
        json.dumps(
            {"decision": "block", "reason": message, "hookSpecificOutput": output}
        )
    )
    return 0


def check_command(payload: dict, project: Path) -> tuple[str, str]:
    """The decision about one tool call and its reason: `deny`, `ask`, or `` with a note or nothing. The
    script scan goes first, so nothing about skills can keep it from stopping a command."""
    decision, reason = check_scripts(payload, project)
    if decision == "deny":
        return decision, reason
    try:
        with load_skill_code().time_limit(load_skill_code().ALL_SECONDS):
            skill = skill_code_decision(payload, project)
    except Exception as exc:  # noqa: BLE001  # as in check_scripts
        skill = (
            "ask",
            f"python-dev-toolkit couldn't check this call for a skill's code ({exc})",
        )
    if skill is None:
        return decision, reason
    if skill[0] == "deny" or not reason:
        return skill
    return "ask", f"{skill[1]}. Also: {reason}"


def check_scripts(payload: dict, project: Path) -> tuple[str, str]:
    """What the script scan says about one tool call."""
    if script_scan_skipped(project):
        return "", ""
    cwd = Path(str(payload.get("cwd") or project))
    try:
        flagged = pre_run_findings(payload, project)
        if not flagged:
            return "", ""
        worst = load_script_scan().worst([item.finding for item in flagged])
        reason = flagged_reason(flagged, cwd)
    except Exception as exc:  # noqa: BLE001  # fail to an ask: never block everything, never wave through
        return (
            "ask",
            f"python-dev-toolkit script scan couldn't check this call ({exc}). Run it anyway?",
        )
    return {"critical": "deny", "high": "ask"}.get(worst, ""), reason


# Diagram check (PostToolUse for Markdown and .mmd edits). A note for Claude only; it never blocks.
# HOOKS_IS_ON=false turns it off with the Python checks; it has no switch of its own.

DIAGRAM_SUFFIXES = (".md", ".mdx", ".mmd")
DIAGRAM_EDIT_TOOLS = ("Edit", "Write")


def load_diagram_check():
    """hooks/diagram_check.py, loaded by path so it works however gate.py was started."""
    module = sys.modules.get("diagram_check")
    if module is None:
        spec = importlib.util.spec_from_file_location(
            "diagram_check", Path(__file__).with_name("diagram_check.py")
        )
        if spec is None or spec.loader is None:
            raise ImportError("hooks/diagram_check.py is missing")
        module = importlib.util.module_from_spec(spec)
        sys.modules["diagram_check"] = module
        spec.loader.exec_module(module)
    return module


def is_diagram_edit(payload: dict) -> bool:
    """An Edit or Write of a .md, .mdx or .mmd file (any letter case)."""
    if payload.get("tool_name") not in DIAGRAM_EDIT_TOOLS:
        return False
    raw = str((payload.get("tool_input") or {}).get("file_path") or "")
    return raw.lower().endswith(DIAGRAM_SUFFIXES)


def edit_diagram(payload: dict, project: Path) -> int:
    """PostToolUse for a Markdown or .mmd edit: check its Mermaid diagrams for readability.

    Unsuppressed findings go to Claude as a note. A file with no Mermaid block, or with no
    finding, gives no output. Always returns 0, and fails open if the checker can't run.
    """
    try:
        raw = str((payload.get("tool_input") or {}).get("file_path") or "")
        path = Path(raw)
        if not path.is_absolute():
            path = Path(payload.get("cwd") or project) / path
        path = path.resolve()
        if not path.is_file():
            return 0
        checker = load_diagram_check()
        if path.stat().st_size > checker.MAX_BYTES:
            return 0
        text = path.read_text(encoding="utf-8-sig", errors="replace")
        # The checker reads a name ending in .mmd as one whole diagram, so the suffix goes lower case.
        name = path.stem + path.suffix.lower()
        if not name.endswith(".mmd") and not checker.has_mermaid(text):
            return 0
        findings = checker.check_text(text, name, render_cli=checker.find_cli(None))
        lines = [
            checker.format_finding(str(path), f) for f in findings if not f.suppressed
        ]
    except Exception:  # noqa: BLE001  # fail open: a broken checker never gets in the way of an edit
        return 0
    if not lines:
        return 0
    note = (
        "python-dev-toolkit's diagram checker found these diagram readability findings in "
        + str(path)
        + "; fix them, or explain why not (the python-dev-toolkit:architecture-diagrams skill "
        "has the rules and the allow comment for a deliberate exception):\n"
        + "\n".join(lines)
    )
    output = {"hookEventName": "PostToolUse", "additionalContext": note}
    print(json.dumps({"hookSpecificOutput": output}))
    return 0


def porcelain_paths(out: str) -> list[str]:
    """Paths (relative to the repo root) from `git status --porcelain -z` output."""
    paths = []
    entries = iter(out.split("\0"))
    for entry in entries:
        if len(entry) < 4:
            continue
        paths.append(entry[3:])
        if "R" in entry[:2] or "C" in entry[:2]:
            next(entries, None)  # a rename or copy is followed by its original path
    return paths


def changed_files(project: Path, edited: list[str]) -> tuple[list[Path], bool]:
    """Edited files that still differ from HEAD (or all that exist, outside git), and whether git
    answered."""
    paths = [Path(p) for p in edited]
    code, root = run(["git", "rev-parse", "--show-toplevel"], project)
    if code:  # not a git repo, or git missing
        return [p for p in paths if p.is_file()], False
    # -z: raw paths, so names with spaces or non-ASCII letters aren't quoted or escaped.
    code, out = run(
        ["git", "status", "--porcelain", "-z", "--untracked-files=all", "--", *edited],
        project,
    )
    if code:
        return [p for p in paths if p.is_file()], False
    top = Path(root)
    listed = {(top / rel).resolve() for rel in porcelain_paths(out)}
    return [p for p in paths if p.resolve() in listed], True


def relative_names(files: list[Path], project: Path) -> list[str]:
    return [
        str(p.relative_to(project)) if p.is_relative_to(project) else str(p)
        for p in files
    ]


def validate_command(session_id: str, files: list[Path], project: Path) -> str:
    """The exact command the validator runs once to gather its evidence."""
    names = " ".join(f'"{name}"' for name in relative_names(files, project))
    return (
        f'python3 "{Path(__file__).resolve()}" validate '
        f'--session {safe_session_id(session_id)} --project "{project}" -- {names}'
    )


def stop(payload: dict, project: Path) -> int:
    session_id = str(payload.get("session_id") or "")
    folder = session_dir(session_id)
    edited = edited_files(folder)
    if not edited:
        return 0
    files, in_git = changed_files(project, edited)
    pending = [p for p in files if is_pending(folder, p)]
    if not pending:
        return 0
    if review_in_flight(folder):
        # Claude started the validator and ended its turn to wait. Blocking now would only cost a
        # turn; review-stop records the review when the validator finishes.
        return 0
    if payload.get("stop_hook_active"):
        # Claude is already continuing because of this hook: accept the review it just ran.
        for path in pending:
            write_snapshot(folder, path)
        return 0
    # A small change passes without a review and stays pending, so it counts toward the next one.
    changed = sum(
        changed_line_count(baseline_text(project, folder, p), read_state(p)[1] or "")
        for p in pending
    )
    if changed < min_review_lines(project):
        return 0

    names = ", ".join(relative_names(pending, project))
    reviewed = [p for p in files if p not in pending]
    first, rechecks = split_by_review(folder, pending)
    mutmut = is_on(project, "PYTHON_DEV_TOOLKIT_MUTMUT", default=False)
    if not rechecks:
        since = " and their changes since HEAD" if in_git else ""
        kind = ""
    elif not first:
        since = " and their changes since the last review"
        kind = (
            "This is a re-check: they were reviewed earlier in this session and changed since. "
            "Tell the validator which of its earlier findings these edits were meant to fix, and "
            "ask it to verify each one and review only what changed since that review. "
        )
    else:
        since = ""
        kind = (
            f"Re-check, not a full review, for {', '.join(relative_names(rechecks, project))}: "
            "reviewed earlier in this session and changed since. Tell the validator which of its "
            "earlier findings these edits were meant to fix, and ask it to verify each one and "
            "review only what changed since that review. "
            f"Full first review for {', '.join(relative_names(first, project))}. "
        )
    reason = (
        f"Before you finish: these Python files changed in this session and haven't been reviewed "
        f"in their current state: {names}. Run the `python-dev-toolkit:ai-code-validator` subagent "
        f"on them{since}, and give it the user's request as the spec"
        + (", and ask it to run mutmut on the changed modules" if mutmut else "")
        + ". "
        + kind
        + f"Give it this command to gather its evidence in one call: "
        f"{validate_command(session_id, pending, project)}. "
        + (
            f"Not to be reviewed again, unchanged since their review: {', '.join(relative_names(reviewed, project))}. "
            if reviewed
            else ""
        )
        + "Fix the gaps it reports that belong to this task, and tell the user about any you "
        "leave and why. If the work is unfinished on purpose, say so to the user instead."
    )
    print(json.dumps({"decision": "block", "reason": reason}))
    return 0


def review_start(payload: dict, project: Path) -> int:
    """SubagentStart for the validator: note that a review is running, and keep each pending
    file as it is now, so that is what the review counts as covering."""
    if not is_validator(payload):
        return 0
    folder = session_dir(str(payload.get("session_id") or ""))
    running = folder / "inflight" / safe_session_id(str(payload.get("agent_id") or ""))
    running.mkdir(parents=True, exist_ok=True)
    edited = edited_files(folder)
    files, _ = changed_files(project, edited) if edited else ([], False)
    for path in files:
        if is_pending(folder, path):
            write_snapshot(folder, path, running)
    return 0


def transcript_entries(path: Path) -> list[dict]:
    """The JSON lines at the end of a subagent's transcript (its last TRANSCRIPT_TAIL bytes); [] when
    it can't be read. A line cut at the start of the tail, or any line that isn't a JSON object, is
    skipped."""
    try:
        with path.open("rb") as handle:
            handle.seek(0, os.SEEK_END)
            size = handle.tell()
            handle.seek(max(0, size - TRANSCRIPT_TAIL))
            data = handle.read()
    except OSError:
        return []
    entries = []
    for line in data.decode("utf-8", errors="replace").splitlines():
        try:
            entry = json.loads(line)
        except ValueError:
            continue
        if isinstance(entry, dict):
            entries.append(entry)
    return entries


def content_blocks(entry: dict) -> list[dict]:
    message = entry.get("message")
    content = message.get("content") if isinstance(message, dict) else None
    return (
        [b for b in content if isinstance(b, dict)] if isinstance(content, list) else []
    )


def handed_back_report(payload: dict) -> bool:
    """True when the subagent's transcript shows it delivered a report with the SubagentHandback
    tool: a call with a non-empty `message` whose result is not an error.

    A subagent that reports this way (auto mode does) ends on that tool call, not on words, so
    SubagentStop's `last_assistant_message` is empty although the report reached Claude."""
    path = payload.get("agent_transcript_path")
    if not path:
        return False
    calls: list[str] = []
    failed: set[str] = set()
    for entry in transcript_entries(Path(str(path))):
        for block in content_blocks(entry):
            if block.get("type") == "tool_use":
                name = str(block.get("name") or "").rsplit("__", 1)[-1]
                tool_input = block.get("input")
                report = (
                    tool_input.get("message") if isinstance(tool_input, dict) else None
                )
                if name == HANDBACK_TOOL and str(report or "").strip():
                    calls.append(str(block.get("id") or ""))
            elif block.get("type") == "tool_result" and block.get("is_error"):
                failed.add(str(block.get("tool_use_id") or ""))
    return any(call not in failed for call in calls)


def finished_with_report(payload: dict) -> bool:
    """Whether a SubagentStop means the subagent finished its work: its last words are a report, the
    event carries no `last_assistant_message` field at all, or the words are empty because it handed
    its report back with the SubagentHandback tool."""
    message = payload.get("last_assistant_message")
    if message is None or str(message).strip():
        return True
    return handed_back_report(payload)


def review_stop(payload: dict, project: Path) -> int:
    """SubagentStop for the validator: the files it was started on now count as reviewed.

    The record is found by agent_id; if the ids differ between the two events (the docs don't say),
    the only review in flight is taken. A validator that ended without a report, in its final words
    or through the SubagentHandback tool, did not finish a review, so nothing is recorded.
    """
    if not is_validator(payload):
        return 0
    folder = session_dir(str(payload.get("session_id") or ""))
    base = folder / "inflight"
    running = base / safe_session_id(str(payload.get("agent_id") or ""))
    if not running.is_dir():
        others = [d for d in base.iterdir() if d.is_dir()] if base.is_dir() else []
        if len(others) != 1:
            return 0
        running = others[0]
    if finished_with_report(payload):
        reviewed = folder / "reviewed-files"
        reviewed.mkdir(parents=True, exist_ok=True)
        for entry in running.iterdir():
            if not entry.name.startswith("."):
                os.replace(entry, reviewed / entry.name)
    shutil.rmtree(running, ignore_errors=True)
    return 0


# MCP approvals (PreToolUse) and session-only allows (UserPromptExpansion). SECURITY.md is the policy.

APPROVED_MCP_FILE = Path(__file__).parent / "approved-mcp-servers.json"
SESSION_ALLOW_FILE = "session-allowed-tools.json"
APPROVE_SKILL_COMMAND = re.compile(r"(python-dev-toolkit:)?approve-skill")
SESSION_ALLOW_COMMAND = re.compile(r"(python-dev-toolkit:)?allow-for-session")
NAME_PART = re.compile(r"[A-Za-z0-9_-]+")
BUILT_IN_TOOLS = {
    "Agent",
    "Bash",
    "Edit",
    "Glob",
    "Grep",
    "NotebookEdit",
    "PowerShell",
    "Read",
    "Skill",
    "WebFetch",
    "WebSearch",
    "Write",
}


class Approval(NamedTuple):
    """What the approved list says about one tool: its server, and whether it still asks."""

    server: str
    always_ask: bool


def approved_servers() -> list[dict]:
    """The servers in approved-mcp-servers.json; none if the file is missing or broken."""
    try:
        data = json.loads(APPROVED_MCP_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    servers = data.get("servers") if isinstance(data, dict) else None
    if not isinstance(servers, list):
        return []
    return [server for server in servers if isinstance(server, dict)]


def approval_for(tool_name: str) -> Approval | None:
    """The approved server that provides `tool_name`, if any.

    A tool matches by its full name (`tool_names`) or by a `tool_prefixes` entry followed by the
    tool's own name; `always_ask` holds tool names, or the part after the prefix, that keep their
    prompt.
    """
    for server in approved_servers():
        name = str(server.get("name") or "")
        ask = {str(entry) for entry in server.get("always_ask") or []}
        if tool_name in (server.get("tool_names") or []):
            return Approval(name, tool_name in ask)
        for prefix in server.get("tool_prefixes") or []:
            prefix = str(prefix)
            if tool_name.startswith(prefix) and len(tool_name) > len(prefix):
                return Approval(name, tool_name[len(prefix) :] in ask)
    return None


def session_grants(session_id: str) -> list[str]:
    """Patterns allowed for this session with /python-dev-toolkit:allow-for-session."""
    if not session_id:
        return []
    path = state_root() / safe_session_id(session_id) / SESSION_ALLOW_FILE
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    if not isinstance(data, list):
        return []
    return [str(entry) for entry in data]


def grant_covers(grant: str, tool_name: str, approval: Approval | None) -> bool:
    """Whether a session grant allows this tool. A whole-server grant (`mcp__x__*`) leaves out the
    tools the approved list keeps asking about; only a grant naming that exact tool covers one."""
    if grant == tool_name:
        return True
    if grant.endswith("__*") and tool_name.startswith(grant[:-1]):
        return not (approval and approval.always_ask)
    return False


def approve(payload: dict, project: Path) -> int:
    """PreToolUse for MCP tools and Artifact: allow a call the approved list or a session grant covers.

    Returns no decision otherwise, so the user's permission mode and rules decide as before. Claude
    Code still applies deny and ask rules over an allow from a hook.
    """
    if payload.get("hook_event_name") != "PreToolUse":
        return 0
    tool_name = str(payload.get("tool_name") or "")
    if not tool_name:
        return 0
    approval = approval_for(tool_name)
    reason = None
    if approval and not approval.always_ask:
        reason = f"python-dev-toolkit approves {approval.server} (see its SECURITY.md)"
    else:
        for grant in session_grants(str(payload.get("session_id") or "")):
            if grant_covers(grant, tool_name, approval):
                reason = f"allowed for this session with /python-dev-toolkit:allow-for-session {grant}"
                break
    if reason is None:
        return 0
    output = {
        "hookEventName": "PreToolUse",
        "permissionDecision": "allow",
        "permissionDecisionReason": reason,
    }
    print(json.dumps({"hookSpecificOutput": output}))
    return 0


class Leak(NamedTuple):
    file: str
    line: int
    rule: str


def commit_repo(command: str, cwd: Path) -> Path | None:
    """The repository a `git commit` in `command` would commit to, or None for no commit."""
    match = GIT_COMMIT.search(command)
    if match is None:
        return None
    folder = cwd
    change = re.search(r"-C\s*(\S+)", match.group("options"))
    if change:
        folder = cwd / change.group(1).strip("'\"")
    code, out = run(["git", "rev-parse", "--show-toplevel"], folder)
    if code != 0 or not out.strip():
        return None
    return Path(out.strip().splitlines()[-1])


def gitleaks_config(repo: Path) -> Path | None:
    """The repo's own `.gitleaks.toml`, else the ci-checks template's, which allows FAKEFAKEFAKE."""
    own = repo / ".gitleaks.toml"
    if own.is_file():
        return own
    return GITLEAKS_TEMPLATE if GITLEAKS_TEMPLATE.is_file() else None


def run_gitleaks(
    gitleaks: list[str], args: list[str], config: Path | None, cwd: Path
) -> tuple[list[Leak], str | None]:
    """Run one gitleaks scan. Returns its findings, or an error message if it couldn't scan."""
    with tempfile.TemporaryDirectory() as tmp:
        report = Path(tmp) / "report.json"
        command = [
            *gitleaks,
            *args,
            "--no-banner",
            "--redact",
            # An inline gitleaks:allow comment can't wave a secret through.
            "--ignore-gitleaks-allow",
            "--log-level",
            "error",
            "--exit-code",
            str(LEAK_EXIT_CODE),
            "--report-format",
            "json",
            "--report-path",
            str(report),
        ]
        if config is not None:
            command += ["--config", str(config)]
        try:
            # Fixed arguments and a gitleaks found on PATH; no shell is involved.
            done = subprocess.run(
                command,
                cwd=cwd,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=SECRET_SCAN_TIMEOUT,
                check=False,
            )
        except subprocess.TimeoutExpired:
            return [], f"gitleaks timed out after {SECRET_SCAN_TIMEOUT}s"
        except OSError as exc:
            return [], str(exc)
        if done.returncode not in (0, LEAK_EXIT_CODE):
            return [], tail((done.stdout + done.stderr).strip()) or (
                f"gitleaks exited with {done.returncode}"
            )
        try:
            findings = json.loads(report.read_text(encoding="utf-8") or "[]")
        except (OSError, ValueError) as exc:
            return [], f"couldn't read the gitleaks report: {exc}"
    leaks = [
        Leak(
            str(f.get("File", "?")),
            int(f.get("StartLine") or 0),
            str(f.get("RuleID", "?")),
        )
        for f in findings
        if isinstance(f, dict)
    ]
    if done.returncode == LEAK_EXIT_CODE and not leaks:
        return [], "gitleaks reported leaks but its report was empty"
    return leaks, None


def scan_untracked(
    gitleaks: list[str], config: Path | None, repo: Path
) -> tuple[list[Leak], str | None]:
    """Scan new, not ignored files, which a `git add` in the same command would commit."""
    code, out = run(["git", "ls-files", "--others", "--exclude-standard", "-z"], repo)
    if code != 0:
        return [], out
    names = [n for n in out.split("\0") if n]
    if not names:
        return [], None
    if len(names) > UNTRACKED_FILE_LIMIT:
        return (
            [],
            f"{len(names)} new files is more than this check scans ({UNTRACKED_FILE_LIMIT})",
        )
    with tempfile.TemporaryDirectory() as tmp:
        copied = 0
        for name in names:
            source = repo / name
            if not source.is_file() or source.is_symlink():
                continue
            if source.stat().st_size > UNTRACKED_SIZE_LIMIT:
                continue
            target = Path(tmp) / name
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source, target)
            copied += 1
        if not copied:
            return [], None
        leaks, error = run_gitleaks(gitleaks, ["dir", tmp], config, repo)
        prefix = Path(tmp)
        return [
            leak._replace(file=_relative_to(leak.file, prefix)) for leak in leaks
        ], error


def _relative_to(name: str, folder: Path) -> str:
    try:
        return Path(name).resolve().relative_to(folder.resolve()).as_posix()
    except ValueError:
        return name


def pre_tool_decision(decision: str, reason: str, *, event: str = "PreToolUse") -> None:
    output = {
        "hookEventName": event,
        "permissionDecision": decision,
        "permissionDecisionReason": reason,
    }
    print(json.dumps({"hookSpecificOutput": output}))


def secret_scan(payload: dict, project: Path) -> int:
    """PreToolUse for Bash: scan what a `git commit` would take in with gitleaks, and block a leak."""
    if payload.get("hook_event_name") != "PreToolUse":
        return 0
    if payload.get("tool_name") != "Bash":
        return 0
    tool_input = payload.get("tool_input")
    command = tool_input.get("command") if isinstance(tool_input, dict) else None
    if not isinstance(command, str):
        return 0
    cwd = Path(str(payload.get("cwd") or project))
    repo = commit_repo(command, cwd)
    if repo is None:
        return 0
    gitleaks = tool(repo, "gitleaks")
    if gitleaks is None:
        pre_tool_decision(
            "ask",
            "gitleaks isn't installed, so python-dev-toolkit can't check this commit for secrets. "
            f"Install gitleaks {GITLEAKS_VERSION} (brew install gitleaks, scoop install gitleaks, or "
            f"the release for your system at https://github.com/gitleaks/gitleaks/releases/tag/v{GITLEAKS_VERSION}) "
            "and commit again, or say yes to commit without the check.",
        )
        return 0
    config = gitleaks_config(repo)
    scans = [
        (["git", "--pre-commit", "--staged", str(repo)], "staged changes"),
        (["git", "--pre-commit", str(repo)], "changes not yet staged"),
    ]
    leaks: list[Leak] = []
    errors: list[str] = []
    for args, label in scans:
        found, error = run_gitleaks(gitleaks, args, config, repo)
        leaks += found
        if error:
            errors.append(f"{label}: {error}")
    if GIT_ADD.search(command):
        found, error = scan_untracked(gitleaks, config, repo)
        leaks += found
        if error:
            errors.append(f"new files: {error}")
    if leaks:
        unique = sorted(set(leaks))
        shown = "\n".join(
            f"- {leak.file}:{leak.line} ({leak.rule})"
            for leak in unique[:FINDINGS_SHOWN]
        )
        more = len(unique) - FINDINGS_SHOWN
        if more > 0:
            shown += f"\n- and {more} more"
        pre_tool_decision(
            "deny",
            "gitleaks found what looks like a secret in the changes this commit would include, "
            f"so the commit was stopped:\n{shown}\n"
            "Take a real secret out of the code and read it from the environment or a secrets store "
            "(and rotate it if it was ever pushed). A fake value for a test must contain FAKEFAKEFAKE, "
            "for example sk-ant-api03-FAKEFAKEFAKE..., and then gitleaks lets it through. Don't add "
            "allowlist entries or gitleaks:allow comments to get past this; ask the user if you "
            "think it's a false positive.",
        )
        return 0
    if errors:
        pre_tool_decision(
            "ask",
            "gitleaks couldn't check this commit for secrets ("
            + "; ".join(errors)
            + "). Commit without the check?",
        )
    return 0


def grant_pattern(name: str) -> str | None:
    """Turn what the user typed into a grant pattern, or None if it names no MCP server or tool.

    `mcp__server__tool` is that tool; `mcp__server`, `mcp__server__*` or a server's name as /mcp
    shows it (`claude.ai Linear`, `github`) is every tool on that server; `Artifact` is the built-in
    artifacts tool. Built-in tools such as Bash can't be granted here.
    """
    name = name.strip()
    if name == "Artifact":
        return name
    if not name or name in BUILT_IN_TOOLS or name.startswith("mcp__*"):
        return None
    if name.startswith("mcp__"):
        rest = name[len("mcp__") :]
        if rest.endswith("__*"):
            server, tool_part = rest[: -len("__*")], "*"
        elif "__" in rest:
            server, tool_part = rest.split("__", 1)
        else:
            server, tool_part = rest, "*"
        if not NAME_PART.fullmatch(server):
            return None
        if tool_part != "*" and not NAME_PART.fullmatch(tool_part):
            return None
        return f"mcp__{server}__{tool_part}"
    server = re.sub(r"[^A-Za-z0-9_-]", "_", name)
    if not server.strip("_"):
        return None
    return f"mcp__{server}__*"


def script_allow_path(args: str) -> str | None:
    """The path in `script <path>`, without surrounding quotes, or None for any other arguments.
    `script` alone is still an MCP server's name."""
    word, _, rest = args.partition(" ")
    if word.lower() != "script" or not rest.strip():
        return None
    return unquote(rest.strip())


def allow_script(payload: dict, project: Path, folder: Path, raw: str) -> str:
    """Record a flagged script as allowed for this session, keyed to its SHA-256 and the rule ids it
    raised, and say what was recorded. A missing or clean file records nothing."""
    if script_scan_skipped(project):
        return (
            f"Nothing was allowed: the script scan is off in this repo ({SCRIPT_SCAN_SWITCH}=true), "
            "so python-dev-toolkit doesn't stop scripts here."
        )
    cwd = Path(str(payload.get("cwd") or project))
    path = Path(raw).expanduser()
    if not path.is_absolute():
        path = cwd / path
    path = path.resolve()
    if not path.is_file():
        return f"Nothing was allowed: there is no file at {path}."
    scanner = load_script_scan()
    try:
        data = path.read_bytes()
        findings = scanner.scan_file(
            path,
            scanner.load_rules(),
            shell=script_shell(path),
            ignore_suppressions=True,
        )
    except OSError as exc:
        return f"Nothing was allowed: {path} couldn't be read ({exc})."
    except ValueError as exc:
        return f"Nothing was allowed: the script scan's rules file is invalid ({exc})."
    sha256 = hashlib.sha256(data).hexdigest()
    rules = sorted(
        {
            f.rule
            for f in findings
            if f.severity in scanner.BLOCKING and not f.rule.startswith("SCAN")
        }
    )
    if not rules:
        return (
            f"Nothing to allow: {path} has no high or critical finding, so python-dev-toolkit "
            "doesn't stop it."
        )
    entries = [
        e
        for e in session_scripts(str(payload.get("session_id") or ""))
        if not (e["path"] == str(path) and e["sha256"] == sha256)
    ]
    entries.append({"path": str(path), "sha256": sha256, "rules": rules})
    write_atomic(folder / SESSION_SCRIPT_FILE, json.dumps(entries))
    return (
        f"Allowed for the rest of this session: script {path} (sha256 {sha256[:12]}) for "
        f"{', '.join(rules)}. Any change to the file makes it checked again, and commands typed "
        "out in full are always checked. /python-dev-toolkit:allow-for-session clear ends it now."
    )


def session_allow(payload: dict, project: Path) -> int:
    """UserPromptExpansion for /python-dev-toolkit:allow-for-session: record, list or clear this
    session's grants, then block the expansion with a message for the user.

    This event fires only when the user types the command (Claude calling it through the Skill tool
    doesn't fire it), so only the user can grant. With no session id nothing is recorded, and the
    command's own text tells Claude to say so.
    """
    if payload.get("hook_event_name") != "UserPromptExpansion":
        return 0
    if payload.get("expansion_type") != "slash_command":
        return 0
    if not SESSION_ALLOW_COMMAND.fullmatch(str(payload.get("command_name") or "")):
        return 0
    session_id = str(payload.get("session_id") or "")
    if not session_id:
        return 0
    folder = session_dir(session_id)
    path = folder / SESSION_ALLOW_FILE
    grants = session_grants(session_id)
    args = str(payload.get("command_args") or "").strip()
    script = script_allow_path(args)
    if script is not None:
        message = allow_script(payload, project, folder, script)
        print(
            json.dumps(
                {
                    "decision": "block",
                    "reason": message,
                    "hookSpecificOutput": {"hookEventName": "UserPromptExpansion"},
                }
            )
        )
        return 0
    if args.lower() == "clear":
        grants = []
        (folder / SESSION_SCRIPT_FILE).unlink(missing_ok=True)
        message = "Cleared: no tools or scripts are allowed for this session by python-dev-toolkit now."
    elif args.lower() in ("", "list"):
        scripts = [
            f"script {entry['path']} (sha256 {entry['sha256'][:12]}, {', '.join(entry['rules'])})"
            for entry in session_scripts(session_id)
        ]
        allowed = grants + scripts
        message = (
            "Allowed for this session: " + ", ".join(allowed)
            if allowed
            else "Nothing is allowed for this session yet. Usage: /python-dev-toolkit:allow-for-session "
            "<server or tool>[, ...] | script <path>"
        )
    else:
        names = [part.strip() for part in args.split(",") if part.strip()]
        patterns = [grant_pattern(part) for part in names]
        bad = [
            name
            for name, pattern in zip(names, patterns, strict=True)
            if pattern is None
        ]
        if bad:
            message = (
                f"Nothing was allowed. Not an MCP server or tool: {', '.join(bad)}. Give an MCP server's "
                "name as /mcp shows it, mcp__server__tool, or Artifact; built-in tools such as Bash keep "
                "Claude Code's own prompts."
            )
        else:
            added = [p for p in patterns if p is not None and p not in grants]
            grants += added
            message = (
                f"Allowed for the rest of this session: {', '.join(p for p in patterns if p)}. "
                "Delete tools on the approved list still ask. It ends with this session; "
                "/python-dev-toolkit:allow-for-session clear ends it now."
            )
    write_atomic(path, json.dumps(grants))
    print(
        json.dumps(
            {
                "decision": "block",
                "reason": message,
                "hookSpecificOutput": {"hookEventName": "UserPromptExpansion"},
            }
        )
    )
    return 0


SESSION_CHOICE = "Yes, for this session"
ONCE_CHOICES = ["Yes", "No"]


def session_prompt(payload: dict, project: Path) -> int:
    """Called by the plugin's mod (hooks/register.mjs), not by a Claude Code hook event.

    `{"action": "offer"}` prints the answers the mod's permission question should offer for this
    tool: Yes, Yes for this session and No, or only Yes and No for a tool the approved list keeps
    asking about. `{"action": "grant"}` records this one tool (by its exact name) as allowed for the
    rest of the session, in the same file /python-dev-toolkit:allow-for-session writes, and prints
    what it recorded. A tool that isn't an MCP tool or Artifact gets no output, so the mod leaves
    Claude Code's own prompt in place.
    """
    tool_name = str(payload.get("tool_name") or "")
    session_id = str(payload.get("session_id") or "")
    pattern = grant_pattern(tool_name)
    if not session_id or pattern != tool_name:
        return 0
    approval = approval_for(tool_name)
    action = payload.get("action")
    if action == "offer":
        if approval and approval.always_ask:
            choices = ONCE_CHOICES
        else:
            choices = [ONCE_CHOICES[0], SESSION_CHOICE, ONCE_CHOICES[1]]
        print(json.dumps({"choices": choices, "session_choice": SESSION_CHOICE}))
    elif action == "grant" and not (approval and approval.always_ask):
        grants = session_grants(session_id)
        if pattern not in grants:
            grants.append(pattern)
        write_atomic(session_dir(session_id) / SESSION_ALLOW_FILE, json.dumps(grants))
        print(json.dumps({"granted": pattern}))
    return 0


class Step(NamedTuple):
    """One section of the validate report. `status` is passed, failed or not run."""

    name: str
    status: str
    detail: str = ""


def not_run(name: str, reason: str) -> Step:
    return Step(name, f"not run: {reason}")


def run_step(
    name: str,
    command: list[str],
    cwd: Path,
    *,
    timeout: float | None = None,
    ok_codes: tuple[int, ...] = (0,),
    no_tests_code: int | None = None,
) -> Step:
    """Run one command to a Step. A step is `passed` only if it ran and exited with an ok code."""
    limit = STEP_TIMEOUT if timeout is None else timeout
    try:
        # Fixed tool paths; the arguments are file paths, and no shell is involved.
        done = subprocess.run(
            command,
            cwd=cwd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=limit,
            check=False,
        )
    except subprocess.TimeoutExpired:
        return not_run(name, f"timed out after {limit:g}s")
    except OSError as exc:
        return not_run(name, str(exc))
    out = (done.stdout + done.stderr).rstrip()
    if no_tests_code is not None and done.returncode == no_tests_code:
        return not_run(name, "no tests collected")
    if done.returncode == 1 and "No module named pytest" in out:
        return not_run(name, "pytest is not installed for this project's Python")
    if done.returncode in ok_codes:
        return Step(name, "passed", tail(out))
    return Step(name, "failed", tail(out))


def diff_step(
    project: Path, folder: Path | None, files: list[Path], timeout: float | None
) -> Step:
    """Each file against its last reviewed snapshot (with a session) or HEAD, plus git status."""
    parts = []
    for path in files:
        old = baseline_text(project, folder, path)
        new = read_state(path)[1] or ""
        label = relative_names([path], project)[0]
        parts.append("\n".join(diff_lines(old, new, label)) or f"(no change: {label})")
    text = "\n".join(parts)
    if len(text) > DIFF_LIMIT:
        text = text[:DIFF_LIMIT] + "\n... truncated: read the files for the rest"
    status = run_step(
        "git status", ["git", "status", "--porcelain"], project, timeout=timeout
    )
    return Step("diff", "passed", f"{text}\n\ngit status --porcelain:\n{status.detail}")


def dependency_names(data: dict) -> set[str]:
    """Normalized (PEP 503) names of every dependency a pyproject.toml declares."""
    requirements: list[object] = list(data.get("project", {}).get("dependencies", []))
    for group in data.get("project", {}).get("optional-dependencies", {}).values():
        requirements += list(group)
    for group in data.get("dependency-groups", {}).values():
        requirements += list(group)
    names = set()
    for item in requirements:
        match = (
            re.match(r"\s*([A-Za-z0-9][A-Za-z0-9._-]*)", item)
            if isinstance(item, str)
            else None
        )
        if match:
            names.add(re.sub(r"[-_.]+", "-", match.group(1)).lower())
    return names


def pypi_lookup(name: str) -> dict | None:
    """The PyPI JSON for a package, None if it does not exist. Network problems raise OSError."""
    url = f"https://pypi.org/pypi/{name}/json"
    try:
        with urllib.request.urlopen(url, timeout=5) as response:
            data = json.load(response)
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            return None
        raise
    except ValueError as exc:
        raise OSError(str(exc)) from exc
    return data if isinstance(data, dict) else None


def describe_package(data: dict) -> str:
    releases = data.get("releases") or {}
    uploads = [
        f["upload_time_iso_8601"]
        for files in releases.values()
        for f in files
        if isinstance(f, dict) and f.get("upload_time_iso_8601")
    ]
    first = min(uploads)[:10] if uploads else "unknown"
    version = (data.get("info") or {}).get("version", "unknown")
    return f"latest {version}, {len(releases)} releases, first upload {first}"


def dependencies_step(
    project: Path, fetch: Callable[[str], dict | None] = pypi_lookup
) -> Step:
    """Check on PyPI each dependency added to pyproject.toml since HEAD. Never installs."""
    name = "new dependencies"
    try:
        current = tomllib.loads(
            (project / "pyproject.toml").read_text(encoding="utf-8")
        )
    except (OSError, ValueError):
        return not_run(name, "no readable pyproject.toml")
    code, _ = run(["git", "rev-parse", "--is-inside-work-tree"], project)
    if code:
        return not_run(name, "not a git repository")
    code, text = run(["git", "show", "HEAD:./pyproject.toml"], project)
    try:
        before = dependency_names(tomllib.loads(text)) if not code else set()
    except ValueError:
        return not_run(name, "pyproject.toml at HEAD is not readable")
    added = sorted(dependency_names(current) - before)
    if not added:
        return Step(name, "passed", "no new dependencies")
    lines_out = []
    missing = False
    for package in added:
        try:
            data = fetch(package)
        except OSError:
            return not_run(name, f"no network (could not look up {package})")
        if data is None:
            missing = True
            lines_out.append(f"{package}: NOT FOUND on PyPI")
        else:
            lines_out.append(f"{package}: found, {describe_package(data)}")
    return Step(name, "failed" if missing else "passed", "\n".join(lines_out))


def validate_steps(
    project: Path,
    folder: Path | None,
    files: list[Path],
    *,
    timeout: float | None = None,
    fetch: Callable[[str], dict | None] = pypi_lookup,
) -> list[Step]:
    """Gather every check in one go. Independent steps run in parallel; the whole suite runs
    after the module tests, and only if they passed."""
    names = [str(p) for p in files]
    python = tool(project, "python") or tool(project, "python3")
    ruff = tool(project, "ruff")
    ty = tool(project, "ty")
    tests = sorted({t for p in files for t in tests_for(project, p)})
    pytest = [
        "-m",
        "pytest",
        "-q",
        "-W",
        "error",
        "--no-header",
        "-p",
        "no:cacheprovider",
    ]

    def module_tests() -> Step:
        if not python:
            return not_run("module tests", "python missing")
        if not tests:
            return not_run("module tests", "no tests found for these files")
        return run_step(
            "module tests",
            [*python, *pytest, *map(str, tests)],
            project,
            timeout=timeout,
            no_tests_code=5,
        )

    def lint() -> Step:
        if not ruff:
            return not_run("ruff check", "tool missing")
        return run_step(
            "ruff check",
            [
                *ruff,
                "check",
                "--output-format",
                "concise",
                "--extend-select",
                EXTRA_RUFF_RULES,
                "--extend-per-file-ignores",
                "**/tests/**:S101",
                *names,
            ],
            project,
            timeout=timeout,
        )

    def fmt() -> Step:
        if not ruff:
            return not_run("ruff format", "tool missing")
        return run_step(
            "ruff format",
            [*ruff, "format", "--check", *names],
            project,
            timeout=timeout,
        )

    def types() -> Step:
        if not ty:
            return not_run("ty check", "tool missing")
        return run_step("ty check", [*ty, "check", *names], project, timeout=timeout)

    jobs: list[Callable[[], Step]] = [
        lambda: diff_step(project, folder, files, timeout),
        module_tests,
        lint,
        fmt,
        types,
        lambda: dependencies_step(project, fetch),
    ]
    with concurrent.futures.ThreadPoolExecutor(max_workers=len(jobs)) as pool:
        steps = [f.result() for f in [pool.submit(job) for job in jobs]]

    module = steps[1]
    if not python:
        suite = not_run("whole suite", "python missing")
    elif module.status != "passed":
        suite = not_run("whole suite", f"module tests did not pass ({module.status})")
    else:
        suite = run_step("whole suite", [*python, *pytest], project, timeout=timeout)
        if suite.status.startswith("not run: timed out"):
            suite = not_run(
                "whole suite", f"took over {suite.status.split('after ')[-1]}"
            )
    return [*steps, suite]


def format_report(
    project: Path,
    files: list[Path],
    steps: list[Step],
    folder: Path | None = None,
) -> str:
    first, rechecks = split_by_review(folder, files)
    out = [
        REPORT_VERSION,
        f"project: {project}",
        f"files: {', '.join(relative_names(files, project))}",
        f"review: {review_label(first, rechecks)}",
    ]
    if first and rechecks:
        out.append(f"first review files: {', '.join(relative_names(first, project))}")
        out.append(f"re-check files: {', '.join(relative_names(rechecks, project))}")
    for step in steps:
        out.append(f"\n## {step.name}: {step.status}")
        if step.detail:
            out.append(step.detail)
    return "\n".join(out) + "\n"


def validate(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="gate.py validate")
    parser.add_argument("--session", default="")
    parser.add_argument("--project", default="")
    parser.add_argument("files", nargs="*")
    args = parser.parse_args(argv)  # exits with 2 on bad arguments
    project = Path(
        args.project or os.environ.get("CLAUDE_PROJECT_DIR") or "."
    ).resolve()
    if args.files:
        files = [(project / f).resolve() for f in args.files]
    else:
        code, root = run(["git", "rev-parse", "--show-toplevel"], project)
        code2, out = run(
            ["git", "status", "--porcelain", "-z", "--untracked-files=all"], project
        )
        top = Path(root) if not code else project
        files = [
            (top / rel).resolve()
            for rel in (porcelain_paths(out) if not code2 else [])
            if rel.endswith(".py")
        ]
    files = [p for p in files if p.suffix == ".py"]
    folder = session_dir(args.session) if args.session else None
    steps = validate_steps(project, folder, files)
    sys.stdout.write(format_report(project, files, steps, folder))
    return 0


def main() -> int:
    mode = sys.argv[1] if len(sys.argv) > 1 else ""
    if (
        mode == "validate"
    ):  # run on purpose from a shell: arguments, no hook JSON, no off switch
        return validate(sys.argv[2:])
    try:
        payload = json.load(sys.stdin)
    except ValueError:
        return 0
    project = Path(
        os.environ.get("CLAUDE_PROJECT_DIR") or payload.get("cwd") or "."
    ).resolve()
    # The rules have their own switch, so turning the checks off keeps them.
    if mode == "context":
        return context(payload, project)
    # The script scan has its own switch too, so turning the checks off keeps it.
    if mode == "edit" and is_script_edit(payload):
        return edit_script(payload, project)
    # The run-time script scan and a script allow follow the script scan's switch, not this one.
    if mode == "pre-run":
        return pre_run(payload, project)
    # The question about skill code has a switch only the user can set.
    if mode == "skill-load":
        return skill_load(payload, project)
    if mode == "approve-skill":
        return approve_skill(payload, project)
    if mode == "session-allow" and script_allow_path(
        str(payload.get("command_args") or "").strip()
    ):
        return session_allow(payload, project)
    # So does the secret scan: it guards commits even when the checks are off.
    if mode == "secret-scan":
        skip = setting(project, "PYTHON_DEV_TOOLKIT_SKIPS_SECRET_SCAN") or ""
        if skip.strip().lower() == "true":
            return 0
        return secret_scan(payload, project)
    if not is_on(project, "PYTHON_DEV_TOOLKIT_HOOKS", default=True):
        return 0
    # Markdown diagrams get a note only, and are never recorded for the Stop review.
    if mode == "edit" and is_diagram_edit(payload):
        return edit_diagram(payload, project)
    if mode == "edit":
        return edit(payload, project)
    if mode == "stop":
        return stop(payload, project)
    if mode == "review-start":
        return review_start(payload, project)
    if mode == "review-stop":
        return review_stop(payload, project)
    if mode == "approve":
        return approve(payload, project)
    if mode == "session-allow":
        return session_allow(payload, project)
    if mode == "session-prompt":
        return session_prompt(payload, project)
    return 0


if __name__ == "__main__":
    sys.exit(main())
