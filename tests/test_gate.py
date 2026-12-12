"""Tests for hooks/gate.py. Standard library only, like the hook itself:

    python3 -m unittest discover -s tests -v

Each test runs gate.py the way Claude Code does (hook JSON on stdin, CLAUDE_* variables set) with a
PATH that holds only the stand-in tools the test puts there.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

GATE = Path(__file__).resolve().parents[1] / "hooks" / "gate.py"


def fake_tool(folder: Path, name: str, output: str, code: int) -> None:
    """An executable that prints `output` and exits with `code`, whatever its arguments."""
    script = folder / name
    script.write_text(f"#!/bin/sh\necho '{output}'\nexit {code}\n", encoding="utf-8")
    script.chmod(0o755)


@unittest.skipIf(os.name == "nt", "stand-in tools are POSIX shell scripts")
class EditHookFindsPython(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp())
        self.project = self.tmp / "project"
        self.bin = self.tmp / "bin"
        self.project.mkdir()
        self.bin.mkdir()
        (self.project / "mod.py").write_text("def add(a, b):\n    return a - b\n")
        (self.project / "test_mod.py").write_text(
            "from mod import add\n\n\ndef test_add():\n    assert add(1, 2) == 3\n"
        )

    def tearDown(self) -> None:
        shutil.rmtree(self.tmp, ignore_errors=True)

    def run_edit(self) -> subprocess.CompletedProcess[str]:
        payload = {
            "session_id": "test",
            "hook_event_name": "PostToolUse",
            "tool_name": "Edit",
            "tool_input": {"file_path": str(self.project / "mod.py")},
            "cwd": str(self.project),
        }
        env = {
            "PATH": str(self.bin),
            "CLAUDE_PROJECT_DIR": str(self.project),
            "CLAUDE_PLUGIN_DATA": str(self.tmp / "data"),
        }
        return subprocess.run(
            [sys.executable, str(GATE), "edit"],
            input=json.dumps(payload),
            capture_output=True,
            text=True,
            env=env,
            check=False,
        )

    def test_failing_tests_are_reported_when_only_python3_is_on_path(self) -> None:
        fake_tool(self.bin, "python3", "FAILED test_mod.py::test_add", 1)
        done = self.run_edit()
        self.assertEqual(done.returncode, 2, done.stderr)
        self.assertIn("FAILED test_mod.py::test_add", done.stderr)

    def test_python_is_preferred_over_python3(self) -> None:
        fake_tool(self.bin, "python", "FAILED via python", 1)
        fake_tool(self.bin, "python3", "FAILED via python3", 1)
        done = self.run_edit()
        self.assertEqual(done.returncode, 2, done.stderr)
        self.assertIn("via python\n", done.stderr)

    def test_project_venv_is_preferred_over_path(self) -> None:
        venv_bin = self.project / ".venv" / "bin"
        venv_bin.mkdir(parents=True)
        fake_tool(venv_bin, "python", "FAILED via venv", 1)
        fake_tool(self.bin, "python3", "FAILED via python3", 1)
        done = self.run_edit()
        self.assertEqual(done.returncode, 2, done.stderr)
        self.assertIn("via venv", done.stderr)

    def test_python_without_pytest_is_not_a_failure(self) -> None:
        fake_tool(self.bin, "python3", "No module named pytest", 1)
        done = self.run_edit()
        self.assertEqual(done.returncode, 0, done.stderr)

    def test_no_python_at_all_skips_tests(self) -> None:
        done = self.run_edit()
        self.assertEqual(done.returncode, 0, done.stderr)


if __name__ == "__main__":
    unittest.main()
