"""Tests for the architecture-reference skill's builder template, standard library only.

The template is copied into a temporary repository for each test and run as a project would run it,
as `python3 docs/build_architecture.py`, so the tests cover the copy a project gets.
"""

from __future__ import annotations

import shutil
import subprocess
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path

TEMPLATE = (
    Path(__file__).resolve().parents[1]
    / "skills"
    / "architecture-reference"
    / "templates"
    / "build_architecture.py"
)

CODE = """\
def load():
    return 1


def save():
    return load()
"""

GOOD = """\
# Example architecture reference

## Contents

1. [The big picture](#1-the-big-picture)
2. [`app.py`: loading and saving](#2-apppy-loading-and-saving)

## 1. The big picture

Loading starts at {{src/app.py|def load(}}; the file is {{src/app.py}}.

```mermaid
flowchart LR
    %% ## not a heading inside a fence
    A --> B
```

## 2. `app.py`: loading and saving

`save` calls `load` at {{src/app.py|return load()}}.
"""


class BuilderTest(unittest.TestCase):
    def setUp(self) -> None:
        self.repo = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.repo)
        (self.repo / ".git").mkdir()
        (self.repo / "src").mkdir()
        (self.repo / "src" / "app.py").write_text(CODE, encoding="utf-8")
        (self.repo / "docs").mkdir()
        shutil.copy(TEMPLATE, self.repo / "docs" / "build_architecture.py")

    def write_source(self, text: str, name: str = "ARCHITECTURE.src.md") -> None:
        (self.repo / "docs" / name).write_text(text, encoding="utf-8")

    def run_builder(self, *args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, "-I", "docs/build_architecture.py", *args],
            cwd=self.repo,
            capture_output=True,
            text=True,
            check=False,
        )

    def output(self) -> str:
        return (self.repo / "docs" / "ARCHITECTURE.md").read_text(encoding="utf-8")

    def test_references_become_relative_path_line_links(self) -> None:
        self.write_source(GOOD)
        result = self.run_builder()
        self.assertEqual(result.returncode, 0, result.stderr)
        out = self.output()
        self.assertIn("[`src/app.py::1`](../src/app.py#L1)", out)
        self.assertIn("[`src/app.py::6`](../src/app.py#L6)", out)
        self.assertIn("[`src/app.py`](../src/app.py)", out)
        self.assertTrue(out.startswith("<!-- Generated from ARCHITECTURE.src.md"))

    def test_links_follow_the_code_when_it_moves(self) -> None:
        self.write_source(GOOD)
        self.run_builder()
        (self.repo / "src" / "app.py").write_text(
            "import os\n\n" + CODE, encoding="utf-8"
        )
        stale = self.run_builder("--check")
        self.assertEqual(stale.returncode, 1)
        self.assertIn("is stale", stale.stderr)
        self.run_builder()
        self.assertIn("[`src/app.py::3`](../src/app.py#L3)", self.output())
        self.assertEqual(self.run_builder("--check").returncode, 0)

    def test_an_escaped_reference_is_left_as_written(self) -> None:
        self.write_source(GOOD + "\nWrite `\\{{path|needle}}` in the source.\n")
        self.assertEqual(self.run_builder().returncode, 0)
        self.assertIn("Write `{{path|needle}}` in the source.", self.output())

    def test_check_writes_nothing(self) -> None:
        self.write_source(GOOD)
        result = self.run_builder("--check")
        self.assertEqual(result.returncode, 1)
        self.assertFalse((self.repo / "docs" / "ARCHITECTURE.md").exists())

    def test_broken_references_are_named(self) -> None:
        self.write_source(
            GOOD
            + "\n{{src/gone.py|x}} {{src/app.py|def nothing(}} {{src/app.py|return}} "
            + "{{src/app.py|return|3}}\n"
        )
        result = self.run_builder()
        self.assertEqual(result.returncode, 1)
        self.assertIn("missing file: src/gone.py", result.stderr)
        self.assertIn("not found: src/app.py | 'def nothing('", result.stderr)
        self.assertIn("ambiguous, lines [2, 6]", result.stderr)
        self.assertIn("occurrence 3 of 2", result.stderr)
        self.assertFalse((self.repo / "docs" / "ARCHITECTURE.md").exists())

    def test_the_nth_occurrence_can_be_chosen(self) -> None:
        self.write_source(GOOD + "\nSecond return: {{src/app.py|return|2}}.\n")
        self.assertEqual(self.run_builder().returncode, 0)
        self.assertIn(
            "Second return: [`src/app.py::6`](../src/app.py#L6).", self.output()
        )

    def test_a_contents_link_to_no_heading_fails(self) -> None:
        self.write_source(GOOD.replace("#1-the-big-picture", "#1-big-picture"))
        result = self.run_builder()
        self.assertEqual(result.returncode, 1)
        self.assertIn("link to a missing heading: #1-big-picture", result.stderr)

    def test_a_section_missing_from_the_contents_fails(self) -> None:
        self.write_source(GOOD + "\n## 3. Sharp edges\n\nNone yet.\n")
        result = self.run_builder()
        self.assertEqual(result.returncode, 1)
        self.assertIn(
            "section not linked from the contents: '3. Sharp edges'", result.stderr
        )

    def test_repeated_headings_get_github_suffixes(self) -> None:
        text = textwrap.dedent(
            """\
            # Doc

            ## Contents

            - [Notes](#notes)
            - [Notes again](#notes-1)

            ## Notes

            ## Notes
            """
        )
        self.write_source(text)
        result = self.run_builder()
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_every_source_next_to_the_script_is_built(self) -> None:
        self.write_source(GOOD)
        self.write_source(
            GOOD.replace("Example", "Second"), name="ARCHITECTURE-api.src.md"
        )
        result = self.run_builder()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue((self.repo / "docs" / "ARCHITECTURE-api.md").is_file())
        self.assertIn("Wrote docs/ARCHITECTURE-api.md", result.stdout)

    def test_no_sources_is_an_error(self) -> None:
        result = self.run_builder()
        self.assertEqual(result.returncode, 1)
        self.assertIn("No *.src.md files", result.stderr)


class RepoBuilder(unittest.TestCase):
    """This repository's own docs/build_architecture.py is a copy of the template, kept identical."""

    def test_the_repo_builder_is_the_template(self) -> None:
        repo_builder = TEMPLATE.parents[3] / "docs" / "build_architecture.py"
        self.assertEqual(
            repo_builder.read_bytes(),
            TEMPLATE.read_bytes(),
            "docs/build_architecture.py differs from the architecture-reference template: "
            "copy the template over it, or make the change in the template too",
        )


if __name__ == "__main__":
    unittest.main()
