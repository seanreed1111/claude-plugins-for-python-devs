"""Find dangerous code in shell (.sh, .bash) and PowerShell (.ps1, .psm1, .psd1) scripts.

The rules live in `script-danger-rules.toml` next to this file: one regex each, with a severity
(critical, high or medium). This module reads text only; it never runs, sources or expands anything.

    python3 hooks/script_scan.py check [--exclude GLOB]... [--ignore-suppressions] PATH...

prints one line per finding and exits 0 when no unsuppressed high or critical finding is left, 1 when
at least one is, and 2 on a usage error or an invalid rules file. `gate.py` imports it for the edit
hook, and CI runs the check command.

A deliberate pattern is suppressed in the file with a comment that gives a reason, on the flagged line
or alone on the line above it:

    curl -fsSL https://example.invalid/install.sh | bash  # python-dev-toolkit: allow[SH001] official installer

Use `--ignore-suppressions` on scripts someone else wrote: their author wrote those comments too.

Standard library only; Python 3.11+.
"""

from __future__ import annotations

import argparse
import fnmatch
import os
import re
import sys
import tomllib
from dataclasses import dataclass
from pathlib import Path

RULES_FILE = Path(__file__).with_name("script-danger-rules.toml")
SHELLS = {"sh", "ps"}
SEVERITIES = ("medium", "high", "critical")  # worst last
STAGES = {"raw", "normalized"}
EXTENSIONS = {".sh": "sh", ".bash": "sh", ".ps1": "ps", ".psm1": "ps", ".psd1": "ps"}
BLOCKING = {"high", "critical"}
MAX_BYTES = 1_000_000

SUPPRESSION = re.compile(
    r"#\s*python-dev-toolkit:\s*allow\[([A-Z]+\d{3}(?:\s*,\s*[A-Z]+\d{3})*)\]\s*(.*)$"
)
PS_BLOCK_COMMENT = re.compile(r"<#.*?#>", re.DOTALL)
PS_INNER_BACKTICK = re.compile(r"(?<=\w)`(?=\w)")
PS_ALIASES = {
    "iex": "invoke-expression",
    "irm": "invoke-restmethod",
    "iwr": "invoke-webrequest",
    "curl": "invoke-webrequest",  # an alias in Windows PowerShell 5.1
    "wget": "invoke-webrequest",  # an alias in Windows PowerShell 5.1
    "icm": "invoke-command",
    "saps": "start-process",
    "start": "start-process",
}
# Whole words only: not part of a longer name (Start-Sleep), a variable ($start) or a member (.start).
PS_ALIAS = re.compile(
    r"(?<![\w$.`-])("
    + "|".join(sorted(PS_ALIASES, key=len, reverse=True))
    + r")(?![\w-])"
)

SCAN_RULES = {
    "SCAN001": "File larger than 1 MB, not scanned",
    "SCAN002": "File could not be read",
    "SCAN003": "Inline suppression without a reason; it does not apply",
}


@dataclass(frozen=True)
class Rule:
    id: str  # "SH001"
    shell: str  # "sh" or "ps"
    severity: str  # "critical", "high" or "medium"
    stage: str  # "raw" or "normalized"
    regex: re.Pattern[str]
    reason: str


@dataclass(frozen=True)
class Finding:
    rule: str  # a catalogue id, or SCAN001 to SCAN003
    severity: str
    line: int  # 1-based physical line where the logical line starts; 1 for a one-line command
    reason: str
    suppressed: bool  # True when a valid inline allow covers it
    suppression: str = ""  # the suppression's reason, when suppressed


def scanner_finding(rule_id: str, line: int) -> Finding:
    """One of the scanner's own findings (SCAN001 to SCAN003), always medium."""
    return Finding(rule_id, "medium", line, SCAN_RULES[rule_id], suppressed=False)


def load_rules(path: Path | None = None) -> list[Rule]:
    """The rule catalogue. Raises ValueError on a file that can't be read or has a bad rule."""
    source = path or RULES_FILE
    try:
        data = tomllib.loads(source.read_text(encoding="utf-8"))
    except (OSError, tomllib.TOMLDecodeError) as exc:
        raise ValueError(f"{source}: {exc}") from exc
    entries = data.get("rule")
    if not isinstance(entries, list) or not entries:
        raise ValueError(f"{source}: no [[rule]] entries")
    rules: list[Rule] = []
    seen: set[tuple[str, str]] = set()
    for number, entry in enumerate(entries, start=1):
        where = f"{source}: rule {number}"
        if not isinstance(entry, dict):
            entry = {}  # reported below as a rule with no id
        values = {}
        for key in ("id", "shell", "severity", "stage", "regex", "reason"):
            value = entry.get(key)
            if not isinstance(value, str) or not value.strip():
                raise ValueError(f"{where}: missing or empty {key}")
            values[key] = value
        where = f"{source}: {values['id']}"
        if not re.fullmatch(r"(SH|PS)\d{3}", values["id"]):
            raise ValueError(f"{where}: id must be SH### or PS###")
        if values["shell"] not in SHELLS:
            raise ValueError(f"{where}: unknown shell {values['shell']!r}")
        if values["severity"] not in SEVERITIES:
            raise ValueError(f"{where}: unknown severity {values['severity']!r}")
        if values["stage"] not in STAGES:
            raise ValueError(f"{where}: unknown stage {values['stage']!r}")
        key = (values["id"], values["regex"])
        if key in seen:
            raise ValueError(f"{where}: the same pattern appears twice")
        seen.add(key)
        flags = re.IGNORECASE if values["shell"] == "ps" else 0
        try:
            regex = re.compile(values["regex"], flags)
        except re.error as exc:
            raise ValueError(f"{where}: pattern does not compile: {exc}") from exc
        rules.append(
            Rule(
                values["id"],
                values["shell"],
                values["severity"],
                values["stage"],
                regex,
                values["reason"].strip(),
            )
        )
    return rules


def shell_for(path: Path | str) -> str | None:
    """ "sh" for .sh and .bash, "ps" for .ps1, .psm1 and .psd1, else None."""
    return EXTENSIONS.get(Path(path).suffix.lower())


def rank(severity: str) -> int:
    return SEVERITIES.index(severity)


def worst(findings: list[Finding]) -> str | None:
    """The highest severity among unsuppressed findings, or None."""
    active = [f.severity for f in findings if not f.suppressed]
    return max(active, key=rank) if active else None


def decode(data: bytes) -> str:
    """Bytes as Windows and Unix editors write them: UTF-16LE or UTF-8 with a byte order mark, else
    UTF-8, with anything undecodable replaced."""
    if data.startswith(b"\xff\xfe"):
        return data[2:].decode("utf-16-le", errors="replace")
    if data.startswith(b"\xef\xbb\xbf"):
        return data[3:].decode("utf-8", errors="replace")
    return data.decode("utf-8", errors="replace")


def suppressions(
    lines: list[str],
) -> tuple[dict[int, tuple[set[str], str]], list[Finding]]:
    """Which physical line (1-based) each valid suppression covers, with its ids and reason, and a
    SCAN003 finding for each one without a reason."""
    covers: dict[int, tuple[set[str], str]] = {}
    problems: list[Finding] = []
    for index, line in enumerate(lines):
        match = SUPPRESSION.search(line)
        if not match:
            continue
        number = index + 1
        reason = match.group(2).strip()
        if not reason:
            problems.append(scanner_finding("SCAN003", number))
            continue
        ids = {part.strip() for part in match.group(1).split(",")}
        target = number
        if (
            line[: match.start()].strip() == ""
        ):  # alone on its line: covers the next non-blank one
            target = next(
                (i + 1 for i in range(index + 1, len(lines)) if lines[i].strip()),
                number,
            )
        old_ids, old_reason = covers.get(target, (set(), ""))
        covers[target] = (old_ids | ids, old_reason or reason)
    return covers, problems


def logical_lines(lines: list[str], shell: str) -> list[tuple[int, int, str]]:
    """(first line, last line, text) for each logical line: full-line comments dropped (and
    PowerShell <# #> blocks), continuation lines joined. Trailing comments stay, because cutting at
    a # inside a string or URL would hide real code."""
    if shell == "ps":
        text = "\n".join(lines)
        text = PS_BLOCK_COMMENT.sub(lambda m: "\n" * m.group(0).count("\n"), text)
        lines = text.split("\n")
    out: list[tuple[int, int, str]] = []
    joining: list[str] = []
    start = 0
    for index, line in enumerate(lines):
        if not joining and line.lstrip().startswith("#"):
            continue
        if not joining:
            start = index + 1
        stripped = line.rstrip()
        marker = "\\" if shell == "sh" else "`"
        if stripped.endswith(marker) and not stripped.endswith(marker * 2):
            joining.append(stripped[:-1])
            continue
        joining.append(line)
        out.append((start, index + 1, " ".join(part.strip() for part in joining)))
        joining = []
    if joining:
        out.append((start, len(lines), " ".join(part.strip() for part in joining)))
    return out


def normalize_ps(text: str) -> str:
    """Lower-case, remove backticks inside words (i`e`x is iex), and spell out the aliases."""
    text = PS_INNER_BACKTICK.sub("", text.lower())
    return PS_ALIAS.sub(lambda m: PS_ALIASES[m.group(1)], text)


def scan_text(
    text: str, shell: str, rules: list[Rule], *, ignore_suppressions: bool = False
) -> list[Finding]:
    """Findings for a script's text or a one-line command. One finding per rule per line: when two
    entries of a rule match, the worse severity is kept. With `ignore_suppressions` the text's own
    allow comments count for nothing, so none is reported either (no SCAN003)."""
    lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    covers, findings = ({}, []) if ignore_suppressions else suppressions(lines)
    mine = [r for r in rules if r.shell == shell]
    hits: dict[tuple[str, int], tuple[Rule, int, int]] = {}

    def hit(rule: Rule, first: int, last: int) -> None:
        key = (rule.id, first)
        old = hits.get(key)
        if old is None or rank(rule.severity) > rank(old[0].severity):
            hits[key] = (rule, first, last)

    raw = [r for r in mine if r.stage == "raw"]
    for number, line in enumerate(lines, start=1):
        for rule in raw:
            if rule.regex.search(line):
                hit(rule, number, number)
    normalized = [r for r in mine if r.stage == "normalized"]
    for first, last, logical in logical_lines(lines, shell):
        candidate = normalize_ps(logical) if shell == "ps" else logical
        for rule in normalized:
            if rule.regex.search(candidate):
                hit(rule, first, last)

    for rule, first, last in sorted(hits.values(), key=lambda h: (h[1], h[0].id)):
        reason = ""
        for number in range(first, last + 1):
            ids, why = covers.get(number, (set(), ""))
            if rule.id in ids:
                reason = why
                break
        findings.append(
            Finding(
                rule.id,
                rule.severity,
                first,
                rule.reason,
                suppressed=bool(reason),
                suppression=reason,
            )
        )
    return sorted(findings, key=lambda f: (f.line, f.rule))


def scan_file(
    path: Path,
    rules: list[Rule],
    max_bytes: int = MAX_BYTES,
    *,
    shell: str | None = None,
    ignore_suppressions: bool = False,
) -> list[Finding]:
    """Findings for a script file. A file over max_bytes gives one SCAN001 finding, an unreadable
    one SCAN002, and a file that is not a shell or PowerShell script none.

    `shell` ("sh" or "ps") scans the file as that kind of script whatever its name, for a file a
    command hands to an interpreter (`bash install`); by default the extension decides.
    `ignore_suppressions` is passed on to scan_text."""
    shell = shell or shell_for(path)
    if shell is None:
        return []
    try:
        if path.stat().st_size > max_bytes:
            return [scanner_finding("SCAN001", 1)]
        data = path.read_bytes()
    except OSError:
        return [scanner_finding("SCAN002", 1)]
    return scan_text(
        decode(data), shell, rules, ignore_suppressions=ignore_suppressions
    )


def format_finding(path: str, finding: Finding) -> str:
    if finding.suppressed:
        return (
            f"{path}:{finding.line}: {finding.rule} suppressed: {finding.suppression}"
        )
    return f"{path}:{finding.line}: {finding.rule} {finding.severity}: {finding.reason}"


def script_files(target: Path) -> list[Path]:
    """A file, or every script under a folder (skipping .git), in a stable order."""
    if target.is_file():
        return [target]
    found = []
    for dirpath, dirnames, filenames in os.walk(target):
        dirnames[:] = sorted(d for d in dirnames if d != ".git")
        found += [Path(dirpath) / n for n in sorted(filenames) if shell_for(n)]
    return found


def display(path: Path) -> str:
    """A path relative to the current folder in POSIX form, when it is inside it."""
    try:
        return path.resolve().relative_to(Path.cwd().resolve()).as_posix()
    except ValueError:
        return path.as_posix()


def escape_annotation(text: str) -> str:
    return text.replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A")


def escape_property(text: str) -> str:
    return escape_annotation(text).replace(":", "%3A").replace(",", "%2C")


def escape_cell(text: str) -> str:
    return text.replace("|", "\\|").replace("\n", " ")


def write_summary(path: str, results: list[tuple[str, Finding]]) -> None:
    active = [(p, f) for p, f in results if not f.suppressed]
    suppressed = [(p, f) for p, f in results if f.suppressed]
    out = ["## Script scan", ""]
    if active:
        out += [
            "| File | Line | Rule | Severity | Reason |",
            "| :- | -: | :- | :- | :- |",
        ]
        out += [
            f"| `{escape_cell(p)}` | {f.line} | {f.rule} | {f.severity} | {escape_cell(f.reason)} |"
            for p, f in active
        ]
    else:
        out.append("No findings.")
    out += ["", "### Suppressions", ""]
    if suppressed:
        out += [
            f"- `{escape_cell(p)}:{f.line}` {f.rule}: {escape_cell(f.suppression)}"
            for p, f in suppressed
        ]
    else:
        out.append("None.")
    with open(path, "a", encoding="utf-8") as handle:
        handle.write("\n".join(out) + "\n")


def check(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(
        prog="script_scan.py check",
        description="Scan .sh, .bash, .ps1, .psm1 and .psd1 files for dangerous code.",
    )
    parser.add_argument(
        "--exclude",
        action="append",
        default=[],
        metavar="GLOB",
        help="fnmatch glob matched against each path relative to the current folder",
    )
    parser.add_argument(
        "--list",
        type=Path,
        default=None,
        metavar="FILE",
        help="also write each scanned script to FILE as `<sh|ps><TAB><path>`, one per line",
    )
    parser.add_argument(
        "--ignore-suppressions",
        action="store_true",
        help="allow comments in the scripts count for nothing; use it on scripts someone else wrote",
    )
    parser.add_argument("--rules", type=Path, default=None, help=argparse.SUPPRESS)
    parser.add_argument("paths", nargs="+", metavar="PATH")
    try:
        args = parser.parse_args(argv)
    except SystemExit as exc:
        return 0 if exc.code == 0 else 2
    try:
        rules = load_rules(args.rules)
    except ValueError as exc:
        print(f"script_scan: invalid rules file: {exc}", file=sys.stderr)
        return 2
    files: list[Path] = []
    for raw in args.paths:
        target = Path(raw)
        if not target.exists():
            print(f"script_scan: no such file or folder: {raw}", file=sys.stderr)
            return 2
        if target.is_file() and shell_for(target) is None:
            print(
                f"script_scan: not a shell or PowerShell script: {raw}", file=sys.stderr
            )
            return 2
        files += script_files(target)
    results: list[tuple[str, Finding]] = []
    scanned: list[str] = []
    for path in dict.fromkeys(files):
        name = display(path)
        if any(fnmatch.fnmatch(name, pattern) for pattern in args.exclude):
            continue
        scanned.append(f"{shell_for(path)}\t{name}")
        results += [
            (name, f)
            for f in scan_file(
                path, rules, ignore_suppressions=args.ignore_suppressions
            )
        ]
    count = len(scanned)
    if args.list is not None:
        args.list.write_text("".join(f"{line}\n" for line in scanned), encoding="utf-8")

    in_actions = os.environ.get("GITHUB_ACTIONS") == "true"
    for name, finding in results:
        print(format_finding(name, finding))
        if in_actions and not finding.suppressed:
            level = "error" if finding.severity in BLOCKING else "warning"
            print(
                f"::{level} file={escape_property(name)},line={finding.line},"
                f"title={finding.rule} {finding.severity}::{escape_annotation(finding.reason)}"
            )
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        write_summary(summary, results)
    blocking = [f for _, f in results if not f.suppressed and f.severity in BLOCKING]
    print(
        f"script_scan: {count} script{'s' if count != 1 else ''} scanned, "
        f"{len(blocking)} high or critical finding{'s' if len(blocking) != 1 else ''}",
        file=sys.stderr,
    )
    return 1 if blocking else 0


def main(argv: list[str]) -> int:
    if not argv or argv[0] != "check":
        print(
            "usage: script_scan.py check [--exclude GLOB]... [--list FILE] "
            "[--ignore-suppressions] PATH...",
            file=sys.stderr,
        )
        return 2
    return check(argv[1:])


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
