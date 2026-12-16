"""Build architecture references from their sources: code references become `path::line` links.

Edit `<name>.src.md`, never the generated `<name>.md` next to it. In a source, a code reference is

    {{path|needle}}      link to the one line of <path> that contains <needle>
    {{path|needle|n}}    link to the n-th such line (1-based), when the needle repeats
    {{path}}             link to the file
    \\{{path|needle}}    left as written, without the backslash, to show the syntax itself

where path is relative to the repository root and needle is a literal piece of text on the line,
usually a definition such as `def handle(` or `class Settings(`. A reference becomes
[`path::line`](relative/path#Lline): a relative link that opens that line on GitHub, on whichever
branch the reader is viewing, and resolves in a local checkout too.

Because lines are found by their content, the links follow the code as it moves. The build fails,
naming every problem, when:

- a referenced file is gone, a needle is not found, or a needle matches more than one line
  without an n;
- a link to a heading in the same document (`](#some-heading)`, as in the table of contents) points
  to no heading;
- a `##` section has no link to it, so the table of contents is missing an entry.

Usage (standard library only, Python 3.12+), from anywhere:

    python3 docs/build_architecture.py                  # rebuild every docs/*.src.md
    python3 docs/build_architecture.py --check          # exit 1 if any output is stale or broken
    python3 docs/build_architecture.py docs/X.src.md    # just this source

Run --check in CI, so a code change that moves a referenced line fails until the reference is rebuilt.

Copied from the python-dev-toolkit plugin's architecture-reference skill
(skills/architecture-reference/templates/build_architecture.py).
"""

from __future__ import annotations

import argparse
import difflib
import os
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path

DOCS = Path(__file__).resolve().parent
SUFFIX = ".src.md"
REF = re.compile(r"(?<!\\)\{\{([^|{}]+?)(?:\|([^|{}]+?))?(?:\|(\d+))?\}\}")
FENCE = re.compile(r"^\s*(```|~~~)")
HEADING = re.compile(r"^(#{1,6})\s+(.*?)\s*#*\s*$")
LOCAL_LINK = re.compile(r"\]\(#([^)\s]+)\)")
TOC_TITLES = {"contents", "table of contents"}


def find_root(start: Path) -> Path:
    """The repository root: the nearest folder above `start` that holds `.git`, else its parent."""
    for folder in (start, *start.parents):
        if (folder / ".git").exists():
            return folder
    return start.parent


def slug(text: str, seen: dict[str, int]) -> str:
    """GitHub's anchor for a heading: lower case, punctuation dropped, spaces to hyphens, deduplicated."""
    text = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", text)  # a link keeps only its text
    text = re.sub(r"[^\w\- ]", "", text.lower()).replace(" ", "-")
    count = seen.get(text, 0)
    seen[text] = count + 1
    return text if count == 0 else f"{text}-{count}"


@dataclass
class Source:
    path: Path
    root: Path
    errors: list[str] = field(default_factory=list)

    @property
    def output(self) -> Path:
        return self.path.with_name(self.path.name.removesuffix(SUFFIX) + ".md")

    def resolve(self, match: re.Match[str]) -> str:
        path, needle, nth = match.group(1).strip(), match.group(2), match.group(3)
        file = self.root / path
        if not file.is_file():
            self.errors.append(f"missing file: {path}")
            return match.group(0)
        href = Path(os.path.relpath(file, self.output.parent)).as_posix()
        if needle is None:
            return f"[`{path}`]({href})"
        lines = file.read_text(encoding="utf-8").splitlines()
        hits = [number for number, line in enumerate(lines, start=1) if needle in line]
        if not hits:
            self.errors.append(f"not found: {path} | {needle!r}")
            return match.group(0)
        if nth is None and len(hits) > 1:
            self.errors.append(
                f"ambiguous, lines {hits}: {path} | {needle!r} (add |n or a longer needle)"
            )
            return match.group(0)
        index = int(nth) - 1 if nth else 0
        if index >= len(hits):
            self.errors.append(f"occurrence {nth} of {len(hits)}: {path} | {needle!r}")
            return match.group(0)
        line = hits[index]
        return f"[`{path}::{line}`]({href}#L{line})"

    def check_anchors(self, text: str) -> None:
        anchors: set[str] = set()
        sections: list[tuple[str, str]] = []
        links: set[str] = set()
        seen: dict[str, int] = {}
        in_fence = False
        for line in text.splitlines():
            if FENCE.match(line):
                in_fence = not in_fence
                continue
            if in_fence:
                continue
            links.update(LOCAL_LINK.findall(line))
            heading = HEADING.match(line)
            if heading:
                anchor = slug(heading.group(2), seen)
                anchors.add(anchor)
                if len(heading.group(1)) == 2:
                    sections.append((heading.group(2), anchor))
        for link in sorted(links - anchors):
            self.errors.append(f"link to a missing heading: #{link}")
        for title, anchor in sections:
            if title.strip().lower() not in TOC_TITLES and anchor not in links:
                self.errors.append(
                    f"section not linked from the contents: {title!r} (#{anchor})"
                )

    def build(self) -> str:
        source = self.path.read_text(encoding="utf-8")
        body = REF.sub(self.resolve, source).replace("\\{{", "{{")
        self.check_anchors(body)
        return (
            f"<!-- Generated from {self.path.name} by build_architecture.py. Edit the source, then run\n"
            f"     python3 {Path(os.path.relpath(Path(__file__).resolve(), self.root)).as_posix()} -->\n\n"
            f"{body}"
        )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "sources",
        nargs="*",
        type=Path,
        help=f"sources to build (default: every *{SUFFIX} next to this script)",
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="fail if an output is stale or a reference is broken; write nothing",
    )
    parser.add_argument(
        "--root",
        type=Path,
        help="repository root that code paths are relative to (default: the folder holding .git)",
    )
    args = parser.parse_args(argv)
    root = (args.root or find_root(DOCS)).resolve()
    paths = [p.resolve() for p in args.sources] or sorted(DOCS.glob(f"*{SUFFIX}"))
    if not paths:
        print(f"No *{SUFFIX} files in {DOCS}.", file=sys.stderr)
        return 1

    failed = False
    for path in paths:
        source = Source(path, root)
        text = source.build()
        name = source.output.relative_to(root).as_posix()
        if source.errors:
            print(f"{path.name}:", *source.errors, sep="\n  ", file=sys.stderr)
            failed = True
            continue
        current = (
            source.output.read_text(encoding="utf-8") if source.output.exists() else ""
        )
        if args.check:
            if current != text:
                diff = difflib.unified_diff(
                    current.splitlines(),
                    text.splitlines(),
                    name,
                    "rebuilt",
                    lineterm="",
                )
                print(*list(diff)[:40], sep="\n", file=sys.stderr)
                print(
                    f"\n{name} is stale. Rebuild it and commit the result.",
                    file=sys.stderr,
                )
                failed = True
            else:
                print(f"{name} is up to date.")
            continue
        source.output.write_text(text, encoding="utf-8")
        print(f"Wrote {name} ({len(re.findall(r'#L[0-9]+[)]', text))} line links).")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
