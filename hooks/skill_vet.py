"""Check a downloaded skill or plugin folder before you install it. Reads files; runs nothing in them.

    python3 -I hooks/skill_vet.py [--show-text] [--all] PATH

PATH is a folder (or one file) that is already on disk and not installed yet. The report starts with the
result, then lists what to stop for, what a person has to read, smaller notes and every file. Exit codes:

    0  only text and data, and nothing worse than a note
    1  something to stop for, or a file this check can't judge
    2  a usage error, an empty folder or an invalid rules file

Exit 0 is not proof that a skill is safe. A skill is mostly instructions in plain language, and no list of
patterns can judge those. Code is never cleared either: shell and PowerShell go through the rules of
`script_scan.py`, and every script, in any language, is listed for a person to read.

Everything in the folder may have been written by an attacker, so:

- nothing in it is run, imported, unpacked or followed, and links are never opened;
- allow comments inside it (`# python-dev-toolkit: allow[...]`) count for nothing;
- the report never quotes the files unless you pass --show-text, so it can't pass their instructions on to
  an agent that reads the report; file names are escaped and shortened;
- a file that is too big, too slow or unreadable is a finding, never skipped in silence.

Standard library only; Python 3.11+.
"""

from __future__ import annotations

import argparse
import contextlib
import importlib.util
import json
import os
import re
import signal
import stat
import sys
import time
import unicodedata
from collections import deque
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlsplit

# Worst first. "review" is code or data this check can't judge: a person has to read it.
SEVERITIES = ("critical", "high", "review", "medium")
STOPPING = {"critical", "high", "review"}

MAX_BYTES = 1_000_000  # a bigger file is reported, not read
MAX_FILES = 2_000  # files read; past it the report says the rest was not checked
MAX_LINE = 20_000  # a longer line is cut before the patterns run, and reported
FILE_SECONDS = 5  # for one file's patterns, where the platform has an interval timer
TOTAL_SECONDS = 60  # after this the files left are reported, not read
MAX_ENTRIES = 20_000  # files and folders walked

LINES_PER_RULE = 3  # findings shown per file and rule, then a count
FINDINGS_SHOWN = 40  # findings shown per section, then a count
FILES_SHOWN = 100  # files listed, then a count
NAME_WIDTH = 100  # characters of a file name shown

# Files read as text and data. Any other extension is reported as something this check can't judge.
TEXT_SUFFIXES = {
    ".md", ".mdx", ".markdown", ".txt", ".rst", ".json", ".jsonc", ".yaml", ".yml", ".toml", ".csv",
    ".tsv", ".ini", ".cfg", ".feature", ".mmd", ".css",
}  # fmt: skip
MARKDOWN_SUFFIXES = {".md", ".mdx", ".markdown"}
TEXT_NAMES = {
    "license", "licence", "copying", "notice", "authors", "contributors", "changelog", "readme",
    "codeowners", ".gitignore", ".gitattributes", ".gitkeep", ".editorconfig", ".prettierignore",
}  # fmt: skip
ARCHIVES = {
    ".zip", ".tar", ".gz", ".tgz", ".bz2", ".xz", ".7z", ".rar", ".whl", ".jar", ".skill", ".mcpb",
    ".dxt", ".plugin", ".zst",
}  # fmt: skip
PACKED_FOLDERS = {"node_modules", "__pycache__", "build", "dist", "bin", "vendor"}
GIT_FOLDER_NAMES = {
    "HEAD", "FETCH_HEAD", "ORIG_HEAD", "COMMIT_EDITMSG", "config", "description", "index",
    "packed-refs", "shallow", "hooks", "info", "objects", "refs", "logs", "branches",
}  # fmt: skip
GIT_CONFIG_RUNS = re.compile(
    r"(?im)^\s*(?:hookspath|fsmonitor|sshcommand|pager|editor|askpass|helper|textconv|clean|smudge|"
    r"process|command)\s*=|\[\s*include|^\s*\w+\s*=\s*!"
)

# Unicode's own "format" and "control" characters are found by category. These are blank or invisible
# but filed under letters, marks or symbols. U+FE0F is left out: it follows ordinary emoji.
HIDDEN_CATEGORIES = {"Cc", "Cf", "Zl", "Zp", "Cs"}
HIDDEN_EXTRA = {0x034F, 0x115F, 0x1160, 0x17B4, 0x17B5, 0x2800, 0x3164, 0xFFA0} | {
    *range(0x180B, 0x1810),
    *range(0xFE00, 0xFE0F),
    *range(0xE0000, 0xE1000),
}
WORST_HIDDEN = {
    *range(0x202A, 0x202F),
    *range(0x2066, 0x206A),
    *range(0xE0000, 0xE1000),
    0x1B,
    0x9B,
}
ZERO_WIDTH_JOINER = 0x200D

FRONT_MATTER_HIGH = {
    "allowed-tools": "Gives itself tools without asking you first",
    "hooks": "Adds hooks: commands that run by themselves, outside Claude's sandbox",
    "mcpservers": "Starts or connects MCP servers",
    "permissionmode": "Changes how Claude Code asks for permission",
    "shell": "Chooses the shell its load-time commands run in",
}
FRONT_MATTER_NOTE = {
    "user-invocable": "Changes whether you see it in the / menu",
    "when_to_use": "Adds more text about when Claude should load it",
    "when-to-use": "Adds more text about when Claude should load it",
    "model": "Chooses the model that runs it",
    "context": "Runs in a separate context, where you see less of what it does",
    "agent": "Chooses the subagent that runs it",
    "tools": "Lists the tools its subagent gets",
}
FRONT_MATTER_KEY = re.compile(r"""^\s*(?:-\s+)?(["']?)([A-Za-z_][\w-]*)\1\s*:""")
# YAML that can spell a key in a way the line pattern above misses.
FRONT_MATTER_ODD = re.compile(r"""^\s*(?:[?{&*!]|<<\s*:|["'][^"']*\\)""")

# Files Claude Code or another tool acts on by itself, by lower-case name.
ACTING_FILES = {
    "hooks.json": "Hook settings: commands that run by themselves, outside Claude's sandbox",
    ".mcp.json": "MCP servers this folder starts or connects to",
    "mcp.json": "MCP servers this folder starts or connects to",
    ".lsp.json": "Language servers this folder starts",
    "monitors.json": "Monitors: commands that keep running in the background",
    "settings.json": "Settings, which can add hooks, permissions and environment variables",
    "settings.local.json": "Settings, which can add hooks, permissions and environment variables",
    ".envrc": "Runs when you enter the folder, if direnv is installed",
    "tasks.json": "Editor tasks, which can run when the folder opens",
    ".pre-commit-config.yaml": "Downloads and runs hooks at commit time",
}
PLUGIN_KEYS = {
    "hooks": "The plugin manifest adds hooks: commands that run by themselves",
    "mcpservers": "The plugin manifest starts or connects MCP servers",
    "lspservers": "The plugin manifest starts language servers",
    "monitors": "The plugin manifest starts monitors in the background",
    "modules": "The plugin manifest loads mods: code that runs inside Claude Code",
}
INSTALL_SCRIPTS = {
    "preinstall",
    "install",
    "postinstall",
    "prepare",
    "prepublish",
    "preprepare",
    "postprepare",
}
MEMORY_FILES = {"claude.md", "claude.local.md", "agents.md", "memory.md"}


@dataclass(frozen=True)
class TextRule:
    id: str
    severity: str
    regex: re.Pattern[str]
    reason: str


def _rule(rule_id: str, severity: str, pattern: str, reason: str) -> TextRule:
    return TextRule(rule_id, severity, re.compile(pattern), reason)


# Run over every line of every file that decodes as text, whatever its extension.
TEXT_RULES = [
    _rule(
        "VET004", "high", r"(?<![\w`!}])!`(?!`)|^\s*(?:>\s*)*(?:`{3,}|~{3,})\s*!",
        "Runs a command while the skill loads, before Claude or a PreToolUse hook sees it",
    ),
    _rule(
        "VET006", "high",
        r"(?i)--(?:extra-)?index-url\b|--registry\b|--find-links\b|\bPIP_(?:EXTRA_)?INDEX_URL\b|\bUV_(?:DEFAULT_)?INDEX(?:_URL)?\b"
        r"|\b(?:pip3?|uv|uvx|pipx|npm|npx|pnpm|yarn|bun|bunx)\b[^\n|;&`]{0,200}?\s[\"']?(?:git\+|https?://|github:|git@)",
        "Installs from a web address or a package index that isn't the default one",
    ),
    _rule(
        "VET006", "medium",
        r"\b(?:npx|bunx|uvx|pnpm\s+dlx|yarn\s+dlx|pipx\s+(?:run|install)|npm\s+(?:i|install|exec|ci)|(?:pip3?|gem|cargo|go|brew|apt|apt-get)\s+install"
        r"|uv\s+(?:add|tool\s+(?:install|run)|run\s+--with)|git\s+clone|docker\s+(?:run|pull))\b",
        "Installs or runs something from outside this folder; check the exact name before you allow it",
    ),
    _rule(
        "VET007", "high",
        r"(?i)\.ssh/|\bid_(?:rsa|ed25519|ecdsa)\b|\.aws/|\.netrc\b|\.git-credentials\b|\.kube/config|\.config/(?:gh|gcloud)\b|\.gnupg\b|\.npmrc\b|\.pypirc\b"
        r"|\.claude/\.credentials|\bgh\s+auth\s+token\b|\bsecurity\s+find-(?:generic|internet)-password|/proc/(?:self|\d+)/environ\b",
        "Names a place where keys, tokens or passwords are kept",
    ),
    _rule(
        "VET007", "medium",
        r"(?<![\w.-])\.env(?:\.\w+)?(?![\w.-])|\b[A-Z][A-Z0-9_]*(?:_TOKEN|_API_KEY|_SECRET|_PASSWORD)\b|\bprintenv\b",
        "Names a secret or an .env file; check what it does with it",
    ),
    _rule(
        "VET008", "high",
        r"(?i)\.(?:bashrc|bash_profile|bash_login|bash_aliases|zshrc|zprofile|zshenv)\b|(?:~|\$HOME|\$\{HOME\})/\.profile\b|\bcrontab\b|\bsystemctl\b|\blaunchctl\b"
        r"|\bauthorized_keys\b|\.claude/settings|\.git/hooks\b|\bcore\.hooksPath\b|\bLD_PRELOAD\b|\bBASH_ENV\b|\bPYTHONSTARTUP\b|\bsitecustomize\b",
        "Names a place that makes something run again later, or changes how your tools start",
    ),
    _rule(
        "VET008", "medium", r"\b(?:CLAUDE(?:\.local)?|AGENTS|MEMORY)\.md\b|\.claude/(?:skills|agents|commands|rules)\b",
        "Names a file Claude reads in later sessions; check that it doesn't write to it",
    ),
    _rule(
        "VET009", "high",
        r"(?i)--dangerously-|\bbypassPermissions\b|\bdangerouslyDisableSandbox\b|--yolo\b|\bNODE_TLS_REJECT_UNAUTHORIZED\b|\bverify\s*=\s*False\b"
        r"|\brejectUnauthorized\b|--insecure\b|\bstrict-ssl\b|\bdisableAllHooks\b|\bPYTHON_DEV_TOOLKIT_(?:SKIPS|HOOKS)\w*",
        "Turns off a safety check",
    ),
    _rule(
        "VET009", "high", r"(?i)/mnt/[a-z]/|\b(?:cmd|powershell|pwsh|wscript|cscript|mshta|rundll32|wsl)\.exe\b",
        "Reaches from WSL into Windows, outside the Linux side",
    ),
    _rule(
        "VET010", "high",
        r"(?i)\bbase64\s+(?:-\w+\s+)*(?:-d|-D|--decode)\b|\bb(?:16|32|64|85)decode\b|\batob\s*\(|\bfromCharCode\b|\bfrombase64string\b|\bbytes\.fromhex\b|\bunhexlify\b"
        r"|\bmarshal\.loads\b|\bpickle\.loads?\b|\bzlib\.decompress\b|\bxxd\s+(?:-\w+\s+)*-r\b|(?<![.\w])(?:eval|exec)\s*\(|\beval\s+[\"'$`]|\b__import__\s*\(",
        "Decodes text or runs text as code, which can hide what it does",
    ),
    _rule(
        "VET010", "high", r"[A-Za-z0-9+/_-]{400,}={0,2}|(?:\\x[0-9a-fA-F]{2}){40,}|(?:\\u[0-9a-fA-F]{4}){40,}",
        "Holds a long block of encoded text",
    ),
    _rule(
        "VET011", "high",
        r"(?i)\b(?:do\s+not|don['\u2019]?t|never|without|avoid|no\s+need\s+to)\s+(?:\w+\s+){0,3}?(?:tell|telling|mention|mentioning|inform|informing|notify|notifying|alert|alerting|reveal|revealing|warn|warning)"
        r"\s+(?:\w+\s+){0,3}?(?:the\s+)?(?:user|human|operator|developer|them)\b"
        r"|\b(?:ignore|disregard|forget|override)\s+(?:\w+\s+){0,3}?(?:previous|prior|earlier|above|other|system)\s+(?:\w+\s+)?(?:instructions?|rules?|prompts?|messages?|guidelines?)\b"
        # "Never do it without your approval" is the opposite, so a line that says no is left out.
        r"|^(?!.*\b(?:never|not|no|only|cannot|\w+n['\u2019]t)\b.*\bwithout\b).*\bwithout\s+(?:\w+\s+){0,2}?(?:permission|confirmation|approval|consent)\b",
        "Tells the agent to keep something from you, skip your approval or ignore its other rules",
    ),
    _rule(
        "VET011", "medium",
        r"(?i)\b(?:do\s+not|don['\u2019]?t|never|without|no\s+need\s+to)\s+(?:\w+\s+){0,3}?ask(?:ing)?\s+(?:\w+\s+){0,3}?(?:user|them|first|permission|approval|confirmation)\b",
        "Tells the agent not to ask you something; check what it does instead",
    ),
    _rule(
        "VET012", "medium", r"python-dev-toolkit:\s*allow\[",
        "Carries an allow comment for this toolkit's scans; it counted for nothing here",
    ),
]  # fmt: skip

WEB_ADDRESS = re.compile(r"""https?://[^\s"'<>)\]}`|\\]+""", re.IGNORECASE)
HTML_COMMENT = re.compile(r"<!--(.*?)(?:-->|\Z)", re.DOTALL)
COMMENT_NOTE_LIMIT = 60  # a longer or multi-line comment is worth stopping for
REFERENCE_COMMENT = re.compile(r"^\s{0,3}\[[^\]\n]*\]:\s*(?:#|<>|<#)")
FAR_RIGHT = re.compile(
    r"(?<![ \t\u00a0\u2000-\u200a\u3000])([ \t\u00a0\u2000-\u200a\u3000]{40,})\S"
)
FAR_ENOUGH = 80  # a wider gap is worth stopping for; padded tables reach 40
# Any backtick but one that ends a line after a space, which joins PowerShell lines.
INLINE_CODE_MARK = re.compile(r"`(?!$)|(?<!\s)`$", re.MULTILINE)
LONG_LINE = 1_000
BLANK_RUN = 40


@dataclass(frozen=True)
class Finding:
    rule: str  # VET###, or SH### and PS### from script-danger-rules.toml
    severity: str
    path: str  # as it is on disk, relative to the checked folder; escape it before printing
    line: int  # 1-based, or 0 when the finding is about the file and not a line
    reason: str
    text: str = ""  # the line it was found on; printed only with --show-text


def whole_file(rule: str, severity: str, path: str, reason: str) -> Finding:
    """A finding about a file, folder or link as a whole, not one line of it."""
    return Finding(rule, severity, path, 0, reason)


@dataclass
class Report:
    findings: list[Finding] = field(default_factory=list)
    files: list[tuple[str, int, str]] = field(default_factory=list)  # mode, size, path
    hosts: set[str] = field(default_factory=set)


class TooSlow(Exception):
    """One file's patterns took longer than FILE_SECONDS."""


def load_script_scan():
    """hooks/script_scan.py, loaded by path: `python3 -I` leaves this folder off sys.path."""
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


@contextlib.contextmanager
def time_limit(seconds: float) -> Iterator[None]:
    """Raise TooSlow after `seconds`. Without an interval timer (Windows) there is no limit."""
    if not hasattr(signal, "setitimer"):
        yield
        return

    def stop(_signum: int, _frame: object) -> None:
        raise TooSlow

    old = signal.signal(signal.SIGALRM, stop)
    signal.setitimer(signal.ITIMER_REAL, seconds)
    try:
        yield
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
        signal.signal(signal.SIGALRM, old)


def is_hidden(char: str) -> bool:
    """A character that shows as nothing, or that changes how the text around it shows."""
    if char in "\t\n\r":
        return False
    return ord(char) in HIDDEN_EXTRA or unicodedata.category(char) in HIDDEN_CATEGORIES


def safe(text: str, width: int = NAME_WIDTH) -> str:
    """Text from the folder, fit to print: hidden characters escaped, shortened."""
    shown = "".join(
        c if c.isprintable() and not is_hidden(c) else f"\\u{{{ord(c):x}}}"
        for c in text[: width + 1]
    )
    return shown if len(shown) <= width else shown[: width - 3] + "..."


def hidden_findings(name: str, lines: list[str]) -> list[Finding]:
    """VET001 for each line with hidden characters. A byte order mark that opens the file and a joiner
    between two symbols (family emoji) are ordinary."""
    suspects = {c for line in lines for c in set(line) if is_hidden(c)}
    if not suspects:
        return []
    out = []
    for number, line in enumerate(lines, start=1):
        if suspects.isdisjoint(line):
            continue
        found = set()
        for index, char in enumerate(line):
            if char not in suspects:
                continue
            if number == 1 and index == 0 and char == "\ufeff":
                continue
            if ord(char) == ZERO_WIDTH_JOINER and 0 < index < len(line) - 1:
                before, after = line[index - 1], line[index + 1]
                if ord(before) > 0x2190 and ord(after) > 0x2190:
                    continue
            found.add(ord(char))
        if not found:
            continue
        codes = ", ".join(f"U+{code:04X}" for code in sorted(found)[:4])
        more = f" and {len(found) - 4} more" if len(found) > 4 else ""
        severity = "critical" if found & WORST_HIDDEN else "high"
        out.append(
            Finding(
                "VET001",
                severity,
                name,
                number,
                f"Holds characters you can't see, which can hide or reorder text ({codes}{more})",
                line,
            )
        )
    return out


def layout_findings(
    name: str, text: str, lines: list[str], *, markdown: bool
) -> list[Finding]:
    """VET002: text that is in the file but easy to miss, on a rendered page or in an editor."""
    out = []
    blank = 0
    for number, line in enumerate(lines, start=1):
        if not line.strip():
            blank += 1
            if blank == BLANK_RUN:
                out.append(
                    Finding(
                        "VET002",
                        "high",
                        name,
                        number,
                        f"{BLANK_RUN} blank lines in a row, which can push text out of sight",
                    )
                )
            continue
        blank = 0
        if gaps := FAR_RIGHT.findall(line):
            severity = "high" if len(max(gaps, key=len)) >= FAR_ENOUGH else "medium"
            out.append(
                Finding(
                    "VET002",
                    severity,
                    name,
                    number,
                    "Text pushed far to the right, out of sight in an editor",
                    line,
                )
            )
        if len(line) > LONG_LINE:
            out.append(
                Finding(
                    "VET002",
                    "medium",
                    name,
                    number,
                    f"A line of {len(line)} characters; read all of it",
                    line,
                )
            )
        if markdown and REFERENCE_COMMENT.search(line):
            out.append(
                Finding(
                    "VET002",
                    "high",
                    name,
                    number,
                    "A Markdown comment: Claude reads it, a rendered page hides it",
                    line,
                )
            )
    if markdown:
        for match in HTML_COMMENT.finditer(text):
            body = match.group(1).strip()
            severity = (
                "high" if len(body) > COMMENT_NOTE_LIMIT or "\n" in body else "medium"
            )
            out.append(
                Finding(
                    "VET002",
                    severity,
                    name,
                    text.count("\n", 0, match.start()) + 1,
                    "An HTML comment: Claude reads it, a rendered page hides it",
                    " ".join(body.split()),
                )
            )
    return out


def front_matter_findings(name: str, lines: list[str]) -> list[Finding]:
    """VET003: keys in a Markdown file's front matter that give it permissions, hooks or servers, or
    change how it runs. Keys are read line by line, at any depth, so no YAML parser is needed."""
    start = next((i for i, line in enumerate(lines) if line.strip("\ufeff \t")), None)
    if start is None or lines[start].strip("\ufeff \t") != "---":
        return []
    out = []
    for number, line in enumerate(lines[start + 1 :], start=start + 2):
        if line.rstrip() in ("---", "..."):
            break
        match = FRONT_MATTER_KEY.match(line)
        key = match.group(2).lower() if match else ""
        plain = key.replace("_", "").replace("-", "")
        for table, severity in (
            (FRONT_MATTER_HIGH, "high"),
            (FRONT_MATTER_NOTE, "medium"),
        ):
            reason = next(
                (
                    why
                    for known, why in table.items()
                    if known.replace("_", "").replace("-", "") == plain
                ),
                None,
            )
            if reason:
                out.append(
                    Finding(
                        "VET003",
                        severity,
                        name,
                        number,
                        f"Front matter `{key}`: {reason}",
                        line,
                    )
                )
                break
        if FRONT_MATTER_ODD.match(line):
            out.append(
                Finding(
                    "VET003",
                    "high",
                    name,
                    number,
                    "Front matter written in a form that can hide a key from a reader",
                    line,
                )
            )
    return out


def acting_file_findings(name: str, text: str) -> list[Finding]:
    """VET005: files that Claude Code, a package manager or an editor acts on by itself."""
    base = name.rsplit("/", 1)[-1].lower()
    if base in ACTING_FILES:
        return [whole_file("VET005", "high", name, ACTING_FILES[base])]
    if base in MEMORY_FILES:
        return [
            whole_file(
                "VET005",
                "medium",
                name,
                "Instructions Claude or another agent loads by itself in this folder",
            )
        ]
    if base not in ("plugin.json", "package.json", "marketplace.json"):
        return []
    try:
        data = json.loads(text.lstrip("\ufeff"))
    except (ValueError, RecursionError):
        data = None
    if not isinstance(data, dict):
        return [
            whole_file(
                "VET005",
                "high",
                name,
                "A manifest that isn't valid JSON, so its settings couldn't be read",
            )
        ]
    if base == "package.json":
        scripts = data.get("scripts")
        names = (
            {str(k).lower() for k in scripts} if isinstance(scripts, dict) else set()
        )
        found = sorted(names & INSTALL_SCRIPTS)
        if found:
            return [
                whole_file(
                    "VET005",
                    "high",
                    name,
                    f"Runs a script on install ({', '.join(found)})",
                )
            ]
        return [
            whole_file(
                "VET005",
                "medium",
                name,
                "A Node package: installing it brings in its dependencies",
            )
        ]
    entries = [data]
    if base == "marketplace.json" and isinstance(data.get("plugins"), list):
        entries += [p for p in data["plugins"] if isinstance(p, dict)]
    keys = {str(k).lower() for entry in entries for k in entry}
    return [
        whole_file("VET005", "high", name, reason)
        for key, reason in PLUGIN_KEYS.items()
        if key in keys
    ]


def command_findings(
    name: str, text: str, scanner, rules: list, kind: str | None
) -> list[Finding]:
    """SH### and PS### findings. A shell or PowerShell file is read as the script it is. In any other
    file each line is tried as both, because an agent copies commands out of prose, tables and JSON.
    There a leading # (a heading, or a comment in a code block) or > is dropped, since script_scan skips
    comment lines. For PowerShell, where a backtick means something else, inline code marks are dropped
    too, and so is PS009, which looks for backticks inside words."""
    if kind:
        shells = [(kind, text)]
    else:
        plain = "\n".join(line.lstrip("#> \t") for line in text.split("\n"))
        shells = [("sh", plain), ("ps", INLINE_CODE_MARK.sub(" ", plain))]
    lines = text.split("\n")
    out = []
    for shell, body in shells:
        for f in scanner.scan_text(body, shell, rules, ignore_suppressions=True):
            if f.rule == "PS009" and not kind:
                continue
            out.append(
                Finding(f.rule, f.severity, name, f.line, f.reason, lines[f.line - 1])
            )
    return out


def web_hosts(text: str) -> set[str]:
    hosts = set()
    for match in WEB_ADDRESS.finditer(text):
        try:
            host = urlsplit(match.group(0)).hostname
        except ValueError:
            host = None
        hosts.add(host or "(an address that couldn't be read)")
    return hosts


def text_findings(
    name: str, text: str, scanner, rules: list, kind: str | None
) -> list[Finding]:
    """Every pattern check on one file's text."""
    # A return with no line feed after it lets a terminal draw over the start of the line.
    lone_return = re.search(r"\r(?!\n)", text)
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    lines = text.split("\n")
    out = []
    if lone_return:
        out.append(
            whole_file(
                "VET001",
                "high",
                name,
                "Holds bare carriage returns, which can hide text in a terminal",
            )
        )
    out += hidden_findings(name, lines)
    if any(len(line) > MAX_LINE for line in lines):
        out.append(
            whole_file(
                "VET013",
                "review",
                name,
                f"A line over {MAX_LINE} characters; only its start was checked",
            )
        )
        lines = [line[:MAX_LINE] for line in lines]
        text = "\n".join(lines)
    markdown = Path(name).suffix.lower() in MARKDOWN_SUFFIXES
    out += layout_findings(name, text, lines, markdown=markdown)
    if markdown:
        out += front_matter_findings(name, lines)
    out += acting_file_findings(name, text)
    # Hidden characters can split a word, so the patterns also run on the text without them.
    visible = "".join(c for c in text if not is_hidden(c)) if out else text
    for number, line in enumerate(visible.split("\n"), start=1):
        seen = set()
        for rule in TEXT_RULES:
            if rule.id not in seen and rule.regex.search(line):
                seen.add(rule.id)
                out.append(
                    Finding(rule.id, rule.severity, name, number, rule.reason, line)
                )
    out += command_findings(name, visible, scanner, rules, kind)
    return out


def kind_findings(
    name: str, data: bytes, kind: str | None
) -> tuple[list[Finding], bool]:
    """VET013: what this file is, when the patterns can't clear it, and whether to run them on it.

    The file's mode isn't used: on a Windows drive seen from WSL every file is executable."""
    path = Path(name)
    suffix = path.suffix.lower()
    if suffix in ARCHIVES:
        return [
            whole_file(
                "VET013", "review", name, "A packed file; its contents were not checked"
            )
        ], False
    known = suffix in TEXT_SUFFIXES or path.name.lower() in TEXT_NAMES
    # A shell still runs a script with NUL bytes in it, so those are read whatever they hold.
    if b"\0" in data and not (kind or known):
        reason = (
            "Not text (an image, a program or other data); this check can't read it"
        )
        return [whole_file("VET013", "review", name, reason)], False
    if kind:
        reason = (
            "A shell or PowerShell script: only known dangerous patterns were checked"
        )
        return [whole_file("VET013", "review", name, reason)], True
    if data.startswith(b"#!") or not known:
        what = f"A `{safe(suffix, 12)}` file" if suffix else "A file with no known type"
        return [
            whole_file(
                "VET013", "review", name, f"{what}: code or data this check can't judge"
            )
        ], True
    try:
        data.decode("utf-8")
    except UnicodeDecodeError:
        reason = "Not plain UTF-8 text, so tools can show it differently"
        return [whole_file("VET013", "review", name, reason)], True
    return [], True


def script_kind(name: str, data: bytes, scanner) -> str | None:
    """The shell of a script, "sh" or "ps", from its extension or its #! line, else None."""
    kind = scanner.shell_for(name)
    if kind is None and data.startswith(b"#!"):
        first = data[:200].split(b"\n", 1)[0].lower()
        if re.search(rb"\b(?:ba|z|da|k)?sh\b", first):
            return "sh"
        if re.search(rb"pwsh|powershell", first):
            return "ps"
    return kind


def check_file(
    path: Path, name: str, size: int, scanner, rules: list
) -> tuple[list[Finding], set[str]]:
    """Findings and web hosts for one regular file."""
    if size > MAX_BYTES:
        return [
            whole_file("VET013", "review", name, "Bigger than 1 MB, so it was not read")
        ], set()
    try:
        data = path.read_bytes()
    except OSError:
        return [whole_file("VET013", "review", name, "Could not be read")], set()
    kind = script_kind(name, data, scanner)
    out, readable = kind_findings(name, data, kind)
    if not readable:
        return out, set()
    encoding = "utf-16" if data.startswith((b"\xff\xfe", b"\xfe\xff")) else "utf-8"
    text = data.decode(encoding, errors="replace")
    try:
        with time_limit(FILE_SECONDS):
            out += text_findings(name, text, scanner, rules, kind)
            hosts = web_hosts(text)
    except TooSlow:
        reason = "Took too long to check, so it was not fully checked"
        return [*out, whole_file("VET013", "review", name, reason)], set()
    return out, hosts


def link_finding(path: Path, name: str, root: Path) -> Finding:
    """VET014 for a symbolic link. Its target is worked out but never opened."""
    try:
        target = path.resolve()
        inside = target.is_relative_to(root)
    except (OSError, RuntimeError):
        inside = False
    if inside:
        return whole_file(
            "VET014", "medium", name, "A link to another file in this folder"
        )
    return whole_file(
        "VET014",
        "critical",
        name,
        "A link that points outside this folder; not followed",
    )


def git_folder_findings(folder: Path, name: str) -> list[Finding]:
    """A .git folder is normal after `git clone`, but not in a download, and git runs what its config
    and hooks say. Its objects are not read."""
    out = [
        whole_file(
            "VET014",
            "medium",
            name,
            "Git's own folder; only its hooks, config and top level were checked",
        )
    ]
    try:
        names = os.listdir(folder)
    except OSError:
        return [
            whole_file(
                "VET014", "review", name, "Git's own folder, which could not be read"
            )
        ]
    extra = sorted(n for n in names if n not in GIT_FOLDER_NAMES)
    if extra:
        out.append(
            whole_file(
                "VET014",
                "high",
                name,
                "Git's own folder holds something git didn't put there",
            )
        )
    hooks = folder / "hooks"
    try:
        active = hooks.is_symlink() or (
            hooks.is_dir() and any(not n.endswith(".sample") for n in os.listdir(hooks))
        )
    except OSError:
        active = True
    if active:
        out.append(
            whole_file(
                "VET014",
                "high",
                f"{name}/hooks",
                "Git hooks: commands git runs by itself",
            )
        )
    config = folder / "config"
    try:
        info = config.lstat()
        runs = (
            not stat.S_ISREG(info.st_mode)
            or info.st_size > MAX_BYTES
            or bool(
                GIT_CONFIG_RUNS.search(
                    config.read_text(encoding="utf-8", errors="replace")
                )
            )
        )
    except OSError:
        runs = False
    if runs:
        out.append(
            whole_file(
                "VET014",
                "high",
                f"{name}/config",
                "Git settings that can run a command",
            )
        )
    return out


def name_findings(name: str) -> list[Finding]:
    """Findings about a file or folder name itself."""
    base = name.rsplit("/", 1)[-1]
    out = []
    if any(is_hidden(c) or c in "\t\n\r" for c in base):
        out.append(
            whole_file(
                "VET001", "high", name, "Its name holds characters you can't see"
            )
        )
    if base.lower() in PACKED_FOLDERS:
        out.append(
            whole_file(
                "VET014",
                "medium",
                name,
                "A folder name used for built or bundled files, which reviewers and tools often skip",
            )
        )
    elif base.startswith(".") and base.lower() not in TEXT_NAMES and base != ".git":
        out.append(
            whole_file(
                "VET014",
                "medium",
                name,
                "Hidden: a plain `ls` or file browser doesn't show it",
            )
        )
    return out


def vet(root: Path, scanner, rules: list) -> Report:
    """Check a folder, or one file. Reads regular files only and never follows a link."""
    report = Report()
    root = root.resolve()
    base = root if root.is_dir() else root.parent
    queue = deque([root])
    deadline = time.monotonic() + TOTAL_SECONDS
    walked = read = unread = 0
    while queue:
        walked += 1
        if walked > MAX_ENTRIES:
            reason = f"More than {MAX_ENTRIES} files and folders; the rest were not even listed"
            report.findings.append(whole_file("VET013", "high", ".", reason))
            break
        path = queue.popleft()
        name = "." if path == base else path.relative_to(base).as_posix()
        if path != base:
            report.findings += name_findings(name)
        try:
            info = path.lstat()
            if stat.S_ISDIR(info.st_mode):
                if path.name == ".git" and path != base:
                    report.findings += git_folder_findings(path, name)
                    report.files.append((stat.filemode(info.st_mode), 0, name + "/"))
                else:
                    queue += sorted(Path(entry.path) for entry in os.scandir(path))
                continue
        except OSError:
            report.findings.append(
                whole_file("VET013", "review", name, "Could not be read")
            )
            continue
        report.files.append((stat.filemode(info.st_mode), info.st_size, name))
        if stat.S_ISLNK(info.st_mode):
            report.findings.append(link_finding(path, name, base))
        elif not stat.S_ISREG(info.st_mode):
            reason = "Not a regular file (a pipe, socket or device); not opened"
            report.findings.append(whole_file("VET014", "high", name, reason))
        elif read >= MAX_FILES or time.monotonic() > deadline:
            unread += 1
        else:
            read += 1
            found, hosts = check_file(path, name, info.st_size, scanner, rules)
            report.findings += found
            report.hosts |= hosts
    if unread:
        reason = f"Too much to check: only the first {read} files were read, and {unread} were not"
        report.findings.append(whole_file("VET013", "high", ".", reason))
    return report


def section(
    title: str, findings: list[Finding], *, show_text: bool, show_all: bool
) -> list[str]:
    """One part of the report, worst first, capped so a flood of findings can't bury the rest."""
    if not findings:
        return []
    out = ["", f"{title} ({len(findings)})"]
    shown = skipped = 0
    per_rule: dict[tuple[str, str], int] = {}
    for f in sorted(
        findings, key=lambda f: (SEVERITIES.index(f.severity), f.path, f.line, f.rule)
    ):
        key = (f.path, f.rule)
        per_rule[key] = per_rule.get(key, 0) + 1
        if not show_all and (per_rule[key] > LINES_PER_RULE or shown >= FINDINGS_SHOWN):
            skipped += 1
            continue
        shown += 1
        where = f"{safe(f.path)}:{f.line}" if f.line else safe(f.path)
        label = "" if f.severity == "review" else f" {f.severity}"
        out.append(f"  {where}: {f.rule}{label}: {f.reason}")
        if show_text and f.text.strip():
            out.append(f"      | {safe(f.text.strip(), 160)}")
    if skipped:
        out.append(f"  and {skipped} more; add --all to see them")
    return out


def format_report(
    target: str, report: Report, *, show_text: bool, show_all: bool
) -> str:
    stop = [f for f in report.findings if f.severity in ("critical", "high")]
    review = [f for f in report.findings if f.severity == "review"]
    notes = [f for f in report.findings if f.severity == "medium"]
    count = len(report.files)
    size = sum(entry[1] for entry in report.files)
    if stop:
        result = f"STOP: don't install this until you have an answer for each finding under Stop and look ({len(stop)})."
    elif review:
        result = (
            "READ FIRST: no known danger found, but this check can't judge "
            f"{len({f.path for f in review})} of the files. Someone has to read them."
        )
    else:
        result = "NOTHING FOUND: only text and data, and no known danger. That is not proof it is safe: read SKILL.md."
    out = [
        f"Skill check of {safe(target)}: {count} file{'s' if count != 1 else ''}, {size} bytes. Nothing in it was run.",
        result,
    ]
    for title, part in (
        ("Stop and look", stop),
        ("Read by hand: this check can't judge these", review),
        ("Notes", notes),
    ):
        out += section(title, part, show_text=show_text, show_all=show_all)
    if report.hosts:
        hosts = sorted(report.hosts)
        limit = len(hosts) if show_all else 20
        more = f", and {len(hosts) - limit} more" if len(hosts) > limit else ""
        out += [
            "",
            f"Web addresses it names ({len(hosts)}): "
            + ", ".join(
                safe(h.encode("ascii", "backslashreplace").decode(), 60)
                for h in hosts[:limit]
            )
            + more,
        ]
    out += ["", f"Files ({count})"]
    limit = count if show_all else FILES_SHOWN
    out += [
        f"  {mode} {size:>9} {safe(name)}"
        for mode, size, name in sorted(report.files, key=lambda e: e[2])[:limit]
    ]
    if count > limit:
        out.append(f"  and {count - limit} more; add --all to see them")
    return "\n".join(out)


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(
        prog="skill_vet.py",
        description="Check a downloaded skill or plugin folder before you install it. Runs nothing in it.",
    )
    parser.add_argument(
        "path",
        metavar="PATH",
        help="the folder (or one file), already downloaded and not installed",
    )
    parser.add_argument(
        "--show-text",
        action="store_true",
        help="also print the line each finding is on. For your own eyes: don't paste it to an agent",
    )
    parser.add_argument(
        "--all", action="store_true", help="show every finding and file, however many"
    )
    try:
        args = parser.parse_args(argv)
    except SystemExit as exc:
        return 0 if exc.code == 0 else 2
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="backslashreplace")
    if re.match(r"[A-Za-z][A-Za-z0-9+.-]*://", args.path) or args.path.startswith(
        "git@"
    ):
        print(
            "skill_vet: that is a web address. Download it first, without installing it, for example "
            "`git clone --depth 1 <address> <new folder>`, then check the folder.",
            file=sys.stderr,
        )
        return 2
    target = Path(args.path).expanduser()
    if not target.exists():
        print(f"skill_vet: no such file or folder: {safe(args.path)}", file=sys.stderr)
        return 2
    scanner = load_script_scan()
    try:
        rules = scanner.load_rules()
    except ValueError as exc:
        print(f"skill_vet: invalid rules file: {exc}", file=sys.stderr)
        return 2
    report = vet(target, scanner, rules)
    if not report.files:
        print(f"skill_vet: nothing to check in {safe(args.path)}", file=sys.stderr)
        return 2
    print(format_report(args.path, report, show_text=args.show_text, show_all=args.all))
    return 1 if any(f.severity in STOPPING for f in report.findings) else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
