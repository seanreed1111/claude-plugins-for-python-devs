"""Fast checks for a blog post or project page, for the dev-blog plugin.

`check_post.py hook` runs on PostToolUse for Edit and Write (see `../hooks/hooks.json`). It acts only on
a Markdown or MDX file inside a `src/content/` folder, the layout of an Astro site, and returns at once
for anything else. Problems go back to Claude with exit code 2, so they get fixed in the same turn;
tell phrases from the plain-prose-pass catalog go back as warnings that never block.

`check_post.py check FILE...` runs the same checks from a shell or CI and exits 1 when any file has a
problem. `--site-root DIR` names the site's root when a file is not under `src/content/`.

What it checks:

- Frontmatter: present, closed, `key: value` lines, a `title`, and a one-line `description` (posts) or
  `summary` (projects). The full schema stays with `astro build`, which validates every collection.
- The opening: no heading, code fence or table before the first 120 words of prose, so every post opens
  with plain sentences (for a project post, the plain-language project brief).
- Every code fence names a language, and every fence closes.
- Root-relative links to `/blog/...` and `/projects/...` name a file that exists in `src/content/`,
  and `/images/...` paths (in links, images and the `image` field) name a file in `public/`.
- Tell phrases from `skills/plain-prose-pass/reference/tells.md`: warnings only.

Turn the hook off in one repo with `DEV_BLOG_SKIPS_HOOKS=true` in the environment or in the `env` block
of the repo's `.claude/settings.json` or `.claude/settings.local.json`. Unset or `false`, it runs.

Standard library only; Python 3.11+.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path

SWITCH = "DEV_BLOG_SKIPS_HOOKS"
OPENING_WORDS = 120
MAX_WARNINGS = 15
POST_SUFFIXES = {".md", ".mdx"}
SUMMARY_KEYS = ("description", "summary")
LINKED_COLLECTIONS = ("blog", "projects")
TELLS_FILE = (
    Path(__file__).resolve().parents[1]
    / "skills"
    / "plain-prose-pass"
    / "reference"
    / "tells.md"
)
TELLS_START = "<!-- hook-phrases:start -->"
TELLS_END = "<!-- hook-phrases:end -->"

FENCE_OPEN = re.compile(r"^ {0,3}(`{3,}|~{3,})(.*)$")
HEADING = re.compile(r"^ {0,3}#{1,6}(\s|$)")
SETEXT_UNDERLINE = re.compile(r"^ {0,3}(=+|-+)\s*$")
FRONTMATTER_KEY = re.compile(r"^([A-Za-z_][\w-]*)\s*:(.*)$")
INLINE_CODE = re.compile(r"(`+)(.+?)\1")
MD_LINK = re.compile(r"\]\(\s*<?([^)\s>]+)")
HTML_LINK = re.compile(r"""(?:src|href)\s*=\s*["']([^"']+)["']""")
REF_DEFINITION = re.compile(r"^ {0,3}\[[^\]]+\]:\s*<?(\S+?)>?(\s|$)")
WORD = re.compile(r"[A-Za-z0-9][\w'’-]*")
MDX_STATEMENT = re.compile(r"^(import|export)\s")


@dataclass(frozen=True)
class Finding:
    line: int
    message: str


@dataclass
class Report:
    errors: list[Finding] = field(default_factory=list)
    warnings: list[Finding] = field(default_factory=list)


@dataclass(frozen=True)
class Tell:
    phrase: str
    advice: str
    pattern: re.Pattern[str]


# ---------------------------------------------------------------------------
# Settings and file discovery


def setting(project: Path, name: str) -> str | None:
    """Read a variable from the environment, else from the repo's Claude settings files."""
    if name in os.environ:
        return os.environ[name]
    for settings_file in ("settings.local.json", "settings.json"):
        try:
            data = json.loads(
                (project / ".claude" / settings_file).read_text(encoding="utf-8")
            )
        except (OSError, ValueError):
            continue
        env = data.get("env") if isinstance(data, dict) else None
        if isinstance(env, dict) and name in env:
            return str(env[name])
    return None


def skips_hooks(project: Path) -> bool:
    """True only when DEV_BLOG_SKIPS_HOOKS is `true`; unset or any other value runs the hook."""
    value = setting(project, SWITCH)
    return value is not None and value.strip().lower() == "true"


def site_root_of(path: Path) -> Path | None:
    """The folder that holds `src/content/` above this post, or None when it isn't a post."""
    if path.suffix.lower() not in POST_SUFFIXES:
        return None
    for parent in path.parents:
        if parent.name == "content" and parent.parent.name == "src":
            return parent.parent.parent
    return None


# ---------------------------------------------------------------------------
# The tell catalog


def load_tells(path: Path = TELLS_FILE) -> list[Tell]:
    """Phrases between the hook-phrases markers in tells.md, one `- phrase: advice` per line."""
    try:
        text = path.read_text(encoding="utf-8")
    except OSError:
        return []
    start, end = text.find(TELLS_START), text.find(TELLS_END)
    if start < 0 or end < start:
        return []
    tells = []
    for raw in text[start + len(TELLS_START) : end].splitlines():
        line = raw.strip()
        if not line.startswith("- "):
            continue
        phrase, _, advice = line[2:].partition(":")
        phrase = phrase.strip().strip("`")
        if not phrase:
            continue
        words = r"\s+".join(re.escape(part) for part in phrase.split())
        words = words.replace("'", "['’]")
        pattern = re.compile(rf"(?<![\w-]){words}(?![\w-])", re.IGNORECASE)
        tells.append(Tell(phrase, advice.strip(), pattern))
    return tells


# ---------------------------------------------------------------------------
# Frontmatter


def frontmatter_end(lines: list[str], report: Report) -> int | None:
    """Index of the closing `---`, or None (with a problem recorded) when there is no frontmatter."""
    if not lines or lines[0].strip() != "---":
        report.errors.append(
            Finding(1, "no frontmatter: the file must start with a line of `---`")
        )
        return None
    end = next((i for i in range(1, len(lines)) if lines[i].strip() == "---"), None)
    if end is None:
        report.errors.append(
            Finding(1, "the frontmatter never closes: add a line of `---` after it")
        )
    return end


def is_nested(line: str) -> bool:
    """Blank, comment, indented or list-item lines: not top-level keys."""
    stripped = line.strip()
    return not stripped or stripped.startswith(("#", "- ")) or line[:1] in (" ", "\t")


def field_value(raw: str, next_line: str) -> str:
    """A top-level value without quotes or a trailing comment; "(block)" for a nested value."""
    value = raw.strip()
    if value[:1] not in ('"', "'"):
        value = re.sub(r"\s+#.*$", "", value)
    value = value.strip().strip("\"'").strip()
    if not value and next_line[:1] in (" ", "\t", "-"):
        return "(block)"
    return value


def frontmatter(lines: list[str], report: Report) -> tuple[dict[str, str], int]:
    """Top-level frontmatter keys and their values, and the index of the first body line."""
    end = frontmatter_end(lines, report)
    if end is None:  # no frontmatter: the body is the whole file
        return {}, 0
    fields: dict[str, str] = {}
    for i in range(1, end):
        if is_nested(lines[i]):
            continue
        match = FRONTMATTER_KEY.match(lines[i])
        if not match:
            report.errors.append(
                Finding(i + 1, "frontmatter line isn't `key: value`; fix the YAML")
            )
            continue
        next_line = lines[i + 1] if i + 1 < end else ""
        fields[match.group(1)] = field_value(match.group(2), next_line)
    return fields, end + 1


def check_fields(fields: dict[str, str], report: Report) -> None:
    if not fields and report.errors:
        return
    if not fields.get("title"):
        report.errors.append(Finding(1, "the frontmatter has no `title`"))
    if not any(fields.get(key) for key in SUMMARY_KEYS):
        report.errors.append(
            Finding(
                1,
                "the frontmatter has no `description` (posts) or `summary` (projects): "
                "this one line shows in post lists, RSS and link previews, often the first "
                "thing a hiring manager reads, so say what the post or project is in plain words",
            )
        )


# ---------------------------------------------------------------------------
# Links


def image_problem(site_root: Path, parts: list[str], target: str) -> str | None:
    if (site_root / "public" / Path(*parts)).is_file():
        return None
    return f"`{target}` has no file at public/{'/'.join(parts)}"


def entry_problem(site_root: Path, parts: list[str], target: str) -> str | None:
    folder = site_root / "src" / "content" / parts[0]
    slug = Path(*parts[1:])
    candidates = (
        folder / slug.with_name(slug.name + ".md"),
        folder / slug.with_name(slug.name + ".mdx"),
        folder / slug / "index.md",
        folder / slug / "index.mdx",
    )
    if any(candidate.is_file() for candidate in candidates):
        return None
    name = "/".join(slug.parts)
    return f"`{target}` names no file: there is no src/content/{parts[0]}/{name}.md or .mdx"


def link_problem(site_root: Path, target: str) -> str | None:
    """Why a root-relative link is broken, or None when it is fine or not checked."""
    if not target.startswith("/") or target.startswith("//"):
        return None
    path = target.split("#", 1)[0].split("?", 1)[0]
    parts = [part for part in path.split("/") if part]
    if parts[:1] == ["images"]:
        return image_problem(site_root, parts, target)
    if len(parts) > 1 and parts[0] in LINKED_COLLECTIONS:
        return entry_problem(site_root, parts, target)
    return None


def links_in(text: str) -> list[str]:
    targets = [m.group(1) for m in MD_LINK.finditer(text)]
    targets += [m.group(1) for m in HTML_LINK.finditer(text)]
    ref = REF_DEFINITION.match(text)
    if ref:
        targets.append(ref.group(1))
    return targets


# ---------------------------------------------------------------------------
# The body


@dataclass
class BodyState:
    words: int = 0
    opening_done: bool = False
    fence: str = ""
    fence_line: int = 0
    in_comment: bool = False
    previous_prose: bool = False


def close_opening(state: BodyState, report: Report, lineno: int, what: str) -> None:
    if state.opening_done:
        return
    state.opening_done = True
    report.errors.append(
        Finding(
            lineno,
            f"{what} after only {state.words} words: open with at least {OPENING_WORDS} words of "
            "plain prose before any heading, code or table. For a project post that opening is "
            "the project brief: what it is, the problem and who has it, what you built or decided, "
            "and where it stands",
        )
    )


def skipped(state: BodyState, line: str) -> bool:
    """Lines inside a code fence or an HTML comment, and the lines that end them."""
    if state.fence:
        closing = rf"^ {{0,3}}{re.escape(state.fence[0])}{{{len(state.fence)},}}\s*$"
        if re.match(closing, line):
            state.fence = ""
        return True
    if state.in_comment:
        state.in_comment = "-->" not in line
        return True
    stripped = line.strip()
    if stripped.startswith("<!--"):
        state.in_comment = "-->" not in stripped[4:]
        return True
    return bool(MDX_STATEMENT.match(line))


def opened_fence(state: BodyState, report: Report, line: str, lineno: int) -> bool:
    fence = FENCE_OPEN.match(line)
    if not fence:
        return False
    state.fence, state.fence_line = fence.group(1), lineno
    state.previous_prose = False
    if not fence.group(2).strip():
        report.errors.append(
            Finding(
                lineno,
                "code fence has no language: name one, such as ```python, ```bash "
                "or ```text for plain output",
            )
        )
    close_opening(state, report, lineno, "a code fence")
    return True


def block_kind(state: BodyState, line: str) -> str:
    """ "heading", "table" or "prose" for a line outside code and comments."""
    if HEADING.match(line) or (state.previous_prose and SETEXT_UNDERLINE.match(line)):
        return "heading"
    if line.strip().startswith("|"):
        return "table"
    return "prose"


def check_links(report: Report, site_root: Path, prose: str, lineno: int) -> None:
    for target in links_in(prose):
        problem = link_problem(site_root, target)
        if problem:
            report.errors.append(Finding(lineno, f"broken link: {problem}"))


def check_tells(report: Report, tells: list[Tell], prose: str, lineno: int) -> None:
    for tell in tells:
        match = tell.pattern.search(prose)
        if not match:
            continue
        advice = f"; try: {tell.advice}" if tell.advice else ""
        report.warnings.append(
            Finding(lineno, f'"{match.group(0)}" is on the tell list{advice}')
        )


def count_words(state: BodyState, prose: str) -> None:
    state.words += len(WORD.findall(MD_LINK.sub("]", prose)))
    state.opening_done = state.opening_done or state.words >= OPENING_WORDS


def check_body(
    lines: list[str], start: int, site_root: Path, tells: list[Tell], report: Report
) -> None:
    state = BodyState()
    for index in range(start, len(lines)):
        lineno, line = index + 1, lines[index]
        if skipped(state, line) or opened_fence(state, report, line, lineno):
            continue
        kind = block_kind(state, line)
        if kind != "prose":
            close_opening(state, report, lineno, f"a {kind}")
        state.previous_prose = kind == "prose" and bool(line.strip())
        if line.strip():
            prose = INLINE_CODE.sub(
                " ", line
            )  # links and tells in inline code don't count
            check_links(report, site_root, prose, lineno)
            count_words(state, prose)
            check_tells(report, tells, prose, lineno)
    if state.fence:
        report.errors.append(Finding(state.fence_line, "this code fence never closes"))


def check_file(path: Path, site_root: Path, tells: list[Tell] | None = None) -> Report:
    report = Report()
    lines = path.read_text(encoding="utf-8").splitlines()
    fields, body_start = frontmatter(lines, report)
    check_fields(fields, report)
    image = fields.get("image")
    problem = link_problem(site_root, image) if image else None
    if problem:
        report.errors.append(Finding(1, f"`image` field: {problem}"))
    check_body(
        lines,
        body_start,
        site_root,
        load_tells() if tells is None else tells,
        report,
    )
    del report.warnings[MAX_WARNINGS:]
    return report


# ---------------------------------------------------------------------------
# Output


def display_name(path: Path, site_root: Path) -> str:
    try:
        return path.relative_to(site_root).as_posix()
    except ValueError:
        return path.as_posix()


def hook_message(name: str, report: Report) -> str:
    out = []
    if report.errors:
        out.append(f"dev-blog check_post: {name} has problems to fix now:")
        out += [f"- line {f.line}: {f.message}" for f in report.errors]
    if report.warnings:
        out.append(
            f"dev-blog check_post: possible AI tells in {name} (warnings; fix only where "
            "the plain-prose-pass skill would, and never change quotes, numbers or claims):"
        )
        out += [f"- line {f.line}: {f.message}" for f in report.warnings]
    return "\n".join(out)


def edited_post(payload: dict, project: Path) -> Path | None:
    """The saved file, when it is a post under src/content/ that exists."""
    tool_input = payload.get("tool_input")
    file_path = tool_input.get("file_path") if isinstance(tool_input, dict) else None
    if not isinstance(file_path, str) or not file_path:
        return None
    path = Path(file_path)
    if not path.is_absolute():
        path = project / path
    return path if site_root_of(path) is not None and path.is_file() else None


def project_of(payload: dict) -> Path:
    return Path(
        os.environ.get("CLAUDE_PROJECT_DIR") or payload.get("cwd") or "."
    ).resolve()


def hook(payload: dict) -> int:
    project = project_of(payload)
    path = None if skips_hooks(project) else edited_post(payload, project)
    site_root = site_root_of(path) if path else None
    if path is None or site_root is None:
        return 0
    try:
        report = check_file(path, site_root)
    except (OSError, UnicodeDecodeError):
        return 0
    message = hook_message(display_name(path, site_root), report)
    if report.errors:
        print(message, file=sys.stderr)
        return 2
    if report.warnings:
        output = {"hookEventName": "PostToolUse", "additionalContext": message}
        print(json.dumps({"hookSpecificOutput": output}))
    return 0


def check(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(
        prog="check_post.py check",
        description="Check blog posts and project pages; exits 1 when any has a problem.",
    )
    parser.add_argument(
        "--site-root",
        type=Path,
        help="the site's root when files aren't under src/content/",
    )
    parser.add_argument("files", nargs="+", type=Path)
    args = parser.parse_args(argv)
    failed = False
    tells = load_tells()
    for path in args.files:
        site_root = args.site_root or site_root_of(path.resolve())
        if site_root is None:
            print(
                f"{path}: not a .md or .mdx file under src/content/; pass --site-root"
            )
            failed = True
            continue
        try:
            report = check_file(path.resolve(), site_root.resolve(), tells)
        except (OSError, UnicodeDecodeError) as error:
            print(f"{path}: can't read it: {error}")
            failed = True
            continue
        for finding in report.errors:
            print(f"{path}:{finding.line}: error: {finding.message}")
        for finding in report.warnings:
            print(f"{path}:{finding.line}: warning: {finding.message}")
        failed = failed or bool(report.errors)
    return 1 if failed else 0


def main() -> int:
    mode = sys.argv[1] if len(sys.argv) > 1 else ""
    if mode == "check":
        return check(sys.argv[2:])
    if mode != "hook":
        print("usage: check_post.py hook < payload.json | check_post.py check FILE...")
        return 0
    try:
        payload = json.load(sys.stdin)
    except ValueError:
        return 0
    return hook(payload) if isinstance(payload, dict) else 0


if __name__ == "__main__":
    sys.exit(main())
