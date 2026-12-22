"""Tests for the skill evals (evals/evals.json) and their runner, evals/run_evals.py.

Standard library only. No test calls a model: `run` is tried with a stand-in `claude` on PATH that
prints a recorded stream-json transcript.

    python3 -m unittest tests.test_evals -v
"""

from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import os
import stat
import subprocess
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RUNNER = ROOT / "evals" / "run_evals.py"

spec = importlib.util.spec_from_file_location("run_evals", RUNNER)
assert spec is not None and spec.loader is not None
run_evals = importlib.util.module_from_spec(spec)
sys.modules["run_evals"] = (
    run_evals  # dataclasses look their module up while the class is built
)
spec.loader.exec_module(run_evals)

TRANSCRIPT = [
    {"type": "system", "subtype": "init"},
    {
        "type": "assistant",
        "message": {
            "content": [
                {"type": "text", "text": "Loading the skill."},
                {
                    "type": "tool_use",
                    "name": "Skill",
                    "input": {"skill": "python-dev-toolkit:pytest"},
                },
            ]
        },
    },
    {
        "type": "assistant",
        "message": {
            "content": [
                {
                    "type": "tool_use",
                    "name": "Bash",
                    "input": {"command": "uv run pytest -q"},
                }
            ]
        },
    },
    {
        "type": "result",
        "total_cost_usd": 0.0123,
        "result": "Added the test.",
        "is_error": False,
    },
]


class EvalsFile(unittest.TestCase):
    def setUp(self) -> None:
        self.raw = json.loads(
            (ROOT / "evals" / "evals.json").read_text(encoding="utf-8")
        )
        self.evals = run_evals.load_evals()

    def test_ids_and_names_are_unique(self) -> None:
        self.assertEqual(len({e.id for e in self.evals}), len(self.evals))
        self.assertEqual(len({e.name for e in self.evals}), len(self.evals))

    def test_every_eval_is_complete(self) -> None:
        for item in self.raw["evals"]:
            with self.subTest(eval=item.get("name")):
                self.assertTrue(
                    {"id", "name", "skill", "fixture", "prompt", "expected_output"}
                    <= item.keys()
                )
                self.assertTrue(item["prompt"].strip())
                self.assertGreaterEqual(len(item["expected_output"]), 3)

    def test_skills_and_fixtures_exist(self) -> None:
        for item in self.evals:
            with self.subTest(eval=item.name):
                self.assertTrue((ROOT / "skills" / item.skill / "SKILL.md").is_file())
                self.assertTrue((ROOT / "evals" / "fixtures" / item.fixture).is_dir())

    def test_each_skill_has_three_evals(self) -> None:
        counts: dict[str, int] = {}
        for item in self.evals:
            counts[item.skill] = counts.get(item.skill, 0) + 1
        for skill in ("pytest", "python-project-setup", "beads-setup"):
            with self.subTest(skill=skill):
                self.assertGreaterEqual(counts.get(skill, 0), 3)


class Runner(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp())
        self.evals = run_evals.load_evals()

    def by_name(self, name: str):
        return next(e for e in self.evals if e.name == name)

    def test_prepare_copies_the_fixture(self) -> None:
        item = self.by_name("pytest-reject-negative-amount")
        dest = run_evals.prepare(item, self.tmp / "ws")
        self.assertTrue((dest / "src" / "shop" / "money.py").is_file())
        self.assertFalse((dest / ".git").exists())

    def test_prepare_initialises_git_when_asked(self) -> None:
        item = self.by_name("beads-setup-look-only")
        dest = run_evals.prepare(item, self.tmp / "ws")
        log = subprocess.run(
            ["git", "log", "--oneline"],
            cwd=dest,
            capture_output=True,
            text=True,
            check=True,
        )
        self.assertIn("Fixture", log.stdout)

    def test_prepare_refuses_an_existing_folder(self) -> None:
        item = self.by_name("pytest-reject-negative-amount")
        (self.tmp / "ws").mkdir()
        with self.assertRaises(SystemExit):
            run_evals.prepare(item, self.tmp / "ws")

    def test_command_loads_the_plugin_except_for_the_baseline(self) -> None:
        item = self.by_name("pytest-reject-negative-amount")
        with_plugin = run_evals.command(
            item, baseline=False, model="haiku", budget_usd=0.5
        )
        baseline = run_evals.command(item, baseline=True, model="haiku", budget_usd=0.5)
        self.assertIn("--plugin-dir", with_plugin)
        self.assertNotIn("--plugin-dir", baseline)
        for args in (with_plugin, baseline):
            self.assertEqual(args[args.index("--model") + 1], "haiku")
            self.assertEqual(args[args.index("--max-budget-usd") + 1], "0.50")
            self.assertEqual(args[args.index("-p") + 1], item.prompt)

    def test_no_installer_is_allowed(self) -> None:
        allowed = " ".join(run_evals.ALLOWED_TOOLS)
        for installer in ("brew", "curl", "npm", "pip", "go ", "irm"):
            with self.subTest(installer=installer):
                self.assertNotIn(f"Bash({installer}", allowed)

    def test_read_transcript(self) -> None:
        facts = run_evals.read_transcript(
            [json.dumps(e) for e in TRANSCRIPT] + ["not json", "[]"]
        )
        self.assertEqual(facts.skills_loaded, ["python-dev-toolkit:pytest"])
        self.assertEqual(facts.commands, ["uv run pytest -q"])
        self.assertAlmostEqual(facts.cost_usd, 0.0123)
        self.assertEqual(facts.result, "Added the test.")
        self.assertTrue(run_evals.skill_loaded(facts, "pytest"))
        self.assertFalse(run_evals.skill_loaded(facts, "beads-setup"))

    def test_sheet_lists_every_behaviour_as_a_box(self) -> None:
        item = self.by_name("pytest-reject-negative-amount")
        facts = run_evals.read_transcript([json.dumps(e) for e in TRANSCRIPT])
        text = run_evals.sheet(item, facts, baseline=False, model="haiku")
        self.assertIn("loaded: **yes**", text)
        self.assertIn("$0.0123", text)
        for behaviour in item.expected_output:
            self.assertIn(f"- [ ] {behaviour}", text)

    def test_run_needs_the_confirm_flag(self) -> None:
        stderr = io.StringIO()
        with contextlib.redirect_stderr(stderr):
            code = run_evals.main(["run", "1", "2", "--out", str(self.tmp / "out")])
        self.assertEqual(code, 2)
        self.assertIn("capped at $1.00", stderr.getvalue())
        self.assertFalse((self.tmp / "out").exists())

    def test_run_with_a_stand_in_claude(self) -> None:
        bin_dir = self.tmp / "bin"
        bin_dir.mkdir()
        recorded = self.tmp / "transcript.jsonl"
        recorded.write_text(
            "\n".join(json.dumps(e) for e in TRANSCRIPT), encoding="utf-8"
        )
        stand_in = bin_dir / "claude"
        stand_in.write_text(
            textwrap.dedent(
                f"""\
                #!/usr/bin/env python3
                import os, sys
                open({str(self.tmp / "args.txt")!r}, "w").write(
                    os.getcwd() + "\\n" + "\\n".join(sys.argv[1:])
                )
                sys.stdout.write(open({str(recorded)!r}).read())
                """
            ),
            encoding="utf-8",
        )
        stand_in.chmod(stand_in.stat().st_mode | stat.S_IEXEC)
        old_path = os.environ["PATH"]
        os.environ["PATH"] = f"{bin_dir}{os.pathsep}{old_path}"
        try:
            with contextlib.redirect_stdout(io.StringIO()) as out:
                code = run_evals.main(
                    ["run", "1", "--confirm-paid-run", "--out", str(self.tmp / "out")]
                )
        finally:
            os.environ["PATH"] = old_path
        self.assertEqual(code, 0)
        self.assertIn("skill loaded", out.getvalue())
        (folder,) = list((self.tmp / "out").iterdir())
        self.assertTrue((folder / "transcript.jsonl").is_file())
        self.assertIn(
            "loaded: **yes**", (folder / "sheet.md").read_text(encoding="utf-8")
        )
        cwd, *args = (self.tmp / "args.txt").read_text(encoding="utf-8").splitlines()
        self.assertIn("eval-1-", cwd)  # a scratch copy, removed after the run
        self.assertIn("--plugin-dir", args)


if __name__ == "__main__":
    unittest.main()
