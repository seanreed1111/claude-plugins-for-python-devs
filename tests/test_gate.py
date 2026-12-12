"""Tests for hooks/gate.py. Standard library only, like the hook itself:

    python3 -m unittest discover -s tests -v

Each test runs gate.py the way Claude Code does (hook JSON on stdin, CLAUDE_* variables set) with a
PATH that holds only the stand-in tools the test puts there.
"""

from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

GATE = Path(__file__).resolve().parents[1] / "hooks" / "gate.py"


def load_gate():
    spec = importlib.util.spec_from_file_location("gate", GATE)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def git(cwd: Path, *args: str) -> None:
    env = {
        **os.environ,
        "GIT_AUTHOR_NAME": "t",
        "GIT_AUTHOR_EMAIL": "t@example.com",
        "GIT_COMMITTER_NAME": "t",
        "GIT_COMMITTER_EMAIL": "t@example.com",
    }
    subprocess.run(
        ["git", "-c", "core.autocrlf=false", "-c", "commit.gpgsign=false", *args],
        cwd=cwd,
        env=env,
        check=True,
        capture_output=True,
    )


def lines(prefix: str, count: int) -> str:
    return "".join(f"{prefix}{i} = {i}\n" for i in range(count))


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


class TestsFor(unittest.TestCase):
    """Which test files the edit hook runs for a module (pure function, so it runs on Windows too)."""

    @classmethod
    def setUpClass(cls) -> None:
        spec = importlib.util.spec_from_file_location("gate", GATE)
        assert spec is not None and spec.loader is not None
        cls.gate = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cls.gate)

    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.project = Path(self.tmp.name).resolve()

    def touch(self, relative: str) -> Path:
        path = self.project / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("", encoding="utf-8")
        return path

    def found(self, module: str) -> list[Path]:
        return self.gate.tests_for(self.project, self.project / module)

    def test_tests_in_the_modules_own_tests_folder_are_found(self) -> None:
        module = self.touch("src/pkg/core/models.py")
        test = self.touch("src/pkg/core/tests/test_models.py")
        self.assertEqual(self.gate.tests_for(self.project, module), [test])

    def test_behaviour_specs_in_tests_bdd_are_found_by_prefix(self) -> None:
        module = self.touch("src/pkg/core/llm.py")
        spec = self.touch("src/pkg/core/tests/bdd/test_llm_contract.py")
        self.touch("src/pkg/core/tests/bdd/test_other.py")
        self.assertEqual(self.gate.tests_for(self.project, module), [spec])

    def test_the_prefix_match_does_not_leak_to_other_modules_tests(self) -> None:
        module = self.touch("src/pkg/core/llm.py")
        self.touch("src/pkg/other/tests/test_llm_contract.py")
        self.assertEqual(self.gate.tests_for(self.project, module), [])

    def test_a_top_level_tests_folder_and_a_neighbour_still_work(self) -> None:
        module = self.touch("src/pkg/billing.py")
        top = self.touch("tests/test_billing.py")
        near = self.touch("src/pkg/test_billing.py")
        self.assertEqual(self.gate.tests_for(self.project, module), sorted([top, near]))

    def test_an_edited_test_file_is_its_own_test(self) -> None:
        test = self.touch("src/pkg/core/tests/test_models.py")
        self.assertEqual(self.gate.tests_for(self.project, test), [test])


class StopReview(unittest.TestCase):
    """The Stop hook's per-file review state and minimum change size (real git, no stand-in tools)."""

    def setUp(self) -> None:
        self.gate = load_gate()
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name).resolve()
        self.project = root / "project"
        self.project.mkdir()
        env = mock.patch.dict(
            os.environ,
            {
                "CLAUDE_PLUGIN_DATA": str(root / "data"),
                "CLAUDE_PROJECT_DIR": str(self.project),
            },
        )
        env.start()
        self.addCleanup(env.stop)
        for name in (
            "PYTHON_DEV_TOOLKIT_REVIEW_MIN_LINES",
            "PYTHON_DEV_TOOLKIT_MUTMUT",
        ):
            os.environ.pop(name, None)
        git(self.project, "init", "-q", "-b", "main")
        (self.project / "a.py").write_text(lines("a", 10), encoding="utf-8")
        (self.project / "b.py").write_text(lines("b", 10), encoding="utf-8")
        git(self.project, "add", "-A")
        git(self.project, "commit", "-q", "-m", "init")
        self.folder = self.gate.session_dir("s1")

    def edit(self, name: str, text: str) -> Path:
        path = self.project / name
        path.write_text(text, encoding="utf-8")
        self.gate.record_edit(self.folder, path)
        return path

    def stop(self, active: bool = False) -> dict | None:
        payload = {"session_id": "s1", "stop_hook_active": active}
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(self.gate.stop(payload, self.project), 0)
        return json.loads(out.getvalue()) if out.getvalue() else None

    def big(self, name: str, prefix: str = "x") -> Path:
        return self.edit(name, lines(prefix, 6))

    def snapshots(self) -> int:
        folder = self.folder / "reviewed-files"
        return len(list(folder.iterdir())) if folder.is_dir() else 0

    def test_a_small_change_passes_without_a_review(self) -> None:
        self.edit("a.py", lines("a", 10).replace("a1 = 1", "a1 = 100"))
        self.assertIsNone(self.stop())

    def test_a_larger_change_blocks_and_names_the_file(self) -> None:
        self.big("a.py")
        decision = self.stop()
        assert decision is not None
        self.assertEqual(decision["decision"], "block")
        self.assertIn("a.py", decision["reason"])
        self.assertNotIn("b.py", decision["reason"])
        self.assertIn("gate.py", decision["reason"])
        self.assertIn("validate --session s1", decision["reason"])
        # The command names the project, so it works from any working directory.
        self.assertIn(f'--project "{self.project}"', decision["reason"])

    def test_after_a_review_only_the_file_edited_again_is_pending(self) -> None:
        self.big("a.py")
        self.big("b.py")
        first = self.stop()
        assert first is not None
        self.assertIn("a.py", first["reason"])
        self.assertIn("b.py", first["reason"])
        self.assertIsNone(self.stop(active=True))
        self.assertIsNone(self.stop())
        self.big("a.py", prefix="y")
        second = self.stop()
        assert second is not None
        self.assertIn("a.py", second["reason"].split("Not to be reviewed")[0])
        self.assertIn("unchanged since their review: b.py", second["reason"])

    def test_a_file_edited_back_to_its_reviewed_content_is_not_pending(self) -> None:
        self.big("a.py")
        self.assertIsNotNone(self.stop())
        self.assertIsNone(self.stop(active=True))
        self.big("a.py", prefix="y")
        self.big("a.py")
        self.assertIsNone(self.stop())

    def test_a_small_change_stays_pending_and_counts_toward_the_next(self) -> None:
        text = lines("a", 10)
        self.edit("a.py", text.replace("a1 = 1", "a1 = 100"))
        self.assertIsNone(self.stop())
        self.edit(
            "a.py", text.replace("a1 = 1", "a1 = 100").replace("a2 = 2", "a2 = 200")
        )
        self.assertIsNone(self.stop())
        self.assertEqual(self.snapshots(), 0)
        self.edit(
            "a.py",
            text.replace("a1 = 1", "a1 = 100")
            .replace("a2 = 2", "a2 = 200")
            .replace("a3 = 3", "a3 = 300"),
        )
        self.assertIsNotNone(self.stop())

    def test_changes_are_counted_from_the_last_review_not_from_head(self) -> None:
        self.big("a.py")
        self.assertIsNotNone(self.stop())
        self.assertIsNone(self.stop(active=True))
        self.edit("a.py", lines("x", 6) + "extra = 1\n")
        self.assertIsNone(self.stop())

    def test_the_threshold_is_a_setting(self) -> None:
        self.edit("a.py", lines("a", 10).replace("a1 = 1", "a1 = 100"))
        with mock.patch.dict(os.environ, {"PYTHON_DEV_TOOLKIT_REVIEW_MIN_LINES": "0"}):
            self.assertIsNotNone(self.stop())

    def test_an_invalid_threshold_falls_back_to_the_default(self) -> None:
        self.edit("a.py", lines("a", 10).replace("a1 = 1", "a1 = 100"))
        for value in ("abc", "-3", ""):
            with mock.patch.dict(
                os.environ, {"PYTHON_DEV_TOOLKIT_REVIEW_MIN_LINES": value}
            ):
                self.assertEqual(self.gate.min_review_lines(self.project), 5)
                self.assertIsNone(self.stop())

    def test_the_threshold_can_come_from_the_repos_settings_file(self) -> None:
        settings = self.project / ".claude"
        settings.mkdir()
        (settings / "settings.json").write_text(
            json.dumps({"env": {"PYTHON_DEV_TOOLKIT_REVIEW_MIN_LINES": "0"}}),
            encoding="utf-8",
        )
        self.assertEqual(self.gate.min_review_lines(self.project), 0)

    def test_a_new_file_counts_all_its_lines(self) -> None:
        self.edit("new_small.py", lines("n", 3))
        self.assertIsNone(self.stop())
        self.edit("new_big.py", lines("n", 6))
        decision = self.stop()
        assert decision is not None
        self.assertIn("new_big.py", decision["reason"])

    def test_a_deleted_file_counts_its_removed_lines(self) -> None:
        path = self.edit("a.py", lines("a", 10) + "x = 1\n")
        path.unlink()
        self.assertIsNotNone(self.stop())

    def test_outside_git_every_line_counts(self) -> None:
        plain = Path(self.tmp.name).resolve() / "plain"
        plain.mkdir()
        path = plain / "m.py"
        path.write_text(lines("m", 6), encoding="utf-8")
        self.gate.record_edit(self.folder, path)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.gate.stop({"session_id": "s1"}, plain)
        self.assertEqual(json.loads(out.getvalue())["decision"], "block")

    def test_accepting_a_review_stores_exactly_the_pending_files(self) -> None:
        self.big("a.py")
        self.big("b.py")
        self.assertIsNotNone(self.stop())
        self.assertIsNone(self.stop(active=True))
        self.assertEqual(self.snapshots(), 2)
        self.assertIsNone(self.stop())

    def test_changed_line_count_counts_additions_and_removals(self) -> None:
        self.assertEqual(self.gate.changed_line_count("a\nb\n", "a\nc\n"), 2)
        self.assertEqual(self.gate.changed_line_count("", "a\nb\n"), 2)
        self.assertEqual(self.gate.changed_line_count("a\n", "a\n"), 0)
        self.assertEqual(self.gate.changed_line_count("--- x\n", "+++ y\n"), 2)


class RunStep(unittest.TestCase):
    """A step is `passed` only when it ran and exited cleanly."""

    def setUp(self) -> None:
        self.gate = load_gate()
        self.cwd = Path.cwd()

    def step(self, code: str, **kwargs):
        return self.gate.run_step("x", [sys.executable, "-c", code], self.cwd, **kwargs)

    def test_exit_zero_passes(self) -> None:
        self.assertEqual(self.step("print('ok')").status, "passed")

    def test_a_non_zero_exit_fails_and_keeps_the_output(self) -> None:
        step = self.step("print('boom'); raise SystemExit(3)")
        self.assertEqual(step.status, "failed")
        self.assertIn("boom", step.detail)

    def test_a_timeout_is_not_run_never_passed(self) -> None:
        step = self.step("import time; time.sleep(5)", timeout=0.2)
        self.assertEqual(step.status, "not run: timed out after 0.2s")

    def test_a_missing_program_is_not_run(self) -> None:
        step = self.gate.run_step("x", ["no-such-program-xyz"], self.cwd)
        self.assertTrue(step.status.startswith("not run"))

    def test_the_no_tests_exit_code_is_not_run(self) -> None:
        step = self.step("raise SystemExit(5)", no_tests_code=5)
        self.assertEqual(step.status, "not run: no tests collected")

    def test_pytest_missing_is_not_run(self) -> None:
        step = self.step("import sys; print('No module named pytest'); sys.exit(1)")
        self.assertTrue(step.status.startswith("not run"))


class Dependencies(unittest.TestCase):
    def setUp(self) -> None:
        self.gate = load_gate()
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.project = Path(self.tmp.name).resolve()

    def write(self, text: str) -> None:
        (self.project / "pyproject.toml").write_text(text, encoding="utf-8")

    def commit(self) -> None:
        git(self.project, "init", "-q", "-b", "main")
        git(self.project, "add", "-A")
        git(self.project, "commit", "-q", "-m", "init")

    def test_names_come_from_every_group_and_are_normalized(self) -> None:
        names = self.gate.dependency_names(
            {
                "project": {
                    "dependencies": ["Foo_Bar>=1", "baz[extra]; python_version<'3.13'"],
                    "optional-dependencies": {"x": ["Qux.Thing"]},
                },
                "dependency-groups": {"dev": ["pytest", {"include-group": "x"}]},
            }
        )
        self.assertEqual(names, {"foo-bar", "baz", "qux-thing", "pytest"})

    def test_only_added_dependencies_are_looked_up(self) -> None:
        self.write('[project]\nname = "p"\ndependencies = ["requests>=2", "My_Pkg"]\n')
        self.commit()
        self.write(
            '[project]\nname = "p"\ndependencies = ["my-pkg", "New.Pkg[x]>=1"]\n'
            '[dependency-groups]\ndev = ["pytest"]\n'
        )
        asked: list[str] = []

        def fetch(name: str) -> dict | None:
            asked.append(name)
            return {
                "info": {"version": "1.2"},
                "releases": {"1.2": [{"upload_time_iso_8601": "2025-01-02T00:00:00Z"}]},
            }

        step = self.gate.dependencies_step(self.project, fetch)
        self.assertEqual(asked, ["new-pkg", "pytest"])
        self.assertEqual(step.status, "passed")
        self.assertIn(
            "new-pkg: found, latest 1.2, 1 releases, first upload 2025-01-02",
            step.detail,
        )

    def test_a_package_that_does_not_exist_fails(self) -> None:
        self.write('[project]\nname = "p"\ndependencies = []\n')
        self.commit()
        self.write('[project]\nname = "p"\ndependencies = ["invented-lib"]\n')
        step = self.gate.dependencies_step(self.project, lambda name: None)
        self.assertEqual(step.status, "failed")
        self.assertIn("invented-lib: NOT FOUND", step.detail)

    def test_no_network_is_not_run(self) -> None:
        self.write('[project]\nname = "p"\ndependencies = []\n')
        self.commit()
        self.write('[project]\nname = "p"\ndependencies = ["httpx2"]\n')

        def offline(name: str) -> dict | None:
            raise OSError("offline")

        step = self.gate.dependencies_step(self.project, offline)
        self.assertEqual(step.status, "not run: no network (could not look up httpx2)")

    def test_no_new_dependencies_passes_without_a_lookup(self) -> None:
        self.write('[project]\nname = "p"\ndependencies = ["requests"]\n')
        self.commit()

        def never(name: str) -> dict | None:
            raise AssertionError("no lookup expected")

        self.assertEqual(
            self.gate.dependencies_step(self.project, never).status, "passed"
        )

    def test_no_pyproject_is_not_run(self) -> None:
        step = self.gate.dependencies_step(self.project)
        self.assertTrue(step.status.startswith("not run"))


class ValidateReport(unittest.TestCase):
    """`gate.py validate`: the diff baseline, the whole-suite rule and the command line."""

    def setUp(self) -> None:
        self.gate = load_gate()
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name).resolve()
        self.project = self.root / "project"
        self.project.mkdir()
        self.bin = self.root / "bin"
        self.bin.mkdir()
        (self.project / "mod.py").write_text("x = 1\ny = 2\n", encoding="utf-8")
        (self.project / "test_mod.py").write_text(
            "def test_x():\n    pass\n", encoding="utf-8"
        )
        git(self.project, "init", "-q", "-b", "main")
        git(self.project, "add", "-A")
        git(self.project, "commit", "-q", "-m", "init")
        (self.project / "mod.py").write_text("x = 1\ny = 3\n", encoding="utf-8")

    def by_name(self, steps) -> dict:
        return {step.name: step for step in steps}

    def test_the_diff_is_against_head_without_a_session(self) -> None:
        step = self.gate.diff_step(self.project, None, [self.project / "mod.py"], None)
        self.assertIn("-y = 2", step.detail)
        self.assertIn("+y = 3", step.detail)
        self.assertIn("a/mod.py", step.detail)

    def test_the_diff_is_against_the_last_review_with_a_session(self) -> None:
        folder = self.gate.session_dir("v1")
        self.gate.write_snapshot(folder, self.project / "mod.py")
        (self.project / "mod.py").write_text("x = 1\ny = 3\nz = 4\n", encoding="utf-8")
        step = self.gate.diff_step(
            self.project, folder, [self.project / "mod.py"], None
        )
        self.assertIn("+z = 4", step.detail)
        self.assertNotIn("+y = 3", step.detail)

    def test_a_long_diff_is_truncated(self) -> None:
        (self.project / "mod.py").write_text(lines("v", 5000), encoding="utf-8")
        step = self.gate.diff_step(self.project, None, [self.project / "mod.py"], None)
        self.assertIn("truncated", step.detail)

    @unittest.skipIf(os.name == "nt", "stand-in tools are POSIX shell scripts")
    def test_missing_tools_are_not_run_and_never_passed(self) -> None:
        with mock.patch.dict(os.environ, {"PATH": str(self.bin)}):
            steps = self.by_name(
                self.gate.validate_steps(self.project, None, [self.project / "mod.py"])
            )
        for name in (
            "module tests",
            "ruff check",
            "ruff format",
            "ty check",
            "whole suite",
        ):
            self.assertTrue(steps[name].status.startswith("not run"), name)

    @unittest.skipIf(os.name == "nt", "stand-in tools are POSIX shell scripts")
    def test_the_whole_suite_runs_only_after_the_module_tests_pass(self) -> None:
        fake_tool(self.bin, "ruff", "all good", 0)
        fake_tool(self.bin, "ty", "types bad", 1)
        fake_tool(self.bin, "python3", "FAILED test_mod.py::test_x", 1)
        with mock.patch.dict(os.environ, {"PATH": str(self.bin)}):
            steps = self.by_name(
                self.gate.validate_steps(self.project, None, [self.project / "mod.py"])
            )
        self.assertEqual(steps["ruff check"].status, "passed")
        self.assertEqual(steps["ty check"].status, "failed")
        self.assertIn("types bad", steps["ty check"].detail)
        self.assertEqual(steps["module tests"].status, "failed")
        self.assertIn("FAILED test_mod.py", steps["module tests"].detail)
        self.assertEqual(
            steps["whole suite"].status, "not run: module tests did not pass (failed)"
        )

    @unittest.skipIf(os.name == "nt", "stand-in tools are POSIX shell scripts")
    def test_the_whole_suite_runs_when_the_module_tests_pass(self) -> None:
        fake_tool(self.bin, "python3", "1 passed", 0)
        with mock.patch.dict(os.environ, {"PATH": str(self.bin)}):
            steps = self.by_name(
                self.gate.validate_steps(self.project, None, [self.project / "mod.py"])
            )
        self.assertEqual(steps["module tests"].status, "passed")
        self.assertEqual(steps["whole suite"].status, "passed")

    @unittest.skipIf(os.name == "nt", "stand-in tools are POSIX shell scripts")
    def test_a_whole_suite_over_the_time_limit_is_reported_not_passed(self) -> None:
        script = self.bin / "python3"
        script.write_text(
            '#!/bin/sh\ncase "$*" in *test_mod.py*) exit 0;; esac\nsleep 3\n',
            encoding="utf-8",
        )
        script.chmod(0o755)
        with mock.patch.dict(
            os.environ, {"PATH": f"{self.bin}{os.pathsep}/usr/bin:/bin"}
        ):
            steps = self.by_name(
                self.gate.validate_steps(
                    self.project, None, [self.project / "mod.py"], timeout=0.5
                )
            )
        self.assertEqual(steps["whole suite"].status, "not run: took over 0.5s")

    def test_the_command_runs_with_hooks_off_and_reads_no_stdin(self) -> None:
        done = subprocess.run(
            [
                sys.executable,
                str(GATE),
                "validate",
                "--project",
                str(self.project),
                "--",
                "mod.py",
            ],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            env={**os.environ, "PYTHON_DEV_TOOLKIT_HOOKS": "off"},
            check=False,
            timeout=120,
        )
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertTrue(done.stdout.startswith("gate validate report v1\n"))
        for section in (
            "## diff",
            "## module tests",
            "## new dependencies",
            "## whole suite",
        ):
            self.assertIn(section, done.stdout)
        self.assertIn("+y = 3", done.stdout)

    def test_with_no_files_it_uses_the_changed_python_files(self) -> None:
        done = subprocess.run(
            [sys.executable, str(GATE), "validate", "--project", str(self.project)],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            check=False,
            timeout=120,
        )
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn("files: mod.py\n", done.stdout)

    def test_bad_arguments_exit_with_2(self) -> None:
        done = subprocess.run(
            [sys.executable, str(GATE), "validate", "--no-such-option"],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(done.returncode, 2)


if __name__ == "__main__":
    unittest.main()
