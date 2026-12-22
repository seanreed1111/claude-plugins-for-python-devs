"""Mechanical checks on the shape of every skill in this repository, standard library only.

The skill shape is described in docs/ARCHITECTURE.src.md, section 4, and in
docs/writing-skills-for-weak-agents.md. This test keeps only the parts a script can decide, so a
weak agent (or a busy human) can't drift from them without CI saying so:

- the frontmatter has a `name` equal to the skill's folder and a `description`;
- the description is under 1,024 characters and starts with "Use when" or "Use before";
- a skill over 135 lines has a `## Quick path` and a `**Done when:**` line in its first 40 lines,
  so the whole procedure sits on the first screen (postmortem-writing is the one exemption);
- the body stays under 500 lines;
- every `references/` or `templates/` file a skill names exists (a mention of another
  plugin's file, such as dev-blog's `reference/diagrams.md`, is not checked).

Judgment items (clear steps, real checks, good examples) stay on the pre-ship checklist in
docs/writing-skills-for-weak-agents.md. Run:

    python3 -m unittest tests.test_skill_shape -v
"""

from __future__ import annotations

import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

DESCRIPTION_LIMIT = 1024
BODY_LIMIT = 500
LONG_SKILL = 135
QUICK_PATH_WITHIN = 40
DESCRIPTION_STARTS = ("Use when", "Use before")

# postmortem-writing was copied from another repository and keeps its own shape, with a
# "Procedure for agents" section on top (docs/ARCHITECTURE.src.md, section 4).
QUICK_PATH_EXEMPT = {"postmortem-writing"}

PATH_REF = re.compile(
    r"(?P<root>\$\{CLAUDE_PLUGIN_ROOT\}/)?(?P<path>(?:[A-Za-z0-9_.-]+/)*(?:references|templates)/[A-Za-z0-9_./-]+)"
)


def skill_files() -> list[Path]:
    """Every SKILL.md in the three plugins: the root python-dev-toolkit and plugins/*."""
    return sorted(
        p
        for p in ROOT.rglob("SKILL.md")
        if ".git" not in p.parts and "fixtures" not in p.parts
    )


def plugin_root(skill: Path) -> Path:
    """The nearest folder above the skill that holds .claude-plugin/plugin.json."""
    for parent in skill.parents:
        if (parent / ".claude-plugin" / "plugin.json").is_file():
            return parent
    return ROOT


def frontmatter(text: str) -> dict[str, str]:
    """The `key: value` lines between the opening and closing `---`, one line per key."""
    lines = text.splitlines()
    if not lines or lines[0] != "---":
        return {}
    fields: dict[str, str] = {}
    for line in lines[1:]:
        if line == "---":
            break
        key, sep, value = line.partition(":")
        if sep:
            fields[key.strip()] = value.strip()
    return fields


def named_paths(text: str) -> list[tuple[bool, str]]:
    """(uses ${CLAUDE_PLUGIN_ROOT}, path) for every references/ or templates/ file the text names.

    Placeholders and shortened paths (`<name>`, `*`, `...`) and folders (a trailing `/`) are skipped.
    """
    found: list[tuple[bool, str]] = []
    for match in PATH_REF.finditer(text):
        start = match.start()
        if start and text[start - 1] in "<*.":
            continue  # part of a placeholder or a ".../templates/x" shorthand
        path = match.group("path").rstrip(".")
        if path.endswith("/") or "..." in path:
            continue
        found.append((match.group("root") is not None, path))
    return found


class SkillShape(unittest.TestCase):
    def test_skills_are_found(self) -> None:
        names = {p.parent.name for p in skill_files()}
        self.assertIn("beads-setup", names)
        self.assertIn("writing-tech-posts", names)  # plugins/dev-blog
        self.assertIn("hotspot-triage", names)  # plugins/code-health

    def test_frontmatter_name_matches_folder(self) -> None:
        for skill in skill_files():
            with self.subTest(skill=str(skill.relative_to(ROOT))):
                fields = frontmatter(skill.read_text(encoding="utf-8"))
                self.assertEqual(fields.get("name"), skill.parent.name)

    def test_description_triggers(self) -> None:
        for skill in skill_files():
            with self.subTest(skill=str(skill.relative_to(ROOT))):
                description = frontmatter(skill.read_text(encoding="utf-8")).get(
                    "description", ""
                )
                self.assertTrue(description, "no description")
                self.assertLess(len(description), DESCRIPTION_LIMIT)
                self.assertTrue(
                    description.startswith(DESCRIPTION_STARTS),
                    f"description starts {description[:40]!r}, not 'Use when' or 'Use before'",
                )

    def test_long_skills_have_a_quick_path(self) -> None:
        for skill in skill_files():
            if skill.parent.name in QUICK_PATH_EXEMPT:
                continue
            lines = skill.read_text(encoding="utf-8").splitlines()
            if len(lines) <= LONG_SKILL:
                continue
            with self.subTest(skill=str(skill.relative_to(ROOT))):
                top = lines[:QUICK_PATH_WITHIN]
                self.assertTrue(
                    "## Quick path" in top,
                    f"no '## Quick path' in the first {QUICK_PATH_WITHIN} lines",
                )
                self.assertTrue(
                    any(line.startswith("**Done when:**") for line in lines),
                    "no '**Done when:**' line",
                )

    def test_bodies_stay_short(self) -> None:
        for skill in skill_files():
            with self.subTest(skill=str(skill.relative_to(ROOT))):
                self.assertLess(
                    len(skill.read_text(encoding="utf-8").splitlines()), BODY_LIMIT
                )

    def test_named_files_exist(self) -> None:
        for skill in skill_files():
            root = plugin_root(skill)
            for in_root, path in named_paths(skill.read_text(encoding="utf-8")):
                with self.subTest(skill=str(skill.relative_to(ROOT)), path=path):
                    candidates = (
                        [root / path] if in_root else [skill.parent / path, root / path]
                    )
                    self.assertTrue(
                        any(c.exists() for c in candidates),
                        f"{path} not found under {skill.parent.relative_to(ROOT)} or the plugin root",
                    )

    def test_exemptions_are_real(self) -> None:
        """An exemption for a skill that no longer exists, or no longer needs it, is removed."""
        names = {p.parent.name: p for p in skill_files()}
        for name in QUICK_PATH_EXEMPT:
            with self.subTest(skill=name):
                self.assertIn(name, names)
                self.assertGreater(
                    len(names[name].read_text(encoding="utf-8").splitlines()),
                    LONG_SKILL,
                )


class Helpers(unittest.TestCase):
    def test_named_paths(self) -> None:
        text = (
            "Read `references/details.md`. Copy `${CLAUDE_PLUGIN_ROOT}/skills/a/templates/x.py`. "
            "Not `.../templates/y.py`, `templates/<name>.py` or the `templates/` folder."
        )
        self.assertEqual(
            named_paths(text),
            [(False, "references/details.md"), (True, "skills/a/templates/x.py")],
        )

    def test_frontmatter(self) -> None:
        self.assertEqual(
            frontmatter("---\nname: a\ndescription: Use when b: c\n---\nbody"),
            {"name": "a", "description": "Use when b: c"},
        )


if __name__ == "__main__":
    unittest.main()
