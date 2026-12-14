"""The only module that reads configuration: CODEHEALTH_* env vars, then [tool.codehealth] in the
analysed repo's pyproject.toml, then defaults. A repo with no config still works."""

from __future__ import annotations

import hashlib
import json
from contextvars import ContextVar
from pathlib import Path
from typing import Literal, Self, override

from pydantic import BaseModel, Field, ValidationError, model_validator
from pydantic_settings import (
    BaseSettings,
    PydanticBaseSettingsSource,
    PyprojectTomlConfigSettingsSource,
    SettingsConfigDict,
)

from codehealth.errors import bad_config

_REPO_ROOT: ContextVar[Path | None] = ContextVar("codehealth_repo_root", default=None)

DEFAULT_EXCLUDE = [
    "**/.venv/**",
    "**/venv/**",
    "**/node_modules/**",
    "**/migrations/**",
    "**/build/**",
    "**/dist/**",
    "**/__pycache__/**",
]


class Thresholds(BaseModel):
    """Smell thresholds. Defaults are the intent doc's, not CodeScene's."""

    model_config = {"extra": "forbid"}

    cyclomatic: int = Field(default=9, description="Complex method when cyclomatic complexity is over this")
    nesting: int = Field(default=4, description="Deep nesting when depth reaches this")
    bumps: int = Field(default=2, description="Bumpy road when this many separate blocks reach depth 2")
    bool_ops: int = Field(default=3, description="Complex conditional when one condition has this many and/or")
    function_lines: int = Field(default=70, description="Large method when longer than this")
    arguments: int = Field(default=5, description="Many arguments when more than this (self/cls excluded)")
    module_lines: int = Field(default=600, description="Large module when longer than this")
    asserts: int = Field(default=8, description="Large assertion block when a test has more consecutive asserts")
    duplicate_statements: int = Field(
        default=6,
        ge=0,
        description="Duplicate block when a change adds this many statements in a row that match code elsewhere; 0 is off",
    )


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="CODEHEALTH_",
        env_nested_delimiter="__",
        pyproject_toml_table_header=("tool", "codehealth"),
        extra="forbid",
    )

    include: list[str] = Field(default=["**/*.py"], description="Globs of files to analyse, relative to the repo root")
    exclude: list[str] = Field(default=DEFAULT_EXCLUDE, description="Globs to skip")
    hotspot_window: str = Field(default="12 months ago", description="git --since value for history")
    gate_is_fail: bool = Field(
        default=False, description="true makes `codehealth delta` exit 1 on a failed file; false only warns"
    )
    gate: Literal["warn", "fail"] | None = Field(
        default=None, description="Older name for gate_is_fail, read only when gate_is_fail is not set anywhere"
    )
    bulk_commit_files: int = Field(default=30, description="Commits touching more files are skipped as bulk changes")
    coupling_min_shared: int = 5
    coupling_min_percent: float = 30.0
    base_branches: list[str] = Field(
        default=["main", "master", "origin/main", "origin/master"],
        description="Tried in order for the default delta base (merge-base with HEAD)",
    )
    cache: bool = Field(default=True, description="Keep file results in a SQLite cache under cache_dir")
    cache_dir: Path = Field(default=Path.home() / ".cache" / "codehealth")
    thresholds: Thresholds = Thresholds()

    @model_validator(mode="after")
    def _read_older_gate(self) -> Self:
        """CODEHEALTH_GATE / gate = "warn"|"fail" still work; gate_is_fail, set in any source, wins."""
        if self.gate is not None and "gate_is_fail" not in self.model_fields_set:
            self.gate_is_fail = self.gate == "fail"
        return self

    @classmethod
    @override
    def settings_customise_sources(
        cls,
        settings_cls: type[BaseSettings],
        init_settings: PydanticBaseSettingsSource,
        env_settings: PydanticBaseSettingsSource,
        dotenv_settings: PydanticBaseSettingsSource,
        file_secret_settings: PydanticBaseSettingsSource,
    ) -> tuple[PydanticBaseSettingsSource, ...]:
        root = _REPO_ROOT.get() or Path.cwd()
        # A missing pyproject.toml reads as empty, so a repo with no config still works.
        pyproject = PyprojectTomlConfigSettingsSource(settings_cls, toml_file=root / "pyproject.toml")
        return (init_settings, env_settings, pyproject)

    def fingerprint(self) -> str:
        """Changes when anything that affects a file's score changes, so cached results stay valid."""
        payload = json.dumps(self.thresholds.model_dump(), sort_keys=True)
        return hashlib.sha256(payload.encode()).hexdigest()[:16]


def load_settings(repo_root: Path, **overrides: object) -> Settings:
    """Settings for one repo: overrides, then env, then that repo's [tool.codehealth]."""
    token = _REPO_ROOT.set(repo_root)
    try:
        return Settings(**overrides)  # ty: ignore[invalid-argument-type]
    except ValidationError as exc:
        raise bad_config(str(exc).replace("\n", " ")) from exc
    finally:
        _REPO_ROOT.reset(token)


class LaunchEnv(BaseSettings):
    """Variables the host sets when it starts the server; read here so nothing else touches os.environ."""

    model_config = SettingsConfigDict(extra="ignore")

    claude_project_dir: Path | None = None
