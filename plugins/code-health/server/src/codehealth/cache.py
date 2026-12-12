"""File results keyed by git blob id, so identical content is never analysed twice. Nothing is written
into the repo: the SQLite file lives under ~/.cache/codehealth/<repo id>/."""

from __future__ import annotations

import hashlib
import sqlite3
import threading
from pathlib import Path

import structlog

from codehealth.models import FileHealth

log = structlog.get_logger(__name__)


class NullCache:
    def get(self, blob_id: str, key: str) -> FileHealth | None:
        return None

    def put(self, blob_id: str, key: str, health: FileHealth) -> None:
        return None

    def flush(self) -> None:
        return None


class SqliteCache:
    """Writes are batched: put() stages rows in the open transaction and flush() commits them once.

    One instance (one connection) serves every call for a database file, from any worker thread, so
    a lock serialises access."""

    def __init__(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        self.path = path
        self._lock = threading.Lock()
        self._db = sqlite3.connect(path, check_same_thread=False)
        self._db.execute(
            "CREATE TABLE IF NOT EXISTS file_health (blob TEXT, key TEXT, payload TEXT, PRIMARY KEY (blob, key))"
        )
        self._db.commit()

    def get(self, blob_id: str, key: str) -> FileHealth | None:
        with self._lock:
            row = self._db.execute(
                "SELECT payload FROM file_health WHERE blob = ? AND key = ?", (blob_id, key)
            ).fetchone()
        return FileHealth.model_validate_json(row[0]) if row else None

    def put(self, blob_id: str, key: str, health: FileHealth) -> None:
        with self._lock:
            self._db.execute(
                "INSERT OR REPLACE INTO file_health VALUES (?, ?, ?)", (blob_id, key, health.model_dump_json())
            )

    def flush(self) -> None:
        with self._lock:
            self._db.commit()

    def close(self) -> None:
        with self._lock:
            self._db.commit()
            self._db.close()


_open: dict[Path, SqliteCache] = {}
_open_lock = threading.Lock()


def open_cache(cache_dir: Path, repo_root: Path, enabled: bool) -> SqliteCache | NullCache:
    """The cache for one repo, reusing its connection across calls instead of opening one per call."""
    if not enabled:
        return NullCache()
    repo_id = hashlib.sha256(str(repo_root.resolve()).encode()).hexdigest()[:16]
    path = (cache_dir / repo_id / "cache.sqlite3").resolve()
    with _open_lock:
        if path in _open:
            return _open[path]
        try:
            cache = SqliteCache(path)
        except (OSError, sqlite3.Error) as exc:
            log.warning("cache_unavailable", error=str(exc), cache_dir=str(cache_dir))
            return NullCache()
        _open[path] = cache
        return cache
