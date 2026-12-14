import pytest

from codehealth.analyzer import PythonAnalyzer, is_test_file
from codehealth.config import Thresholds
from codehealth.models import Band, SmellKind, band_for
from tests import samples

T = Thresholds()


def analyze(source: str, path: str = "pkg/mod.py"):
    return PythonAnalyzer().analyze(path, source, T)


def kinds(source: str, path: str = "pkg/mod.py") -> set[SmellKind]:
    return {s.kind for s in analyze(source, path).smells}


def test_clean_file_scores_ten_and_green():
    health = analyze(samples.CLEAN)
    assert (health.score, health.band, health.smells) == (10.0, Band.GREEN, [])
    assert [f.name for f in health.functions] == ["add", "Greeter.greet"]


def test_greet_arguments_exclude_self():
    greet = analyze(samples.CLEAN).functions[1]
    assert greet.arguments == 1


def test_deep_nesting_is_a_warn_smell_at_threshold_plus_one():
    health = analyze(samples.NESTED)
    fn = health.functions[0]
    assert fn.nesting == 5
    (smell,) = [s for s in health.smells if s.kind is SmellKind.DEEP_NESTING]
    assert (smell.function, smell.value, smell.threshold, smell.severity, smell.line) == ("parse", 5, 4, "warn", 1)
    assert health.score == 9.0


def test_nesting_one_level_deeper_turns_red_and_costs_more():
    before, after = analyze(samples.NESTED), analyze(samples.NESTED_WORSE)
    (smell,) = [s for s in after.smells if s.kind is SmellKind.DEEP_NESTING]
    assert smell.severity == "red" and smell.value == 6
    assert after.score is not None and before.score is not None and after.score < before.score


def test_elif_chain_does_not_count_as_nesting():
    fn = analyze(samples.ELIF_CHAIN).functions[0]
    assert fn.nesting == 1
    assert fn.cyclomatic == 5


def test_bumpy_road_counts_separate_nested_blocks():
    health = analyze(samples.BUMPY)
    assert health.functions[0].bumps == 2
    assert SmellKind.BUMPY_ROAD in {s.kind for s in health.smells}


def test_complex_conditional_counts_boolean_operators():
    health = analyze(samples.CONDITIONAL)
    assert health.functions[0].max_bool_ops == 3
    assert SmellKind.COMPLEX_CONDITIONAL in {s.kind for s in health.smells}


def test_many_arguments_counts_keyword_only_but_not_self():
    health = analyze(samples.MANY_ARGS)
    assert health.functions[0].arguments == 6
    assert SmellKind.MANY_ARGUMENTS in {s.kind for s in health.smells}


@pytest.mark.parametrize(("lines", "expected"), [(69, False), (70, True)])
def test_large_method_boundary(lines: int, expected: bool):
    # def line + body + return: lines + 2 lines in total; threshold is "over 70".
    assert (SmellKind.LARGE_METHOD in kinds(samples.big_function("f", lines - 1))) is expected


@pytest.mark.parametrize(("branches", "expected"), [(8, False), (9, True)])
def test_complex_method_boundary(branches: int, expected: bool):
    # cyclomatic = 1 + branches; threshold is "over 9".
    assert (SmellKind.COMPLEX_METHOD in kinds(samples.complex_function("f", branches))) is expected


def test_brain_method_replaces_its_parts():
    nested_branches = "\n".join(
        f"    if x == {i}:\n        for a in x:\n            for b in a:\n                if b:\n                    y = {i}"
        for i in range(16)
    )
    source = f"def brain(x):\n    y = 0\n{nested_branches}\n    return y\n"
    found = kinds(source)
    assert SmellKind.BRAIN_METHOD in found
    assert not found & {SmellKind.COMPLEX_METHOD, SmellKind.DEEP_NESTING, SmellKind.LARGE_METHOD}


def test_large_module():
    source = "\n".join(f"x{i} = {i}" for i in range(601)) + "\n"
    health = analyze(source)
    assert health.lines == 601
    assert [s.kind for s in health.smells] == [SmellKind.LARGE_MODULE]


def test_large_assertion_block_only_in_test_files():
    source = samples.test_with_asserts(9)
    assert SmellKind.LARGE_ASSERTION_BLOCK in kinds(source, "tests/test_x.py")
    assert SmellKind.LARGE_ASSERTION_BLOCK not in kinds(source, "pkg/helpers.py")
    assert SmellKind.LARGE_ASSERTION_BLOCK not in kinds(samples.test_with_asserts(8), "tests/test_x.py")


def test_nested_functions_are_measured_separately():
    source = "def outer():\n    def inner(x):\n        if x:\n            return 1\n    return inner\n"
    fns = {f.name: f for f in analyze(source).functions}
    assert fns["outer"].cyclomatic == 1
    assert fns["outer.inner"].cyclomatic == 2


def test_syntax_error_reports_instead_of_raising():
    health = analyze("def broken(:\n")
    assert health.score is None and health.band is None
    assert health.error is not None and "cannot parse" in health.error


def test_score_floors_at_one():
    source = "".join(samples.complex_function(f"f{i}", 30) for i in range(10))
    assert analyze(source).score == 1.0


@pytest.mark.parametrize(
    ("score", "band"), [(10, Band.GREEN), (9.0, Band.GREEN), (8.9, Band.YELLOW), (4.0, Band.YELLOW), (3.9, Band.RED)]
)
def test_bands(score: float, band: Band):
    assert band_for(score) is band


@pytest.mark.parametrize(
    ("path", "expected"), [("tests/test_a.py", True), ("a_test.py", True), ("src/testing.py", False)]
)
def test_is_test_file(path: str, expected: bool):
    assert is_test_file(path) is expected


# ---- statement windows for the duplicate check ----------------------------------------------

TOTAL = """
def {name}({a}, {b}):
    {t} = 0
    for {i} in {a}:
        {t} += {i}
    {t} = {t} * {b}
    print({t})
    record({t})
    return {t}
"""


def window_hashes(source: str, path: str = "pkg/mod.py") -> list[str]:
    return [b.hash for b in analyze(source, path).blocks]


def test_renamed_copy_has_the_same_window():
    first = TOTAL.format(name="a", a="x", b="y", t="total", i="n")
    copy = TOTAL.format(name="b", a="items", b="factor", t="acc", i="item")
    assert window_hashes(first) == window_hashes(copy) != []
    (block,) = analyze(first).blocks
    assert (block.line, block.end_line, block.function) == (3, 9, "a")


def test_renaming_must_be_consistent():
    first = TOTAL.format(name="a", a="x", b="y", t="total", i="n")
    mixed = first.replace("record(total)", "record(other)")
    assert window_hashes(first) != window_hashes(mixed)


def test_called_names_and_constants_are_kept():
    first = TOTAL.format(name="a", a="x", b="y", t="total", i="n")
    assert window_hashes(first) != window_hashes(first.replace("record(", "audit("))
    assert window_hashes(first) != window_hashes(first.replace("= 0", "= 1"))


def test_imports_and_docstrings_do_not_count():
    imports = '"""Module."""\nimport a\nimport b\nimport c\nfrom d import e\nfrom f import g\nimport h\n'
    assert window_hashes(imports) == []


def test_short_lists_and_test_files_have_no_windows():
    assert window_hashes("def f(x):\n    y = x\n    return y\n") == []
    source = TOTAL.format(name="a", a="x", b="y", t="total", i="n")
    assert window_hashes(source, "tests/test_mod.py") == []
    assert PythonAnalyzer().analyze("pkg/mod.py", source, Thresholds(duplicate_statements=0)).blocks == []


def test_a_run_of_fields_or_constants_has_no_window():
    fields = "class M:\n" + "".join(f"    f{n}: int = Field(default={n})\n" for n in range(8))
    assert window_hashes(fields) == []
    assert window_hashes("".join(f"C{n} = other.c{n}\n" for n in range(8))) == []
