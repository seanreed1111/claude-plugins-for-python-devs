"""Tests for the dev-blog plugin's hook script, plugins/dev-blog/scripts/check_post.py.

Standard library only, like the script itself:

    python3 -m unittest discover -s tests -v

Most tests run the script the way Claude Code does: hook JSON on stdin, CLAUDE_PROJECT_DIR set, in a
throwaway Astro-shaped site (src/content/blog, src/content/projects, public/images).
"""

from __future__ import annotations

import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

PLUGIN = Path(__file__).resolve().parents[1] / "plugins" / "dev-blog"
SCRIPT = PLUGIN / "scripts" / "check_post.py"

PROSE = " ".join(["Plain words that explain the project to anyone reading."] * 14)
POST = f"""---
title: A post
description: One plain line about the post.
pubDate: 2026-12-14
tags: [python]
draft: true
---

{PROSE}

## Details

```python
print("hi")
```
"""


def load_script():
    spec = importlib.util.spec_from_file_location("check_post", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = (
        module  # dataclasses look their module up while the class is built
    )
    spec.loader.exec_module(module)
    return module


class Site(unittest.TestCase):
    """A temporary site and a way to run the hook on one of its files."""

    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        for folder in ("src/content/blog", "src/content/projects", "public/images"):
            (self.root / folder).mkdir(parents=True)
        self.env = {
            key: value
            for key, value in os.environ.items()
            if key != "DEV_BLOG_SKIPS_HOOKS"
        }
        self.env["CLAUDE_PROJECT_DIR"] = str(self.root)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def write(self, relative: str, text: str) -> Path:
        path = self.root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path

    def hook(
        self, file_path: str | Path, env: dict[str, str] | None = None
    ) -> subprocess.CompletedProcess[str]:
        payload = {
            "hook_event_name": "PostToolUse",
            "tool_name": "Write",
            "tool_input": {"file_path": str(file_path)},
            "cwd": str(self.root),
        }
        return subprocess.run(
            [sys.executable, str(SCRIPT), "hook"],
            input=json.dumps(payload),
            capture_output=True,
            text=True,
            env=env or self.env,
            check=False,
        )

    def assert_clean(self, done: subprocess.CompletedProcess[str]) -> None:
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(done.stdout, "")
        self.assertEqual(done.stderr, "")

    def assert_problem(self, done: subprocess.CompletedProcess[str], text: str) -> None:
        self.assertEqual(done.returncode, 2, done.stdout)
        self.assertIn(text, done.stderr)


class WhichFiles(Site):
    def test_clean_post_passes_silently(self) -> None:
        self.assert_clean(self.hook(self.write("src/content/blog/a.md", POST)))

    def test_markdown_outside_src_content_is_ignored(self) -> None:
        self.assert_clean(self.hook(self.write("docs/notes.md", "# no frontmatter\n")))

    def test_non_markdown_under_src_content_is_ignored(self) -> None:
        self.assert_clean(self.hook(self.write("src/content/blog/a.txt", "x\n")))

    def test_mdx_is_checked(self) -> None:
        done = self.hook(self.write("src/content/blog/a.mdx", "no frontmatter\n"))
        self.assert_problem(done, "no frontmatter")

    def test_relative_path_is_resolved_against_the_project(self) -> None:
        self.write("src/content/blog/a.md", "no frontmatter\n")
        self.assert_problem(self.hook("src/content/blog/a.md"), "no frontmatter")

    def test_missing_file_is_ignored(self) -> None:
        self.assert_clean(self.hook(self.root / "src/content/blog/gone.md"))

    def test_bad_stdin_is_ignored(self) -> None:
        done = subprocess.run(
            [sys.executable, str(SCRIPT), "hook"],
            input="not json",
            capture_output=True,
            text=True,
            env=self.env,
            check=False,
        )
        self.assertEqual(done.returncode, 0)


class Switch(Site):
    def bad_post(self) -> Path:
        return self.write("src/content/blog/a.md", "no frontmatter\n")

    def test_env_true_skips(self) -> None:
        env = {**self.env, "DEV_BLOG_SKIPS_HOOKS": "true"}
        self.assert_clean(self.hook(self.bad_post(), env))

    def test_env_false_runs(self) -> None:
        env = {**self.env, "DEV_BLOG_SKIPS_HOOKS": "false"}
        self.assert_problem(self.hook(self.bad_post(), env), "no frontmatter")

    def test_other_values_run(self) -> None:
        env = {**self.env, "DEV_BLOG_SKIPS_HOOKS": "yes"}
        self.assert_problem(self.hook(self.bad_post(), env), "no frontmatter")

    def test_settings_json_env_true_skips(self) -> None:
        self.write(
            ".claude/settings.json",
            json.dumps({"env": {"DEV_BLOG_SKIPS_HOOKS": "true"}}),
        )
        self.assert_clean(self.hook(self.bad_post()))

    def test_settings_local_wins_over_settings(self) -> None:
        self.write(
            ".claude/settings.json",
            json.dumps({"env": {"DEV_BLOG_SKIPS_HOOKS": "true"}}),
        )
        self.write(
            ".claude/settings.local.json",
            json.dumps({"env": {"DEV_BLOG_SKIPS_HOOKS": "false"}}),
        )
        self.assert_problem(self.hook(self.bad_post()), "no frontmatter")


class Frontmatter(Site):
    def test_unclosed(self) -> None:
        done = self.hook(self.write("src/content/blog/a.md", "---\ntitle: x\n"))
        self.assert_problem(done, "never closes")

    def test_missing_title(self) -> None:
        done = self.hook(
            self.write("src/content/blog/a.md", POST.replace("title: A post\n", ""))
        )
        self.assert_problem(done, "no `title`")

    def test_missing_description(self) -> None:
        text = POST.replace("description: One plain line about the post.\n", "")
        done = self.hook(self.write("src/content/blog/a.md", text))
        self.assert_problem(done, "no `description` (posts) or `summary`")

    def test_empty_quoted_description(self) -> None:
        text = POST.replace("One plain line about the post.", '""')
        done = self.hook(self.write("src/content/blog/a.md", text))
        self.assert_problem(done, "no `description`")

    def test_project_with_summary_passes(self) -> None:
        text = f"""---
title: Project
summary: A plain sentence about the project.
stack:
  - Python
  - uv
featured: true
---

<!-- a note for the author -->

{PROSE}
"""
        self.assert_clean(self.hook(self.write("src/content/projects/p.md", text)))

    def test_line_that_is_not_key_value(self) -> None:
        text = POST.replace("tags: [python]\n", "just some words\n")
        done = self.hook(self.write("src/content/blog/a.md", text))
        self.assert_problem(done, "isn't `key: value`")

    def test_hash_in_title_is_not_a_comment(self) -> None:
        text = POST.replace("title: A post", "title: C# tips")
        self.assert_clean(self.hook(self.write("src/content/blog/a.md", text)))


class Opening(Site):
    def post(self, body: str) -> str:
        return POST.split("---\n\n", 1)[0] + "---\n\n" + body

    def test_heading_first_fails(self) -> None:
        done = self.hook(
            self.write(
                "src/content/projects/p.md", self.post("## The problem\n\nText.\n")
            )
        )
        self.assert_problem(done, "a heading after only 0 words")

    def test_comment_then_heading_fails(self) -> None:
        body = "<!-- note\nspanning lines -->\n\n## The problem\n\nText.\n"
        done = self.hook(self.write("src/content/projects/p.md", self.post(body)))
        self.assert_problem(done, "a heading after only 0 words")

    def test_code_fence_in_opening_fails(self) -> None:
        body = "Short intro.\n\n```bash\nuv sync\n```\n"
        done = self.hook(self.write("src/content/blog/a.md", self.post(body)))
        self.assert_problem(done, "a code fence after only 2 words")

    def test_table_in_opening_fails(self) -> None:
        body = "Short intro.\n\n| a | b |\n|---|---|\n"
        done = self.hook(self.write("src/content/blog/a.md", self.post(body)))
        self.assert_problem(done, "a table after only 2 words")

    def test_setext_heading_in_opening_fails(self) -> None:
        body = "Title line\n----------\n\nText.\n"
        done = self.hook(self.write("src/content/blog/a.md", self.post(body)))
        self.assert_problem(done, "a heading")

    def test_heading_after_enough_words_passes(self) -> None:
        self.assert_clean(self.hook(self.write("src/content/blog/a.md", POST)))

    def test_short_post_without_headings_passes(self) -> None:
        body = "A short post with only a few words and no headings at all.\n"
        self.assert_clean(
            self.hook(self.write("src/content/blog/a.md", self.post(body)))
        )

    def test_only_reported_once(self) -> None:
        body = "## One\n\n## Two\n"
        done = self.hook(self.write("src/content/blog/a.md", self.post(body)))
        self.assertEqual(done.stderr.count("plain prose before"), 1)


class Fences(Site):
    def post(self, tail: str) -> str:
        return POST.split("## Details", 1)[0] + tail

    def test_fence_without_language_fails(self) -> None:
        done = self.hook(
            self.write("src/content/blog/a.md", self.post("```\nx\n```\n"))
        )
        self.assert_problem(done, "code fence has no language")

    def test_tilde_fence_with_language_passes(self) -> None:
        text = self.post("~~~text\nout\n~~~\n")
        self.assert_clean(self.hook(self.write("src/content/blog/a.md", text)))

    def test_unclosed_fence_fails(self) -> None:
        done = self.hook(
            self.write("src/content/blog/a.md", self.post("```python\nx\n"))
        )
        self.assert_problem(done, "never closes")

    def test_longer_fence_holds_a_shorter_one(self) -> None:
        text = self.post("````markdown\n```\ninner\n```\n````\n")
        self.assert_clean(self.hook(self.write("src/content/blog/a.md", text)))


class Links(Site):
    def post(self, tail: str) -> str:
        return POST + "\n" + tail + "\n"

    def test_link_to_missing_post_fails(self) -> None:
        done = self.hook(
            self.write("src/content/blog/a.md", self.post("[x](/blog/nope/)"))
        )
        self.assert_problem(done, "src/content/blog/nope.md")

    def test_links_to_existing_files_pass(self) -> None:
        self.write("src/content/blog/other.md", POST)
        self.write("src/content/blog/series/part-1.mdx", POST)
        self.write("src/content/projects/sim/index.md", POST)
        self.write("public/images/demo.gif", "GIF")
        tail = (
            "[a](/blog/other/#section) [b](/blog/series/part-1) [c](/projects/sim/)\n"
            "![d](/images/demo.gif) [e](/blog/) [f](/about/) [g](https://example.com)\n"
            '<img src="/images/demo.gif" alt="demo">\n'
            "[ref]: /blog/other/"
        )
        self.assert_clean(
            self.hook(self.write("src/content/blog/a.md", self.post(tail)))
        )

    def test_missing_image_fails(self) -> None:
        done = self.hook(
            self.write("src/content/blog/a.md", self.post("![d](/images/nope.png)"))
        )
        self.assert_problem(done, "public/images/nope.png")

    def test_image_field_is_checked(self) -> None:
        text = POST.replace("draft: true", "image: /images/nope.gif")
        done = self.hook(self.write("src/content/projects/p.md", text))
        self.assert_problem(done, "`image` field")

    def test_links_in_code_are_ignored(self) -> None:
        tail = "Use `[x](/blog/nope/)` in text.\n\n```markdown\n[x](/blog/nope/)\n```"
        self.assert_clean(
            self.hook(self.write("src/content/blog/a.md", self.post(tail)))
        )


class Tells(Site):
    def test_tell_is_a_warning_not_a_block(self) -> None:
        text = POST + "\nLet's delve into how it serves as a cache.\n"
        done = self.hook(self.write("src/content/blog/a.md", text))
        self.assertEqual(done.returncode, 0, done.stderr)
        context = json.loads(done.stdout)["hookSpecificOutput"]
        self.assertEqual(context["hookEventName"], "PostToolUse")
        self.assertIn('"delve" is on the tell list', context["additionalContext"])
        self.assertIn('"serves as"', context["additionalContext"])

    def test_curly_apostrophe_matches(self) -> None:
        text = POST + "\nIt’s worth noting that this works.\n"
        done = self.hook(self.write("src/content/blog/a.md", text))
        self.assertIn("worth noting", done.stdout)

    def test_tells_in_code_are_ignored(self) -> None:
        text = POST + "\nCall `delve()` here.\n\n```python\ndelve = 1\n```\n"
        self.assert_clean(self.hook(self.write("src/content/blog/a.md", text)))

    def test_part_of_a_word_is_not_a_tell(self) -> None:
        text = POST + "\nThe robustness tests and the leveraged buyout.\n"
        self.assert_clean(self.hook(self.write("src/content/blog/a.md", text)))

    def test_problems_and_tells_together_block_with_both(self) -> None:
        text = POST + "\nWe delve into it.\n\n```\nx\n```\n"
        done = self.hook(self.write("src/content/blog/a.md", text))
        self.assert_problem(done, "code fence has no language")
        self.assertIn("delve", done.stderr)

    def test_warnings_are_capped(self) -> None:
        text = POST + "\n" + "We delve.\n\n" * 40
        done = self.hook(self.write("src/content/blog/a.md", text))
        context = json.loads(done.stdout)["hookSpecificOutput"]["additionalContext"]
        self.assertEqual(context.count("tell list"), 15)


class Catalog(unittest.TestCase):
    def test_catalog_has_hook_phrases(self) -> None:
        tells = load_script().load_tells()
        self.assertGreater(len(tells), 20)
        self.assertTrue(all(tell.advice for tell in tells))

    def test_missing_catalog_means_no_tells(self) -> None:
        self.assertEqual(load_script().load_tells(Path("/nonexistent/tells.md")), [])


class CheckCommand(Site):
    def run_check(self, *args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, str(SCRIPT), "check", *args],
            capture_output=True,
            text=True,
            env=self.env,
            check=False,
        )

    def test_clean_files_exit_0(self) -> None:
        path = self.write("src/content/blog/a.md", POST)
        done = self.run_check(str(path))
        self.assertEqual(done.returncode, 0, done.stdout)

    def test_problem_exits_1_with_location(self) -> None:
        path = self.write("src/content/blog/a.md", "no frontmatter\n")
        done = self.run_check(str(path))
        self.assertEqual(done.returncode, 1)
        self.assertIn(f"{path}:1: error: no frontmatter", done.stdout)

    def test_file_outside_content_needs_site_root(self) -> None:
        path = self.write("drafts/a.md", POST)
        self.assertEqual(self.run_check(str(path)).returncode, 1)
        done = self.run_check("--site-root", str(self.root), str(path))
        self.assertEqual(done.returncode, 0, done.stdout)


class Manifest(unittest.TestCase):
    def test_hook_runs_this_script(self) -> None:
        manifest = json.loads((PLUGIN / "hooks" / "hooks.json").read_text("utf-8"))
        (entry,) = manifest["hooks"]["PostToolUse"]
        self.assertEqual(entry["matcher"], "Edit|Write")
        (command,) = entry["hooks"]
        self.assertEqual(
            command["args"], ["${CLAUDE_PLUGIN_ROOT}/scripts/check_post.py", "hook"]
        )

    def test_plugin_is_in_the_marketplace_without_a_version(self) -> None:
        root = PLUGIN.parents[1]
        market = json.loads(
            (root / ".claude-plugin/marketplace.json").read_text("utf-8")
        )
        (entry,) = [p for p in market["plugins"] if p["name"] == "dev-blog"]
        self.assertEqual(entry["source"], "./plugins/dev-blog")
        self.assertNotIn("version", entry)


if __name__ == "__main__":
    unittest.main()
