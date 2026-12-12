"""In-memory stand-ins for the Protocols."""

from __future__ import annotations

from codehealth.git import git_blob_id
from codehealth.models import FileHealth
from codehealth.protocols import Commit, DiffEntry


class FakeCache:
    def __init__(self) -> None:
        self.store: dict[tuple[str, str], FileHealth] = {}
        self.gets = 0
        self.hits = 0
        self.flushes = 0

    def get(self, blob_id: str, key: str) -> FileHealth | None:
        self.gets += 1
        found = self.store.get((blob_id, key))
        self.hits += found is not None
        return found

    def put(self, blob_id: str, key: str, health: FileHealth) -> None:
        self.store[(blob_id, key)] = health

    def flush(self) -> None:
        self.flushes += 1


class FakeHistory:
    """A working tree plus a commit log; enough for hotspots and coupling."""

    def __init__(self, files: dict[str, str], commits: list[Commit], start: dict[str, str] | None = None) -> None:
        self.worktree = {p: s.encode() for p, s in files.items()}
        self.commits = commits
        self.start = {p: s.encode() for p, s in (start or {}).items()}
        self.blobs = {git_blob_id(d): d for d in [*self.worktree.values(), *self.start.values()]}

    def files(self, ref: str | None) -> dict[str, str]:
        return {p: git_blob_id(d) for p, d in self.worktree.items()}

    def read_blobs(self, blob_ids: list[str]) -> dict[str, bytes]:
        return {b: self.blobs[b] for b in blob_ids if b in self.blobs}

    def blob_at(self, ref: str | None, path: str) -> str | None:
        source = self.start if ref == "start" else self.worktree
        return git_blob_id(source[path]) if path in source else None

    def read_worktree(self, path: str) -> bytes | None:
        return self.worktree.get(path)

    def resolve(self, ref: str) -> str:
        return ref

    def try_resolve(self, ref: str) -> str | None:
        return None

    def merge_base(self, a: str, b: str) -> str | None:
        return None

    def diff(self, base: str, target: str | None) -> list[DiffEntry]:
        return []

    def log(self, since: str) -> list[Commit]:
        return self.commits

    def commit_before(self, since: str) -> str | None:
        return "start" if self.start else None

    def is_shallow(self) -> bool:
        return False
