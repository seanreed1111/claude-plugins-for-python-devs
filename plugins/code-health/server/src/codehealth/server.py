"""stdio MCP server: four read-only tools over the core analyses.

The repo is, in order: the tool's `repo` argument, `codehealth mcp --repo`, CLAUDE_PROJECT_DIR,
then the server's working directory (Claude Code starts it in the project folder).
"""

from __future__ import annotations

from collections.abc import Callable
from functools import partial
from pathlib import Path
from typing import Annotated

import anyio
import structlog
from mcp.server import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ToolAnnotations
from pydantic import Field

from codehealth.__about__ import __version__
from codehealth.analysis import CodeHealth
from codehealth.app import build
from codehealth.config import LaunchEnv
from codehealth.errors import CodeHealthError
from codehealth.models import CouplingResult, DeltaResult, HotspotsResult, ReviewResult

log = structlog.get_logger(__name__)

mcp = MCPServer(
    "codehealth",
    version=__version__,
    instructions=(
        "Code health for a local Python git repo: per-file health scores (1-10, green/yellow/red), "
        "a delta check of a change against its base, hotspots (often-changed unhealthy files) and "
        "change coupling. All tools only read. Call delta_review before a commit or PR to see if a "
        "change made code worse; call list_hotspots to find where debt costs the most."
    ),
)

READ_ONLY = ToolAnnotations(read_only_hint=True, destructive_hint=False, idempotent_hint=True, open_world_hint=False)
_default_repo: dict[str, str | None] = {"repo": None}

RepoArg = Annotated[str | None, Field(description="Path to the git repo; defaults to the project Claude Code opened")]
Detail = Annotated[bool, Field(description="Every smell and function change instead of the worst few")]


def set_default_repo(repo: str | None) -> None:
    _default_repo["repo"] = repo


def _service(repo: str | None) -> CodeHealth:
    chosen = repo or _default_repo["repo"] or LaunchEnv().claude_project_dir or Path.cwd()
    return build(chosen)


def _build_and_run[T](repo: str | None, work: Callable[[CodeHealth], T]) -> T:
    return work(_service(repo))


async def _call[T](repo: str | None, work: Callable[[CodeHealth], T]) -> T:
    """Run the build (git rev-parse, config, cache) and the analysis off the event loop; known failures
    reach Claude as tool errors."""
    try:
        return await anyio.to_thread.run_sync(partial(_build_and_run, repo, work))
    except CodeHealthError as exc:
        raise ToolError(str(exc)) from exc


@mcp.tool(annotations=READ_ONLY)
async def code_health_review(
    paths: Annotated[
        list[str] | None,
        Field(description="Files, folders or globs relative to the repo root; empty for every included file"),
    ] = None,
    ref: Annotated[str | None, Field(description="A git ref to read instead of the working tree")] = None,
    detail: Detail = False,
    limit: Annotated[int, Field(ge=1, le=500, description="Files to return, worst first")] = 20,
    repo: RepoArg = None,
) -> ReviewResult:
    """Health score (1-10) and smells for Python files: complex, deeply nested, bumpy, large or
    many-argument functions, complex conditionals, large modules and large assert blocks in tests.
    Each smell names the function, line, metric, value and threshold."""
    return await _call(repo, lambda s: s.review(paths=paths, ref=ref, detail=detail, limit=limit))


@mcp.tool(annotations=READ_ONLY)
async def delta_review(
    base: Annotated[
        str | None, Field(description="Commit or branch to compare against; default merge-base of HEAD with main")
    ] = None,
    target: Annotated[
        str, Field(description="'worktree' (uncommitted and committed changes), 'staged', or a git ref")
    ] = "worktree",
    detail: Detail = False,
    repo: RepoArg = None,
) -> DeltaResult:
    """Did this change make the code worse? Scores each changed Python file at the base and the
    target, lists smells added, made worse and fixed, and functions that got worse. Verdict per file
    and overall: fail (score dropped or a new red smell), warn (an existing smell got worse, a new file
    has smells, or the change added 6+ statements that copy code elsewhere in the repo, named in
    duplicates_added) or pass. Only the changed files are scored; other files are read once for the duplicate check
    and cached."""
    return await _call(repo, lambda s: s.delta(base=base, target=target, detail=detail))


@mcp.tool(annotations=READ_ONLY)
async def list_hotspots(
    since: Annotated[str | None, Field(description="git --since value, e.g. '6 months ago'; default 12 months")] = None,
    limit: Annotated[int, Field(ge=1, le=100)] = 10,
    path_glob: Annotated[str | None, Field(description="Only files matching this glob, e.g. 'src/**'")] = None,
    repo: RepoArg = None,
) -> HotspotsResult:
    """Where debt costs the most: Python files ranked by change frequency x (10 - health), with
    commits, churn, current health and whether health went up or down over the window. A red file
    nobody touches ranks low; a yellow file edited every week ranks high."""
    return await _call(repo, lambda s: s.hotspots(since=since, limit=limit, path_glob=path_glob))


@mcp.tool(annotations=READ_ONLY)
async def change_coupling(
    path: Annotated[str | None, Field(description="Only pairs that include this file")] = None,
    since: Annotated[str | None, Field(description="git --since value; default 12 months")] = None,
    min_shared: Annotated[int | None, Field(ge=1, description="Minimum shared commits; default 5")] = None,
    min_percent: Annotated[float | None, Field(ge=0, le=100, description="Minimum coupling %; default 30")] = None,
    limit: Annotated[int, Field(ge=1, le=200)] = 20,
    repo: RepoArg = None,
) -> CouplingResult:
    """Files that usually change together (shared commits / mean commits of the pair), and source
    files that changed in commits where their tests (tests/**/test_<name>.py) did not."""
    return await _call(
        repo, lambda s: s.coupling(path=path, since=since, min_shared=min_shared, min_percent=min_percent, limit=limit)
    )


def run(repo: str | None = None) -> None:
    set_default_repo(repo)
    log.info("codehealth_mcp_start", repo=repo, version=__version__)
    mcp.run()
