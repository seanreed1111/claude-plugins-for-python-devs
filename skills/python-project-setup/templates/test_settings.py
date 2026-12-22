"""Tests for the settings waterfall in templates/settings.py: one test per case in SKILL.md section 4.

Copy to src/<pkg>/tests/test_settings.py and rename yourpkg and YOURPKG_. These are the only
tests that set environment variables, with monkeypatch, which puts the old values back.
Every fake secret contains FAKEFAKEFAKE. Checked with pydantic-settings 2.16.4 and pytest 9.2.0.
"""

from pathlib import Path

import pytest

from yourpkg.settings import DOTENV_SEARCH_DEPTH, Settings

CODE_KEY = "code-FAKEFAKEFAKE"
DOTENV_KEY = "dotenv-FAKEFAKEFAKE"
ENV_KEY = "env-FAKEFAKEFAKE"


@pytest.fixture(autouse=True)
def isolated(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Run every test in an empty folder, with no YOURPKG_ variables and no upward search.

    A stray .env in an ancestor of tmp_path, or a variable in the developer's shell, can't
    leak in. Tests of the upward search raise env_file_depth again.
    """
    for name in ("YOURPKG_API_KEY", "YOURPKG_SOURCE"):
        monkeypatch.delenv(name, raising=False)
    set_search_depth(monkeypatch, 0)
    monkeypatch.chdir(tmp_path)
    return tmp_path


def set_search_depth(monkeypatch: pytest.MonkeyPatch, depth: int) -> None:
    """Patch Settings.model_config's env_file_depth; monkeypatch restores it after the test."""
    monkeypatch.setattr(
        Settings, "model_config", {**Settings.model_config, "env_file_depth": depth}
    )


def search_upward(
    monkeypatch: pytest.MonkeyPatch, depth: int = DOTENV_SEARCH_DEPTH
) -> None:
    set_search_depth(monkeypatch, depth)


def api_key(settings: Settings) -> str | None:
    return None if settings.api_key is None else settings.api_key.get_secret_value()


def test_dotenv_beats_a_code_argument(isolated: Path) -> None:
    (isolated / ".env").write_text(f"YOURPKG_API_KEY={DOTENV_KEY}\n")

    assert api_key(Settings(api_key=CODE_KEY)) == DOTENV_KEY


def test_real_environment_beats_dotenv(
    isolated: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (isolated / ".env").write_text(f"YOURPKG_API_KEY={DOTENV_KEY}\n")
    monkeypatch.setenv("YOURPKG_API_KEY", ENV_KEY)

    assert api_key(Settings()) == ENV_KEY


def test_dotenv_in_a_parent_folder_is_found(
    isolated: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (isolated / ".env").write_text(f"YOURPKG_API_KEY={DOTENV_KEY}\n")
    child = isolated / "a" / "b"
    child.mkdir(parents=True)
    monkeypatch.chdir(child)
    search_upward(monkeypatch)

    assert api_key(Settings()) == DOTENV_KEY


def test_nearest_dotenv_wins_and_files_are_not_merged(
    isolated: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (isolated / ".env").write_text(
        "YOURPKG_SOURCE=jsonl\nYOURPKG_API_KEY=parent-FAKEFAKEFAKE\n"
    )
    child = isolated / "child"
    child.mkdir()
    (child / ".env").write_text(f"YOURPKG_API_KEY={DOTENV_KEY}\n")
    monkeypatch.chdir(child)
    search_upward(monkeypatch)

    settings = Settings()

    assert api_key(settings) == DOTENV_KEY
    assert settings.source == "fake"  # the parent's YOURPKG_SOURCE is not merged in


def test_search_stops_at_the_depth_limit(
    isolated: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (isolated / ".env").write_text(f"YOURPKG_API_KEY={DOTENV_KEY}\n")
    child = isolated / "a" / "b"
    child.mkdir(parents=True)
    monkeypatch.chdir(child)
    search_upward(monkeypatch, depth=1)  # looks in child and a/, not in isolated/

    assert api_key(Settings()) is None


def test_missing_dotenv_is_fine(isolated: Path) -> None:
    assert not (isolated / ".env").exists()

    assert api_key(Settings()) is None


def test_empty_value_counts_as_unset(isolated: Path) -> None:
    (isolated / ".env").write_text("YOURPKG_API_KEY=\n")

    assert api_key(Settings(api_key=CODE_KEY)) == CODE_KEY


def test_non_utf8_dotenv_fails_at_startup(isolated: Path) -> None:
    (isolated / ".env").write_bytes(b"YOURPKG_API_KEY=\xff\xfeFAKEFAKEFAKE\n")

    with pytest.raises(UnicodeDecodeError):
        Settings()
