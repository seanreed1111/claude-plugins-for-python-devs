"""Glob matching for repo-relative POSIX paths, with ** spanning directories (Python 3.12 safe)."""

from __future__ import annotations

import re
from functools import lru_cache


@lru_cache(maxsize=256)
def _compile(pattern: str) -> re.Pattern[str]:
    out: list[str] = []
    i = 0
    while i < len(pattern):
        if pattern.startswith("**/", i):
            out.append("(?:.*/)?")
            i += 3
        elif pattern.startswith("**", i):
            out.append(".*")
            i += 2
        elif pattern[i] == "*":
            out.append("[^/]*")
            i += 1
        elif pattern[i] == "?":
            out.append("[^/]")
            i += 1
        else:
            out.append(re.escape(pattern[i]))
            i += 1
    return re.compile("".join(out) + r"\Z")


def matches(path: str, pattern: str) -> bool:
    return _compile(pattern.removeprefix("./")).match(path) is not None


def selected(path: str, include: list[str], exclude: list[str]) -> bool:
    return any(matches(path, p) for p in include) and not any(matches(path, p) for p in exclude)


def is_glob(text: str) -> bool:
    return any(ch in text for ch in "*?[")
