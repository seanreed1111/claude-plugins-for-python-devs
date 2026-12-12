"""HistorySource over the git CLI. Git is a subprocess, not pydriller or GitPython, to keep installs light."""

from __future__ import annotations

import hashlib
import subprocess
import time
from pathlib import Path

import structlog

from codehealth.errors import bad_since, git_failed, not_a_repo
from codehealth.protocols import Commit, DiffEntry, FileChange

log = structlog.get_logger(__name__)

WORKTREE: None = None
INDEX = ":"
_STATUS = {"A": "added", "M": "modified", "R": "renamed", "D": "deleted", "C": "added", "T": "modified"}


def git_blob_id(data: bytes) -> str:
    """The id git would give this content, so working-tree files share cache entries with commits."""
    return hashlib.sha1(b"blob %d\0" % len(data) + data, usedforsecurity=False).hexdigest()


def find_repo_root(path: Path) -> Path:
    start = path if path.is_dir() else path.parent
    try:
        out = subprocess.run(
            ["git", "-C", str(start), "rev-parse", "--show-toplevel"],
            capture_output=True,
            text=True,
            check=True,
        )
    except (subprocess.CalledProcessError, FileNotFoundError, NotADirectoryError) as exc:
        raise not_a_repo(str(path)) from exc
    return Path(out.stdout.strip())


class GitHistory:
    def __init__(self, root: Path) -> None:
        self.root = root

    def _run(self, *args: str, check: bool = True, input_: bytes | None = None) -> bytes:
        proc = subprocess.run(
            ["git", "-c", "core.quotepath=off", "-C", str(self.root), *args],
            capture_output=True,
            input=input_,
            check=False,
        )
        if check and proc.returncode != 0:
            raise git_failed(list(args), proc.stderr.decode(errors="replace"))
        return proc.stdout if proc.returncode == 0 else b""

    def files(self, ref: str | None) -> dict[str, str]:
        if ref is WORKTREE:
            raw = self._run("ls-files", "-z", "--cached", "--others", "--exclude-standard")
            out: dict[str, str] = {}
            for path in sorted({p for p in raw.decode().split("\0") if p}):
                full = self.root / path
                if full.is_file():
                    out[path] = git_blob_id(full.read_bytes())
            return out
        if ref == INDEX:
            raw = self._run("ls-files", "-z", "--stage")
            entries = (line.split("\t", 1) for line in raw.decode().split("\0") if line)
            return {path: meta.split()[1] for meta, path in entries}
        raw = self._run("ls-tree", "-r", "-z", self.resolve(ref))
        result: dict[str, str] = {}
        for line in raw.decode().split("\0"):
            if not line:
                continue
            meta, path = line.split("\t", 1)
            _mode, kind, blob = meta.split()
            if kind == "blob":
                result[path] = blob
        return result

    def read_blobs(self, blob_ids: list[str]) -> dict[str, bytes]:
        wanted = list(dict.fromkeys(blob_ids))
        if not wanted:
            return {}
        raw = self._run("cat-file", "--batch", input_=("\n".join(wanted) + "\n").encode())
        out: dict[str, bytes] = {}
        pos = 0
        for blob in wanted:
            nl = raw.index(b"\n", pos)
            header = raw[pos:nl].decode().split()
            pos = nl + 1
            if len(header) < 3 or header[1] == "missing":
                continue
            size = int(header[2])
            out[blob] = raw[pos : pos + size]
            pos += size + 1
        return out

    def read_worktree(self, path: str) -> bytes | None:
        full = self.root / path
        return full.read_bytes() if full.is_file() else None

    def blob_at(self, ref: str | None, path: str) -> str | None:
        if ref is WORKTREE:
            data = self.read_worktree(path)
            return git_blob_id(data) if data is not None else None
        spec = f":{path}" if ref == INDEX else f"{ref}:{path}"
        out = self._run("rev-parse", "--verify", "--quiet", spec, check=False).decode().strip()
        return out or None

    def resolve(self, ref: str) -> str:
        return self._run("rev-parse", "--verify", f"{ref}^{{commit}}").decode().strip()

    def try_resolve(self, ref: str) -> str | None:
        out = self._run("rev-parse", "--verify", "--quiet", f"{ref}^{{commit}}", check=False)
        return out.decode().strip() or None

    def merge_base(self, a: str, b: str) -> str | None:
        return self._run("merge-base", a, b, check=False).decode().strip() or None

    def diff(self, base: str, target: str | None) -> list[DiffEntry]:
        args = ["diff", "--name-status", "-z", "-M"]
        if target == INDEX:
            args += ["--cached", base]
        elif target is WORKTREE:
            args.append(base)
        else:
            args += [base, target]
        tokens = self._run(*args).decode().split("\0")
        entries: list[DiffEntry] = []
        i = 0
        while i < len(tokens) and tokens[i]:
            code = tokens[i][0]
            if code in "RC":
                old, new = tokens[i + 1], tokens[i + 2]
                status = "renamed" if code == "R" else "added"
                entries.append(DiffEntry(status, new, old))
                i += 3
            else:
                entries.append(DiffEntry(_STATUS.get(code, "modified"), tokens[i + 1]))  # ty: ignore[invalid-argument-type]
                i += 2
        if target is WORKTREE:
            untracked = self._run("ls-files", "-z", "--others", "--exclude-standard").decode().split("\0")
            entries.extend(DiffEntry("added", p) for p in untracked if p)
        return entries

    def check_since(self, since: str) -> None:
        """git reads a date it can't parse as now, which silently empties the window; refuse that instead."""
        out = self._run("rev-parse", f"--since={since}", check=False).decode().strip()
        stamp = out.removeprefix("--max-age=")
        if not stamp.isdigit() or int(stamp) >= time.time() - 60:
            raise bad_since(since)

    def log(self, since: str) -> list[Commit]:
        self.check_since(since)
        raw = self._run(
            "log",
            "--no-merges",
            "-M",
            "--numstat",
            "-z",
            f"--since={since}",
            "--format=%x1e%H %at",
            "HEAD",
            check=False,
        ).decode(errors="replace")
        return parse_log(raw)

    def commit_before(self, since: str) -> str | None:
        out = self._run("rev-list", "-1", f"--before={since}", "HEAD", check=False)
        return out.decode().strip() or None

    def is_shallow(self) -> bool:
        return self._run("rev-parse", "--is-shallow-repository", check=False).decode().strip() == "true"


def parse_log(raw: str) -> list[Commit]:
    """Parse `git log --numstat -z --format=%x1e%H %at`, renames as old -> new."""
    commits: list[Commit] = []
    for record in raw.split("\x1e"):
        if not record.strip():
            continue
        header, _, body = record.partition("\0")
        sha, _, ts = header.strip().partition(" ")
        tokens = body.lstrip("\n").split("\0")
        changes: list[FileChange] = []
        i = 0
        while i < len(tokens):
            token = tokens[i].lstrip("\n")
            if not token:
                i += 1
                continue
            parts = token.split("\t")
            added = int(parts[0]) if parts[0].isdigit() else 0
            deleted = int(parts[1]) if parts[1].isdigit() else 0
            if len(parts) >= 3 and parts[2]:
                changes.append(FileChange(parts[2], None, added, deleted))
                i += 1
            else:
                changes.append(FileChange(tokens[i + 2], tokens[i + 1], added, deleted))
                i += 3
        commits.append(Commit(sha, int(ts or 0), changes))
    return commits
