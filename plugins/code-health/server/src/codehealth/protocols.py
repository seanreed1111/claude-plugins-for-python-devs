"""The three seams the core reaches the outside world through, so each adapter can be swapped or faked."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal, Protocol

from codehealth.config import Thresholds
from codehealth.models import FileHealth


@dataclass(frozen=True)
class FileChange:
    path: str
    old_path: str | None
    added: int
    deleted: int


@dataclass(frozen=True)
class Commit:
    sha: str
    timestamp: int
    changes: list[FileChange] = field(default_factory=list)


@dataclass(frozen=True)
class DiffEntry:
    status: Literal["added", "modified", "renamed", "deleted"]
    path: str
    old_path: str | None = None


class LanguageAnalyzer(Protocol):
    version: str

    def analyze(self, path: str, source: str, thresholds: Thresholds) -> FileHealth: ...


class HistorySource(Protocol):
    """Files and history of one repository. ref None means the working tree; ':' means the index."""

    def files(self, ref: str | None) -> dict[str, str]:
        """Path to blob id for every file at ref."""
        ...

    def read_blobs(self, blob_ids: list[str]) -> dict[str, bytes]: ...

    def read_worktree(self, path: str) -> bytes | None: ...

    def blob_at(self, ref: str | None, path: str) -> str | None: ...

    def resolve(self, ref: str) -> str: ...

    def try_resolve(self, ref: str) -> str | None: ...

    def merge_base(self, a: str, b: str) -> str | None: ...

    def diff(self, base: str, target: str | None) -> list[DiffEntry]:
        """Changes from base to target: None for the working tree, ':' for the index, else a ref."""
        ...

    def log(self, since: str) -> list[Commit]:
        """Non-merge commits since a git date, newest first. Raises CH004 for a date git can't read."""
        ...

    def commit_before(self, since: str) -> str | None: ...

    def is_shallow(self) -> bool: ...


class Cache(Protocol):
    def get(self, blob_id: str, key: str) -> FileHealth | None: ...

    def put(self, blob_id: str, key: str, health: FileHealth) -> None: ...

    def flush(self) -> None:
        """Make the puts so far durable; called once per batch."""
        ...
