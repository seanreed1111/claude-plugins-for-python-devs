"""Hooks for the python-dev-toolkit plugin: the user's standing rules at the start of each session
and subagent, checks after each Python edit, and a review before Claude stops.

`gate.py context` runs on SessionStart and SubagentStart. It adds `standing-rules.md` (next to this
file) to Claude's context. Turn it off in one repo with `PYTHON_DEV_TOOLKIT_RULES=off`.

`gate.py edit` runs on PostToolUse for Edit and Write. For a `.py` file it runs ruff, ty and the
file's tests with the project's own tools, and feeds any failure back to Claude. It also records
the file as edited in this session.

`gate.py stop` runs on Stop. If Python files edited in this session still differ from HEAD and
haven't been reviewed in their current state, it blocks the stop once and asks Claude to run the
`python-dev-toolkit:ai-code-validator` subagent on them.

Both are on by default and return at once when there is nothing to check. Turn them off in one
repo with `PYTHON_DEV_TOOLKIT_HOOKS=off`. Each switch is read from the environment or from the `env`
block of the repo's `.claude/settings.json` or `.claude/settings.local.json`.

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


def is_off(project: Path, name: str = "PYTHON_DEV_TOOLKIT_HOOKS") -> bool:
    value = setting(project, name)
    return value is not None and value.strip().lower() in OFF_VALUES


def context(payload: dict, project: Path) -> int:
    """Add the user's standing rules to the context of a new session or subagent."""
    if is_off(project, "PYTHON_DEV_TOOLKIT_RULES"):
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


def session_dir(session_id: str) -> Path:
    """This session's state folder. Edited files are one marker file each, so edits that run at
    the same time never overwrite each other's record."""
    base = Path(
        os.environ.get("CLAUDE_PLUGIN_DATA")
        or Path(tempfile.gettempdir()) / "python-dev-toolkit"
    )
    folder = base / "gate"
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
    safe = "".join(c for c in session_id if c.isalnum() or c in "-_") or "unknown"
    path = folder / safe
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


def read_reviewed(folder: Path) -> str:
    try:
        return (folder / "reviewed").read_text(encoding="utf-8").strip()
    except OSError:
        return ""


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
            encoding="utf-8",
            errors="replace",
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
    listed = set()
    entries = iter(out.split("\0"))
    for entry in entries:
        if len(entry) < 4:
            continue
        listed.add((top / entry[3:]).resolve())
        if "R" in entry[:2] or "C" in entry[:2]:
            next(entries, None)  # a rename or copy is followed by its original path
    return [p for p in paths if p.resolve() in listed], True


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
    folder = session_dir(str(payload.get("session_id") or ""))
    edited = edited_files(folder)
    if not edited:
        return 0
    files, in_git = changed_files(project, edited)
    if not files:
        return 0
    current = fingerprint(files)
    if read_reviewed(folder) == current:
        return 0
    if payload.get("stop_hook_active"):
        # Claude is already continuing because of this hook: accept the review it just ran.
        write_atomic(folder / "reviewed", current)
        return 0

    names = ", ".join(
        str(p.relative_to(project)) if p.is_relative_to(project) else str(p)
        for p in files
    )
    mutmut = setting(project, "PYTHON_DEV_TOOLKIT_MUTMUT") == "1"
    reason = (
        f"Before you finish: these Python files changed in this session and haven't been reviewed "
        f"in their current state: {names}. Run the `python-dev-toolkit:ai-code-validator` subagent "
        + ("on them and their diff against HEAD" if in_git else "on them")
        + ", and give it the user's request as the spec"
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
    # The rules have their own switch, so turning the checks off keeps them.
    if mode == "context":
        return context(payload, project)
    if is_off(project):
        return 0
    if mode == "edit":
        return edit(payload, project)
    if mode == "stop":
        return stop(payload, project)
    return 0


if __name__ == "__main__":
    sys.exit(main())
