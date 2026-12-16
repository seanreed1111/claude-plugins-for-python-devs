"""Python code health from the standard library's ast: per-function metrics, smells and a 1-10 score.

The score starts at 10 and loses a fixed penalty per smell (1.5x when the smell is red, at 1.5x its
threshold or more), floored at 1. Penalties are steps, not a slope, so a smell that gets a bit worse
without turning red leaves the score alone; delta_review reports that as a warning instead.
"""

from __future__ import annotations

import ast
import copy
import hashlib
from dataclasses import dataclass, field
from pathlib import PurePosixPath
from typing import override

from codehealth.config import Thresholds
from codehealth.models import BlockHash, FileHealth, FunctionMetrics, Smell, SmellKind, band_for

ANALYZER_VERSION = "3"  # 2: repeated qualified names get a #n suffix; 3: statement windows for duplicates

WEIGHTS: dict[SmellKind, float] = {
    SmellKind.COMPLEX_METHOD: 1.0,
    SmellKind.DEEP_NESTING: 1.0,
    SmellKind.BUMPY_ROAD: 0.75,
    SmellKind.COMPLEX_CONDITIONAL: 0.5,
    SmellKind.LARGE_METHOD: 0.75,
    SmellKind.MANY_ARGUMENTS: 0.5,
    SmellKind.BRAIN_METHOD: 2.0,
    SmellKind.LARGE_MODULE: 1.0,
    SmellKind.LARGE_ASSERTION_BLOCK: 0.5,
}
RED_FACTOR = 1.5

_FUNCS = (ast.FunctionDef, ast.AsyncFunctionDef)
_BLOCKS = (ast.If, ast.For, ast.AsyncFor, ast.While, ast.With, ast.AsyncWith, ast.Try, ast.TryStar, ast.Match)
_DECISIONS = (ast.If, ast.IfExp, ast.For, ast.AsyncFor, ast.While, ast.ExceptHandler, ast.match_case)


def is_test_file(path: str) -> bool:
    name = PurePosixPath(path).name
    return name.startswith("test_") or name.endswith("_test.py")


def _own_nodes(fn: ast.AST) -> list[ast.AST]:
    """Nodes of a function body, not descending into nested functions, lambdas or classes."""
    out: list[ast.AST] = []
    stack = list(ast.iter_child_nodes(fn))
    while stack:
        node = stack.pop()
        if isinstance(node, (*_FUNCS, ast.Lambda, ast.ClassDef)):
            continue
        out.append(node)
        stack.extend(ast.iter_child_nodes(node))
    return out


def cyclomatic(fn: ast.AST) -> int:
    total = 1
    for node in _own_nodes(fn):
        if isinstance(node, _DECISIONS):
            total += 1
        elif isinstance(node, ast.comprehension):
            total += 1 + len(node.ifs)
        elif isinstance(node, ast.BoolOp):
            total += len(node.values) - 1
    return total


def _child_blocks(node: ast.AST) -> list[list[ast.stmt]]:
    """Statement lists directly inside a compound statement."""
    lists: list[list[ast.stmt]] = []
    for name in ("body", "orelse", "finalbody"):
        value = getattr(node, name, None)
        if isinstance(value, list) and value and isinstance(value[0], ast.stmt):
            lists.append(value)
    for handler in getattr(node, "handlers", []) or []:
        lists.append(handler.body)
    for case in getattr(node, "cases", []) or []:
        lists.append(case.body)
    return lists


def nesting_depth(stmts: list[ast.stmt]) -> int:
    """Max depth of nested blocks. An elif continues its if rather than nesting under it."""
    best = 0
    for stmt in stmts:
        if isinstance(stmt, (*_FUNCS, ast.ClassDef)) or not isinstance(stmt, _BLOCKS):
            continue
        inner = 0
        for block in _child_blocks(stmt):
            is_elif = (
                isinstance(stmt, ast.If) and block is stmt.orelse and len(block) == 1 and isinstance(block[0], ast.If)
            )
            depth = nesting_depth(block)
            inner = max(inner, depth - 1 if is_elif else depth)
        best = max(best, 1 + inner)
    return best


def bumps(body: list[ast.stmt]) -> int:
    """Separate top-level blocks in a function that each reach depth 2 or more."""
    return sum(1 for stmt in body if nesting_depth([stmt]) >= 2)


def max_bool_ops(fn: ast.AST) -> int:
    best = 0
    for node in _own_nodes(fn):
        if isinstance(node, ast.If | ast.While | ast.IfExp | ast.Assert):
            ops = sum(len(n.values) - 1 for n in ast.walk(node.test) if isinstance(n, ast.BoolOp))
            best = max(best, ops)
    return best


def argument_count(fn: ast.FunctionDef | ast.AsyncFunctionDef, in_class: bool) -> int:
    args = [*fn.args.posonlyargs, *fn.args.args]
    if in_class and args and args[0].arg in {"self", "cls"}:
        args = args[1:]
    return len(args) + len(fn.args.kwonlyargs)


def max_consecutive_asserts(body: list[ast.stmt]) -> int:
    best = run = 0
    for stmt in body:
        run = run + 1 if isinstance(stmt, ast.Assert) else 0
        best = max(best, run)
    return best


@dataclass
class _Collector(ast.NodeVisitor):
    functions: list[tuple[str, ast.FunctionDef | ast.AsyncFunctionDef, bool]] = field(default_factory=list)
    scope: list[tuple[str, bool]] = field(default_factory=list)
    seen: dict[str, int] = field(default_factory=dict)

    @override
    def visit_ClassDef(self, node: ast.ClassDef) -> None:
        self.scope.append((node.name, True))
        self.generic_visit(node)
        self.scope.pop()

    def _visit_fn(self, node: ast.FunctionDef | ast.AsyncFunctionDef) -> None:
        qual = ".".join([name for name, _ in self.scope] + [node.name])
        # A property's getter and setter, @overload stubs or a redefinition share a name; number the
        # repeats (C.x, C.x#2) so the delta, which matches smells by name, never merges two functions.
        self.seen[qual] = self.seen.get(qual, 0) + 1
        if self.seen[qual] > 1:
            qual = f"{qual}#{self.seen[qual]}"
        in_class = bool(self.scope) and self.scope[-1][1]
        self.functions.append((qual, node, in_class))
        self.scope.append((node.name, False))
        self.generic_visit(node)
        self.scope.pop()

    @override
    def visit_FunctionDef(self, node: ast.FunctionDef) -> None:
        self._visit_fn(node)

    @override
    def visit_AsyncFunctionDef(self, node: ast.AsyncFunctionDef) -> None:
        self._visit_fn(node)


def measure(qual: str, fn: ast.FunctionDef | ast.AsyncFunctionDef, in_class: bool) -> FunctionMetrics:
    end = fn.end_lineno or fn.lineno
    return FunctionMetrics(
        name=qual,
        line=fn.lineno,
        lines=end - fn.lineno + 1,
        cyclomatic=cyclomatic(fn),
        nesting=nesting_depth(fn.body),
        bumps=bumps(fn.body),
        max_bool_ops=max_bool_ops(fn),
        arguments=argument_count(fn, in_class),
        max_consecutive_asserts=max_consecutive_asserts(fn.body),
    )


def _smell(kind: SmellKind, fn: str | None, line: int, metric: str, value: int, threshold: int) -> Smell:
    red = value >= threshold * RED_FACTOR or kind is SmellKind.BRAIN_METHOD
    weight = WEIGHTS[kind]
    return Smell(
        kind=kind,
        function=fn,
        line=line,
        metric=metric,
        value=value,
        threshold=threshold,
        severity="red" if red else "warn",
        penalty=round(weight * (RED_FACTOR if red else 1.0), 2),
    )


def function_smells(m: FunctionMetrics, t: Thresholds, test_file: bool) -> list[Smell]:
    found: list[Smell] = []
    complex_ = m.cyclomatic > t.cyclomatic
    deep = m.nesting >= t.nesting
    large = m.lines > t.function_lines
    if complex_ and deep and large:
        # A brain method replaces its three parts so one function isn't charged four times.
        found.append(_smell(SmellKind.BRAIN_METHOD, m.name, m.line, "cyclomatic", m.cyclomatic, t.cyclomatic))
    else:
        if complex_:
            found.append(_smell(SmellKind.COMPLEX_METHOD, m.name, m.line, "cyclomatic", m.cyclomatic, t.cyclomatic))
        if deep:
            found.append(_smell(SmellKind.DEEP_NESTING, m.name, m.line, "nesting", m.nesting, t.nesting))
        if large:
            found.append(_smell(SmellKind.LARGE_METHOD, m.name, m.line, "lines", m.lines, t.function_lines))
    if m.bumps >= t.bumps:
        found.append(_smell(SmellKind.BUMPY_ROAD, m.name, m.line, "bumps", m.bumps, t.bumps))
    if m.max_bool_ops >= t.bool_ops:
        found.append(_smell(SmellKind.COMPLEX_CONDITIONAL, m.name, m.line, "bool_ops", m.max_bool_ops, t.bool_ops))
    if m.arguments > t.arguments:
        found.append(_smell(SmellKind.MANY_ARGUMENTS, m.name, m.line, "arguments", m.arguments, t.arguments))
    if test_file and m.name.split(".")[-1].startswith("test") and m.max_consecutive_asserts > t.asserts:
        found.append(
            _smell(SmellKind.LARGE_ASSERTION_BLOCK, m.name, m.line, "asserts", m.max_consecutive_asserts, t.asserts)
        )
    return found


class _Template(ast.NodeTransformer):
    """Blanks out variable and parameter names, recording them in visiting order, so a copy that only
    renamed them still matches. Names that are called, attribute names and constants stay, so code that
    merely has the same shape does not match."""

    def __init__(self) -> None:
        self.names: list[str] = []

    @override
    def visit_Call(self, node: ast.Call) -> ast.AST:
        if not isinstance(node.func, ast.Name):
            node.func = self.visit(node.func)
        node.args = [self.visit(a) for a in node.args]
        node.keywords = [self.visit(k) for k in node.keywords]
        return node

    @override
    def visit_Name(self, node: ast.Name) -> ast.AST:
        self.names.append(node.id)
        node.id = "_"
        return node

    @override
    def visit_arg(self, node: ast.arg) -> ast.AST:
        self.names.append(node.arg)
        node.arg = "_"
        return self.generic_visit(node)


def _skipped(stmt: ast.stmt) -> bool:
    """Imports and docstrings repeat across files by design, so they never count toward a duplicate."""
    docstring = (
        isinstance(stmt, ast.Expr) and isinstance(stmt.value, ast.Constant) and isinstance(stmt.value.value, str)
    )
    return docstring or isinstance(stmt, ast.Import | ast.ImportFrom)


def _declaration(stmt: ast.stmt) -> bool:
    """A field or constant: `name: str`, `x = 1`, `y = other.attr`, `z: int = Field(default=1)`. A window of
    only these has no logic."""
    if not isinstance(stmt, ast.AnnAssign | ast.Assign):
        return False
    value = stmt.value
    if value is None or isinstance(value, ast.Constant | ast.Name | ast.Attribute):
        return True
    return isinstance(value, ast.Call) and all(
        isinstance(arg, ast.Constant) for arg in [*value.args, *(k.value for k in value.keywords)]
    )


def _template(stmt: ast.stmt) -> tuple[str, list[str]]:
    """One statement's shape (ast.dump with names blanked) and its names in order. Works on a copy."""
    t = _Template()
    shape = ast.dump(t.visit(copy.deepcopy(stmt)))
    return shape, t.names


def _window_hash(parts: list[tuple[str, list[str]]]) -> str:
    """Hash of the shapes plus each name's first-seen number across the whole window, so the renaming must
    be consistent: `a = f(x); g(a)` matches `b = f(y); g(b)` but not `b = f(y); g(c)`."""
    first: dict[str, int] = {}
    numbers = [first.setdefault(n, len(first)) for _, names in parts for n in names]
    text = "\n".join(shape for shape, _ in parts) + "|" + ",".join(map(str, numbers))
    return hashlib.blake2b(text.encode(), digest_size=8).hexdigest()


def block_hashes(tree: ast.Module, size: int) -> list[BlockHash]:
    """Every run of `size` consecutive statements in every statement list, hashed after renaming."""
    out: list[BlockHash] = []
    seq = 0

    def walk(stmts: list[ast.stmt], function: str | None, scope: list[str]) -> None:
        nonlocal seq
        kept = [s for s in stmts if not _skipped(s)]
        parts = [_template(s) for s in kept] if len(kept) >= size else []
        for i in range(len(kept) - size + 1):
            window = kept[i : i + size]
            if not all(_declaration(s) for s in window):  # a run of fields or constants is not logic
                end = window[-1].end_lineno or window[-1].lineno
                digest = _window_hash(parts[i : i + size])
                out.append(BlockHash(hash=digest, line=window[0].lineno, end_line=end, function=function, seq=seq))
            seq += 1
        seq += 1  # a gap, so windows from different lists never look consecutive
        for stmt in kept:
            if isinstance(stmt, _FUNCS):
                qual = ".".join([*scope, stmt.name])
                walk(stmt.body, qual, [*scope, stmt.name])
            elif isinstance(stmt, ast.ClassDef):
                walk(stmt.body, function, [*scope, stmt.name])
            else:
                for block in _child_blocks(stmt):
                    walk(block, function, scope)

    if size > 0:
        walk(tree.body, None, [])
    return out


def score_from(smells: list[Smell]) -> float:
    return round(max(1.0, 10.0 - sum(s.penalty for s in smells)), 1)


class PythonAnalyzer:
    """The LanguageAnalyzer for Python."""

    version = ANALYZER_VERSION

    def analyze(self, path: str, source: str, thresholds: Thresholds) -> FileHealth:
        lines = source.count("\n") + (0 if source.endswith("\n") or not source else 1)
        try:
            tree = ast.parse(source, filename=path)
        except (SyntaxError, ValueError) as exc:
            return FileHealth(path=path, score=None, band=None, lines=lines, error=f"cannot parse: {exc}")
        collector = _Collector()
        collector.visit(tree)
        test_file = is_test_file(path)
        metrics = [measure(q, fn, in_class) for q, fn, in_class in collector.functions]
        smells = [s for m in metrics for s in function_smells(m, thresholds, test_file)]
        if lines > thresholds.module_lines:
            smells.append(_smell(SmellKind.LARGE_MODULE, None, 1, "lines", lines, thresholds.module_lines))
        smells.sort(key=lambda s: (-s.penalty, s.line))
        score = score_from(smells)
        blocks = [] if test_file else block_hashes(tree, thresholds.duplicate_statements)
        return FileHealth(
            path=path, score=score, band=band_for(score), lines=lines, smells=smells, functions=metrics, blocks=blocks
        )
