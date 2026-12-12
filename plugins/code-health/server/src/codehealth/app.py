"""Composition root: the one place adapters are chosen and wired."""

from __future__ import annotations

from pathlib import Path

from codehealth.analysis import CodeHealth
from codehealth.analyzer import PythonAnalyzer
from codehealth.cache import open_cache
from codehealth.config import load_settings
from codehealth.git import GitHistory, find_repo_root


def build(repo: str | Path = ".", **overrides: object) -> CodeHealth:
    root = find_repo_root(Path(repo).expanduser().resolve())
    settings = load_settings(root, **overrides)
    return CodeHealth(
        repo=str(root),
        settings=settings,
        history=GitHistory(root),
        analyzer=PythonAnalyzer(),
        cache=open_cache(settings.cache_dir, root, settings.cache),
    )
