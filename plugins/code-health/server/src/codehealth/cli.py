"""`codehealth review|delta|hotspots|coupling|mcp`. The CLI is a pydantic-settings model, so every
option is a flag; repo config still comes from that repo's [tool.codehealth]."""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field
from pydantic_settings import BaseSettings, CliApp, CliPositionalArg, CliSubCommand, SettingsConfigDict, get_subcommand

from codehealth.app import build
from codehealth.errors import CodeHealthError
from codehealth.logging_setup import configure_logging

Format = Literal["text", "json"]


class Review(BaseModel):
    """Score Python files (default: every included file)."""

    paths: CliPositionalArg[list[str]] = Field(default_factory=list)
    ref: str | None = Field(default=None, description="Read a git ref instead of the working tree")
    detail: bool = False
    limit: int = 20
    format: Format = "text"


class Delta(BaseModel):
    """Did a change make code worse? Exits 1 on a failed file with --gate-is-fail."""

    base: str | None = Field(default=None, description="Default: merge-base of HEAD with main")
    target: str = Field(default="worktree", description="worktree, staged or a git ref")
    staged: bool = Field(default=False, description="Shorthand for --target staged")
    gate_is_fail: bool | None = Field(
        default=None, description="Exit 1 on a failed file; overrides [tool.codehealth] gate_is_fail"
    )
    gate: Literal["warn", "fail"] | None = Field(default=None, description="Older form of --gate-is-fail")
    detail: bool = False
    format: Format = "text"


class Hotspots(BaseModel):
    """Often-changed, unhealthy files."""

    since: str | None = None
    limit: int = 10
    path_glob: str | None = None
    format: Format = "text"


class Coupling(BaseModel):
    """Files that change together, and source changed without its tests."""

    path: str | None = None
    since: str | None = None
    min_shared: int | None = None
    min_percent: float | None = None
    limit: int = 20
    format: Format = "text"


class Mcp(BaseModel):
    """Run the stdio MCP server."""


class Cli(BaseSettings):
    """Code health, hotspots and change coupling for a Python git repo."""

    model_config = SettingsConfigDict(cli_prog_name="codehealth", cli_kebab_case=True, cli_implicit_flags=True)

    repo: Path = Field(default=Path("."), description="Repo to analyse")
    log_level: str = Field(default="WARNING", description="stderr log level")
    review: CliSubCommand[Review]
    delta: CliSubCommand[Delta]
    hotspots: CliSubCommand[Hotspots]
    coupling: CliSubCommand[Coupling]
    mcp: CliSubCommand[Mcp]

    def cli_cmd(self) -> None:
        configure_logging(self.log_level)
        cmd = get_subcommand(self)
        if isinstance(cmd, Mcp):
            from codehealth.server import run

            explicit = str(self.repo) if self.repo != Path(".") else None
            run(explicit)
            return
        if not isinstance(cmd, BaseModel):
            return
        try:
            code = self._run(cmd)
        except CodeHealthError as exc:
            print(f"codehealth: {exc}", file=sys.stderr)
            code = 2
        if code:
            raise SystemExit(code)

    def _run(self, cmd: BaseModel) -> int:
        if isinstance(cmd, Review):
            result = build(self.repo).review(cmd.paths or None, ref=cmd.ref, detail=cmd.detail, limit=cmd.limit)
            _emit(result, cmd.format)
            return 0
        if isinstance(cmd, Delta):
            overrides = _gate_override(cmd)
            target = "staged" if cmd.staged else cmd.target
            delta = build(self.repo, **overrides).delta(base=cmd.base, target=target, detail=cmd.detail)
            _emit(delta, cmd.format)
            return 1 if delta.gate == "fail" and delta.verdict == "fail" else 0
        if isinstance(cmd, Hotspots):
            _emit(build(self.repo).hotspots(since=cmd.since, limit=cmd.limit, path_glob=cmd.path_glob), cmd.format)
            return 0
        if isinstance(cmd, Coupling):
            result = build(self.repo).coupling(
                path=cmd.path, since=cmd.since, min_shared=cmd.min_shared, min_percent=cmd.min_percent, limit=cmd.limit
            )
            _emit(result, cmd.format)
            return 0
        return 0


def _gate_override(cmd: Delta) -> dict[str, bool]:
    """--gate-is-fail / --no-gate-is-fail, else the older --gate warn|fail, else the repo's config."""
    if cmd.gate_is_fail is not None:
        return {"gate_is_fail": cmd.gate_is_fail}
    if cmd.gate is not None:
        return {"gate_is_fail": cmd.gate == "fail"}
    return {}


def _emit(result: BaseModel, fmt: Format) -> None:
    if fmt == "json":
        print(result.model_dump_json(indent=2))
    else:
        print(getattr(result, "summary", result.model_dump_json(indent=2)))


def main(argv: list[str] | None = None) -> None:
    CliApp.run(Cli, cli_args=argv if argv is not None else sys.argv[1:])
