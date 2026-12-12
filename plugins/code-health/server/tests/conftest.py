from __future__ import annotations

import os
import shutil
import subprocess
from collections.abc import Iterator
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


GIT_SETTINGS = {
    "core.autocrlf": "false",  # the machine's setting must not change blob ids
    "core.fsync": "none",  # throwaway repos: skip the disk flush on every commit
    "gc.auto": "0",
    "commit.gpgsign": "false",
    "init.defaultBranch": "main",
}


@pytest.fixture(scope="session", autouse=True)
def git_environment(tmp_path_factory: pytest.TempPathFactory) -> Iterator[None]:
    """Make every git process the tests start, including the ones codehealth starts, independent
    of the machine's git configuration, and cheaper. Settings go in through environment variables,
    so no test pays for `git config` processes."""
    empty_config = tmp_path_factory.mktemp("git-config") / "gitconfig"
    empty_config.write_text("", encoding="utf-8")
    env = {
        "GIT_CONFIG_GLOBAL": str(empty_config),
        "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_CONFIG_COUNT": str(len(GIT_SETTINGS)),
    }
    for number, (key, value) in enumerate(GIT_SETTINGS.items()):
        env[f"GIT_CONFIG_KEY_{number}"] = key
        env[f"GIT_CONFIG_VALUE_{number}"] = value
    with pytest.MonkeyPatch.context() as patch:
        for name, value in env.items():
            patch.setenv(name, value)
        yield


@pytest.fixture(scope="session")
def repo_template(tmp_path_factory: pytest.TempPathFactory, git_environment: None) -> Path:
    """One empty repository, made once and copied for each test: copying it is about ten times
    cheaper than `git init`. An empty template folder leaves out the sample hooks."""
    no_hooks = tmp_path_factory.mktemp("git-template")
    template = tmp_path_factory.mktemp("repo-template")
    subprocess.run(["git", "init", "-q", f"--template={no_hooks}", str(template)], check=True, capture_output=True)
    return template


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
        # newline="": write the text as given. Path.write_text turns "\n" into "\r\n" on Windows,
        # which would change the blob id the tests compare against.
        full.write_text(text, encoding="utf-8", newline="")

    def head(self) -> str:
        """The commit HEAD points at, read from the files, without a git process."""
        git_dir = self.root / ".git"
        head = (git_dir / "HEAD").read_text(encoding="utf-8").strip()
        if head.startswith("ref: "):
            ref = git_dir / head.removeprefix("ref: ")
            if ref.is_file():
                return ref.read_text(encoding="utf-8").strip()
            return self.git("rev-parse", "HEAD").strip()  # a packed ref
        return head

    def commit(self, files: dict[str, str], message: str = "change", days_later: int = 1) -> str:
        for path, text in files.items():
            self.write(path, text)
        self.clock += days_later * 86_400
        self.git("add", "-A")
        self.git("commit", "-q", "--no-verify", "-m", message)
        return self.head()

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
def repo(tmp_path: Path, repo_template: Path) -> Repo:
    root = tmp_path / "repo"
    shutil.copytree(repo_template, root)
    return Repo(root)
