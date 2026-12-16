from pytest_bdd import given, parsers, scenarios, then, when

from codehealth.cli import main
from codehealth.models import DeltaResult
from tests import samples
from tests.conftest import Repo

scenarios("features/delta.feature")


@given("a repo on main with a parser that has nesting 5", target_fixture="state")
def parser_repo(repo: Repo) -> dict[str, object]:
    repo.commit({"pkg/parser.py": samples.NESTED})
    return {"repo": repo, "gate": "warn"}


@given(parsers.parse('the gate is "{gate}"'))
def set_gate(state: dict[str, object], gate: str) -> None:
    state["gate"] = gate


@when("I nest the parser one level deeper without committing")
def worsen(state: dict[str, object]) -> None:
    repo = state["repo"]
    assert isinstance(repo, Repo)
    repo.write("pkg/parser.py", samples.NESTED_WORSE)


@when("I flatten the parser without committing")
def flatten(state: dict[str, object]) -> None:
    repo = state["repo"]
    assert isinstance(repo, Repo)
    repo.write("pkg/parser.py", "def parse(rows):\n    return [c for r in rows for c in r]\n")


def _delta(state: dict[str, object]) -> DeltaResult:
    repo = state["repo"]
    assert isinstance(repo, Repo)
    return repo.service().delta()


@then(parsers.parse('the delta verdict is "{verdict}"'))
def verdict_is(state: dict[str, object], verdict: str) -> None:
    assert _delta(state).verdict == verdict


@then(parsers.parse('the decline names the function "{function}" with nesting {value:d}'))
def decline_names(state: dict[str, object], function: str, value: int) -> None:
    (f,) = _delta(state).files
    assert [(s.function, s.metric, s.value) for s in f.smells_worse] == [(function, "nesting", value)]


@then(parsers.parse('the delta lists "{kind}" as fixed'))
def lists_fixed(state: dict[str, object], kind: str) -> None:
    (f,) = _delta(state).files
    assert [s.kind.value for s in f.smells_fixed] == [kind]


@then(parsers.parse("codehealth delta exits with {code:d}"))
def exits_with(state: dict[str, object], code: int) -> None:
    repo = state["repo"]
    assert isinstance(repo, Repo)
    try:
        gate_is_fail = "true" if state["gate"] == "fail" else "false"
        main(["--repo", str(repo.root), "delta", "--gate-is-fail", gate_is_fail])
        actual = 0
    except SystemExit as exc:
        actual = int(exc.code or 0)
    assert actual == code
