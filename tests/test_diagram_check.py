"""Tests for hooks/diagram_check.py, the Mermaid readability checker. Standard library only:

    python3 -m unittest discover -s tests -v

The bad fixtures in tests/fixtures/diagrams/bad/ break one rule each; the first line names it
(`<!-- expect: DG004 -->`). The good fixtures, and the architecture-diagrams skill's recipes and
template, must raise nothing. Render tests run only when the `mermaid` CLI (npm package `mermaid`
13.0.0 or later) is on PATH.
"""

from __future__ import annotations

import contextlib
import importlib.util
import io
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CHECKER = ROOT / "hooks" / "diagram_check.py"
FIXTURES = Path(__file__).resolve().parent / "fixtures" / "diagrams"
SKILL = ROOT / "skills" / "architecture-diagrams"


def load_checker():
    spec = importlib.util.spec_from_file_location("diagram_check", CHECKER)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["diagram_check"] = module
    spec.loader.exec_module(module)
    return module


check = load_checker()
MERMAID = shutil.which("mermaid")


def active(findings):
    return [f for f in findings if not f.suppressed]


def rules(findings) -> list[str]:
    return sorted(f.rule for f in active(findings))


def run(*args: str) -> tuple[int, str, str]:
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = check.main(list(args))
    return code, out.getvalue(), err.getvalue()


def md(body: str, after: str = "\nWhat to notice.\n") -> str:
    return f"```mermaid\n{body}\n```\n{after}"


TITLE = "    accTitle: A title\n    accDescr: A description.\n"


class BadFixtures(unittest.TestCase):
    def test_each_bad_fixture_raises_only_its_own_rule(self) -> None:
        paths = sorted((FIXTURES / "bad").glob("*.md"))
        self.assertEqual(len(paths), 13)
        for path in paths:
            first = path.read_text(encoding="utf-8").splitlines()[0]
            self.assertTrue(first.startswith("<!-- expect: "), path)
            expected = first.removeprefix("<!-- expect: ").removesuffix(" -->").strip()
            with self.subTest(fixture=path.name):
                self.assertEqual(rules(check.check_file(path)), [expected])

    def test_every_rule_has_a_bad_fixture(self) -> None:
        static = {rule for rule in check.RULES if not rule.startswith("DG1")}
        names = {path.stem for path in (FIXTURES / "bad").glob("*.md")}
        self.assertEqual(names, static)


class GoodFiles(unittest.TestCase):
    def test_good_fixtures_pass(self) -> None:
        for path in sorted((FIXTURES / "good").iterdir()):
            with self.subTest(fixture=path.name):
                self.assertEqual(rules(check.check_file(path)), [])

    def test_the_skill_recipes_and_template_pass(self) -> None:
        for path in (
            SKILL / "references" / "mermaid-recipes.md",
            SKILL / "templates" / "diagram-set.md",
        ):
            with self.subTest(file=path.name):
                text = path.read_text(encoding="utf-8")
                self.assertTrue(check.has_mermaid(text))
                self.assertEqual(rules(check.check_file(path)), [])


class Parsing(unittest.TestCase):
    def test_graph_counts_as_flowchart(self) -> None:
        text = md("graph TD\n" + TITLE + '    q{"Ready?"} --> done["Done"]')
        self.assertEqual(rules(check.check_text(text, "x.md")), ["DG004"])

    def test_a_mermaid_fence_inside_a_line_is_not_a_block(self) -> None:
        text = "Render each ```mermaid block with the CLI.\n"
        self.assertEqual(check.find_blocks(text), [])
        self.assertFalse(check.has_mermaid(text))

    def test_tilde_fences_and_longer_fences_are_blocks(self) -> None:
        text = "~~~~mermaid\nflowchart TB\n" + TITLE + "~~~~\n\nProse.\n"
        blocks = check.find_blocks(text)
        self.assertEqual(len(blocks), 1)
        self.assertEqual(blocks[0].fence_line, 1)
        self.assertEqual(rules(check.check_text(text, "x.md")), [])

    def test_src_references_become_paths(self) -> None:
        self.assertEqual(
            check.strip_src_references("{{hooks/gate.py|def main(}} and {{README.md}}"),
            "hooks/gate.py and README.md",
        )
        self.assertEqual(
            check.strip_src_references(r"\{{kept|as is}}"), r"\{{kept|as is}}"
        )

    def test_ampersand_and_chains_count_every_edge(self) -> None:
        block = check.find_blocks(
            md("flowchart TB\n" + TITLE + "    a & b --> c --> d")
        )[0]
        chart = check.parse_flowchart(block)
        self.assertEqual(sorted(chart.nodes), ["a", "b", "c", "d"])
        self.assertEqual(
            [(s, t) for s, t, *_ in chart.edges], [("a", "c"), ("b", "c"), ("c", "d")]
        )

    def test_inline_text_labels_count_as_labels(self) -> None:
        body = (
            "flowchart TB\n" + TITLE + '    subgraph s["System: X"]\n'
            '        a["A<br/>[Container: Python]"]\n        b["B<br/>[Container: Python]"]\n'
            '        c["C<br/>[Container: Python]"]\n        d["D<br/>[Container: Python]"]\n'
            "    end\n"
            "    a -- calls --> b\n    b -. notifies .-> c\n    c == writes ==> d\n"
            "    d -->|reads| a"
        )
        self.assertEqual(rules(check.check_text(md(body), "x.md")), [])

    def test_an_empty_label_is_no_label(self) -> None:
        body = (
            "flowchart TB\n" + TITLE + '    subgraph s["System: X"]\n'
            '        a["A<br/>[Container: Python]"]\n        b["B<br/>[Container: Python]"]\n'
            '    end\n    a -->|""| b'
        )
        self.assertEqual(rules(check.check_text(md(body), "x.md")), ["DG004"])

    def test_invisible_links_need_no_label(self) -> None:
        body = (
            "flowchart TB\n" + TITLE + '    subgraph s["System: X"]\n'
            '        a["A<br/>[Container: Python]"]\n        b["B<br/>[Container: Python]"]\n'
            "    end\n    a ~~~ b"
        )
        self.assertEqual(rules(check.check_text(md(body), "x.md")), [])

    def test_a_line_it_cannot_read_is_a_warning_not_a_crash(self) -> None:
        body = "flowchart TB\n" + TITLE + "    a --> \n    ??? nonsense ???"
        findings = check.check_text(md(body), "x.md")
        self.assertIn("DG000", rules(findings))
        self.assertTrue(all(f.severity == "warning" for f in active(findings)))

    def test_an_mmd_file_is_one_diagram_with_no_prose_rule(self) -> None:
        self.assertEqual(
            rules(
                check.check_text("flowchart LR\n" + TITLE + "    a --> b\n", "x.mmd")
            ),
            [],
        )

    def test_init_directives_and_elk_are_unsupported(self) -> None:
        text = md(
            "---\nconfig:\n  layout: elk\n---\n%%{init: {}}%%\nflowchart TB\n" + TITLE
        )
        self.assertEqual(rules(check.check_text(text, "x.md")), ["DG007", "DG007"])

    def test_a_block_at_the_end_of_the_file_has_no_prose(self) -> None:
        text = md("flowchart TB\n" + TITLE + "    a --> b", after="")
        self.assertEqual(rules(check.check_text(text, "x.md")), ["DG012"])

    def test_recipe_classes_need_a_key_table(self) -> None:
        good = (FIXTURES / "good" / "container.md").read_text(encoding="utf-8")
        no_key = good.replace("| Key | Meaning |", "| Part | Meaning |")
        self.assertEqual(rules(check.check_text(no_key, "x.md")), ["DG010"])


class AllowComments(unittest.TestCase):
    def test_an_allow_with_a_reason_suppresses_only_its_rule_in_its_block(self) -> None:
        nodes = "\n".join(f"    n{i} --> n{i + 1}" for i in range(16))
        allowed = md(
            "flowchart TB\n"
            + TITLE
            + "    %% python-dev-toolkit: allow[DG002] the point\n"
            + nodes
        )
        findings = check.check_text(
            allowed + "\n" + md("flowchart TB\n" + nodes), "x.md"
        )
        self.assertEqual(rules(findings), ["DG001", "DG002"])  # the second block only
        self.assertEqual(
            [f.suppression for f in findings if f.suppressed], ["the point"]
        )

    def test_an_allow_without_a_reason_is_an_error_and_does_not_apply(self) -> None:
        nodes = "\n".join(f"    n{i} --> n{i + 1}" for i in range(16))
        text = md(
            "flowchart TB\n"
            + TITLE
            + "    %% python-dev-toolkit: allow[DG002]\n"
            + nodes
        )
        self.assertEqual(rules(check.check_text(text, "x.md")), ["DG000", "DG002"])


class CommandLine(unittest.TestCase):
    def test_exit_0_with_only_warnings_1_with_an_error_2_on_misuse(self) -> None:
        self.assertEqual(run("check", str(FIXTURES / "good"))[0], 0)
        self.assertEqual(run("check", str(FIXTURES / "bad" / "DG009.md"))[0], 0)
        code, out, _ = run("check", str(FIXTURES / "bad"))
        self.assertEqual(code, 1)
        findings = [line for line in out.splitlines() if not line.startswith("::")]
        self.assertEqual(len(findings), 13)  # GitHub Actions adds "::" annotation lines
        self.assertEqual(run("check", str(FIXTURES / "missing"))[0], 2)
        self.assertEqual(run("check", str(CHECKER))[0], 2)
        self.assertEqual(run()[0], 2)
        self.assertEqual(run("lint", "x.md")[0], 2)

    def test_output_names_the_file_line_and_rule(self) -> None:
        _, out, _ = run("check", str(FIXTURES / "bad" / "DG004.md"))
        self.assertRegex(
            out, r"DG004\.md:\d+: DG004 error: edge \"api --> db\" has no label"
        )

    def test_exclude_skips_matching_paths(self) -> None:
        cwd = os.getcwd()
        try:
            os.chdir(ROOT)
            code, out, _ = run(
                "check", "tests/fixtures/diagrams/bad", "--exclude", "*/bad/*"
            )
        finally:
            os.chdir(cwd)
        self.assertEqual((code, out), (0, ""))

    def test_render_without_a_cli_is_skipped_with_a_note(self) -> None:
        missing = str(Path(tempfile.gettempdir()) / "no-such-mermaid-cli")
        code, _, err = run(
            "check", "--render", "--mermaid-cli", missing, str(FIXTURES / "good")
        )
        self.assertEqual(code, 0)
        self.assertIn("DG100 and DG101 were not checked", err)


@unittest.skipUnless(MERMAID, "the mermaid CLI is not on PATH")
class Render(unittest.TestCase):
    def test_the_recipes_render_and_are_large_enough(self) -> None:
        path = SKILL / "references" / "mermaid-recipes.md"
        self.assertEqual(rules(check.check_file(path, render_cli=MERMAID)), [])

    def test_a_wide_lr_chain_is_too_small_to_read(self) -> None:
        chain = " --> ".join(f'n{i}["Step number {i}"]' for i in range(10))
        text = md("flowchart LR\n" + TITLE + "    " + chain)
        found = check.check_text(text, "x.md", render_cli=MERMAID)
        self.assertIn("DG101", rules(found))

    def test_a_gantt_chart_is_not_measured(self) -> None:
        tasks = "\n".join(
            f"    Task number {i} :t{i}, 2030-01-{i + 1:02d}, 3d" for i in range(8)
        )
        text = md("gantt\n" + TITLE + "    dateFormat YYYY-MM-DD\n" + tasks)
        self.assertEqual(rules(check.check_text(text, "x.md", render_cli=MERMAID)), [])

    def test_a_syntax_error_does_not_render(self) -> None:
        text = md("flowchart TB\n" + TITLE + '    a["unclosed --> b')
        found = check.check_text(text, "x.md", render_cli=MERMAID)
        self.assertIn("DG100", rules(found))


if __name__ == "__main__":
    unittest.main()
