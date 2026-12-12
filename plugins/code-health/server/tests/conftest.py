from __future__ import annotations

import os
import subprocess
from dataclasses import dataclass
from pathlib import Path

import pytest

from codehealth.analysis import CodeHealth
from codehealth.analyzer import PythonAnalyzer
from codehealth.config import load_settings
from tests.fakes import FakeCache


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


@pytest.fixture(autouse=True)
def isolated_cache(tmp_path_factory: pytest.TempPathFactory, monkeypatch: pytest.MonkeyPatch) -> Path:
    cache_dir = tmp_path_factory.mktemp("cache")
    monkeypatch.setenv("CODEHEALTH_CACHE_DIR", str(cache_dir))
    return cache_dir


@dataclass
class Repo:
    root: Path
    clock: int = 1_790_000_000

    def git(self, *args: str) -> str:
        env = {
            **os.environ,
            "GIT_AUTHOR_NAME": "t",
            "GIT_AUTHOR_EMAIL": "t@example.com",
            "GIT_COMMITTER_NAME": "t",
            "GIT_COMMITTER_EMAIL": "t@example.com",
            "GIT_AUTHOR_DATE": f"@{self.clock} +0000",
            "GIT_COMMITTER_DATE": f"@{self.clock} +0000",
        }
        return subprocess.run(
            ["git", "-C", str(self.root), *args], capture_output=True, text=True, check=True, env=env
        ).stdout

    def write(self, path: str, text: str) -> None:
        full = self.root / path
        full.parent.mkdir(parents=True, exist_ok=True)
        full.write_text(text)

    def commit(self, files: dict[str, str], message: str = "change", days_later: int = 1) -> str:
        for path, text in files.items():
            self.write(path, text)
        self.clock += days_later * 86_400
        self.git("add", "-A")
        self.git("commit", "-q", "--no-verify", "-m", message)
        return self.git("rev-parse", "HEAD").strip()

    def service(self, cache: FakeCache | None = None, **overrides: object) -> CodeHealth:
        from codehealth.git import GitHistory

        return CodeHealth(
            repo=str(self.root),
            settings=load_settings(self.root, **overrides),
            history=GitHistory(self.root),
            analyzer=PythonAnalyzer(),
            cache=cache or FakeCache(),
        )


@pytest.fixture
def repo(tmp_path: Path) -> Repo:
    root = tmp_path / "repo"
    root.mkdir()
    r = Repo(root)
    r.git("init", "-q", "-b", "main")
    r.git("config", "commit.gpgsign", "false")
    return r
