import pytest

from codehealth.globs import matches, selected


@pytest.mark.parametrize(
    ("path", "pattern", "expected"),
    [
        ("a.py", "**/*.py", True),
        ("src/pkg/a.py", "**/*.py", True),
        ("src/pkg/a.py", "src/**/*.py", True),
        ("src/a.py", "src/**/*.py", True),
        ("tests/a.py", "src/**/*.py", False),
        ("src/pkg/a.py", "src/*.py", False),
        (".venv/lib/x.py", "**/.venv/**", True),
        ("app/migrations/0001.py", "**/migrations/**", True),
        ("src/pkg/legacy_x.py", "src/pkg/legacy_*.py", True),
        ("src/a.pyc", "**/*.py", False),
        ("src/a.py", "src/[ab].py", True),
        ("src/c.py", "src/[ab].py", False),
        ("src/c.py", "src/[!ab].py", True),
        ("src/a.py", "src/[!ab].py", False),
        ("src/x7.py", "src/x[0-9].py", True),
        ("src/a/b.py", "src[/]a/b.py", False),
        ("src/[a.py", "src/[a.py", True),
    ],
)
def test_matches(path: str, pattern: str, expected: bool):
    assert matches(path, pattern) is expected


def test_selected_applies_exclude_after_include():
    assert selected("src/a.py", ["**/*.py"], ["**/.venv/**"])
    assert not selected(".venv/a.py", ["**/*.py"], ["**/.venv/**"])
