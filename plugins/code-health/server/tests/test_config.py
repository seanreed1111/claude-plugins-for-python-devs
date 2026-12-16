"""gate_is_fail is the true/false setting; the older gate = "warn"|"fail" is still read."""

from pathlib import Path

import pytest

from codehealth.config import load_settings
from codehealth.errors import CodeHealthError


@pytest.fixture(autouse=True)
def no_gate_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("CODEHEALTH_GATE", raising=False)
    monkeypatch.delenv("CODEHEALTH_GATE_IS_FAIL", raising=False)


def write_config(root: Path, body: str) -> None:
    (root / "pyproject.toml").write_text(f"[tool.codehealth]\n{body}\n", encoding="utf-8")


def test_the_gate_only_warns_by_default(tmp_path: Path):
    assert load_settings(tmp_path).gate_is_fail is False


@pytest.mark.parametrize(("value", "expected"), [("true", True), ("false", False)])
def test_gate_is_fail_from_the_environment(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, value: str, expected: bool):
    monkeypatch.setenv("CODEHEALTH_GATE_IS_FAIL", value)
    assert load_settings(tmp_path).gate_is_fail is expected


def test_gate_is_fail_from_pyproject(tmp_path: Path):
    write_config(tmp_path, "gate_is_fail = true")
    assert load_settings(tmp_path).gate_is_fail is True


@pytest.mark.parametrize(("gate", "expected"), [("fail", True), ("warn", False)])
def test_the_older_gate_is_still_read(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, gate: str, expected: bool):
    monkeypatch.setenv("CODEHEALTH_GATE", gate)
    assert load_settings(tmp_path).gate_is_fail is expected
    monkeypatch.delenv("CODEHEALTH_GATE")
    write_config(tmp_path, f'gate = "{gate}"')
    assert load_settings(tmp_path).gate_is_fail is expected


def test_gate_is_fail_wins_over_the_older_gate(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("CODEHEALTH_GATE", "fail")
    write_config(tmp_path, "gate_is_fail = false")
    assert load_settings(tmp_path).gate_is_fail is False


def test_a_bad_gate_value_still_fails_at_startup(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("CODEHEALTH_GATE", "fial")
    with pytest.raises(CodeHealthError):
        load_settings(tmp_path)
