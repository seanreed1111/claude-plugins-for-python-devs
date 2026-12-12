"""Regression tests for the sharp edges listed in docs/ARCHITECTURE.md (fixed December 2026)."""

import sqlite3

import pytest

from codehealth.analyzer import PythonAnalyzer
from codehealth.cache import SqliteCache, open_cache
from codehealth.config import Thresholds
from codehealth.errors import CodeHealthError
from codehealth.models import FileHealth
from codehealth.protocols import Commit, FileChange
from tests import samples
from tests.conftest import Repo
from tests.fakes import FakeCache, FakeHistory
from tests.test_analysis import service_over

PROPERTY = """\
class C:
    @property
    def x(self):
        return 1

    @x.setter
    def x(self, v):
        if v:
            if v > 1:
                if v > 2:
                    if v > 3:
                        pass
"""

PROPERTY_GETTER_NESTED = PROPERTY.replace(
    "        return 1\n",
    "        if self:\n            if self:\n                if self:\n                    if self:\n                        return 1\n"
    "        return 1\n",
)


def test_explicit_paths_respect_exclude(repo: Repo):
    repo.commit(
        {
            "pyproject.toml": '[tool.codehealth]\nexclude = ["vendor/**"]\n',
            "src/a.py": samples.CLEAN,
            "vendor/b.py": samples.CLEAN,
        }
    )
    service = repo.service()
    assert service.review(["vendor/b.py"]).files_analysed == 0
    assert service.review(["**/*.py"]).files_analysed == 1
    assert [f.path for f in service.review(["./src/"]).files] == ["src/a.py"]


def test_bracket_globs_select_files(repo: Repo):
    repo.commit({"src/a.py": samples.CLEAN, "src/b.py": samples.CLEAN, "src/c.py": samples.CLEAN})
    assert {f.path for f in repo.service().review(["src/[ab].py"]).files} == {"src/a.py", "src/b.py"}


def test_repeated_qualified_names_are_numbered():
    health = PythonAnalyzer().analyze("pkg/m.py", PROPERTY, Thresholds())
    assert [f.name for f in health.functions] == ["C.x", "C.x#2"]
    assert [s.function for s in health.smells] == ["C.x#2"]


def test_delta_names_the_smell_in_a_property_getter(repo: Repo):
    repo.commit({"pkg/m.py": PROPERTY})
    repo.write("pkg/m.py", PROPERTY_GETTER_NESTED)
    (file,) = repo.service().delta().files
    assert file.verdict == "fail"
    assert [(s.kind.value, s.function) for s in file.smells_added] == [("deep_nesting", "C.x")]


@pytest.mark.parametrize("since", ["garbage", "foo bar", "now"])
def test_unreadable_since_is_an_error(repo: Repo, since: str):
    repo.commit({"a.py": samples.CLEAN})
    service = repo.service()
    with pytest.raises(CodeHealthError) as exc:
        service.hotspots(since=since)
    assert exc.value.code == "CH004"
    with pytest.raises(CodeHealthError):
        service.coupling(since=since)


def test_readable_since_still_works(repo: Repo):
    repo.commit({"a.py": samples.CLEAN})
    for since in ["10 years ago", "2001-01-01", "520.weeks.ago"]:
        assert repo.service().hotspots(since=since).since == since


def test_coupling_path_accepts_dot_slash(tmp_path):
    files = {p: "x = 1\n" for p in ("src/a.py", "src/b.py")}
    commits = [
        Commit(f"c{i}", 0, [FileChange("src/a.py", None, 1, 1), FileChange("src/b.py", None, 1, 1)]) for i in range(5)
    ]
    service = service_over(FakeHistory(files, commits), tmp_path)
    assert [(p.a, p.b) for p in service.coupling(path="./src/a.py").pairs] == [("src/a.py", "src/b.py")]
    assert service.coupling(path="./src/a.py").path == "src/a.py"


def test_open_cache_reuses_one_connection(tmp_path):
    first = open_cache(tmp_path / "cache", tmp_path, enabled=True)
    second = open_cache(tmp_path / "cache", tmp_path, enabled=True)
    assert isinstance(first, SqliteCache) and first is second


def test_sqlite_cache_commits_once_per_batch(tmp_path):
    cache = SqliteCache(tmp_path / "c.sqlite3")
    health = FileHealth(path="a.py", score=10.0, band=None, lines=1)
    for i in range(3):
        cache.put(f"blob{i}", "k", health)

    def rows_seen_by_another_connection() -> int:
        other = sqlite3.connect(tmp_path / "c.sqlite3", timeout=0.1)
        try:
            count = other.execute("SELECT COUNT(*) FROM file_health").fetchone()[0]
            assert isinstance(count, int)
            return count
        finally:
            other.close()

    assert rows_seen_by_another_connection() == 0
    cache.flush()
    assert rows_seen_by_another_connection() == 3
    cache.close()


def test_health_of_flushes_once_per_batch(repo: Repo):
    repo.commit({"a.py": samples.CLEAN, "b.py": samples.NESTED, "c.py": samples.CLEAN})
    cache = FakeCache()
    service = repo.service(cache=cache)
    service.review()
    service.review()  # all hits: nothing to write
    assert cache.flushes == 1 and len(cache.store) == 2  # a.py and c.py share one blob


def test_bulk_commits_count_only_analysed_files(tmp_path):
    files = {"core.py": samples.NESTED}
    docs = [FileChange(f"docs/p{i}.md", None, 1, 1) for i in range(40)]
    commits = [Commit("c1", 0, [FileChange("core.py", None, 1, 1), *docs])]
    result = service_over(FakeHistory(files, commits), tmp_path).hotspots()
    assert result.bulk_commits_skipped == 0
    assert [h.path for h in result.hotspots] == ["core.py"]


def test_trend_follows_a_chain_of_renames(tmp_path):
    files = {"c.py": samples.NESTED_WORSE}
    commits = [
        Commit("c3", 0, [FileChange("c.py", "b.py", 1, 1)]),
        Commit("c2", 0, [FileChange("b.py", "a.py", 1, 1)]),
    ]
    history = FakeHistory(files, commits, start={"b.py": samples.CLEAN})
    (spot,) = service_over(history, tmp_path).hotspots().hotspots
    assert (spot.path, spot.trend, spot.health_at_start) == ("c.py", "down", 10.0)
