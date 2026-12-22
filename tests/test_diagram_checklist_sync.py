"""The readability checklist has two copies: python-dev-toolkit's architecture-diagrams skill and
dev-blog's reference/diagrams.md (dev-blog installs on its own, so it can't point at the toolkit).
This test fails when the two marked blocks differ. Standard library only:

    python3 -m unittest tests.test_diagram_checklist_sync -v
"""

from __future__ import annotations

import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TOOLKIT = ROOT / "skills" / "architecture-diagrams" / "SKILL.md"
DEV_BLOG = (
    ROOT
    / "plugins"
    / "dev-blog"
    / "skills"
    / "writing-tech-posts"
    / "reference"
    / "diagrams.md"
)
MARKED = re.compile(
    r"<!-- diagram-checklist:start -->\n(.*?)\n<!-- diagram-checklist:end -->",
    re.DOTALL,
)


def checklist(path: Path) -> str:
    blocks = MARKED.findall(path.read_text(encoding="utf-8"))
    assert len(blocks) == 1, (
        f"{path}: expected one marked checklist, found {len(blocks)}"
    )
    return blocks[0]


class ChecklistCopies(unittest.TestCase):
    def test_dev_blog_holds_the_same_checklist_as_the_toolkit(self) -> None:
        self.assertEqual(checklist(DEV_BLOG), checklist(TOOLKIT))

    def test_the_checklist_has_twelve_items(self) -> None:
        items = re.findall(r"^\d+\. ", checklist(TOOLKIT), re.MULTILINE)
        self.assertEqual(len(items), 12)


if __name__ == "__main__":
    unittest.main()
