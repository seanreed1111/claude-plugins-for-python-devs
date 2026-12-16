"""Result models shared by the analyses, the MCP server and the CLI.

Every result carries a short markdown `summary` so Claude can quote it, plus the structured
fields a skill reasons over.
"""

from __future__ import annotations

from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, Field


class Band(StrEnum):
    GREEN = "green"
    YELLOW = "yellow"
    RED = "red"


class SmellKind(StrEnum):
    COMPLEX_METHOD = "complex_method"
    DEEP_NESTING = "deep_nesting"
    BUMPY_ROAD = "bumpy_road"
    COMPLEX_CONDITIONAL = "complex_conditional"
    LARGE_METHOD = "large_method"
    MANY_ARGUMENTS = "many_arguments"
    BRAIN_METHOD = "brain_method"
    LARGE_MODULE = "large_module"
    LARGE_ASSERTION_BLOCK = "large_assertion_block"


Severity = Literal["warn", "red"]
Verdict = Literal["pass", "warn", "fail"]


def band_for(score: float) -> Band:
    """Bands follow CodeScene's shape: green 9 to 10, yellow 4 to 8.9, red below 4."""
    if score >= 9:
        return Band.GREEN
    if score >= 4:
        return Band.YELLOW
    return Band.RED


class Smell(BaseModel):
    kind: SmellKind
    function: str | None = Field(
        description="Qualified name (Class.method, outer.inner; a repeated name gets #2, #3); None for module smells."
    )
    line: int
    metric: str
    value: int
    threshold: int
    severity: Severity = Field(description="red when the value is 1.5x the threshold or more")
    penalty: float

    @property
    def key(self) -> tuple[str, str | None]:
        return (self.kind.value, self.function)


class FunctionMetrics(BaseModel):
    name: str = Field(description="Qualified name; a repeated name gets #2, #3")
    line: int
    lines: int
    cyclomatic: int
    nesting: int
    bumps: int
    max_bool_ops: int
    arguments: int
    max_consecutive_asserts: int


class BlockHash(BaseModel):
    """One window of consecutive statements, hashed after renaming local names, for the duplicate check."""

    hash: str
    line: int
    end_line: int
    function: str | None = Field(description="Enclosing function's qualified name; None at module or class level")
    seq: int = Field(description="Window number; consecutive windows in one statement list differ by 1")


class DuplicateBlock(BaseModel):
    """Statements added by a change that repeat code found elsewhere in the repo."""

    line: int
    end_line: int
    function: str | None
    other_path: str = Field(description="A file that already has the same statements")
    other_line: int


class FileHealth(BaseModel):
    path: str
    score: float | None = Field(description="1 to 10, 10 healthy; None when the file can't be parsed")
    band: Band | None
    lines: int
    smells: list[Smell] = []
    functions: list[FunctionMetrics] = []
    blocks: list[BlockHash] = Field(default=[], description="Statement windows for the duplicate check; none in tests")
    error: str | None = None


class FileSummary(BaseModel):
    """A FileHealth trimmed for a reply: the worst smells only unless detail is on."""

    path: str
    score: float | None
    band: Band | None
    lines: int
    smell_count: int
    smells: list[Smell]
    error: str | None = None


class ReviewResult(BaseModel):
    repo: str
    ref: str = Field(description="worktree, or the git ref that was read")
    files_analysed: int
    average_score: float | None
    bands: dict[str, int]
    files: list[FileSummary] = Field(description="Worst first")
    thresholds: dict[str, int]
    summary: str


class FunctionChange(BaseModel):
    function: str
    metric: str
    before: int | None
    after: int


class FileDelta(BaseModel):
    path: str
    old_path: str | None = None
    status: Literal["added", "modified", "renamed", "deleted"]
    score_before: float | None
    score_after: float | None
    smells_added: list[Smell] = []
    smells_fixed: list[Smell] = []
    smells_worse: list[Smell] = Field(default=[], description="Existing smells whose value went up")
    functions_worse: list[FunctionChange] = []
    duplicates_added: list[DuplicateBlock] = Field(
        default=[], description="New blocks that copy statements found elsewhere; warn only, the score is unchanged"
    )
    verdict: Verdict


class DeltaResult(BaseModel):
    repo: str
    base: str = Field(description="The commit compared against")
    base_label: str
    target: str
    verdict: Verdict
    gate: Literal["warn", "fail"]
    files: list[FileDelta]
    thresholds: dict[str, int]
    summary: str


class Hotspot(BaseModel):
    path: str
    commits: int
    churn: int = Field(description="Lines added plus deleted in the window")
    health: float | None
    band: Band | None
    rank: float = Field(description="commits / max commits x (10 - health); higher is worse")
    trend: Literal["up", "down", "flat", "new", "unknown"] = Field(
        description="Health now compared with the start of the window"
    )
    health_at_start: float | None = None


class HotspotsResult(BaseModel):
    repo: str
    since: str
    commits_analysed: int
    bulk_commits_skipped: int
    shallow_clone: bool
    hotspots: list[Hotspot]
    summary: str


class CouplingPair(BaseModel):
    a: str
    b: str
    shared_commits: int
    commits_a: int
    commits_b: int
    percent: float = Field(description="shared / mean(commits_a, commits_b) x 100")


class MissingTestChange(BaseModel):
    source: str
    test: str | None = Field(description="Matching tests/**/test_<name>.py, or None if there is none")
    source_commits: int
    commits_without_test: int


class CouplingResult(BaseModel):
    repo: str
    since: str
    path: str | None
    min_shared: int
    min_percent: float
    commits_analysed: int
    pairs: list[CouplingPair]
    changed_without_tests: list[MissingTestChange]
    summary: str
