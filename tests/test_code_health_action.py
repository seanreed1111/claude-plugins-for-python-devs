"""Tests for the code-health CI action's report script, standard library only like the script.

The last test runs the whole action script against a throwaway git repository when uv is on PATH,
the way CI runs it, and is skipped otherwise.
"""

from __future__ import annotations

import importlib.util
import json
import os
import re
import shutil
import subprocess
import tempfile
import textwrap
import unittest
from pathlib import Path

ACTION = Path(__file__).resolve().parents[1] / "plugins" / "code-health" / "action"
SERVER = ACTION.parent / "server"

_spec = importlib.util.spec_from_file_location(
    "code_health_report", ACTION / "report.py"
)
assert _spec is not None and _spec.loader is not None
report = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(report)


METRICS = {
    "deep_nesting": "nesting",
    "complex_method": "cyclomatic",
    "many_arguments": "arguments",
}


def _smell(
    kind: str, function: str | None, line: int, value: int, threshold: int
) -> dict:
    return {
        "kind": kind,
        "function": function,
        "line": line,
        "metric": METRICS[kind],
        "value": value,
        "threshold": threshold,
        "severity": "warn",
        "penalty": 1.0,
    }


def _file(
    path: str, before: float | None, after: float | None, verdict: str, **found: list
) -> dict:
    return {
        "path": path,
        "status": "deleted"
        if after is None
        else "added"
        if before is None
        else "modified",
        "score_before": before,
        "score_after": after,
        "smells_added": found.get("added", []),
        "smells_worse": found.get("worse", []),
        "smells_fixed": [],
        "functions_worse": [],
        "duplicates_added": found.get("duplicates", []),
        "verdict": verdict,
    }


def _result(gate: str = "warn") -> dict:
    copied = {
        "line": 20,
        "end_line": 27,
        "function": "f",
        "other_path": "src/c.py",
        "other_line": 5,
    }
    return {
        "repo": "/repo",
        "base": "0123456789abcdef0123",
        "base_label": "HEAD^1",
        "target": "HEAD",
        "verdict": "fail",
        "gate": gate,
        "thresholds": {},
        "summary": "**fail**: 4 Python files changed between HEAD^1 and HEAD.",
        "files": [
            _file(
                "src/a,b.py",
                10.0,
                8.5,
                "fail",
                added=[_smell("deep_nesting", "load", 12, 6, 4)],
            ),
            _file(
                "src/b.py",
                9.0,
                9.0,
                "warn",
                worse=[_smell("complex_method", None, 3, 12, 9)],
                duplicates=[copied],
            ),
            _file(
                "src/new.py",
                None,
                9.5,
                "warn",
                added=[_smell("many_arguments", "make", 1, 6, 5)],
            ),
            _file("src/gone.py", 7.0, None, "pass"),
        ],
    }


class EscapeTest(unittest.TestCase):
    def test_message_cannot_start_a_new_command(self):
        self.assertEqual(report.escape_data("50%\n::error::x"), "50%25%0A::error::x")

    def test_property_separators_are_encoded(self):
        self.assertEqual(report.escape_property("a:b,c"), "a%3Ab%2Cc")


class AnnotationsTest(unittest.TestCase):
    def test_warn_mode_reports_every_finding_as_a_warning(self):
        lines = report.annotations(_result("warn"))
        self.assertEqual(len(lines), 4)
        self.assertTrue(all(line.startswith("::warning ") for line in lines))
        self.assertIn(
            "file=src/a%2Cb.py,line=12,title=code-health%3A new deep_nesting::",
            lines[0],
        )
        self.assertIn("`load`: nesting 6 (threshold 4). Score 10.0 -> 8.5.", lines[0])
        self.assertIn("module level: cyclomatic is now 12", lines[1])
        self.assertIn("line=20,endLine=27,", lines[2])
        self.assertIn("repeat src/c.py:5", lines[2])
        self.assertIn(
            "`make`: arguments 6 (threshold 5). New file, score 9.5.", lines[3]
        )

    def test_fail_mode_makes_only_failed_files_errors(self):
        lines = report.annotations(_result("fail"))
        self.assertTrue(lines[0].startswith("::error "))
        self.assertTrue(lines[1].startswith("::warning "))

    def test_deleted_files_have_no_annotations(self):
        self.assertFalse(
            any("gone.py" in line for line in report.annotations(_result()))
        )


class SummaryTest(unittest.TestCase):
    def test_warn_mode_summary(self):
        text = report.summary_markdown(_result("warn"), 0, "A note.")
        self.assertIn("**Warn mode:**", text)
        self.assertIn("`CODEHEALTH_GATE_IS_FAIL=true`", text)
        self.assertIn("Compared `HEAD^1` (`0123456789ab`) with `HEAD`.", text)
        self.assertIn("A note.", text)
        self.assertIn("| `src/a,b.py` | 10.0 | 8.5 | fail |", text)
        self.assertIn("| `src/gone.py` | 7.0 | - | pass |", text)

    def test_fail_mode_summary(self):
        self.assertIn("**Fail mode:**", report.summary_markdown(_result("fail"), 1))

    def test_no_result_points_to_the_log(self):
        text = report.summary_markdown(None, 2)
        self.assertIn("exit code 2", text)


class MainTest(unittest.TestCase):
    def test_writes_summary_and_prints_annotations(self):
        with tempfile.TemporaryDirectory() as tmp:
            delta = Path(tmp, "delta.json")
            delta.write_text(json.dumps(_result()), encoding="utf-8")
            summary = Path(tmp, "summary.md")
            summary.write_text("earlier step\n", encoding="utf-8")
            proc = subprocess.run(
                [
                    "python3",
                    "-I",
                    str(ACTION / "report.py"),
                    str(delta),
                    str(summary),
                    "0",
                ],
                capture_output=True,
                text=True,
                check=True,
            )
            self.assertTrue(
                summary.read_text(encoding="utf-8").startswith(
                    "earlier step\n## code-health delta"
                )
            )
            self.assertEqual(proc.stdout.count("::warning "), 4)

    def test_unreadable_json_still_writes_a_summary(self):
        with tempfile.TemporaryDirectory() as tmp:
            summary = Path(tmp, "summary.md")
            subprocess.run(
                [
                    "python3",
                    "-I",
                    str(ACTION / "report.py"),
                    str(Path(tmp, "missing.json")),
                    str(summary),
                    "2",
                ],
                check=True,
            )
            self.assertIn("exit code 2", summary.read_text(encoding="utf-8"))


class TemplatePinTest(unittest.TestCase):
    """The two workflow templates pin code-health's action to the same full commit SHA."""

    def test_templates_share_one_full_sha(self):
        root = ACTION.parents[2]
        pattern = re.compile(
            r"uses: seanreed1111/claude-plugins-for-python-devs/plugins/code-health/action@(\S+)"
        )
        pins = set()
        for template in (
            "skills/ci-checks/templates/checks.yml",
            "templates/github-actions/python-checks.yml",
        ):
            found = pattern.findall((root / template).read_text(encoding="utf-8"))
            self.assertEqual(len(found), 1, template)
            self.assertRegex(found[0], r"^[0-9a-f]{40}$", template)
            pins.update(found)
        self.assertEqual(len(pins), 1, f"move both pins together: {sorted(pins)}")


def _git(repo: Path, *args: str) -> str:
    env = {
        **os.environ,
        "GIT_AUTHOR_NAME": "t",
        "GIT_AUTHOR_EMAIL": "t@example.com",
        "GIT_COMMITTER_NAME": "t",
        "GIT_COMMITTER_EMAIL": "t@example.com",
    }
    return subprocess.run(
        ["git", "-C", str(repo), *args],
        capture_output=True,
        text=True,
        check=True,
        env=env,
    ).stdout


NESTED = textwrap.dedent(
    """\
    def load(rows):
        for row in rows:
            if row:
                for cell in row:
                    if cell:
                        while cell:
                            if cell > 3:
                                cell -= 1
                            cell -= 1
        return rows
    """
)


@unittest.skipUnless(shutil.which("uv") and shutil.which("bash"), "needs uv and bash")
class ActionScriptTest(unittest.TestCase):
    """Runs the action's codehealth step as CI would, on a push that adds a deeply nested function."""

    def _run_step(
        self, repo: Path, tmp: Path, before: str, gate_is_fail: str
    ) -> tuple[int, str, str]:
        action = (ACTION / "action.yml").read_text(encoding="utf-8")
        script = action.split("      run: |\n", 1)[1]
        script = re.sub(r"^        ", "", script, flags=re.MULTILINE)
        summary = tmp / f"summary-{gate_is_fail}.md"
        env = {
            **os.environ,
            "EVENT_NAME": "push",
            "PUSH_BEFORE": before,
            "SERVER": str(SERVER),
            "REPORT": str(ACTION / "report.py"),
            "UV_PROJECT_ENVIRONMENT": str(tmp / "venv"),
            "RUNNER_TEMP": str(tmp),
            "GITHUB_WORKSPACE": str(repo),
            "GITHUB_STEP_SUMMARY": str(summary),
            "CODEHEALTH_GATE_IS_FAIL": gate_is_fail,
            "CODEHEALTH_CACHE": "false",
        }
        proc = subprocess.run(
            ["bash", "-c", script],
            check=False,
            cwd=repo,
            capture_output=True,
            text=True,
            env=env,
        )
        return proc.returncode, proc.stdout, summary.read_text(encoding="utf-8")

    def test_push_reports_a_new_smell_and_fails_only_in_fail_mode(self):
        with tempfile.TemporaryDirectory() as tmp_name:
            tmp = Path(tmp_name)
            repo = tmp / "repo"
            repo.mkdir()
            _git(repo, "init", "-q", "-b", "main")
            (repo / "app.py").write_text(
                "def load(rows):\n    return rows\n", encoding="utf-8"
            )
            _git(repo, "add", ".")
            _git(repo, "commit", "-q", "-m", "first")
            before = _git(repo, "rev-parse", "HEAD").strip()
            (repo / "app.py").write_text(NESTED, encoding="utf-8")
            _git(repo, "commit", "-q", "-am", "second")

            code, out, summary = self._run_step(repo, tmp, before, "false")
            self.assertEqual(code, 0, out)
            self.assertIn(
                "::warning file=app.py,line=1,title=code-health%3A new deep_nesting::",
                out,
            )
            self.assertIn("**Warn mode:**", summary)
            self.assertIn("| `app.py` | 10.0 |", summary)

            code, out, summary = self._run_step(repo, tmp, before, "true")
            self.assertEqual(code, 1, out)
            self.assertIn("::error file=app.py,", out)
            self.assertIn("**Fail mode:**", summary)


if __name__ == "__main__":
    unittest.main()
