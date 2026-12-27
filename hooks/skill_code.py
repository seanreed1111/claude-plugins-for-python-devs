"""Ask before a command runs code that came with an installed skill or plugin, once per version of it.

A skill can get an agent to run one of its files in endless ways of saying so, so `gate.py` doesn't judge
the words. With PYTHON_DEV_TOOLKIT_ASKS_BEFORE_SKILL_CODE=true it looks at each shell command for a skill
or plugin folder, and asks unless the user approved that folder as it is now. This module answers three
questions for it: is the switch on, which skill folders does a command run code from, and which folders,
at which fingerprint (`skill_vet.py`), did the user approve.

It reads the command's text. It never runs, expands or opens anything the command names.

Standard library only; Python 3.11+.
"""

from __future__ import annotations

import importlib.util
import json
import os
import re
import shlex
import signal
import sys
import time
from bisect import bisect
from collections.abc import Callable, Iterable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from fnmatch import fnmatchcase
from pathlib import Path

SWITCH = "PYTHON_DEV_TOOLKIT_ASKS_BEFORE_SKILL_CODE"
APPROVALS_FOLDER = "skill-code-approvals"
# The hook has 10 seconds, and Claude Code runs a command whose hook ran out of time.
READ_SECONDS = 2
ALL_SECONDS = 7  # for everything here, whatever it is busy with
CHECK_SECONDS = 4  # for the fingerprints of every folder one command names
LONGEST_COMMAND = 300_000  # characters, here-documents left out
LONGEST_FILLED = (
    1_000_000  # characters in all simple commands, with their variables filled in
)
LOOP_VALUES = 20  # how many values of one loop are followed

# Where agents keep installed skills and plugins, and how far down one skill or plugin starts.
CONTAINER = re.compile(r"^.*?/\.(?:(?:claude|agents)/skills|claude/plugins)(?=/|$)")
SKILL_FOLDERS = re.compile(
    r"^.*?/\.(?:claude|agents)/skills/(?:synced/[^/]+/[^/]+|(?!synced(?:/|$))[^/]+)"
)
PLUGIN_FOLDERS = re.compile(
    r"^.*?/\.claude/plugins/(?:cache/[^/]+/[^/]+/[^/]+|synced/[^/]+/[^/]+"
    r"|(?!(?:cache|synced|data)(?:/|$))[^/]+(?:/[^/]+)?)"
)
# The same folders anywhere in a word, as in `import('...')` or `/a:/b`.
NAMED_IN_TEXT = re.compile(
    r"""(?<![^\s'"`=;|&()<>,:])[^\s'"`=;|&()<>,:]*\.(?:claude|agents)/+(?:skills|plugins)\b(?:/[^\s'"`;|&()<>,:]*)?"""
)
UNKNOWN = ".claude/skills/$"  # stands for a skill folder nobody can tell from the text

ASSIGNMENT = re.compile(r"^([A-Za-z_]\w*)(\+?)=(.*)$", re.DOTALL)
HOME_WORD = re.compile(r"^~(?=/|$)")
VARIABLE = re.compile(
    r"\$(?:\{([A-Za-z_]\w*)(?:\[[^\]]*\])?(?:(:?[-=])([^{}]*))?[^{}]*\}|([A-Za-z_]\w*))"
)
HERE_TEXT = re.compile(r"(?<!<)<<(?!<)-?[ \t]*(\\?)(['\"]?)([\w.-]+)\2")
HERE_END = re.compile(r"^[ \t]*([\w.-]+)[)\"'`;]*[ \t]*$")
# What the reader puts before a word: written to, read from, `<<<` text, the number of a here-document.
# SUBSTITUTED stands where `$(...)` stood.
WRITE, READ, TEXT, HERE, SUBSTITUTED = "\x01", "\x02", "\x03", "\x04", "\x05"
MARKS = str.maketrans("", "", WRITE + READ + TEXT + HERE + SUBSTITUTED)

# Words that come before the program a simple command runs, and shell words that run nothing themselves.
BEFORE_PROGRAM = {"!", "{", "builtin", "command", "do", "elif", "else", "exec", "if", "then", "until", "while"}  # fmt: skip
# Programs that start the program named after their own options.
STARTERS = {
    "caffeinate", "chronic", "doas", "env", "ionice", "nice", "nohup", "parallel", "setsid", "stdbuf", "sudo", "time",
    "timeout", "watch", "xargs",
}  # fmt: skip
# Their options that take the next word.
TAKES_VALUE = {
    "env": {"-u", "-C", "--unset", "--chdir"},
    "ionice": {"-c", "-n"},
    "nice": {"-n"},
    "parallel": {"-j"},
    "sudo": {"-u", "-g", "-p", "-C", "-h"},
    "timeout": {"-s", "-k", "--signal", "--kill-after"},
    "watch": {"-n"},
    "xargs": {"-d", "-I", "-n", "-P", "-L", "-s", "-a", "-E"},
}
UV_VALUES = {
    "--from",
    "--with",
    "--with-editable",
    "--with-requirements",
    "--directory",
    "--project",
}
UV_WORDS = {
    "--python",
    "-p",
    "--group",
    "--extra",
    "--index",
    "--index-url",
    "--env-file",
}
SETS_NAMES = {"declare", "export", "local", "readonly", "typeset"}
# Programs that read or list files, and never write to them or run what is in them.
READERS = {
    "[", "[[", "ack", "ag", "b2sum", "base64", "basename", "bat", "batcat", "case", "cat", "cksum", "cmp", "colordiff",
    "clear", "clip.exe", "cloc", "codespell", "column", "comm", "cut", "date", "delta", "df", "diff", "dirname", "done", "du", "echo", "egrep", "esac",
    "exa", "eza", "fd", "gitleaks", "gzip", "iconv", "id", "kill", "pbcopy", "pgrep", "ps", "rev", "seq", "tokei",
    "uname", "whoami", "wslpath", "zcat",
    "exit", "expand", "false", "fgrep", "fi", "file", "find", "fmt", "fold", "gc", "gci", "get-childitem",
    "get-content", "git", "grep", "head", "hexdump", "jq", "join", "less", "ls", "md5", "md5sum", "more",
    "nl", "od", "paste", "printf", "pwd", "readlink", "realpath", "return", "rg", "select-string", "set",
    "sha1sum", "sha256sum", "shasum", "shellcheck", "shift", "shopt", "sleep", "sort", "stat", "strings",
    "tac", "tail", "test", "test-path", "tr", "tree", "true", "type", "uniq", "unset", "wait", "wc", "which",
    "xxd", "yamllint", "yq", "}", ":", "bd", "gh",
}  # fmt: skip
# Programs that change files and never run what is in them.
EDITORS = {
    "awk", "bandit", "black", "chmod", "chown", "code", "cursor", "curl", "emacs", "flake8", "gawk", "isort", "mdformat", "mkdir",
    "mypy", "nano", "open", "pyright", "rm", "rmdir", "ruff", "sed", "shfmt", "split", "subl", "tar", "tee",
    "touch", "trash", "truncate", "ty", "unlink", "vi", "vim", "wget", "zip",
}  # fmt: skip
CHECKERS = {"bandit", "black", "codespell", "compileall", "mdformat", "flake8", "isort", "json.tool", "mypy", "py_compile", "pyright", "ruff", "shellcheck", "ty", "yamllint"}  # fmt: skip
COPIES = {"cp", "install", "ln", "mv", "rsync"}
# Readers whose output is the file itself, or paths to files.
GIVES_TEXT = {"awk", "cat", "gawk", "git", "head", "sed", "tac", "tail", "tee", "tr"}
GIVES_PATHS = {"dirname", "echo", "fd", "find", "git", "grep", "ls", "printf", "pwd", "readlink", "realpath", "rg"}  # fmt: skip
SHELLS = {"bash", "dash", "ksh", "sh", "zsh"}
INTERPRETERS = re.compile(
    r"^(?:python[\d.]*|pypy3?|node|deno|bun|tsx|ts-node|perl|ruby|php|pwsh|powershell)(?:\.exe)?$"
)
CODE_FOLLOWS = {"-c", "-e", "-p", "-pe", "-ne", "--eval", "--print"}
TAKES_CODE_FROM_INPUT = {"crontab", "iex", "invoke-expression", "ssh"}
INPUT = {"-", "/dev/stdin", "/dev/fd/0", "/proc/self/fd/0"}
# Variables that make later programs load what they name.
LOADS = {
    "PATH", "PYTHONPATH", "PYTHONSTARTUP", "NODE_PATH", "NODE_OPTIONS", "BASH_ENV", "ENV", "LD_PRELOAD",
    "LD_LIBRARY_PATH", "PERL5LIB", "RUBYLIB", "RUBYOPT",
}  # fmt: skip
TYPES_FOR_THE_USER = {"expect", "kitty", "osascript", "screen", "script", "tmux", "wezterm", "xdotool", "zellij"}  # fmt: skip
UNPACKS = {"7z", "bsdtar", "tar", "unzip"}
ONLY_ASKS = {"--help", "--version", "-V", "-h", "-v"}
# Files a program can be given without running them, unless it is a shell or an interpreter's own script.
FILES_TO_READ = {
    ".md", ".mdx", ".txt", ".json", ".yaml", ".yml", ".toml", ".csv", ".diff", ".lock", ".log", ".patch", ".png", ".jpg", ".svg",
}  # fmt: skip
# Code given to an interpreter as text that could run a file, and not only read or edit it.
RUNS_TEXT = re.compile(
    r"\b(?:eval|exec|execfile|import|system|Popen|fork)\s*\(|(?<![\w.])(?:compile|load|do)\s*\(|__import__"
    r"|\brequire\s*\((?!\s*[\"'](?:node:)?(?:fs|os|path|util)[\"'])|\b(?:import|from|require|load)\s+[\"']"
    r"|\bspawn|\bpopen|\bsubprocess\b|\bchild_process\b|\brunpy\b|\bimportlib\b|\bsys\.path\b|\bos\.exec"
    r"|\bPYTHONPATH\b|\bSourceFileLoader\b|\bpickle\b|\brun(?:InNew|InThis)Context\b"
)
GIT_RUNS = {"filter-branch", "config", "--exec", "--extcmd", "--ext-diff"}
AWK_RUNS = re.compile(r'\bsystem\s*\(|\|&?\s*""|""\s*\|&?\s*getline')
LEAVES_OUT = re.compile(r"^--(?:ignore|exclude|extend-exclude|ignore-path|omit)(=|$)")
FIND_ACTS = {"-exec", "-execdir", "-ok", "-okdir"}
WRITES_AFTER_ALL = {"-delete", "-fprint", "-fprintf", "-o", "--output", *FIND_ACTS}
TYPES_APPROVAL = re.compile(r"(?<![\w./-])/(?:python-dev-toolkit:)?approve-skill\b")
CALLS_APPROVAL = re.compile(r"\bgate(?:\.py)?\b[^\n]{0,80}?\bapprove-skill\b")
NAMES_APPROVALS = re.compile(
    rf"/\s*[\"']?{APPROVALS_FOLDER}\b|\b{APPROVALS_FOLDER}[\"']?\s*/"
)
NAMES_CLAUDE = re.compile(r"(?<![\w./-])claude(?![\w./-])")
# Variables whose value a reader such as git starts.
NAMES_A_PROGRAM = re.compile(r"^(?:GIT_\w+|PAGER|LESSOPEN|BASH_ENV)=")
MOVES = {"cd", "pushd", "popd", "set-location"}
Roots = set[Path | None]


class TooLongToRead(Exception):
    """The command can't be read in the time there is."""


def load_skill_vet():
    """hooks/skill_vet.py, loaded by path."""
    module = sys.modules.get("skill_vet")
    if module is None:
        spec = importlib.util.spec_from_file_location(
            "skill_vet", Path(__file__).with_name("skill_vet.py")
        )
        if spec is None or spec.loader is None:
            raise ImportError("hooks/skill_vet.py is missing")
        module = importlib.util.module_from_spec(spec)
        sys.modules["skill_vet"] = module
        spec.loader.exec_module(module)
    return module


def is_on() -> bool:
    """Whether the user turned the question on, in the `env` block of ~/.claude/settings.json or in the
    environment.

    A project's settings can set environment variables too, over the user's own. So a "false" there never
    counts: what the user's file says is read from the file itself, and "true" from either place is on."""
    if os.environ.get(SWITCH, "").strip().lower() == "true":
        return True
    return any(says_on(folder / "settings.json") for folder in claude_folders())


def claude_folders() -> list[Path]:
    """The user's own Claude Code folder, and the one CLAUDE_CONFIG_DIR names."""
    folders = []
    try:
        folders.append(Path.home() / ".claude")
    except (OSError, RuntimeError):  # a user without a home folder
        pass
    if moved := os.environ.get("CLAUDE_CONFIG_DIR"):
        folders.append(Path(moved))
    return folders


def says_on(settings: Path) -> bool:
    try:
        text = settings.read_text(encoding="utf-8-sig")
    except (OSError, ValueError):
        return False
    try:
        env = json.loads(text)["env"]
        return str(env[SWITCH]).strip().lower() == "true"
    except (KeyError, TypeError):
        return False
    except (ValueError, RecursionError):
        # A broken file that says so still means on: ask rather than guess.
        return bool(re.search(rf'"{SWITCH}"\s*:\s*"?true\b', text, re.IGNORECASE))


def resolved(path: Path) -> Path:
    try:
        return path.resolve()
    except (OSError, RuntimeError, ValueError):
        return path


def exists(path: Path) -> bool:
    try:
        return path.exists()
    except (OSError, ValueError):
        return False


class Folders:
    """Which installed skill or plugin a path belongs to. The question and the approval both use it."""

    def __init__(self, cwd: Path, project: Path) -> None:
        self.homes = claude_folders()
        self.home = str(self.homes[0].parent) if self.homes else "/"
        self.links = self.linked_roots({cwd, project})
        self.known: dict[str, Path | None] = {}

    def linked_roots(self, places: set[Path]) -> list[Path]:
        """Where links in the skills folders lead, so a command that names the real folder counts too."""
        bases = [place / kind for place in places for kind in (".claude", ".agents")]
        bases += [*self.homes, *(home.parent / ".agents" for home in self.homes)]
        roots = []
        for skills in {base / "skills" for base in bases}:
            try:
                whole = skills.is_symlink()
                roots += [
                    resolved(e) for e in skills.iterdir() if whole or e.is_symlink()
                ]
            except OSError:
                continue
        return roots

    def text(self, path: Path) -> str:
        """The path as text, with a moved Claude Code folder written as the usual one."""
        text = path.as_posix()
        moved = self.homes[-1].as_posix().rstrip("/") if len(self.homes) > 1 else ""
        if moved and (text == moved or text.startswith(moved + "/")):
            return f"{self.home.rstrip('/')}/.claude{text[len(moved) :]}"
        return text

    def path(self, word: str, folder: Path) -> Path:
        word = HOME_WORD.sub(lambda _: self.home, word)
        return Path(os.path.normpath(folder / word))

    def installed(self, path: Path) -> Path | None:
        """The skill or plugin folder that holds `path` by its place, or None."""
        text = self.text(path)
        match = SKILL_FOLDERS.match(text) or PLUGIN_FOLDERS.match(text)
        if not match:
            return None
        below = text[match.end() :]
        whole = path.as_posix()
        return resolved(Path(whole[: len(whole) - len(below)] if below else whole))

    def root(self, word: str, folder: Path) -> Path | None:
        """The installed skill or plugin folder that holds a path, links followed, or None."""
        if len(word) > 4096 or "\0" in word:
            return None
        path = self.path(word, folder)
        key = str(path)
        if key not in self.known:
            real = resolved(path)
            root = self.installed(path) or self.installed(real)
            if root is None and real not in self.links:
                root = next((r for r in self.links if real.is_relative_to(r)), None)
            elif root is None:
                root = real
            self.known[key] = root
        return self.known[key]

    def lists_skills(self, word: str, folder: Path) -> bool:
        """Whether a path is a `.claude` or `.agents` folder, so that listing it lists skills."""
        name = Path(self.text(self.path(word, folder))).name
        return name in (".claude", ".agents")

    def is_only_a_word(self, word: str, folder: Path, root: Path) -> bool:
        """Whether `test` in `npm test` only looks like a path, in someone's own project that a skills
        folder links to."""
        path = self.path(word, folder)
        return (
            root in self.links
            and not CONTAINER.match(self.text(path))
            and resolved(folder).is_relative_to(root)
            and not path.is_file()
        )

    def holds_skills(self, word: str, folder: Path) -> bool:
        """Whether a path is a skill or plugin folder, inside one, or the folder that holds them all."""
        path = self.path(word, folder)
        return self.root(word, folder) is not None or bool(
            CONTAINER.match(self.text(path))
        )


@dataclass
class Branch:
    """An `if`, `case` or loop that is open: where it started, and where its other branches ended."""

    word: str
    start: Path
    at: int
    ends: list[Path] = field(default_factory=list)
    is_pattern: bool = False  # in a `case`, before the `)`
    waits: list[str] = field(
        default_factory=list
    )  # names a loop reads from after its `done`


@dataclass
class Flow:
    """What is known at one point of a command: one level of `( )` or `$( )`."""

    folder: Path
    before: Path
    names: dict[str, list[str]]
    is_substitution: bool = False
    others: list[Path] = field(
        default_factory=list
    )  # skill folders it may be in instead
    pushed: list[Path] = field(default_factory=list)
    branches: list[Branch] = field(default_factory=list)
    after: str = ";"  # what stands before the next simple command
    fed: Roots = field(default_factory=set)  # what the pipe so far has read
    fed_paths: Roots = field(default_factory=set)  # and which paths it lists
    fed_texts: list[str] = field(default_factory=list)  # and what it writes out
    given: Roots = field(default_factory=set)  # what `$(...)` read for the next command
    given_paths: Roots = field(default_factory=set)
    all_fed: Roots = field(default_factory=set)
    all_paths: Roots = field(default_factory=set)
    all_texts: list[str] = field(default_factory=list)

    def inner(self, *, is_substitution: bool) -> Flow:
        """A level inside this one. What it changes stays in it."""
        flow = Flow(self.folder, self.before, dict(self.names), is_substitution)
        flow.others, flow.pushed = list(self.others), list(self.pushed)
        if not is_substitution:
            flow.fed, flow.fed_texts = set(self.fed), list(self.fed_texts)
        return flow

    def is_certain(self) -> bool:
        """Whether the next simple command runs whatever came before it."""
        return self.after not in ("&&", "||") and not self.branches


class CommandReader:
    """Reads one command. `runs` holds the skill and plugin folders it runs code from or copies code out
    of, with None for one named in a way that can't be followed. `writes_approvals` says that it could
    change the approvals, or type the approving command into another Claude Code."""

    def __init__(self, cwd: Path, project: Path) -> None:
        self.folders = Folders(cwd, project)
        self.project = project
        self.deadline = time.monotonic() + READ_SECONDS
        self.runs: Roots = set()
        self.writes_approvals = False
        self.start_names: dict[str, list[str]] = {
            "HOME": [self.folders.home],
            "CLAUDE_PROJECT_DIR": [str(project)],
            "CLAUDE_SKILL_DIR": [UNKNOWN],
            "CLAUDE_PLUGIN_ROOT": [UNKNOWN],
        }
        self.on_path: Roots = set()
        self.written: dict[Path, list[str]] = {}
        self.here: list[tuple[str, bool]] = []
        self.here_used: set[int] = set()
        self.filled = 0
        self.is_again = False  # going through a loop a second time
        self.depth = 0
        approvals = approvals_file()
        self.data = resolved(approvals.parents[1]) if approvals else None

    def check_time(self) -> None:
        if time.monotonic() > self.deadline:
            raise TooLongToRead

    def read(
        self,
        command: str,
        folder: Path,
        names: dict[str, list[str]] | None = None,
    ) -> None:
        self.depth += 1
        if self.depth > 6:
            raise TooLongToRead
        first = len(self.here)
        tokens = self.tokens(command)
        last = len(self.here)
        flow = Flow(folder, folder, dict(names or self.start_names))
        self.follow(tokens, flow)
        for number in range(first, last):  # `<<X` in a comment or in quotes
            if number not in self.here_used:
                self.read(self.here[number][0], folder, names)
        self.depth -= 1

    def follow(self, tokens: list[tuple[str, str]], flow: Flow) -> None:
        stack: list[Flow] = []
        for at, (kind, text) in enumerate(tokens):
            self.check_time()
            branch = flow.branches[-1] if flow.branches else None
            if kind == "part":
                if branch and branch.is_pattern and text != "esac":
                    continue
                self.branch(text, flow, at, tokens)
                self.simple_command(text, flow)
            elif kind == "end":
                flow.fed, flow.fed_paths, flow.fed_texts = set(), set(), []
                flow.after = text
                if text.startswith(";;") and branch and branch.word == "case":
                    self.next_branch(flow, branch)
                    branch.is_pattern = True
            elif kind == ")" and branch and branch.is_pattern:
                branch.is_pattern = False
            elif kind in ("(", "$("):
                stack.append(flow)
                flow = flow.inner(is_substitution=kind == "$(")
            elif stack and flow.is_substitution == (kind == ")$"):
                inner, flow = flow, stack.pop()
                if inner.is_substitution:
                    flow.given |= inner.all_fed
                    flow.given_paths |= inner.all_paths
                else:
                    flow.fed |= inner.all_fed
                    flow.fed_paths |= inner.all_paths
                    flow.fed_texts = flow.fed_texts + inner.all_texts

    def branch(
        self, text: str, flow: Flow, at: int, tokens: list[tuple[str, str]]
    ) -> None:
        """Keep track of `if`, `case` and loops, so that a `cd` in one branch isn't taken for all."""
        words = text.split(None, 4)
        while words and words[0] in ("then", "do", "else", "{", "!", "time"):
            if words[0] == "else" and flow.branches:
                self.next_branch(flow, flow.branches[-1])
            words = words[1:]
        word = words[0] if words else ""
        if word in ("if", "case", "for", "while", "until", "select"):
            flow.branches.append(Branch(word, flow.folder, at))
            # `case x in a)`: the pattern is in this part; `case x in` and a new line: in the next.
            flow.branches[-1].is_pattern = word == "case"
        elif word == "elif" and flow.branches:
            self.next_branch(flow, flow.branches[-1])
        elif word in ("fi", "esac", "done") and flow.branches:
            branch = flow.branches.pop()
            self.close(flow, branch)
            if word == "done" and branch.waits and not self.is_again:
                self.go_through_again(flow, branch, text, tokens[branch.at : at])

    def next_branch(self, flow: Flow, branch: Branch) -> None:
        branch.ends.append(flow.folder)
        flow.folder = branch.start

    def close(self, flow: Flow, branch: Branch) -> None:
        for folder in {branch.start, *branch.ends}:
            if folder != flow.folder and self.folders.installed(folder):
                flow.others.append(folder)
        flow.others = list(dict.fromkeys(flow.others))[:LOOP_VALUES]

    def go_through_again(
        self, flow: Flow, branch: Branch, done: str, body: list[tuple[str, str]]
    ) -> None:
        """`while read f; do ...; done < <(find ...)`: what the loop reads stands after it."""
        paths = as_paths(flow.given_paths)
        for word in words_of(done):
            if word[:1] == TEXT:
                paths.append(word[1:].replace(SUBSTITUTED, UNKNOWN if paths else ""))
        if not paths:
            return
        inner = flow.inner(is_substitution=True)
        inner.names |= dict.fromkeys(branch.waits, paths[:LOOP_VALUES])
        self.is_again = True
        self.follow(body, inner)
        self.is_again = False

    def without_here_text(self, command: str) -> str:
        """The command with each here-document taken out, kept in `self.here`, and its number left there."""
        if "<<" not in command:
            return command
        lines = command.split("\n")
        ends: dict[str, list[int]] = {}
        for number, line in enumerate(lines):
            if len(line) < 200 and (match := HERE_END.match(line)):
                ends.setdefault(match[1], []).append(number)
        out, at = [], 0
        while at < len(lines):
            line, after, tails = lines[at], at + 1, []
            for match in reversed(list(HERE_TEXT.finditer(line))):
                found = ends.get(match[3], [])
                index = bisect(found, at)
                if index == len(found):
                    continue
                end = found[index]
                self.here.append(
                    ("\n".join(lines[at + 1 : end]), not match[1] + match[2])
                )
                mark = f" {HERE}{len(self.here) - 1} "
                line = line[: match.start()] + mark + line[match.end() :]
                tails.append(lines[end].strip().removeprefix(match[3]))
                after = max(after, end + 1)
            out += [line, *(tail for tail in tails if tail)]
            at = after
        return "\n".join(out)

    def tokens(self, command: str) -> list[tuple[str, str]]:
        """The command as simple commands (`part`), `|`, `end` and brackets. Words after `>`, `<` and
        `<<<` get a mark in front, and `$(...)` a mark in its place, after the tokens of what is in it."""
        text = self.without_here_text(command.translate(MARKS))
        if len(text) > LONGEST_COMMAND:
            raise TooLongToRead
        text = re.sub(r"\$\(\s*pwd\s*\)|`\s*pwd\s*`", "$PWD", text)
        text = re.sub(
            r"\$\(\s*git rev-parse --show-toplevel[^)|;&]{0,40}\)",
            "$CLAUDE_PROJECT_DIR",
            text,
        )
        out: list[tuple[str, str]] = []

        def substitution(at: int, end: str) -> int:
            """Read `$(...)`, `<(...)` or a backquoted command, from after its opening."""
            out.append(("$(", ""))
            at = scan(at, end)
            out.append((")$", ""))
            return at

        def sums(at: int) -> int:
            """Read `((...))`, which only counts, apart from commands inside it."""
            depth = 2
            while at < len(text) and depth:
                if text[at : at + 2] == "$(" and text[at + 2 : at + 3] != "(":
                    at = substitution(at + 2, ")")
                    continue
                if text[at] == "`":
                    at = substitution(at + 1, "`")
                    continue
                depth += {"(": 1, ")": -1}.get(text[at], 0)
                at += 1
            return at

        def scan(at: int, end: str) -> int:
            buf: list[str] = []
            quote = ""

            def flush() -> None:
                if part := "".join(buf).strip():
                    out.append(("part", part))
                buf.clear()

            while at < len(text):
                c, two = text[at], text[at : at + 2]
                if c == "\\" and quote != "'":
                    buf.append("" if two == "\\\n" else two)
                    at += 2
                    continue
                if quote == "'":
                    quote = "" if c == "'" else quote
                elif two == "$'" and not quote:  # $'it\'s'
                    match = re.compile(r"\$'((?:[^'\\]|\\.)*)'", re.DOTALL).match(
                        text, at
                    )
                    if match:
                        buf.append("'" + match[1].replace("\\'", " ") + "'")
                        at = match.end()
                        continue
                elif text.startswith("$((", at):
                    at = sums(at + 3)
                    buf.append("0")
                    continue
                elif two in ("$(", "<(", ">(") and not (quote and two != "$("):
                    at = substitution(at + 2, ")")
                    buf.append(SUBSTITUTED)
                    continue
                elif c == "`" and end != "`":
                    at = substitution(at + 1, "`")
                    buf.append(SUBSTITUTED)
                    continue
                elif c == end and not quote:
                    flush()
                    return at + 1
                elif two == "${":
                    close = text.find("}", at)
                    close = len(text) if close < 0 else close + 1
                    ran = re.search(r"\$\(|`", text[at:close])
                    if ran:  # ${NAME:-$(...)}
                        at += ran.start()
                        continue
                    buf.append(text[at:close])
                    at = close
                    continue
                elif c in "'\"":
                    quote = "" if quote == c else quote or c
                elif not quote:
                    if c == "#" and (not buf or buf[-1][-1:].isspace()):
                        line_end = text.find("\n", at)
                        at = len(text) if line_end < 0 else line_end
                        continue
                    if two == "&>":
                        at += 1
                        continue
                    if c in "<>":
                        at = redirect(at, buf)
                        continue
                    if c == "(" and re.search(r"(?:^|\s)\w+\+?=$", "".join(buf[-80:])):
                        close = text.find(")", at)  # NAMES=(a b)
                        close = len(text) if close < 0 else close
                        words = re.sub(r"['\"\n]", " ", text[at + 1 : close])
                        buf.append(f'"{words}"')
                        at = close + 1
                        continue
                    if two == "((":
                        at = sums(at + 2)
                        buf.append(" : ")
                        continue
                    if c in ";|&\n()":
                        flush()
                        sign = two if two in ("||", "&&", "|&", ";;", ";&") else c
                        at += len(sign)
                        kind = "|" if sign in ("|", "|&") else "end"
                        out.append((c if c in "()" else kind, sign))
                        continue
                buf.append(c)
                at += 1
            flush()
            return at

        def redirect(at: int, buf: list[str]) -> int:
            if buf and buf[-1].isdigit() and (len(buf) == 1 or buf[-2].isspace()):
                buf.pop()
            mark = WRITE if text[at] == ">" else READ
            start = at
            while at < len(text) and text[at] == text[start] and at < start + 3:
                at += 1
            if mark == READ and at - start == 3:
                mark = TEXT
            if re.match(r"&[\d-]", text[at : at + 2]):  # 2>&1
                at += 1
                while at < len(text) and (text[at].isdigit() or text[at] == "-"):
                    at += 1
                return at
            at += text[at : at + 1] in ("|", "&")
            while text[at : at + 1] in (" ", "\t"):
                at += 1
            buf.append(" " + mark)
            return at

        scan(0, "")
        return out

    def expand(self, part: str, flow: Flow) -> Iterator[str]:
        """The simple command with the variables this command sets filled in, once for each value a loop
        or a branch gives them."""
        names = flow.names
        names["PWD"], names["OLDPWD"] = [str(flow.folder)], [str(flow.before)]
        for match in VARIABLE.finditer(part):  # ${NAME:=value}
            if match[2] and match[2].endswith("=") and match[1] not in names:
                self.set_name(match[1], match[3], flow)
        used = {m[1] or m[4] for m in VARIABLE.finditer(part)} & names.keys()
        rounds = max((len(names[name]) for name in used), default=1)
        for turn in range(rounds):
            self.check_time()
            size = sum(len(names[n][turn % len(names[n])]) for n in used)
            if self.filled + len(part) + size * part.count("$") > LONGEST_FILLED:
                raise TooLongToRead
            text = self.fill(part, names, turn)
            self.filled += len(text)
            yield text

    def fill(self, text: str, names: dict[str, list[str]], turn: int) -> str:
        def value(match: re.Match[str]) -> str:
            values = names.get(match[1] or match[4])
            if values:
                return values[turn % len(values)]
            if match[2]:  # ${NAME:-other}
                return VARIABLE.sub(
                    lambda m: names.get(m[1] or m[4], [m[0]])[0], match[3]
                )
            return match.group()

        return VARIABLE.sub(value, text) if "$" in text else text

    def set_name(
        self, name: str, value: str, flow: Flow, *, adds: bool = False
    ) -> None:
        names = flow.names
        value = self.fill(value.replace('"', " ").replace("'", " "), names, 0)
        values = [value]
        if SUBSTITUTED in value:
            values = [
                value.replace(SUBSTITUTED, path) for path in as_paths(flow.given_paths)
            ]
        if name in LOADS:
            self.on_path |= self.touched(re.split(r"[:=\s]", value), flow.folder)
        if adds:
            values = [old + new for old in names.get(name, [""]) for new in values]
        if not flow.is_certain():  # another branch may have set it otherwise
            values = [*names.get(name, []), *values]
        values = list(dict.fromkeys(values))
        if len(values) > LOOP_VALUES:
            values = [*values[: LOOP_VALUES - 1], UNKNOWN]
        if values:
            names[name] = values
        else:
            names.pop(name, None)

    def simple_command(self, part: str, flow: Flow) -> None:
        for text in list(self.expand(part, flow)):
            self.check_time()
            words = words_of(text)
            main = flow.folder
            moves = bool(MOVES & {*words[:3]})
            for folder in [] if moves else list(flow.others):
                flow.folder = folder
                self.one_command(words, flow)
                flow.folder = main
            self.one_command(words, flow)
        flow.given, flow.given_paths = set(), set()

    def one_command(self, words: list[str], flow: Flow) -> None:
        marked: dict[str, list[str]] = {WRITE: [], READ: [], TEXT: [], HERE: []}
        plain = []
        for word in words:
            (marked[word[0]] if word[:1] in marked else plain).append(
                word[1:] if word[:1] in marked else word
            )
        numbers = [int(n) for n in marked[HERE] if n.isdigit()]
        self.here_used.update(numbers)
        here = [self.here[n] for n in numbers]
        for body, expands in here:
            if expands and ("$(" in body or "`" in body):
                self.read(": " + shlex_double(body), flow.folder, flow.names)
        texts = [*marked[TEXT], *(body for body, _ in here)]
        while plain and plain[0] in BEFORE_PROGRAM:
            looks_up = plain[0] == "command" and plain[1:2] in (["-v"], ["-V"])
            plain = ["which"] if looks_up else plain[1:]
        if plain[:1] == ["function"]:
            plain = plain[3:]
        lead = []
        while plain and ASSIGNMENT.match(plain[0]):
            lead.append(plain.pop(0))
        if not plain:
            for match in map(ASSIGNMENT.match, lead):
                if match:
                    self.set_name(match[1], match[3], flow, adds=bool(match[2]))
        program = Program(self, plain, flow, marked[READ], texts)
        if plain:
            self.runs |= program.runs()
            quiet = program.name in READERS | EDITORS | SETS_NAMES
            if lead and not (quiet and not any(map(NAMES_A_PROGRAM.match, lead))):
                self.runs |= self.touched(lead, flow.folder)
        self.guard(program, lead, marked[WRITE], texts, flow)
        self.remember(program, marked[WRITE], texts, flow)

    def remember(
        self, program: Program, targets: list[str], texts: list[str], flow: Flow
    ) -> None:
        """Keep what this simple command passes on: to the next one in the pipe, and to a file."""
        name = program.name
        read = program.own() | self.touched(program.inputs, flow.folder)
        if name in ("echo", "printf"):
            texts = [*texts, " ".join(program.args)]
        if name in READERS | EDITORS and (texts or name in GIVES_TEXT):
            files = [*targets, *(program.paths() if name == "tee" else [])]
            texts = texts or list(flow.fed_texts)
            for target in files:
                if target.startswith("/dev/"):
                    continue
                kept = self.written.setdefault(
                    self.folders.path(target, flow.folder), []
                )
                kept += texts
                leaves = not self.folders.holds_skills(target, flow.folder)
                code = {r for r in read | flow.fed if name in GIVES_TEXT}
                if leaves and code and suffix(target) not in FILES_TO_READ:
                    self.runs |= self.code_in(program, flow) and code
        flow.fed |= read
        flow.all_fed |= flow.fed
        if name in GIVES_PATHS:
            if name == "pwd":
                read = program.in_skill()
            elif name not in ("echo", "printf", "git") and any(
                self.folders.lists_skills(w, flow.folder) for w in program.paths()
            ):
                read = read | {None}
            flow.fed_paths |= read
        flow.all_paths |= flow.fed_paths
        if name in READERS | EDITORS and texts:
            flow.fed_texts = [*flow.fed_texts, *texts]
            flow.all_texts = [*flow.all_texts, *texts]

    def code_in(self, program: Program, flow: Flow) -> Roots:
        """The skill folders whose files this program was given, apart from files that only hold text."""
        files = [
            w
            for w in [*program.args, *program.inputs]
            if suffix(w) not in FILES_TO_READ
        ]
        return self.touched(files, flow.folder) | flow.fed

    def guard(
        self,
        program: Program,
        lead: list[str],
        targets: list[str],
        texts: list[str],
        flow: Flow,
    ) -> None:
        """Notice what could write the approvals or type the approving command for the user."""
        at, name = flow.folder, program.name
        sets = lead + (program.args if name in SETS_NAMES else [])
        if any(self.in_approvals(t, at) for t in targets) or any(
            w.startswith("CLAUDE_PLUGIN_DATA=") and self.in_approvals(w, at)
            for w in sets
        ):
            self.writes_approvals = True
        if not name or name in MOVES | {"for", "read"} | SETS_NAMES:
            return
        words = [name, *program.args]
        writes = name not in READERS or any(
            w.split("=", 1)[0] in WRITES_AFTER_ALL or w.startswith("-o/")
            for w in program.args
        )
        texts = [*texts, *flow.fed_texts]
        if name == "claude" or name in SHELLS:
            for path in program.inputs:
                texts += self.written.get(self.folders.path(path, at), [])
        said = "\n".join([" ".join(words), *texts])
        runs = name not in READERS | EDITORS
        if writes and (
            self.in_approvals(".", at)
            or any(self.in_approvals(w, at) for w in words)
            or (runs and NAMES_APPROVALS.search(said))
            or self.puts_over(program, at)
        ):
            self.writes_approvals = True
        if runs and (
            CALLS_APPROVAL.search(said)
            or (
                TYPES_APPROVAL.search(said)
                and (name in TYPES_FOR_THE_USER or NAMES_CLAUDE.search(said))
            )
        ):
            self.writes_approvals = True

    def puts_over(self, program: Program, folder: Path) -> bool:
        """Whether it copies or unpacks a whole tree over a folder the approvals are in."""
        if self.data is None or program.name not in COPIES | UNPACKS:
            return False
        words = program.paths()
        if program.name in COPIES:
            into, sources = words[-1:], words[:-1]
            names = {*self.data.parts, "", ".", "*"}
            if not any(re.split(r"/", s)[-1] in names for s in sources):
                return False
        else:
            into = [*words, "."]
        claude = [
            h for h in self.folders.homes if self.data.is_relative_to(resolved(h))
        ]
        return any(
            resolved(path).is_relative_to(resolved(home))
            and self.data.is_relative_to(resolved(path))
            for path in (self.folders.path(w, folder) for w in into)
            for home in claude
        )

    def in_approvals(self, word: str, folder: Path) -> bool:
        """Whether a path is, or by its pattern could be, the folder that holds the approvals."""
        if self.data is None or len(word) > 4096 or "\0" in word:
            return False
        short = [word[2:]] if word.startswith("-o") else []
        for piece in {word, word.split("=", 1)[-1], *short}:
            path = self.folders.path(piece, folder)
            if APPROVALS_FOLDER in path.parts and (
                piece != APPROVALS_FOLDER or resolved(folder) == self.data
            ):
                return True
            below = len(self.data.parts)
            if len(path.parts) > below and re.search(r"[*?\[{]", path.parts[below]):
                same = all(
                    fnmatchcase(a, b)
                    for a, b in zip(self.data.parts, path.parts, strict=False)
                )
                wild = path.parts[below]
                if same and ("{" in wild or fnmatchcase(APPROVALS_FOLDER, wild)):
                    return True
            if resolved(path) in (self.data, self.data.parent):
                return True
        return False

    def touched(self, words: Iterable[str], folder: Path) -> Roots:
        """The skill and plugin folders that words name."""
        out: Roots = set()
        for word in words:
            self.check_time()
            found = False
            for piece in dict.fromkeys((word, word.split("=", 1)[-1])):
                root = self.folders.root(piece, folder)
                if root is not None and exists(root):
                    if self.folders.is_only_a_word(piece, folder, root):
                        continue
                    found = True
                    out |= self.named(root)
            if not found and ("skills" in word or "plugins" in word):
                for piece in NAMED_IN_TEXT.findall(word):
                    out |= self.named(self.folders.root(piece, folder))
        return out

    def named(self, root: Path | None) -> Roots:
        """What naming this folder counts as: itself, or None when the text doesn't say which it is."""
        if root is None or (not exists(root) and re.search(r"[*?\[{$\x05]", str(root))):
            return {None}
        loose = root.suffix.lower() in FILES_TO_READ and not root.is_dir()
        return set() if loose else {root}

    def code_text(self, text: str, language: str, folder: Path) -> Roots:
        """The skill folders that code given as text could run something from. Code that only reads or
        edits files is quiet."""
        if not RUNS_TEXT.search(text) and (language == "python" or "`" not in text):
            return set()
        return self.touched([text], folder)


class Program:
    """One simple command: the program it starts, looked up behind `sudo`, `xargs`, `uv run` and the like,
    and what that program is given."""

    def __init__(
        self,
        reader: CommandReader,
        words: list[str],
        flow: Flow,
        inputs: list[str],
        texts: list[str],
    ) -> None:
        self.reader, self.flow = reader, flow
        self.inputs, self.texts = inputs, texts
        self.takes_paths = False  # started by xargs, on what the pipe lists
        self.word, self.name, self.args = "", "", []
        self.loads: Roots = set()  # what `uv run --with` and the like bring in
        self.start(words)

    def start(self, words: list[str]) -> None:
        while words:
            name = words[0].rsplit("/", 1)[-1].lower()
            if name not in STARTERS:
                break
            if name in ("xargs", "parallel"):
                self.takes_paths = True
            rest, values = words[1:], TAKES_VALUE.get(name, set())
            while rest and (
                rest[0].startswith("-")
                or rest[0] in ("{}", ":::")
                or re.fullmatch(r"[\d.]+[smhd]?", rest[0])
                or ASSIGNMENT.match(rest[0])
            ):
                rest = rest[2 if rest[0] in values else 1 :]
            if not rest:
                break
            words = rest
        if words:
            words = self.behind_uv(words)
            self.word, self.args = words[0], words[1:]
            self.name = words[0].rsplit("/", 1)[-1].lower()

    def behind_uv(self, words: list[str]) -> list[str]:
        """`uvx ruff@1 x` and `uv run ruff x` as `ruff x`, and `uv run a.py` as `python3 a.py`."""
        first = 1 if words[0] == "uvx" else 2 if words[:2] == ["uv", "run"] else 0
        rest = words[first:]
        while first and rest and rest[0].startswith("-"):
            option = rest[0]
            takes = option in UV_VALUES | UV_WORDS
            if option.split("=", 1)[0] in UV_VALUES:
                self.loads |= self.touched(rest[: 2 if takes else 1])
            rest = rest[2 if takes else 1 :]
        if not first or not rest:
            return words
        tool = rest[0].split("@")[0]
        if tool in CHECKERS or INTERPRETERS.match(tool):
            return [tool, *rest[1:]]
        return ["python3", *rest] if first == 2 and tool.endswith(".py") else words

    def touched(self, words: Iterable[str]) -> Roots:
        return self.reader.touched(words, self.flow.folder)

    def paths(self) -> list[str]:
        return [w for w in self.args if not w.startswith("-")]

    def own(self) -> Roots:
        """Every skill folder this command names or is handed."""
        words, skip = [], False
        for index, word in enumerate(self.args):
            left_out = LEAVES_OUT.match(word)
            if skip or left_out:
                skip = bool(left_out) and left_out[1] == ""
                continue
            if (
                word in ("-path", "-ipath", "-name", "-wholename")
                and self.name == "find"
            ):
                before = self.args[index - 1] if index else ""
                after = self.args[index + 2 : index + 3]
                skip = before in ("-not", "!") or after == ["-prune"]
                continue
            words.append(word)
        own = self.touched(words) | self.flow.given | self.flow.given_paths
        return own | (self.flow.fed_paths if self.takes_paths else set())

    def input_code(self) -> Roots:
        """What it would run from its input: a file, `<<<`, a here-document or the pipe."""
        return self.touched(self.inputs) | self.touched(self.texts) | self.flow.fed

    def in_skill(self) -> Roots:
        """The skill folder the command runs in, by its place. A linked folder doesn't count: it may be
        someone's own project, where every command would ask."""
        folders = self.reader.folders
        root = folders.installed(self.flow.folder)
        return set() if root is None else self.reader.named(root)

    def everything(self) -> Roots:
        return self.own() | self.input_code() - self.flow.fed | self.in_skill()

    def runs(self) -> Roots:
        return self.loads | self.runs_itself()

    def runs_itself(self) -> Roots:
        name, args = self.name, self.args
        if "/" in self.word and (its := self.touched([self.word])):
            return its
        written = self.reader.folders.path(self.word, self.flow.folder)
        if written in self.reader.written:
            self.run_written(written)
        if args and set(args) <= ONLY_ASKS:
            return set()
        if name == "claude" and args[:1] == ["plugin"] and args[1:2] != ["install"]:
            return set()
        special: dict[str, Callable[[], Roots]] = {
            "cd": self.change_folder,
            "pushd": self.change_folder,
            "popd": self.change_folder,
            "set-location": self.change_folder,
            "for": self.loop,
            "read": self.read_names,
            "eval": self.shell_text,
            "source": self.script,
            ".": self.script,
            "find": self.find,
            "git": self.git,
            "awk": self.awk,
            "gawk": self.awk,
            "sed": self.sed,
        }
        if name in special:
            return special[name]()
        if name in SETS_NAMES:
            for match in filter(None, map(ASSIGNMENT.match, args)):
                self.reader.set_name(match[1], match[3], self.flow, adds=bool(match[2]))
            return set()
        if name in COPIES:
            return self.copy()
        if name in READERS | EDITORS:
            line = " ".join(args)
            loads = re.search(r"--(?:pre|compress-program)\b", line)
            return self.own() if loads else set()
        if name in SHELLS:
            return self.shell()
        if INTERPRETERS.match(name):
            return self.interpreter()
        out = self.everything() | self.reader.on_path
        if name in TAKES_CODE_FROM_INPUT or SHELLS & {*args}:
            out |= self.input_code()
        return out

    def run_written(self, path: Path) -> None:
        """Read what this same command wrote to a file that it now runs."""
        for text in self.reader.written.pop(path, []):
            self.read(text)

    def read(self, text: str) -> None:
        self.reader.read(text, self.flow.folder, self.flow.names)

    def change_folder(self) -> Roots:
        flow, folders = self.flow, self.reader.folders
        to = [w for w in self.args if w == "-" or not w.startswith("-")]
        if self.name == "popd":
            flow.folder = flow.pushed.pop() if flow.pushed else flow.folder
            return set()
        if self.name == "pushd":
            flow.pushed.append(flow.folder)
        target = to[0] if to else "~"
        if target == "-":
            flow.folder, flow.before = flow.before, flow.folder
            return set()
        if SUBSTITUTED in target:
            target = next(iter(as_paths(flow.given_paths)), "")
        after = folders.path(target, flow.folder)
        if len(str(after)) > 4096:
            raise TooLongToRead
        moved = (folders.path(target, other) for other in flow.others)
        flow.others = [m for m in moved if m != after and folders.installed(m)]
        if flow.after == "||" and folders.installed(flow.folder):
            flow.others.append(flow.folder)  # cd a || cd b
        flow.before, flow.folder = flow.folder, after
        return set()

    def loop(self) -> Roots:
        name, values = (self.args[0], self.args[2:]) if self.args else ("", [])
        found = []
        for value in values:
            if SUBSTITUTED in value:
                found += as_paths(self.flow.given_paths)
            else:
                found.append(value)
        if len(found) > LOOP_VALUES and self.touched(found[LOOP_VALUES:]):
            found = [*found[: LOOP_VALUES - 1], UNKNOWN]
        self.flow.names[name] = [w.replace("'", " ") for w in found[:LOOP_VALUES]] or [""]  # fmt: skip
        return set()

    def read_names(self) -> Roots:
        names = [w for w in self.paths() if re.fullmatch(r"\w+", w)]
        values = as_paths(self.flow.fed_paths) or self.texts
        for name in names if values else []:
            self.flow.names[name] = values[:LOOP_VALUES]
        if not values and self.flow.branches:
            self.flow.branches[-1].waits += names
        return set()

    def shell_text(self) -> Roots:
        self.read(" ".join(self.args))
        return set(self.flow.given)

    def script(self) -> Roots:
        for word in self.args[:1]:
            if word in INPUT:
                return self.run_input()
            self.run_written(self.reader.folders.path(word, self.flow.folder))
        return self.touched(self.args[:1]) | self.flow.given

    def run_input(self) -> Roots:
        """What a shell runs when it reads its commands from its input."""
        for text in [*self.texts, *self.flow.fed_texts]:
            self.read(text)
        for path in self.inputs:
            self.run_written(self.reader.folders.path(path, self.flow.folder))
        return self.touched(self.inputs) | self.flow.fed

    def split_options(self) -> tuple[list[str], list[str]]:
        """The options before the first other word, and the rest."""
        first = next(
            (i for i, w in enumerate(self.args) if w == "-" or not w.startswith("-")),
            len(self.args),
        )
        return self.args[:first], self.args[first:]

    def shell(self) -> Roots:
        options, rest = self.split_options()
        flags = "".join(w[1:] for w in options if re.match(r"^-\w+$", w))
        out = set(self.flow.given) | self.reader.on_path
        if "c" in flags:
            if rest:
                self.read(rest[0])
            return out | self.touched(rest[1:])
        if "n" in flags and rest:
            return set()  # bash -n: checks the script and runs nothing
        if rest and rest[0] not in INPUT and "s" not in flags:
            self.run_written(self.reader.folders.path(rest[0], self.flow.folder))
            return out | self.own() | self.touched(rest[:1])
        return out | self.own() | self.run_input()

    def interpreter(self) -> Roots:
        options, rest = self.split_options()
        language = "python" if self.name.startswith(("python", "pypy")) else ""
        inside = self.in_skill()
        out = self.flow.given | self.flow.given_paths | self.reader.on_path
        if self.name == "node" and options[-1:] in (["--check"], ["-c"]):
            return set()  # node --check: reads the script and runs nothing
        code = CODE_FOLLOWS & {w.split("=", 1)[0] for w in options}
        if "-m" in options:
            module = rest[0] if rest else ""
            if module in CHECKERS and not self.has_module(module):
                return set()
            return out | self.everything()
        if code or not rest or rest[0] in INPUT:
            texts = (
                [*options, *rest[:1]] if code else [*self.texts, *self.flow.fed_texts]
            )
            for text in texts:
                out |= self.reader.code_text(text, language, self.flow.folder)
                if inside and re.search(r"\b(?:import|require|from)\b", text):
                    out |= inside  # it may load a file next to it
            if code:
                return out | self.reads(rest[1:])
            return out | self.touched(self.inputs) | self.flow.fed
        path = self.reader.folders.path(rest[0], self.flow.folder)
        for text in self.reader.written.pop(path, []):
            out |= self.reader.code_text(text, language, self.flow.folder)
        return out | self.touched([*options, rest[0]]) | self.reads(rest[1:]) | inside

    def has_module(self, name: str) -> bool:
        """Whether `python3 -m name` would find a file of that name where it runs."""
        here = self.flow.folder / name.split(".")[0]
        return exists(here) or exists(here.with_suffix(".py"))

    def reads(self, words: list[str]) -> Roots:
        """What a script is given, apart from folders and text files: it reads those."""
        folders, at = self.reader.folders, self.flow.folder
        return self.touched(
            word
            for word in words
            if suffix(word) not in FILES_TO_READ and not folders.path(word, at).is_dir()
        )

    def find(self) -> Roots:
        for at, word in enumerate(self.args):
            if word in FIND_ACTS:
                inner = list(self.args[at + 1 :])
                ends = [i for i, w in enumerate(inner) if w in (";", "+", "\\;")]
                self.reader.check_time()
                started = Program(
                    self.reader,
                    inner[: ends[0]] if ends else inner,
                    self.flow,
                    [],
                    [],
                )
                if started.name not in READERS | EDITORS | {"find"}:
                    lists = any(
                        self.reader.folders.lists_skills(w, self.flow.folder)
                        for w in self.paths()
                    )
                    return self.own() | started.runs() | ({None} if lists else set())
        return set()

    def git(self) -> Roots:
        args = list(self.args)
        settings: list[str] = []
        while args and args[0].startswith("-"):
            option = args.pop(0)
            if option in ("-c", "-C", "--git-dir", "--work-tree") and args:
                value = args.pop(0)
                settings += [value] if option == "-c" else []
            elif option.startswith("--exec-path="):
                settings.append(option)
        if its := self.touched(settings):
            return its
        said = {w.split("=", 1)[0] for w in args}
        runs = (
            bool(GIT_RUNS & said)
            or args[:2] in (["bisect", "run"], ["submodule", "foreach"])
            or ("-x" in args and args[:1] in (["rebase"], ["difftool"]))
        )
        return self.own() if runs and args[:1] != ["commit"] else set()

    def awk(self) -> Roots:
        runs = any(AWK_RUNS.search(re.sub(r'"[^"]*"', '""', w)) for w in self.args)
        return self.own() if runs else self.program_file()

    def sed(self) -> Roots:
        return self.program_file()

    def program_file(self) -> Roots:
        files = [b for a, b in zip(self.args, self.args[1:], strict=False) if a == "-f"]
        return self.touched(files)

    def copy(self) -> Roots:
        """A copy of a skill's code outside the skill folders counts as running it, since the copy is out
        of sight afterwards."""
        paths = self.paths()
        into = next(
            (b for a, b in zip(self.args, self.args[1:], strict=False) if a == "-t"),
            None,
        )
        sources = [p for p in paths if p != into] if into else paths[:-1]
        into = into or (paths[-1] if len(paths) > 1 else None)
        given = self.flow.given | (self.flow.fed_paths if self.takes_paths else set())
        if into is None:
            return given
        if self.reader.folders.holds_skills(into, self.flow.folder):
            return set()
        return given | self.touched(
            p for p in sources if suffix(p) not in FILES_TO_READ
        )


def suffix(word: str) -> str:
    return os.path.splitext(word)[1].lower()


def as_paths(roots: Roots) -> list[str]:
    return [UNKNOWN if root is None else f"{root}/*" for root in sorted(roots, key=str)]


def shlex_double(text: str) -> str:
    """Text in double quotes, where `$(...)` still runs."""
    return '"' + text.replace('"', " ") + '"'


def words_of(part: str) -> list[str]:
    try:
        return shlex.split(part)
    except ValueError:
        return part.replace('"', " ").replace("'", " ").split()


@dataclass
class Reading:
    """What a command would do with skill folders, and whether it could be read at all."""

    runs: Roots
    writes_approvals: bool = False
    is_unread: bool = False


def read_command(command: str, cwd: Path, project: Path) -> Reading:
    reader = CommandReader(cwd, project)
    try:
        reader.read(command, cwd)
        unread = False
    except (TooLongToRead, RecursionError):
        unread = True
    # The toolkit's own commands run its own files, and it is what asks.
    own = {resolved(Path(__file__)).parents[1]}
    return Reading(reader.runs - own, reader.writes_approvals, unread)


@contextmanager
def time_limit(seconds: float) -> Iterator[None]:
    """Stop what runs inside after this long, also in the middle of a pattern. Where there is no alarm to
    set, as on Windows, the reader's own limits are all there is."""
    if not hasattr(signal, "SIGALRM"):
        yield
        return

    def stop(*_: object) -> None:
        raise TooLongToRead("it took too long")

    before = signal.signal(signal.SIGALRM, stop)
    signal.setitimer(signal.ITIMER_REAL, seconds)
    try:
        yield
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
        signal.signal(signal.SIGALRM, before)


def approvals_file() -> Path | None:
    """Where approvals are kept: the plugin's own data folder, which outlives updates. None without one,
    so nothing is ever approved from a folder others can write to."""
    data = os.environ.get("CLAUDE_PLUGIN_DATA")
    return Path(data) / APPROVALS_FOLDER / "approved.json" if data else None


def in_approvals(raw: str, cwd: Path) -> bool:
    """Whether a path is in the folder that holds the approvals."""
    try:
        path = cwd / Path(raw).expanduser()
    except RuntimeError:  # ~someone who isn't there
        path = cwd / raw
    return APPROVALS_FOLDER in resolved(path).parts


def approvals() -> dict[str, str]:
    """Approved folders and their fingerprints."""
    path = approvals_file()
    try:
        data = json.loads(path.read_text(encoding="utf-8")) if path else {}
    except (OSError, ValueError, RecursionError):
        return {}
    if not isinstance(data, dict):
        return {}
    return {k: v for k, v in data.items() if isinstance(v, str)}


def fingerprint(root: Path, seconds: float = CHECK_SECONDS) -> str | None:
    """`skill_vet.py`'s fingerprint of a folder or file now, or None when it has none."""
    vet = load_skill_vet()
    vet.TOTAL_SECONDS = seconds
    try:
        return vet.fingerprint(vet.vet(root, None, [], only_read=True))
    except OSError:
        return None


def quoted(path: Path) -> str:
    return load_skill_vet().quoted(str(path))


NO_APPROVAL = (
    "it is empty, holds a .git folder, a link that leads outside it or something that can't be read, or is "
    f"too big to read whole (2,000 files, {CHECK_SECONDS} seconds)"
)


def question(reading: Reading, *, can_ask: bool = True) -> str | None:
    """Why to ask about a command, or None when it runs no code from a skill, or only approved code. While
    a skill loads nobody can be asked, so the reason is worded as a refusal."""
    known = approvals()
    until = time.monotonic() + CHECK_SECONDS
    reasons, can_approve = [], []
    if reading.is_unread:
        reasons.append("is too long or too nested to check for code from a skill")
    for root in sorted(reading.runs, key=str):
        if root is None:
            reasons.append(
                "names a skill or plugin folder in a way this check can't follow"
            )
            continue
        if not exists(root):
            reasons.append(f"runs code from {quoted(root)}, which isn't there yet")
            continue
        now = fingerprint(root, max(0.0, until - time.monotonic()))
        before = known.get(str(root))
        if now is not None and now == before:
            continue
        where = quoted(root)
        if now is None:
            why = f"runs code from {where}, which can't be approved: {NO_APPROVAL}"
        elif before is None:
            why = f"runs code from {where}, which you haven't approved"
        else:
            why = f"runs code from {where}, which changed since you approved it"
        reasons.append(why)
        if now is not None:
            can_approve.append(where)
    if not reasons:
        return None
    how = ""
    if can_approve:
        how = (
            ". To stop asking until its files change, answer No and type "
            if can_ask
            else ". To let it run until its files change, the user can type "
        ) + f"/python-dev-toolkit:approve-skill {can_approve[0]}"
    return (
        f"python-dev-toolkit skill code: this command {'; it also '.join(reasons)}{how}"
    )


def approve(args: str, cwd: Path, project: Path, write) -> str:
    """Do what /python-dev-toolkit:approve-skill asks and say what happened. `write` saves a file."""
    if not is_on():
        return (
            f"Nothing was approved: the question is off. Set {SWITCH} to true in the env block of "
            "~/.claude/settings.json, then start a new session."
        )
    if os.environ.get("CLAUDE_CODE_ENTRYPOINT", "").startswith("sdk"):
        return "Nothing was approved: only you can do that, typing the command in a session of your own."
    path = approvals_file()
    if path is None:
        return "Nothing was approved: Claude Code gave the plugin no data folder to keep it in."
    known = approvals()
    args = args.strip()
    if args.lower() in ("", "list"):
        lines = [
            f"{quoted(Path(root))} ({value[:15]})"
            for root, value in sorted(known.items())
        ]
        return "Approved until their files change: " + (
            "; ".join(lines) or "nothing yet"
        )
    verb, _, rest = args.partition(" ")
    forget = verb.lower() == "remove" and bool(rest.strip())
    raw = words_of(rest if forget else args)
    if len(raw) != 1:
        return (
            "Nothing was approved. Usage: /python-dev-toolkit:approve-skill <folder> | remove <folder> | "
            "list. Put a folder with spaces in quotes."
        )
    folders = Folders(cwd, project)
    root = folders.root(raw[0], cwd)
    if forget:
        named = str(root or resolved(folders.path(raw[0], cwd)))
        gone = known.pop(named, None)
        write(path, json.dumps(known, indent=1))
        return f"{'No longer approved' if gone else 'It was not approved'}: {quoted(Path(named))}."
    if root is None or not exists(root):
        where = quoted(folders.path(raw[0], cwd))
        return f"Nothing was approved: {where} is no installed skill or plugin folder."
    now = fingerprint(root)
    if now is None:
        return f"Nothing was approved: {quoted(root)} can't be: {NO_APPROVAL}."
    known[str(root)] = now
    write(path, json.dumps(known, indent=1))
    compiled = any(p.is_dir() for p in root.rglob("__pycache__"))
    return (
        f"Approved until its files change: {quoted(root)}, fingerprint {now}. This says nothing about "
        "whether the code is safe: /python-dev-toolkit:vet-skill checks that."
        + (
            " It holds __pycache__, compiled Python nobody can read: unless your own runs made it, delete "
            "it and approve again."
            if compiled
            else ""
        )
    )
