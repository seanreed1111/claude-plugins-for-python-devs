---
name: features-with-pytest-bdd
description: Use when binding approved Gherkin .feature files to tests with pytest-bdd, once the pytest skill's router says pytest-bdd fits (non-developers edit and run the scenarios, the feature is a contract that must not drift, or an existing step library covers it) and the user agrees, or when fixing or reviewing an existing pytest-bdd binding. Otherwise features are bound to plain pytest (the features-with-plain-pytest skill), even in a project that has pytest-bdd installed. Covers wiring features with scenarios(), step definitions and step reuse, typed step parsers, Scenario Outline values, data tables and doc strings, registering tags as pytest markers, and proving every new scenario fails before the code exists. Writing or reviewing the feature files themselves is the gherkin-feature-files skill.
---

# Binding features to tests with pytest-bdd

## Quick path

Follow these steps in order. Each one points to the section with the detail.

1. Check that the `pytest` skill's router says pytest-bdd fits and the user agreed. If not, stop and use `features-with-plain-pytest` (the paragraph "Check first that pytest-bdd is the right binding" below).
2. Check the feature file is approved and every scenario has an exact `Then`. If not, stop and go back to `gherkin-feature-files`.
3. Read the project and list the existing step phrases (section 0).
4. Wire the features to a test module with `scenarios()` (section 1).
5. Write the step definitions, reusing existing phrases (section 2), with outline values through parsers (section 3) and failure fakes at the boundary (section 4).
6. Register every new tag as a pytest marker (section 5).
7. Run the new scenarios and see each one fail for the missing behaviour (section 6).
8. Run the four checks in section 7.

**Done when:** all four checks in section 7 pass and each new scenario was seen failing for the missing behaviour.

Written against pytest-bdd 9.0.1 (the API below has been stable since 8.x). Check the installed version in `uv.lock`
or `uv tree` if anything doesn't match.

Versions this skill was checked against (PyPI, 22 December 2026):

| Package | Version | Role |
|---|---|---|
| `pytest-bdd` | 9.0.1 | Binds `.feature` files to step definitions |
| `pytest` | 9.2.0 | Test runner |
| `parse` | 1.22.4 | The parser behind `parsers.parse`; pytest-bdd installs it |

This skill starts where [`gherkin-feature-files`](../gherkin-feature-files/SKILL.md) stops: at an approved feature
file. If the feature file is not approved, or a scenario has no exact `Then`, go back to that skill and fix the
feature first. A step definition can't make up for a scenario that is missing or vague.

**Check first that pytest-bdd is the right binding.** Plain pytest
([`features-with-plain-pytest`](../features-with-plain-pytest/SKILL.md)) is the default, and pytest-bdd is never
mandatory, even in a project that has it installed. Use this skill only when the
[router in the `pytest` skill](../pytest/SKILL.md#which-testing-skill-the-router) says it fits and the user agrees: non-developers edit the scenarios and expect them
to run, the feature is a contract whose wording must not drift from the tests, or an existing step library already
covers most steps. Never add pytest-bdd to a project on your own. Unit-level behaviour, long input tables, error codes
and UI click flows are plain pytest, with no feature file at all.

## 0. Read the project first

The project's own rules win over this skill. Read:

- `pyproject.toml` → `[tool.pytest.ini_options]`: `testpaths`, `markers`, `--strict-markers`, and
  `bdd_features_base_dir` if the project sets one. By default leave it unset: `scenarios("features/<name>.feature")`
  then resolves relative to the test module, so features sit next to the tests that bind them.
- The project's `CLAUDE.md` for where features and step files live.
- The existing step definitions. **Reuse existing step phrases before writing new ones**:
  `rg -n '@(given|when|then)\(' src` lists them.

## 1. Wiring features to tests

One small test module binds a folder or file of features:

```python
# src/pkg/items/tests/bdd/test_items.py
from pytest_bdd import scenarios

from pkg.items.tests.bdd.steps.item_steps import *  # registers the step fixtures in this module

scenarios("features")  # every feature under src/pkg/items/tests/bdd/features/, relative to this module
```

The star import is how pytest-bdd registers the steps in this module; keep it. Ruff 0.17's default rules and the
`python-project-setup` template don't enable `F403` (star imports), and they do report an unused `noqa`, so add
`# noqa: F403` to that line only if `uv run ruff check` reports `F403` there.

- Use `@scenario("file.feature", "Scenario name")` only when one scenario needs a custom test body; it must come
  before the `scenarios(...)` call in the module.
- Generate stubs instead of typing them: `pytest-bdd generate src/pkg/items/tests/bdd/features/fetch.feature`, and
  list unbound scenarios and missing steps with
  `pytest --generate-missing --feature src/pkg/items/tests/bdd/features src/pkg/items/tests/bdd`.

## 2. Step definitions

```python
# src/pkg/items/tests/bdd/steps/item_steps.py: step definitions for this package's features
from collections.abc import Sequence
from datetime import UTC, datetime

from pytest_bdd import given, parsers, then, when

# The project's own model and fake: use their real import paths.
from pkg.items.models import Item
from pkg.tests.fakes import FakeItemSource


def _day(text: str) -> datetime:
    return datetime.fromisoformat(text).replace(tzinfo=UTC)


@given("a source with these items:", target_fixture="source")
def source_with_items(datatable: Sequence[Sequence[object]]) -> FakeItemSource:
    header, *rows = [[str(cell) for cell in row] for row in datatable]
    records = [dict(zip(header, row, strict=True)) for row in rows]
    items = [Item(id=r["id"], published_at=_day(r["published"]), text="") for r in records]
    return FakeItemSource(items=items)


@when(parsers.parse("I fetch items since {cutoff}"), target_fixture="fetched")
def fetch_since(source: FakeItemSource, cutoff: str) -> list[Item]:
    return list(source.fetch(since=_day(cutoff)))


@then(parsers.parse("I get {count:d} items"))
def got_count(fetched: list[Item], count: int) -> None:
    assert len(fetched) == count
```

- **Steps are thin.** They call the app's public API or composition root and the project's fakes. No business logic,
  no branching, no loops beyond turning a table into objects.
- **A `Then` step asserts the exact value the scenario states,** with `==` on the whole value, never `assert result`
  or `len(x) > 0`. For a refusal, assert the specific error and message, then that nothing changed.
- **A scenario that names several effects gets one `Then` or `And` step for each.** If the feature says the order is
  refused **and** nothing is stored, the steps check both.
- Pass state between steps with `target_fixture` (the step's return value becomes a fixture), not with globals or a
  shared dict.
- Layout per package: `tests/bdd/test_*.py` (binds features), `tests/bdd/features/*.feature`,
  `tests/bdd/steps/*_steps.py`. Every `tests/`, `bdd/` and `steps/` folder is a package (`__init__.py`) and all
  imports are absolute (`from pkg.items.tests.bdd.steps.item_steps import ...`).
- A test module star-imports the step modules it needs, so the fixtures register in that module. Steps used by
  several packages go in the lowest package that contains all their users, usually `src/pkg/tests/bdd/steps/`; a
  package's steps may be imported by tests of packages that depend on it. A `conftest.py` also works for steps that
  every test below it should see.
- **One phrase per meaning.** Before adding a step, search for an existing one that says the same thing and
  parametrize it (`{count:d}`) rather than adding a near-duplicate. Use the `parse` parser for typed placeholders,
  `cfparse` for cardinality fields such as `{values:Type+}` (with `extra_types`), and `re` only when you need a regex.
- `datatable` (a list of rows, each a list of cells) and `docstring` (one string) are reserved argument names for a
  step's table and doc string. Don't use them for anything else.
- Steps can use any pytest fixture (`tmp_path`, the project's settings or fakes). Fake only boundaries (the network,
  the clock, another process), never the code the scenario is about. Fake secrets contain `FAKEFAKEFAKE` (the
  `pytest` skill).

**Async code.** pytest-bdd 9.0.1 doesn't run `async def` steps: its README and changelog don't mention async
support, and in a check with pytest 9.2.0 an `async def` `Then` step that raises passed, with only a "coroutine was
never awaited" warning (it fails under `-W error`). Write every step as a plain `def`. When a step must call async
code, run it with `anyio.run(fn, *args)` inside the step. When most of the behaviour is async, bind the feature with
plain pytest instead (`features-with-plain-pytest`), where async tests run under `pytest.mark.anyio`.

## 3. Scenario Outline values

- `<name>` placeholders are only parsed in outlines. Values reach steps **through the step parser**, not as fixtures:
  write the step with `parsers.parse("I fetch items since {cutoff}")`, and the column value arrives as `cutoff`.
- Empty cells arrive as `""`. If you need `None`, convert in the parser.
- Several `Examples` blocks, each tagged (`@positive`, `@negative`), are selectable with `-m` or `-k`.

## 4. Steps that simulate failures

The feature's failure scenarios (a source that fails partway, a 429 with no `Retry-After`, a timeout) are bound with
a fake at the boundary that raises or answers that way on cue. Put the fake in the project's shared test support, so
every feature that names the same fault uses the same one. Check the effects the scenario names after the failure:
what the caller got, and that whatever was opened was closed and nothing was half-written.

## 5. Tags as markers

- Tags become pytest markers without the `@` (`@items` → `-m items`).
- With `--strict-markers`, **every tag must be registered** under `markers` in `pyproject.toml`, or the run fails. Add
  the marker in the same change as the tag.

## 6. Prove every new scenario fails first

Before the code exists, run the new scenarios and read why each one fails:

| Result | Meaning | What to do |
|---|---|---|
| Fails on an assertion about the missing behaviour, or `NotImplementedError` from a stub | Correct | Keep it |
| `StepDefinitionNotFoundError`, an import error, a fixture error | The binding is broken | Fix the step or import, then run again |
| Passes | The step checks nothing, or the behaviour already exists | Tighten the `Then` step. If it is already exact, tell the user. Don't delete it |

A guard scenario (one written to stop a fix from going too far) may pass from the start; say so in your report.

## 7. Check before you finish

1. `uv run pytest src/pkg/items -q` (the package's tests, or the project's command), then the full suite.
2. `pytest --generate-missing --feature src/pkg/items/tests/bdd/features src/pkg/items/tests/bdd` reports nothing
   missing.
3. Every new tag is a registered marker; the run passes with `--strict-markers`.
4. Every new scenario was seen failing for the missing behaviour before the code was written (section 6).
