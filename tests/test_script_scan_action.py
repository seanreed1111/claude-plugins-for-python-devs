"""Checks for actions/script-scan/action.yml, standard library only like the scanner it runs.

python3 -m unittest discover -s tests -v
"""

from __future__ import annotations

import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ACTION = ROOT / "actions" / "script-scan" / "action.yml"


def run_blocks(text: str) -> list[str]:
    """The body of every `run: |` block, by indentation."""
    blocks = []
    lines = text.splitlines()
    for i, line in enumerate(lines):
        match = re.match(r"^(\s*)run: (\|)?(.*)$", line)
        if not match:
            continue
        if not match.group(2):
            blocks.append(match.group(3))
            continue
        indent = len(match.group(1))
        body = []
        for following in lines[i + 1 :]:
            if following.strip() and len(following) - len(following.lstrip()) <= indent:
                break
            body.append(following)
        blocks.append("\n".join(body))
    return blocks


class ScriptScanAction(unittest.TestCase):
    def setUp(self) -> None:
        self.text = ACTION.read_text(encoding="utf-8")

    def test_inputs_reach_scripts_only_through_env(self) -> None:
        blocks = run_blocks(self.text)
        self.assertGreaterEqual(len(blocks), 4)
        for block in blocks:
            self.assertNotIn("${{", block)

    def test_shellcheck_archive_has_a_sha256(self) -> None:
        match = re.search(r"SHELLCHECK_SHA256: (\S+)", self.text)
        self.assertIsNotNone(match)
        self.assertRegex(match.group(1), r"^[0-9a-f]{64}$")
        self.assertIn("sha256sum -c", self.text)
        self.assertIn("releases/download/v0.12.0/", self.text)

    def test_linters_are_pinned_and_warn_only(self) -> None:
        self.assertIn("-Version 1.25.0", self.text)
        self.assertNotIn("::error", self.text)
        # Runners start bash with -e, so a linter's own exit 1 would fail the step.
        shellcheck = next(
            b for b in run_blocks(self.text) if "--severity=warning --format=gcc" in b
        )
        self.assertIn("set +e", shellcheck)

    def test_every_action_is_pinned_by_commit(self) -> None:
        uses = re.findall(r"^\s+(?:- )?uses: (\S+)", self.text, re.MULTILINE)
        self.assertTrue(uses)
        for ref in uses:
            self.assertRegex(ref, r"@[0-9a-f]{40}$")

    def test_the_scanner_path_resolves_from_the_action(self) -> None:
        self.assertIn("${{ github.action_path }}/../../hooks/script_scan.py", self.text)
        self.assertTrue(
            (ACTION.parent / ".." / ".." / "hooks" / "script_scan.py").is_file()
        )

    def test_this_repo_runs_the_action(self) -> None:
        workflow = (ROOT / ".github" / "workflows" / "checks.yml").read_text(
            encoding="utf-8"
        )
        self.assertIn("uses: $/actions/script-scan", workflow)
        self.assertIn("exclude: tests/fixtures/scripts/dangerous/*", workflow)


if __name__ == "__main__":
    unittest.main()
