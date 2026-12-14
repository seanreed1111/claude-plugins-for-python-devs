import json

import pytest

from codehealth.cli import main
from tests import samples
from tests.conftest import Repo


def run(capsys: pytest.CaptureFixture[str], *args: str) -> tuple[int, str]:
    try:
        main(list(args))
        code = 0
    except SystemExit as exc:
        code = int(exc.code or 0)
    return code, capsys.readouterr().out


def test_review_text_and_json(repo: Repo, capsys):
    repo.commit({"a.py": samples.NESTED_WORSE})
    code, out = run(capsys, "--repo", str(repo.root), "review")
    assert code == 0 and "1 files" in out and "a.py" in out
    code, out = run(capsys, "--repo", str(repo.root), "review", "--format", "json", "a.py")
    assert json.loads(out)["files"][0]["path"] == "a.py"


@pytest.mark.parametrize(("gate_is_fail", "expected"), [("false", 0), ("true", 1)])
def test_delta_exit_code_follows_gate_is_fail(repo: Repo, capsys, gate_is_fail: str, expected: int):
    repo.commit({"a.py": samples.NESTED})
    repo.write("a.py", samples.NESTED_WORSE)
    code, out = run(capsys, "--repo", str(repo.root), "delta", "--gate-is-fail", gate_is_fail)
    assert code == expected and "**fail**" in out


@pytest.mark.parametrize(("gate", "expected"), [("warn", 0), ("fail", 1)])
def test_delta_still_takes_the_older_gate_flag(repo: Repo, capsys, gate: str, expected: int):
    repo.commit({"a.py": samples.NESTED})
    repo.write("a.py", samples.NESTED_WORSE)
    code, out = run(capsys, "--repo", str(repo.root), "delta", "--gate", gate)
    assert code == expected and "**fail**" in out


def test_delta_staged_flag(repo: Repo, capsys):
    repo.commit({"a.py": samples.NESTED})
    repo.write("a.py", samples.NESTED_WORSE)
    code, out = run(capsys, "--repo", str(repo.root), "delta", "--staged", "--gate-is-fail", "true")
    assert code == 0 and "**pass**" in out


def test_hotspots_and_coupling_commands(repo: Repo, capsys):
    repo.commit({"a.py": samples.NESTED})
    assert run(capsys, "--repo", str(repo.root), "hotspots", "--since", "10 years ago")[1].startswith("Top hotspots")
    assert "coupled pairs" in run(capsys, "--repo", str(repo.root), "coupling", "--since", "10 years ago")[1]


def test_not_a_repo_exits_2(tmp_path, capsys):
    try:
        main(["--repo", str(tmp_path), "review"])
        code = 0
    except SystemExit as exc:
        code = int(exc.code or 0)
    assert code == 2
    assert "CH001" in capsys.readouterr().err
