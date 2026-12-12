"""One error type with a stable code and a remediation, so Claude and the CLI can act on it."""

from __future__ import annotations


class CodeHealthError(Exception):
    def __init__(self, code: str, message: str, remediation: str) -> None:
        super().__init__(f"{code}: {message} Fix: {remediation}")
        self.code = code
        self.message = message
        self.remediation = remediation


def not_a_repo(path: str) -> CodeHealthError:
    return CodeHealthError(
        "CH001",
        f"{path} is not inside a git repository.",
        "Run codehealth from a git checkout, or pass repo / --repo with its path.",
    )


def git_failed(args: list[str], stderr: str) -> CodeHealthError:
    return CodeHealthError(
        "CH002",
        f"git {' '.join(args)} failed: {stderr.strip()[:300]}",
        "Check that the ref or path exists (git log, git branch -a).",
    )


def bad_config(detail: str) -> CodeHealthError:
    return CodeHealthError(
        "CH003",
        f"[tool.codehealth] in pyproject.toml is invalid: {detail}",
        "Fix or remove the setting; every key has a default.",
    )
