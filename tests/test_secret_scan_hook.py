"""Tests for `gate.py secret-scan`, the PreToolUse hook that runs gitleaks before Claude's commits.

Standard library only, like the hook. A stand-in gitleaks records how it was called and writes the
report the test asks for, so these run without gitleaks; tests/test_gitleaks_config.py runs the real
one. Run with:

    python3 -m unittest discover -s tests -v
"""

from __future__ import annotations

import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
GATE = ROOT / "hooks" / "gate.py"
TEMPLATE = ROOT / "skills" / "ci-checks" / "templates" / "gitleaks.toml"


def load_gate():
    spec = importlib.util.spec_from_file_location("gate", GATE)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def git(cwd: Path, *args: str) -> None:
    subprocess.run(
        ["git", "-c", "user.name=t", "-c", "user.email=t@example.com", *args],
        cwd=cwd,
        check=True,
        capture_output=True,
    )


# Writes the report the test put in STUB_REPORT (or none) to --report-path, appends its arguments to
# STUB_CALLS, and exits with STUB_EXIT.
STUB = textwrap.dedent(
    """\
    import json, os, sys
    args = sys.argv[1:]
    with open(os.environ["STUB_CALLS"], "a", encoding="utf-8") as calls:
        calls.write(json.dumps(args) + "\\n")
    report = args[args.index("--report-path") + 1]
    with open(report, "w", encoding="utf-8") as out:
        out.write(os.environ.get("STUB_REPORT", "[]"))
    sys.exit(int(os.environ.get("STUB_EXIT", "0")))
    """
)


class CommitDetection(unittest.TestCase):
    """Which Bash commands count as a commit, and in which repository."""

    def setUp(self) -> None:
        self.gate = load_gate()

    def test_commit_commands_match(self) -> None:
        for command in (
            "git commit -m 'x'",
            "git commit -am x",
            "git add -A && git commit -m x",
            "cd sub; git commit",
            "git -C some/dir commit -m x",
            "git -c commit.gpgsign=false commit -m x",
            "git --no-pager commit --amend --no-edit",
            "(git commit -m x)",
        ):
            self.assertTrue(self.gate.GIT_COMMIT.search(command), command)

    def test_other_commands_do_not(self) -> None:
        for command in (
            "git status",
            "git log --grep=commit",
            "git commit-tree HEAD^{tree}",
            "legit commit",
            "echo commit",
            "git show HEAD",
        ):
            self.assertFalse(self.gate.GIT_COMMIT.search(command), command)

    def test_git_add_is_spotted_for_new_files(self) -> None:
        self.assertTrue(self.gate.GIT_ADD.search("git add . && git commit -m x"))
        self.assertFalse(self.gate.GIT_ADD.search("git commit -m 'add tests'"))

    def test_minus_c_names_the_repository(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "repo"
            repo.mkdir()
            git(repo, "init", "-q")
            found = self.gate.commit_repo("git -C repo commit -m x", Path(tmp))
            self.assertEqual(found, repo.resolve())
            self.assertIsNone(self.gate.commit_repo("git commit -m x", Path(tmp)))
            self.assertIsNone(self.gate.commit_repo("git status", repo))


@unittest.skipIf(os.name == "nt", "the stand-in gitleaks is a POSIX script")
class SecretScanHook(unittest.TestCase):
    """`gate.py secret-scan` run as Claude Code runs it, with a stand-in gitleaks."""

    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.repo = self.tmp / "repo"
        self.bin = self.tmp / "bin"
        self.repo.mkdir()
        self.bin.mkdir()
        git(self.repo, "init", "-q")
        git(self.repo, "commit", "-q", "--allow-empty", "-m", "init")
        self.calls = self.tmp / "calls.jsonl"
        stub = self.bin / "gitleaks"
        stub.write_text(f"#!{sys.executable}\n{STUB}", encoding="utf-8")
        stub.chmod(0o755)
        git_path = shutil.which("git")
        assert git_path is not None
        os.symlink(git_path, self.bin / "git")
        self.env = {
            "PATH": str(self.bin),
            "HOME": str(self.tmp),
            "CLAUDE_PROJECT_DIR": str(self.repo),
            "CLAUDE_PLUGIN_DATA": str(self.tmp / "data"),
            "STUB_CALLS": str(self.calls),
        }

    def hook(self, command: str, **env: str) -> dict | None:
        payload = {
            "session_id": "s1",
            "hook_event_name": "PreToolUse",
            "tool_name": "Bash",
            "cwd": str(self.repo),
            "tool_input": {"command": command},
        }
        done = subprocess.run(
            [sys.executable, str(GATE), "secret-scan"],
            input=json.dumps(payload),
            capture_output=True,
            text=True,
            env={**self.env, **env},
            check=False,
            timeout=60,
        )
        self.assertEqual(done.returncode, 0, done.stderr)
        return json.loads(done.stdout) if done.stdout.strip() else None

    def decision(self, out: dict | None) -> tuple[str, str] | None:
        if out is None:
            return None
        spec = out["hookSpecificOutput"]
        return spec["permissionDecision"], spec["permissionDecisionReason"]

    def stub_calls(self) -> list[list[str]]:
        if not self.calls.exists():
            return []
        return [json.loads(line) for line in self.calls.read_text().splitlines()]

    def leak_report(self) -> str:
        return json.dumps(
            [
                {
                    "File": "app/config.py",
                    "StartLine": 3,
                    "RuleID": "github-pat",
                    "Secret": "REDACTED",
                }
            ]
        )

    def test_a_clean_commit_goes_ahead_with_no_decision(self) -> None:
        self.assertIsNone(self.hook("git commit -m x"))
        scans = [call[:3] for call in self.stub_calls()]
        self.assertIn(["git", "--pre-commit", "--staged"], scans)
        self.assertIn(["git", "--pre-commit", str(self.repo.resolve())], scans)

    def test_a_leak_denies_the_commit_and_names_the_file(self) -> None:
        decision = self.decision(
            self.hook("git commit -m x", STUB_EXIT="99", STUB_REPORT=self.leak_report())
        )
        assert decision is not None
        self.assertEqual(decision[0], "deny")
        self.assertIn("app/config.py:3 (github-pat)", decision[1])
        self.assertIn("FAKEFAKEFAKE", decision[1])

    def test_every_scan_redacts_and_uses_the_template_config(self) -> None:
        self.hook("git commit -m x")
        for call in self.stub_calls():
            self.assertIn("--redact", call)
            self.assertIn("--ignore-gitleaks-allow", call)
            self.assertEqual(call[call.index("--config") + 1], str(TEMPLATE))

    def test_the_repos_own_config_wins(self) -> None:
        own = self.repo / ".gitleaks.toml"
        own.write_text("[extend]\nuseDefault = true\n", encoding="utf-8")
        self.hook("git commit -m x")
        for call in self.stub_calls():
            self.assertEqual(call[call.index("--config") + 1], str(own.resolve()))

    def test_new_files_are_scanned_only_when_the_command_adds_them(self) -> None:
        (self.repo / "new.py").write_text("x = 1\n", encoding="utf-8")
        self.hook("git commit -m x")
        self.assertFalse(any(call[0] == "dir" for call in self.stub_calls()))
        self.hook("git add -A && git commit -m x")
        self.assertTrue(any(call[0] == "dir" for call in self.stub_calls()))

    def test_other_commands_never_run_gitleaks(self) -> None:
        self.assertIsNone(self.hook("git status && git log --oneline"))
        self.assertEqual(self.stub_calls(), [])

    def test_without_gitleaks_it_asks_before_the_commit(self) -> None:
        (self.bin / "gitleaks").unlink()
        decision = self.decision(self.hook("git commit -m x"))
        assert decision is not None
        self.assertEqual(decision[0], "ask")
        self.assertIn("gitleaks isn't installed", decision[1])

    def test_a_gitleaks_error_asks_rather_than_passing(self) -> None:
        decision = self.decision(self.hook("git commit -m x", STUB_EXIT="2"))
        assert decision is not None
        self.assertEqual(decision[0], "ask")

    def test_the_skip_switch_turns_it_off(self) -> None:
        self.assertIsNone(
            self.hook(
                "git commit -m x",
                PYTHON_DEV_TOOLKIT_SKIPS_SECRET_SCAN="true",
                STUB_EXIT="99",
                STUB_REPORT=self.leak_report(),
            )
        )
        self.assertEqual(self.stub_calls(), [])

    def test_the_skip_switch_is_read_from_claude_settings(self) -> None:
        settings = self.repo / ".claude" / "settings.json"
        settings.parent.mkdir()
        settings.write_text(
            json.dumps({"env": {"PYTHON_DEV_TOOLKIT_SKIPS_SECRET_SCAN": "true"}}),
            encoding="utf-8",
        )
        self.assertIsNone(self.hook("git commit -m x"))
        self.assertEqual(self.stub_calls(), [])

    def test_turning_the_other_hooks_off_keeps_the_scan(self) -> None:
        decision = self.decision(
            self.hook(
                "git commit -m x",
                PYTHON_DEV_TOOLKIT_HOOKS_IS_ON="false",
                STUB_EXIT="99",
                STUB_REPORT=self.leak_report(),
            )
        )
        assert decision is not None
        self.assertEqual(decision[0], "deny")

    def test_only_bash_pre_tool_use_counts(self) -> None:
        payload = {
            "hook_event_name": "PreToolUse",
            "tool_name": "Write",
            "cwd": str(self.repo),
            "tool_input": {"command": "git commit -m x"},
        }
        done = subprocess.run(
            [sys.executable, str(GATE), "secret-scan"],
            input=json.dumps(payload),
            capture_output=True,
            text=True,
            env=self.env,
            check=False,
            timeout=60,
        )
        self.assertEqual(done.stdout.strip(), "")
        self.assertEqual(self.stub_calls(), [])


class SecretScanFiles(unittest.TestCase):
    """hooks.json registers the scan, and this repo's config is the template's."""

    def test_hooks_json_runs_the_scan_before_bash(self) -> None:
        hooks = json.loads((ROOT / "hooks" / "hooks.json").read_text("utf-8"))["hooks"]
        entries = [
            e
            for e in hooks["PreToolUse"]
            if any("secret-scan" in h.get("args", []) for h in e["hooks"])
        ]
        self.assertEqual(len(entries), 1)
        self.assertEqual(entries[0]["matcher"], "^Bash$")

    def test_this_repos_config_is_the_template(self) -> None:
        self.assertEqual(
            (ROOT / ".gitleaks.toml").read_text("utf-8"), TEMPLATE.read_text("utf-8")
        )

    def test_the_allowlists_match_secret_values_only(self) -> None:
        """The fake marker, and Claude Code beta names for generic-api-key only; no path or file."""
        import tomllib

        config = tomllib.loads(TEMPLATE.read_text("utf-8"))
        self.assertTrue(config["extend"]["useDefault"])
        self.assertEqual(
            config["allowlists"],
            [
                {
                    "description": "Fake test secrets: the secret value contains FAKEFAKEFAKE",
                    "regexTarget": "secret",
                    "regexes": ["FAKEFAKEFAKE"],
                },
                {
                    "description": "Claude Code anthropic-beta feature names (lowercase-words-YYYY-MM-DD)",
                    "targetRules": ["generic-api-key"],
                    "regexTarget": "secret",
                    "regexes": [r"^[a-z]+(?:-[a-z]+)*-20\d{2}-\d{2}-\d{2}$"],
                },
            ],
        )
        for rule in config["rules"]:
            for allow in rule.get("allowlists", []):
                self.assertNotIn("paths", allow, rule["id"])


if __name__ == "__main__":
    unittest.main()
