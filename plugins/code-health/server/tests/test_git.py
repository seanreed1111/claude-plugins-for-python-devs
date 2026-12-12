import pytest

from codehealth.errors import CodeHealthError
from codehealth.git import GitHistory, find_repo_root, git_blob_id, parse_log
from tests.conftest import Repo


def test_parse_log_handles_plain_renamed_and_binary_entries():
    raw = "\x1eaaa 100\0\n0\t0\t\0old/a.py\0new/a.py\0\x1ebbb 90\0\n1\t2\tb.py\0-\t-\timg.png\0"
    first, second = parse_log(raw)
    assert (first.sha, first.timestamp) == ("aaa", 100)
    assert [(c.path, c.old_path) for c in first.changes] == [("new/a.py", "old/a.py")]
    assert [(c.path, c.added, c.deleted) for c in second.changes] == [("b.py", 1, 2), ("img.png", 0, 0)]


def test_blob_id_matches_git(repo: Repo):
    repo.commit({"a.py": "x = 1\n"})
    assert git_blob_id(b"x = 1\n") == repo.git("rev-parse", "HEAD:a.py").strip()


def test_files_reads_worktree_index_and_ref(repo: Repo):
    first = repo.commit({"a.py": "x = 1\n"})
    repo.write("a.py", "x = 2\n")
    repo.write("new.py", "y = 1\n")
    history = GitHistory(repo.root)
    assert set(history.files(None)) == {"a.py", "new.py"}
    assert set(history.files(":")) == {"a.py"}
    assert history.files(first)["a.py"] == git_blob_id(b"x = 1\n")
    assert history.files(None)["a.py"] == git_blob_id(b"x = 2\n")


def test_read_blobs_batches_and_skips_missing(repo: Repo):
    repo.commit({"a.py": "x = 1\n", "b.py": "y = 2\n"})
    history = GitHistory(repo.root)
    blobs = history.files("HEAD")
    out = history.read_blobs([blobs["a.py"], "0" * 40, blobs["b.py"]])
    assert out == {blobs["a.py"]: b"x = 1\n", blobs["b.py"]: b"y = 2\n"}


def test_diff_reports_worktree_staged_and_renames(repo: Repo):
    base = repo.commit({"a.py": "x = 1\n", "b.py": "y = 1\n" * 20})
    repo.git("mv", "b.py", "c.py")
    repo.write("a.py", "x = 2\n")
    repo.write("untracked.py", "z = 1\n")
    history = GitHistory(repo.root)
    worktree = {(e.status, e.path, e.old_path) for e in history.diff(base, None)}
    assert worktree == {("modified", "a.py", None), ("renamed", "c.py", "b.py"), ("added", "untracked.py", None)}
    staged = {(e.status, e.path) for e in history.diff(base, ":")}
    assert staged == {("renamed", "c.py")}


def test_not_a_repo(tmp_path):
    with pytest.raises(CodeHealthError) as err:
        find_repo_root(tmp_path)
    assert err.value.code == "CH001"


def test_resolve_unknown_ref_raises_with_code(repo: Repo):
    repo.commit({"a.py": "x = 1\n"})
    with pytest.raises(CodeHealthError) as err:
        GitHistory(repo.root).resolve("nope")
    assert err.value.code == "CH002"
