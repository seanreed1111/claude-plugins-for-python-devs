"""Build ARCHITECTURE.md from ARCHITECTURE.src.md, resolving every code reference to its current line.

Edit ARCHITECTURE.src.md, never ARCHITECTURE.md. In the source, a code reference is written as

    {{path|needle}}      link to the one line of <path> that contains <needle>
    {{path|needle|n}}    link to the n-th such line (1-based), when the needle repeats
    {{path}}             link to the file

where path is relative to the repository root (the python-dev-toolkit plugin folder) and needle is a
literal piece of text, usually a definition such as `def edit(` or a skill heading. A reference becomes
[`path::line`](../path#Lline), a relative link that opens that line on GitHub and in a checkout.

Because lines are found by content, the links follow the code as it moves. The build fails, naming
each problem, when a file is gone, a needle is not found, or a needle matches more than one line
without an n. Fix the needle in the source (or the code) and build again.

Usage (stdlib only, Python 3.12+), from anywhere:

    python docs/build_architecture.py          # rewrite ARCHITECTURE.md
    python docs/build_architecture.py --check  # exit 1 if it is stale or broken

This is a copy of plugins/code-health/docs/build_architecture.py, kept separate on purpose so each
plugin's docs stay inside that plugin's folder.

CI runs --check, so a code change that moves a referenced line fails until ARCHITECTURE.md is rebuilt.
"""

from __future__ import annotations

import argparse
import difflib
import re
import sys
from pathlib import Path

DOCS = Path(__file__).resolve().parent
PLUGIN = DOCS.parent  # the repository root is the python-dev-toolkit plugin folder
SOURCE = DOCS / "ARCHITECTURE.src.md"
OUTPUT = DOCS / "ARCHITECTURE.md"

REF = re.compile(r"\{\{([^|{}]+?)(?:\|([^|{}]+?))?(?:\|(\d+))?\}\}")
HEADER = (
    "<!-- Generated from ARCHITECTURE.src.md by build_architecture.py. Edit the source, then run\n"
    "     python docs/build_architecture.py -->\n\n"
)


def resolve(match: re.Match[str], errors: list[str]) -> str:
    path, needle, nth = match.group(1).strip(), match.group(2), match.group(3)
    file = PLUGIN / path
    if not file.is_file():
        errors.append(f"missing file: {path}")
        return match.group(0)
    href = f"../{path}"
    if needle is None:
        return f"[`{path}`]({href})"
    hits = [
        i
        for i, line in enumerate(file.read_text(encoding="utf-8").splitlines(), start=1)
        if needle in line
    ]
    if not hits:
        errors.append(f"not found: {path} | {needle!r}")
        return match.group(0)
    if nth is None and len(hits) > 1:
        errors.append(
            f"ambiguous, lines {hits}: {path} | {needle!r} (add |n or a longer needle)"
        )
        return match.group(0)
    index = int(nth) - 1 if nth else 0
    if index >= len(hits):
        errors.append(f"occurrence {nth} of {len(hits)}: {path} | {needle!r}")
        return match.group(0)
    line = hits[index]
    return f"[`{path}::{line}`]({href}#L{line})"


def build() -> tuple[str, list[str]]:
    errors: list[str] = []
    body = REF.sub(lambda m: resolve(m, errors), SOURCE.read_text(encoding="utf-8"))
    return HEADER + body, errors


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--check",
        action="store_true",
        help="fail if ARCHITECTURE.md is stale or a reference is broken",
    )
    args = parser.parse_args(argv)
    text, errors = build()
    if errors:
        print(
            "Broken code references in ARCHITECTURE.src.md:",
            *errors,
            sep="\n  ",
            file=sys.stderr,
        )
        return 1
    current = OUTPUT.read_text(encoding="utf-8") if OUTPUT.exists() else ""
    if args.check:
        if current != text:
            diff = difflib.unified_diff(
                current.splitlines(),
                text.splitlines(),
                "ARCHITECTURE.md",
                "rebuilt",
                lineterm="",
            )
            print(*list(diff)[:40], sep="\n", file=sys.stderr)
            print(
                "\nARCHITECTURE.md is stale. Run: python docs/build_architecture.py",
                file=sys.stderr,
            )
            return 1
        print("ARCHITECTURE.md is up to date.")
        return 0
    OUTPUT.write_text(text, encoding="utf-8")
    print(
        f"Wrote {OUTPUT.relative_to(PLUGIN)} ({len(re.findall(r'#L[0-9]+[)]', text))} line links)."
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
