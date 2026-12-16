"""The four v0 analyses over the three Protocols: review, delta, hotspots and change coupling."""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from itertools import combinations
from pathlib import PurePosixPath

import structlog

from codehealth.analyzer import is_test_file
from codehealth.config import Settings
from codehealth.globs import is_glob, matches, selected
from codehealth.models import (
    BlockHash,
    CouplingPair,
    CouplingResult,
    DeltaResult,
    DuplicateBlock,
    FileDelta,
    FileHealth,
    FileSummary,
    FunctionChange,
    Hotspot,
    HotspotsResult,
    MissingTestChange,
    ReviewResult,
    Verdict,
)
from codehealth.protocols import Cache, Commit, DiffEntry, HistorySource, LanguageAnalyzer

log = structlog.get_logger(__name__)

INDEX = ":"
_VERDICT_ORDER: dict[Verdict, int] = {"pass": 0, "warn": 1, "fail": 2}
_FUNCTION_METRICS = {
    "cyclomatic": "cyclomatic",
    "nesting": "nesting",
    "lines": "function_lines",
    "arguments": "arguments",
    "max_bool_ops": "bool_ops",
    "bumps": "bumps",
}


def _normalise(path: str) -> str:
    """A repo-relative path as git prints it: no leading ./ and no trailing /."""
    return path.removeprefix("./").rstrip("/")


def _ref_label(ref: str | None) -> str:
    if ref is None:
        return "worktree"
    return "staged" if ref == INDEX else ref


@dataclass
class CodeHealth:
    repo: str
    settings: Settings
    history: HistorySource
    analyzer: LanguageAnalyzer
    cache: Cache

    # ---- file health ----------------------------------------------------------------------

    def _cache_key(self, path: str) -> str:
        kind = "test" if is_test_file(path) else "src"
        return f"{self.analyzer.version}:{self.settings.fingerprint()}:{kind}"

    def _selected(self, path: str) -> bool:
        return path.endswith(".py") and selected(path, self.settings.include, self.settings.exclude)

    def health_of(self, blobs: dict[str, str]) -> dict[str, FileHealth]:
        """Health for path -> blob id, from the cache where possible and one batched read for the rest."""
        results: dict[str, FileHealth] = {}
        missing: dict[str, str] = {}
        for path, blob in blobs.items():
            hit = self.cache.get(blob, self._cache_key(path))
            if hit is not None:
                results[path] = hit.model_copy(update={"path": path})
            else:
                missing[path] = blob
        contents = self.history.read_blobs(list(missing.values())) if missing else {}
        try:
            for path, blob in missing.items():
                data = contents.get(blob)
                if data is None:
                    data = self.history.read_worktree(path)
                if data is None:
                    continue
                health = self.analyzer.analyze(path, data.decode("utf-8", errors="replace"), self.settings.thresholds)
                self.cache.put(blob, self._cache_key(path), health)
                results[path] = health
        finally:
            if missing:
                self.cache.flush()  # one commit per batch, not one per file
        log.debug("health_of", files=len(blobs), cache_hits=len(blobs) - len(missing))
        return results

    def _select_paths(self, all_files: dict[str, str], paths: list[str] | None) -> dict[str, str]:
        chosen = {p: b for p, b in all_files.items() if self._selected(p)}
        if paths is None or not paths:
            return chosen
        # paths narrow the selection; they never bring back a file that include or exclude leaves out.
        wanted: dict[str, str] = {}
        for raw in paths:
            pattern = _normalise(raw)
            for path, blob in chosen.items():
                hit = matches(path, pattern) if is_glob(pattern) else path == pattern or path.startswith(pattern + "/")
                if hit:
                    wanted[path] = blob
        return wanted

    # ---- code_health_review ---------------------------------------------------------------

    def review(
        self, paths: list[str] | None = None, ref: str | None = None, detail: bool = False, limit: int = 20
    ) -> ReviewResult:
        files = self._select_paths(self.history.files(ref), paths)
        health = sorted(self.health_of(files).values(), key=lambda h: (h.score if h.score is not None else 0, h.path))
        scored = [h.score for h in health if h.score is not None]
        bands = Counter(h.band.value for h in health if h.band is not None)
        summaries = [
            FileSummary(
                path=h.path,
                score=h.score,
                band=h.band,
                lines=h.lines,
                smell_count=len(h.smells),
                smells=h.smells if detail else h.smells[:3],
                error=h.error,
            )
            for h in health[:limit]
        ]
        average = round(sum(scored) / len(scored), 1) if scored else None
        return ReviewResult(
            repo=self.repo,
            ref=_ref_label(ref),
            files_analysed=len(health),
            average_score=average,
            bands={b: bands.get(b, 0) for b in ("green", "yellow", "red")},
            files=summaries,
            thresholds=self.settings.thresholds.model_dump(),
            summary=_review_summary(summaries, len(health), average, bands),
        )

    # ---- delta_review ---------------------------------------------------------------------

    def default_base(self) -> tuple[str, str]:
        for branch in self.settings.base_branches:
            sha = self.history.try_resolve(branch)
            if sha is not None:
                base = self.history.merge_base(sha, "HEAD")
                if base is not None:
                    return base, f"merge-base of HEAD and {branch}"
        return self.history.resolve("HEAD"), "HEAD"

    def delta(self, base: str | None = None, target: str = "worktree", detail: bool = False) -> DeltaResult:
        if base is not None:
            base_sha, base_label = self.history.resolve(base), base
        else:
            base_sha, base_label = self.default_base()
        target_ref: str | None = {"worktree": None, "staged": INDEX}.get(target, target)
        entries = [
            e
            for e in self.history.diff(base_sha, target_ref)
            if self._selected(e.path) or (e.old_path is not None and self._selected(e.old_path))
        ]
        before_blobs: dict[str, str] = {}
        after_blobs: dict[str, str] = {}
        for e in entries:
            old = e.old_path or e.path
            if e.status != "added":
                blob = self.history.blob_at(base_sha, old)
                if blob is not None:
                    before_blobs[old] = blob
            if e.status != "deleted":
                blob = self.history.blob_at(target_ref, e.path)
                if blob is not None:
                    after_blobs[e.path] = blob
        before = self.health_of(before_blobs)
        after = self.health_of(after_blobs)
        duplicates = self._duplicates(target_ref, entries, before, after)
        files: list[FileDelta] = []
        for e in entries:
            old = e.old_path or e.path
            files.append(
                compare_file(
                    e.path,
                    e.old_path,
                    e.status,
                    before.get(old),
                    after.get(e.path),
                    self.settings.thresholds.model_dump(),
                    detail,
                    duplicates=duplicates.get(e.path, []),
                )
            )
        files.sort(key=lambda f: (-_VERDICT_ORDER[f.verdict], f.path))
        verdict: Verdict = max((f.verdict for f in files), key=_VERDICT_ORDER.__getitem__, default="pass")
        return DeltaResult(
            repo=self.repo,
            base=base_sha,
            base_label=base_label,
            target=target,
            verdict=verdict,
            gate="fail" if self.settings.gate_is_fail else "warn",
            files=files,
            thresholds=self.settings.thresholds.model_dump(),
            summary=_delta_summary(files, verdict, base_label, target),
        )

    def _duplicates(
        self,
        target_ref: str | None,
        entries: list[DiffEntry],
        before: dict[str, FileHealth],
        after: dict[str, FileHealth],
    ) -> dict[str, list[DuplicateBlock]]:
        """Blocks in the changed files whose statements now occur more often in the repo than at the base.
        Unchanged files are the same at both ends, so one cached pass over them serves both counts."""
        if self.settings.thresholds.duplicate_statements == 0:
            return {}
        changed = {e.path for e in entries} | {e.old_path for e in entries if e.old_path is not None}
        rest = {p: b for p, b in self._select_paths(self.history.files(target_ref), None).items() if p not in changed}
        unchanged = self.health_of(rest)
        base_count: Counter[str] = Counter()
        target_count: Counter[str] = Counter()
        where: dict[str, list[tuple[str, int]]] = {}
        for health, counts in (
            (unchanged, (base_count, target_count)),
            (before, (base_count,)),
            (after, (target_count,)),
        ):
            for path, h in sorted(health.items()):
                for block in h.blocks:
                    for count in counts:
                        count[block.hash] += 1
                    if health is not before:
                        where.setdefault(block.hash, []).append((path, block.line))
        found: dict[str, list[DuplicateBlock]] = {}
        for e in entries:
            h = after.get(e.path)
            if h is None:
                continue
            was = before.get(e.old_path or e.path)
            had = Counter(b.hash for b in was.blocks) if was is not None else Counter()
            blocks = new_duplicates(e.path, h.blocks, had, (base_count, target_count), where)
            if blocks:
                found[e.path] = blocks
        return found

    # ---- history --------------------------------------------------------------------------

    def _history(self, since: str) -> tuple[list[Commit], int, dict[str, str]]:
        """Commits in the window with paths renamed to their newest name, minus commits that touch more
        than bulk_commit_files analysed files."""
        commits = self.history.log(since)
        alias: dict[str, str] = {}

        def current(path: str) -> str:
            seen = set()
            while path in alias and path not in seen:
                seen.add(path)
                path = alias[path]
            return path

        kept: list[Commit] = []
        skipped = 0
        for commit in commits:  # newest first, so a rename is seen before the old name's commits
            for change in commit.changes:
                if change.old_path is not None:
                    alias[change.old_path] = current(change.path)
            # Count only analysed files, so docs, data or lockfiles in a commit don't make it "bulk".
            if sum(1 for c in commit.changes if self._selected(c.path)) > self.settings.bulk_commit_files:
                skipped += 1
                continue
            kept.append(commit)
        renamed = {old: current(old) for old in alias}
        return kept, skipped, renamed

    @staticmethod
    def _files_in(commit: Commit, renamed: dict[str, str]) -> set[str]:
        return {renamed.get(c.path, c.path) for c in commit.changes}

    def hotspots(self, since: str | None = None, limit: int = 10, path_glob: str | None = None) -> HotspotsResult:
        window = since or self.settings.hotspot_window
        commits, skipped, renamed = self._history(window)
        current = self.history.files(None)
        counts: Counter[str] = Counter()
        churn: Counter[str] = Counter()
        for commit in commits:
            for change in commit.changes:
                path = renamed.get(change.path, change.path)
                if path in current and self._selected(path) and (path_glob is None or matches(path, path_glob)):
                    counts[path] += 1
                    churn[path] += change.added + change.deleted
        health = self.health_of({p: current[p] for p in counts})
        top = max(counts.values(), default=1)
        spots: list[Hotspot] = []
        for path, n in counts.items():
            h = health.get(path)
            score = h.score if h else None
            rank = round(n / top * (10 - score), 2) if score is not None else 0.0
            spots.append(
                Hotspot(
                    path=path,
                    commits=n,
                    churn=churn[path],
                    health=score,
                    band=h.band if h else None,
                    rank=rank,
                    trend="unknown",
                )
            )
        spots.sort(key=lambda s: (-s.rank, -s.commits, s.path))
        spots = spots[:limit]
        self._add_trends(spots, window, renamed)
        return HotspotsResult(
            repo=self.repo,
            since=window,
            commits_analysed=len(commits),
            bulk_commits_skipped=skipped,
            shallow_clone=self.history.is_shallow(),
            hotspots=spots,
            summary=_hotspot_summary(spots, window, len(commits)),
        )

    def _add_trends(self, spots: list[Hotspot], window: str, renamed: dict[str, str]) -> None:
        start = self.history.commit_before(window)
        if start is None:
            for s in spots:
                s.trend = "new"
            return
        old_names: dict[str, list[str]] = {}
        for old, new in renamed.items():  # newest rename first, so nearer names are tried first
            old_names.setdefault(new, []).append(old)
        start_blobs: dict[str, str] = {}
        for s in spots:
            for name in [s.path, *old_names.get(s.path, [])]:
                blob = self.history.blob_at(start, name)
                if blob is not None:
                    start_blobs[s.path] = blob
                    break
        then = self.health_of(start_blobs)
        for s in spots:
            past = then.get(s.path)
            if past is None or past.score is None:
                s.trend = "new" if s.path not in start_blobs else "unknown"
                continue
            s.health_at_start = past.score
            if s.health is None:
                s.trend = "unknown"
            elif s.health > past.score:
                s.trend = "up"
            elif s.health < past.score:
                s.trend = "down"
            else:
                s.trend = "flat"

    def coupling(
        self,
        path: str | None = None,
        since: str | None = None,
        min_shared: int | None = None,
        min_percent: float | None = None,
        limit: int = 20,
    ) -> CouplingResult:
        window = since or self.settings.hotspot_window
        path = _normalise(path) if path is not None else None
        shared_min = min_shared if min_shared is not None else self.settings.coupling_min_shared
        percent_min = min_percent if min_percent is not None else self.settings.coupling_min_percent
        commits, _skipped, renamed = self._history(window)
        current = set(self.history.files(None))
        per_file: Counter[str] = Counter()
        pairs: Counter[tuple[str, str]] = Counter()
        touched: list[set[str]] = []
        for commit in commits:
            files = {p for p in self._files_in(commit, renamed) if p in current and self._selected(p)}
            touched.append(files)
            per_file.update(files)
            pairs.update(combinations(sorted(files), 2))
        found: list[CouplingPair] = []
        for (a, b), n in pairs.items():
            if path is not None and path not in (a, b):
                continue
            percent = round(n / ((per_file[a] + per_file[b]) / 2) * 100, 1)
            if n >= shared_min and percent >= percent_min:
                found.append(
                    CouplingPair(
                        a=a, b=b, shared_commits=n, commits_a=per_file[a], commits_b=per_file[b], percent=percent
                    )
                )
        found.sort(key=lambda p: (-p.percent, -p.shared_commits, p.a, p.b))
        missing = _changed_without_tests(touched, current, path)
        return CouplingResult(
            repo=self.repo,
            since=window,
            path=path,
            min_shared=shared_min,
            min_percent=percent_min,
            commits_analysed=len(commits),
            pairs=found[:limit],
            changed_without_tests=missing[:limit],
            summary=_coupling_summary(found[:limit], missing[:limit], window),
        )


# ---- pure helpers (tested directly) -------------------------------------------------------


def matching_test_file(source: str, files: set[str]) -> str | None:
    """src/pkg/x.py -> tests/**/test_x.py (or x_test.py), preferring the folder that shares most of its path."""
    stem = PurePosixPath(source).stem.lstrip("_")  # _client.py is tested by test_client.py
    candidates = [f for f in files if PurePosixPath(f).name in {f"test_{stem}.py", f"{stem}_test.py"}]
    if not candidates:
        return None
    parts = set(PurePosixPath(source).parts[:-1])
    return max(candidates, key=lambda f: (len(parts & set(PurePosixPath(f).parts[:-1])), -len(f)))


def _changed_without_tests(touched: list[set[str]], current: set[str], only: str | None) -> list[MissingTestChange]:
    sources: Counter[str] = Counter()
    without: Counter[str] = Counter()
    tests = {f for f in current if is_test_file(f)}
    mapping: dict[str, str | None] = {}
    for files in touched:
        for f in files:
            if is_test_file(f) or PurePosixPath(f).name in {"__init__.py", "conftest.py"}:
                continue
            if only is not None and f != only:
                continue
            if f not in mapping:
                mapping[f] = matching_test_file(f, tests)
            sources[f] += 1
            if mapping[f] not in files:
                without[f] += 1
    rows = [
        MissingTestChange(source=f, test=mapping[f], source_commits=sources[f], commits_without_test=without[f])
        for f in sources
        if without[f] > 0
    ]
    rows.sort(key=lambda r: (-r.commits_without_test, -r.source_commits, r.source))
    return rows


def new_duplicates(
    path: str,
    blocks: list[BlockHash],
    had: Counter[str],
    counts: tuple[Counter[str], Counter[str]],
    where: dict[str, list[tuple[str, int]]],
) -> list[DuplicateBlock]:
    """Windows of one changed file that occur at least twice in the repo now and more often than at the
    base, merged into runs (a copied run of 8 statements is 3 overlapping windows of 6), each pointing at
    one other copy. `had` counts the file's own windows at the base: that many copies of a window in this
    file are old (the first ones), so moving or keeping code is never reported, only the new copies."""
    base_count, target_count = counts
    found: list[DuplicateBlock] = []
    seen: Counter[str] = Counter()
    last_seq = -2
    for block in sorted(blocks, key=lambda b: b.seq):
        seen[block.hash] += 1
        new_here = seen[block.hash] > had[block.hash]
        if not new_here or target_count[block.hash] < 2 or target_count[block.hash] <= base_count[block.hash]:
            continue
        if found and block.seq == last_seq + 1:
            found[-1].end_line = max(found[-1].end_line, block.end_line)
        else:
            # The other copy must lie outside this block: a list of same-shaped statements repeats itself.
            other = next(
                (
                    loc
                    for loc in where.get(block.hash, [])
                    if loc[0] != path or not block.line <= loc[1] <= block.end_line
                ),
                None,
            )
            if other is None:
                continue
            found.append(
                DuplicateBlock(
                    line=block.line,
                    end_line=block.end_line,
                    function=block.function,
                    other_path=other[0],
                    other_line=other[1],
                )
            )
        last_seq = block.seq
    # A copied function shows up as windows of its body and of the blocks inside it; keep the outer ones.
    return [d for d in found if not any(o is not d and o.line <= d.line and d.end_line <= o.end_line for o in found)]


def compare_file(
    path: str,
    old_path: str | None,
    status: str,
    before: FileHealth | None,
    after: FileHealth | None,
    thresholds: dict[str, int],
    detail: bool,
    *,
    duplicates: list[DuplicateBlock] | None = None,
) -> FileDelta:
    """fail: the score dropped, a smell turned red or appeared red, or the file stopped parsing.
    warn: no fail, but a smell got worse, a new one appeared (a new file has no score to drop, and in
    an existing file a new smell warns only when a fix elsewhere kept the score up) or the change added
    statements that copy code found elsewhere. pass otherwise."""
    duplicates = duplicates or []
    before_smells = {s.key: s for s in (before.smells if before else [])}
    after_smells = {s.key: s for s in (after.smells if after else [])}
    added = [s for k, s in after_smells.items() if k not in before_smells]
    fixed = [s for k, s in before_smells.items() if k not in after_smells]
    worse = [s for k, s in after_smells.items() if k in before_smells and s.value > before_smells[k].value]
    new_red = [s for s in added if s.severity == "red"] + [
        s for s in worse if s.severity == "red" and before_smells[s.key].severity != "red"
    ]
    score_before = before.score if before else None
    score_after = after.score if after else None
    verdict: Verdict = "pass"
    if status != "deleted":
        dropped = score_before is not None and score_after is not None and score_after < score_before
        if (
            dropped
            or new_red
            or (after is not None and after.error is not None and (before is None or before.error is None))
        ):
            verdict = "fail"
        elif worse or added or duplicates:
            verdict = "warn"
    functions_worse = _functions_worse(before, after, thresholds)
    if not detail:
        functions_worse = functions_worse[:5]
    return FileDelta(
        path=path,
        old_path=old_path,
        status=status,  # ty: ignore[invalid-argument-type]
        score_before=score_before,
        score_after=score_after,
        smells_added=added,
        smells_fixed=fixed,
        smells_worse=worse,
        functions_worse=functions_worse,
        duplicates_added=duplicates if detail else duplicates[:5],
        verdict=verdict,
    )


def _functions_worse(
    before: FileHealth | None, after: FileHealth | None, thresholds: dict[str, int]
) -> list[FunctionChange]:
    if after is None:
        return []
    old = {f.name: f for f in (before.functions if before else [])}
    changes: list[FunctionChange] = []
    for fn in after.functions:
        prev = old.get(fn.name)
        for metric, threshold_name in _FUNCTION_METRICS.items():
            value = getattr(fn, metric)
            was = getattr(prev, metric) if prev else None
            limit = thresholds[threshold_name]
            near_limit = value >= limit * 0.8
            if near_limit and (was is None or value > was):
                changes.append(FunctionChange(function=fn.name, metric=metric, before=was, after=value))
    return changes


def _fmt(score: float | None) -> str:
    return "n/a" if score is None else f"{score:.1f}"


def _review_summary(files: list[FileSummary], total: int, average: float | None, bands: Counter[str]) -> str:
    if not total:
        return "No Python files matched."
    lines = [
        (
            f"**{total} files**, average {_fmt(average)}: {bands.get('red', 0)} red, "
            f"{bands.get('yellow', 0)} yellow, {bands.get('green', 0)} green."
        )
    ]
    for f in files[:5]:
        if f.score is not None and f.score >= 9:
            break
        worst = f"; worst: {f.smells[0].kind.value} in {f.smells[0].function or 'module'}" if f.smells else ""
        lines.append(f"- `{f.path}` {_fmt(f.score)} ({f.band.value if f.band is not None else 'error'}){worst}")
    return "\n".join(lines)


def _delta_summary(files: list[FileDelta], verdict: Verdict, base: str, target: str) -> str:
    if not files:
        return f"**pass**: no Python files changed between {base} and {target}."
    lines = [f"**{verdict}**: {len(files)} Python files changed between {base} and {target}."]
    for f in files:
        if f.verdict == "pass" and not f.smells_fixed:
            continue
        bits = [f"{_fmt(f.score_before)} -> {_fmt(f.score_after)}"]
        bits += [f"new {s.kind.value} in {s.function or 'module'} ({s.metric} {s.value})" for s in f.smells_added[:3]]
        bits += [
            f"worse {s.kind.value} in {s.function or 'module'} ({s.metric} now {s.value})" for s in f.smells_worse[:3]
        ]
        bits += [
            f"lines {d.line}-{d.end_line} copy `{d.other_path}:{d.other_line}`; reuse it"
            for d in f.duplicates_added[:3]
        ]
        bits += [f"fixed {s.kind.value} in {s.function or 'module'}" for s in f.smells_fixed[:3]]
        lines.append(f"- {f.verdict} `{f.path}`: " + "; ".join(bits))
    return "\n".join(lines)


def _hotspot_summary(spots: list[Hotspot], window: str, commits: int) -> str:
    if not spots:
        return f"No Python files changed since {window} ({commits} commits)."
    lines = [f"Top hotspots since {window} ({commits} commits):"]
    for s in spots[:5]:
        lines.append(f"- `{s.path}`: {s.commits} commits, health {_fmt(s.health)}, rank {s.rank}, trend {s.trend}")
    return "\n".join(lines)


def _coupling_summary(pairs: list[CouplingPair], missing: list[MissingTestChange], window: str) -> str:
    lines = [f"{len(pairs)} coupled pairs since {window}."]
    for p in pairs[:5]:
        lines.append(f"- `{p.a}` + `{p.b}`: {p.shared_commits} shared commits ({p.percent}%)")
    if missing:
        lines.append(f"{len(missing)} source files changed without their tests; top:")
        for m in missing[:3]:
            test = f"without `{m.test}`" if m.test is not None else "and it has no test file"
            lines.append(f"- `{m.source}`: {m.commits_without_test} of {m.source_commits} commits {test}")
    return "\n".join(lines)
