"""Hooks for the python-dev-toolkit plugin: checks after each Python edit, and a review before Claude stops.

`gate.py edit` runs on PostToolUse for Edit and Write. For a `.py` file it runs ruff, ty and the
file's tests with the project's own tools, and feeds any failure back to Claude. It also records
the file as edited in this session.

`gate.py stop` runs on Stop. If Python files edited in this session still differ from HEAD and
haven't been reviewed in their current state, it blocks the stop once and asks Claude to run the
`python-dev-toolkit:ai-code-validator` subagent on them.

Both are on by default and return at once when there is nothing to check. Turn them off in one
repo with `PYTHON_DEV_TOOLKIT_HOOKS=off` in the environment or in the `env` block of the repo's
`.claude/settings.json` or `.claude/settings.local.json`.

Standard library only; Python 3.11+.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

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


def is_off(project: Path) -> bool:
    value = setting(project, "PYTHON_DEV_TOOLKIT_HOOKS")
    return value is not None and value.strip().lower() in OFF_VALUES


def state_file(session_id: str) -> Path:
    base = Path(
        os.environ.get("CLAUDE_PLUGIN_DATA")
        or Path(tempfile.gettempdir()) / "python-dev-toolkit"
    )
    folder = base / "gate"
    folder.mkdir(parents=True, exist_ok=True)
    now = time.time()
    for old in folder.glob("*.json"):
        try:
            if now - old.stat().st_mtime > STATE_MAX_AGE:
                old.unlink()
        except OSError:
            pass
    safe = "".join(c for c in session_id if c.isalnum() or c in "-_") or "unknown"
    return folder / f"{safe}.json"


def load_state(path: Path) -> dict:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def save_state(path: Path, state: dict) -> None:
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(state), encoding="utf-8")
    tmp.replace(path)


def tool(project: Path, name: str) -> list[str] | None:
    """The project's own copy of a tool, else one on PATH. Never installs anything."""
    for scripts in ("bin", "Scripts"):
        for suffix in ("", ".exe"):
            candidate = project / ".venv" / scripts / f"{name}{suffix}"
            if candidate.is_file():
                return [str(candidate)]
    found = shutil.which(name)
    return [found] if found else None


def run(command: list[str], cwd: Path) -> tuple[int, str]:
    try:
        # Fixed tool paths; the only arguments are file paths, and no shell is involved.
        done = subprocess.run(
            command,
            cwd=cwd,
            capture_output=True,
            text=True,
            timeout=STEP_TIMEOUT,
            check=False,
        )
    except subprocess.TimeoutExpired:
        return 1, f"timed out after {STEP_TIMEOUT}s"
    except OSError as exc:
        return 1, str(exc)
    return done.returncode, (done.stdout + done.stderr).rstrip()


def tail(text: str) -> str:
    return text if len(text) <= OUTPUT_LIMIT else "...\n" + text[-OUTPUT_LIMIT:]


def is_test_file(path: Path) -> bool:
    return path.name.startswith("test_") or path.stem.endswith("_test")


def tests_for(project: Path, path: Path) -> list[Path]:
    """Test files for a module: test_<name>.py or <name>_test.py next to it or under tests/."""
    if is_test_file(path):
        return [path]
    names = {f"test_{path.stem}.py", f"{path.stem}_test.py"}
    found = [path.parent / name for name in names if (path.parent / name).is_file()]
    for root in (project / "tests", project / "test"):
        if not root.is_dir():
            continue
        for dirpath, dirnames, filenames in os.walk(root):
            dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS]
            found += [Path(dirpath) / name for name in filenames if name in names]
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

    state_path = state_file(str(payload.get("session_id") or ""))
    state = load_state(state_path)
    edited = set(state.get("edited", []))
    edited.add(str(path))
    state["edited"] = sorted(edited)
    state["project"] = str(project)
    save_state(state_path, state)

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
    python = tool(project, "python")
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
        if code not in (0, 5):  # 5: no tests collected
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


def changed_files(project: Path, edited: list[str]) -> list[Path]:
    """Edited files that still differ from HEAD (or all that exist, outside git)."""
    paths = [Path(p) for p in edited]
    code, root = run(["git", "rev-parse", "--show-toplevel"], project)
    if code:  # not a git repo, or git missing
        return [p for p in paths if p.is_file()]
    code, out = run(
        ["git", "status", "--porcelain", "--untracked-files=all", "--", *edited],
        project,
    )
    if code:
        return [p for p in paths if p.is_file()]
    top = Path(root)
    listed = {
        (top / line[3:].split(" -> ")[-1].strip('"')).resolve()
        for line in out.splitlines()
        if line
    }
    return [p for p in paths if p.resolve() in listed]


def fingerprint(files: list[Path]) -> str:
    digest = hashlib.sha256()
    for path in sorted(files):
        digest.update(str(path).encode())
        try:
            digest.update(path.read_bytes())
        except OSError:
            digest.update(b"<deleted>")
    return digest.hexdigest()


def stop(payload: dict, project: Path) -> int:
    state_path = state_file(str(payload.get("session_id") or ""))
    state = load_state(state_path)
    edited = state.get("edited") or []
    if not edited:
        return 0
    files = changed_files(project, edited)
    if not files:
        return 0
    current = fingerprint(files)
    if state.get("reviewed") == current:
        return 0
    if payload.get("stop_hook_active"):
        # Claude is already continuing because of this hook: accept the review it just ran.
        state["reviewed"] = current
        save_state(state_path, state)
        return 0

    names = ", ".join(
        str(p.relative_to(project)) if p.is_relative_to(project) else str(p)
        for p in files
    )
    mutmut = setting(project, "PYTHON_DEV_TOOLKIT_MUTMUT") == "1"
    reason = (
        f"Before you finish: these Python files changed in this session and haven't been reviewed "
        f"in their current state: {names}. Run the `python-dev-toolkit:ai-code-validator` subagent "
        "on them and their diff against HEAD, and give it the user's request as the spec"
        + (", and ask it to run mutmut on the changed modules" if mutmut else "")
        + ". Fix the gaps it reports that belong to this task, and tell the user about any you "
        "leave and why. If the work is unfinished on purpose, say so to the user instead."
    )
    print(json.dumps({"decision": "block", "reason": reason}))
    return 0


def main() -> int:
    mode = sys.argv[1] if len(sys.argv) > 1 else ""
    try:
        payload = json.load(sys.stdin)
    except ValueError:
        return 0
    project = Path(
        os.environ.get("CLAUDE_PROJECT_DIR") or payload.get("cwd") or "."
    ).resolve()
    if is_off(project):
        return 0
    if mode == "edit":
        return edit(payload, project)
    if mode == "stop":
        return stop(payload, project)
    return 0


if __name__ == "__main__":
    sys.exit(main())
