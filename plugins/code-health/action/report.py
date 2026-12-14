"""Turns `codehealth delta --format json` into a GitHub job summary and inline annotations.

Standard library only, so it runs on the runner's own python3 before or without the server's
environment. The action runs it as:

    python3 -I report.py DELTA_JSON SUMMARY_FILE EXIT_CODE [NOTE]

It appends Markdown to SUMMARY_FILE ($GITHUB_STEP_SUMMARY) and prints one workflow command per
finding to stdout, which GitHub shows on the changed lines of the pull request or commit.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

MAX_TABLE_ROWS = 50
MAX_ANNOTATIONS = 50


def escape_data(text: str) -> str:
    """Workflow command message: % and line breaks are encoded so a value can't end the command."""
    return text.replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A")


def escape_property(text: str) -> str:
    """Workflow command property (file=, title=): also encodes the separators : and ,."""
    return escape_data(text).replace(":", "%3A").replace(",", "%2C")


def _where(function: str | None) -> str:
    return f"`{function}`" if function else "module level"


def _score(value: float | None) -> str:
    return "-" if value is None else f"{value:.1f}"


def findings(result: dict[str, Any]) -> list[tuple[str, dict[str, int], str, str]]:
    """One (path, lines, title, message) per new smell, worse smell and copied block, worst file first."""
    out: list[tuple[str, dict[str, int], str, str]] = []
    for f in result.get("files", []):
        if f.get("status") == "deleted":
            continue
        path = f["path"]
        before, after = _score(f.get("score_before")), _score(f.get("score_after"))
        scores = (
            f"New file, score {after}."
            if f.get("score_before") is None
            else f"Score {before} -> {after}."
        )
        for s in f.get("smells_added", []):
            out.append(
                (
                    path,
                    {"line": s["line"]},
                    f"code-health: new {s['kind']}",
                    f"{_where(s.get('function'))}: {s['metric']} {s['value']} (threshold {s['threshold']}). {scores}",
                )
            )
        for s in f.get("smells_worse", []):
            out.append(
                (
                    path,
                    {"line": s["line"]},
                    f"code-health: worse {s['kind']}",
                    f"{_where(s.get('function'))}: {s['metric']} is now {s['value']} (threshold {s['threshold']}). {scores}",
                )
            )
        for d in f.get("duplicates_added", []):
            out.append(
                (
                    path,
                    {"line": d["line"], "endLine": d["end_line"]},
                    "code-health: copied block",
                    f"Lines {d['line']}-{d['end_line']} repeat {d['other_path']}:{d['other_line']}; call that code instead.",
                )
            )
        if f.get("score_after") is None and f.get("verdict") == "fail":
            out.append(
                (path, {"line": 1}, "code-health: file no longer parses", scores)
            )
    return out


def annotations(result: dict[str, Any]) -> list[str]:
    """Workflow commands for the findings. A failed file is an error only when the gate is in fail mode."""
    level_by_path = {
        f["path"]: "error"
        if result.get("gate") == "fail" and f.get("verdict") == "fail"
        else "warning"
        for f in result.get("files", [])
    }
    lines = []
    for path, where, title, message in findings(result)[:MAX_ANNOTATIONS]:
        props = [f"file={escape_property(path)}"]
        props += [f"{key}={value}" for key, value in where.items()]
        props.append(f"title={escape_property(title)}")
        lines.append(
            f"::{level_by_path.get(path, 'warning')} {','.join(props)}::{escape_data(message)}"
        )
    return lines


def summary_markdown(
    result: dict[str, Any] | None, exit_code: int, note: str = ""
) -> str:
    """The job summary: what was compared, the gate mode, the verdict and a table of changed files."""
    out = ["## code-health delta", ""]
    if result is None:
        out.append(
            f"codehealth stopped with exit code {exit_code} before it produced a result; the step log has the error."
        )
        return "\n".join(out) + "\n"
    gate_is_fail = result.get("gate") == "fail"
    out.append(
        "**Fail mode:** a file whose health dropped fails this job."
        if gate_is_fail
        else "**Warn mode:** findings are reported here and on the changed lines, and never fail this job. "
        "`CODEHEALTH_GATE_IS_FAIL=true` turns on fail mode."
    )
    out.append("")
    out.append(
        f"Compared `{result.get('base_label', '')}` (`{result.get('base', '')[:12]}`) with `{result.get('target', '')}`."
    )
    if note:
        out.append(f"{note}")
    out += ["", result.get("summary", ""), ""]
    files = result.get("files", [])
    if files:
        out += ["| File | Before | After | Verdict |", "|---|---|---|---|"]
        for f in files[:MAX_TABLE_ROWS]:
            out.append(
                f"| `{f['path']}` | {_score(f.get('score_before'))} | {_score(f.get('score_after'))} | {f['verdict']} |"
            )
        if len(files) > MAX_TABLE_ROWS:
            out.append(
                f"\n{len(files) - MAX_TABLE_ROWS} more files are in the step log."
            )
    return "\n".join(out) + "\n"


def load(path: Path) -> dict[str, Any] | None:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def main(argv: list[str]) -> int:
    if len(argv) not in (3, 4):
        print(
            "usage: report.py DELTA_JSON SUMMARY_FILE EXIT_CODE [NOTE]", file=sys.stderr
        )
        return 2
    result = load(Path(argv[0]))
    exit_code = int(argv[2])
    note = argv[3] if len(argv) == 4 else ""
    with Path(argv[1]).open("a", encoding="utf-8") as summary:
        summary.write(summary_markdown(result, exit_code, note))
    if result is not None:
        print(result.get("summary", ""))
        for line in annotations(result):
            print(line)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
