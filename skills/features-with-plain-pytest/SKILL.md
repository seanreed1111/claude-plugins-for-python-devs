---
name: features-with-plain-pytest
description: Use when turning approved Gherkin .feature files into plain pytest test functions in a Python project, with no BDD library, or when fixing or reviewing such tests. This is the default binding, including in projects that have pytest-bdd installed, unless the pytest skill's router says pytest-bdd fits and the user agrees. Covers one test per scenario, names and docstrings taken from the scenario, every step copied as a comment, Background as a fixture, Scenario Outline as parametrize, exact asserts and refusals, stubs for code that does not exist yet, and proving every new test fails first. Writing the feature files is the gherkin-feature-files skill; binding them with pytest-bdd step definitions is the features-with-pytest-bdd skill.
---

# Binding features to plain pytest tests

## Quick path

Follow these steps in order. Each one points to the section with the detail.

1. Read the project (section 0).
2. Check the feature file is approved and every scenario has an exact `Then`. If not, stop and go back to `gherkin-feature-files`.
3. Make one test module per feature file and one test per scenario, in the feature's order (section 1).
4. Name each test from its scenario title, add its docstring and copy every step line as a comment (section 2).
5. Write each body: Given arranges, one `When` call, one exact assert per `Then` (sections 3 and 4).
6. Turn Background into a fixture and each Scenario Outline into `parametrize` (sections 5 and 6).
7. Add stubs only for code that does not exist yet (section 7).
8. Run the new module and see each test fail for the missing behaviour, then run the suite (section 8).

**Done when:** every box in section 10 is ticked and each new test was seen failing for the missing behaviour.

This is the default binding: feature files as the specification, no BDD library, no step registry, no parsers, no
extra dependency. Each scenario then becomes one ordinary pytest function, and the feature file stays the readable
source the test is checked against line by line.

This skill starts where [`gherkin-feature-files`](../gherkin-feature-files/SKILL.md) stops: at an approved feature
file. If the feature file is not approved, or a scenario has no exact `Then`, go back to that skill. Use
[`features-with-pytest-bdd`](../features-with-pytest-bdd/SKILL.md) instead only when the
[router in the `pytest` skill](../pytest/SKILL.md#which-testing-skill-the-router) says it fits and the user agrees. General pytest
practice (fixtures, fakes, fake secrets) is in the [`pytest`](../pytest/SKILL.md) skill.

## 0. Read the project first

The project's own rules win over this skill. Read:

- The project's `CLAUDE.md` for where features and their test modules live, and who approves features.
- `pyproject.toml` → `[tool.pytest.ini_options]` for `testpaths` and `addopts`.
- The project's test support module (fakes, builders), usually `src/pkg/tests/`. Reuse what is there.

## 1. From feature file to test module

| In the feature file | In the test module |
|---|---|
| The file `features/<name>.feature` | One module `test_<name>.py` beside the `features/` folder. Each run of characters other than `a`-`z` and `0`-`9` in `<name>` becomes `_`: `fetch-items.feature` gives `test_fetch_items.py` |
| `Feature:` and its description | The module docstring `"""Tests for <path of the feature file>."""` only |
| `Background:` | One `@pytest.fixture` (section 5) |
| `Rule:` | Nothing; its scenarios become tests as usual |
| `Scenario:` or `Example:` | One test function |
| `Scenario Outline:` | One test function with `@pytest.mark.parametrize` (section 6) |
| `Examples:` row | One `pytest.param(..., id="...")` |
| `@tag` | Nothing, unless the project maps tags to markers. Then register each one (`--strict-markers`) |
| Each step line | A comment above the code that does it (section 2) |

- Layout per package: `src/pkg/items/tests/features/fetch-items.feature` and
  `src/pkg/items/tests/test_fetch_items.py`, unless the project says otherwise.
- The module holds exactly one test per scenario or outline, in the feature's order. Unit tests that the feature does
  not ask for go in another module.
- Imports are absolute and name the installed package (`from pkg.items.fetch import fetch_since`).

## 2. Names, docstrings and step comments

Every test traces to its scenario, so a reader can put the two files side by side.

- **Name:** the scenario title, lowercased, every run of other characters turned into one `_`, leading and trailing
  `_` dropped, `test_` in front. `A cutoff after the last item returns nothing` gives
  `test_a_cutoff_after_the_last_item_returns_nothing`. If two scenario titles give the same name, stop and ask the
  feature's owner to retitle one; don't add a suffix.
- **Docstring:** the keyword and the exact title with a period: `"""Scenario: A cutoff after the last item returns
  nothing."""` (`Example:` or `Scenario Outline:` when the feature uses those).
- **Step comments:** copy every step line, keyword included, as `# ` plus the line. Background steps come first in
  every test, with ` (Background)` at the end. Keep `<placeholders>` as written. Every step gets a comment, even when
  its code lives in a fixture.

### A complete module

The feature, `src/pkg/items/tests/features/fetch-items.feature`:

```gherkin
Feature: Fetch items since a cutoff
  Background:
    Given a source with two items

  Scenario: A cutoff after the last item returns nothing
    When I fetch items since 2026-07-01
    Then I get no items

  Scenario: A cutoff before 2000 is refused
    When I fetch items since 1999-12-31
    Then the fetch is refused with "cutoff 1999-12-31 is before 2000-01-01"
```

The stub (section 7) the tests import until the behaviour exists:

```python
# src/pkg/items/fetch.py
from datetime import date

from pkg.items.models import Item
from pkg.items.ports import ItemSource


class CutoffTooEarlyError(ValueError):
    """The cutoff is before the first date the source can hold."""


def fetch_since(source: ItemSource, cutoff: date) -> list[Item]:
    """Return the source's items published on or after the cutoff."""
    raise NotImplementedError
```

The test module. It runs with the project's `Item` model and `FakeItemSource` fake (the `pytest` skill, section 3):

```python
# src/pkg/items/tests/test_fetch_items.py
"""Tests for src/pkg/items/tests/features/fetch-items.feature."""

from datetime import UTC, date, datetime

import pytest

from pkg.items.fetch import CutoffTooEarlyError, fetch_since
from pkg.items.models import Item
from pkg.tests.fakes import FakeItemSource


@pytest.fixture
def source() -> FakeItemSource:
    """Background: a source with two items."""
    return FakeItemSource(
        items=[
            Item(id="a", published_at=datetime(2026, 1, 1, tzinfo=UTC), text=""),
            Item(id="b", published_at=datetime(2026, 6, 1, tzinfo=UTC), text=""),
        ]
    )


def test_a_cutoff_after_the_last_item_returns_nothing(source: FakeItemSource) -> None:
    """Scenario: A cutoff after the last item returns nothing."""
    # Given a source with two items (Background)
    # When I fetch items since 2026-07-01
    fetched = fetch_since(source, date(2026, 7, 1))
    # Then I get no items
    assert fetched == []


def test_a_cutoff_before_2000_is_refused(source: FakeItemSource) -> None:
    """Scenario: A cutoff before 2000 is refused."""
    # Given a source with two items (Background)
    # When I fetch items since 1999-12-31
    # Then the fetch is refused with "cutoff 1999-12-31 is before 2000-01-01"
    with pytest.raises(CutoffTooEarlyError, match="cutoff 1999-12-31 is before 2000-01-01"):
        fetch_since(source, date(1999, 12, 31))
```

Against the stub, both tests fail with `NotImplementedError`, which section 8 counts as the right failure.

## 3. The test body

- **Given is arrange**, through the public API or the Background fixture.
- **When is act: exactly one call** to the behaviour under test, its result stored.
- **Then is assert: one `assert` or one `pytest.raises` block per `Then`, `And` or `But` line** after the `When`. A
  scenario that names several effects gets an assert for each.
- **No `if`, `for`, `while` or `try`** in a test, and no `with` other than `pytest.raises`. A test that branches can
  pass without checking anything.
- Reading state in a `Then` through public query functions is allowed; that is not a second action.
- When the `When` step calls async code, the test is `async def` and the module sets `pytestmark = pytest.mark.anyio`,
  as the `async-http` skill says (section 4); if the project already uses `pytest-asyncio`, use its marker instead.

## 4. Asserts and refusals

- **Exact values,** written as literals from the feature or as the outline's parameter: `assert hits == [27, 3]`,
  not `assert hits` or `len(hits) > 0`. Never compute the expected value with the code's own logic.
- **Observable outcomes only:** return values, public attributes, raised errors, what a fake recorded at a boundary.
  Never private attributes or the order of internal calls.
- **A raised refusal** names the specific error class and a stable part of its message:
  `with pytest.raises(CutoffInFutureError, match="cutoff 2027-01-01 is after today"):` with only the `When` call
  inside. Then assert that nothing changed, when the feature says so.
- **A returned refusal** (an outcome object that says accepted or refused): assert its exact fields, and call it
  outside any `pytest.raises`, so an unexpected raise fails the test.
- **Each rule fails in both directions.** A rule that refuses needs the scenario that accepts too, so "always
  refuse" and "always accept" both fail somewhere. If the feature lacks one, report the gap; do not add the test
  here.

## 5. Background fixtures

- One `@pytest.fixture` per thing the Background creates, named after it in snake_case, with a return type.
- Its docstring is `Background: ` and the step text without its keyword.
- Every test in the module takes it as an argument. Build real objects; fake only boundaries.

## 6. Scenario Outlines

```python
@pytest.mark.parametrize(
    ("cutoff", "count"),
    [
        pytest.param("2025-12-31", 2, id="day-before-first"),
        pytest.param("2026-01-01", 2, id="on-first"),
        pytest.param("2026-07-01", 0, id="after-last"),
    ],
)
def test_items_on_or_after_the_cutoff_are_returned(source: FakeItemSource, cutoff: str, count: int) -> None:
    """Scenario Outline: Items on or after the cutoff are returned."""
    # Given a source with two items (Background)
    # When I fetch items since <cutoff>
    fetched = fetch_since(source, date.fromisoformat(cutoff))
    # Then I get <count> items
    assert len(fetched) == count
```

- One parametrize argument per `Examples` column, same name and order; one `pytest.param` per row, in table order.
- Whole numbers become `int`, decimals `float`, everything else `str`. Every `id` says why the row exists and is
  unique in the test.
- Assert with the parameter, never with a value derived from it.

## 7. Stubs for code that does not exist yet

Add only what the tests need to import and set up, so they fail on the missing behaviour and nothing else:

- the function the `When` calls: a typed signature, a docstring, and `raise NotImplementedError`;
- a class the `Given` steps build: a constructor that stores its arguments, no logic;
- each error class a `Then` names, in full.

Fakes stand in only for boundaries (the network, the clock, the file system, another process), never for the code
under test. Fake secrets contain `FAKEFAKEFAKE` (the `pytest` skill).

## 8. Prove every new test fails first

Run the new module and read why each test fails. The count is one per scenario plus one per outline row.

| Result | Meaning | What to do |
|---|---|---|
| `AssertionError` on the missing behaviour, or `NotImplementedError` from a stub | Correct | Keep it |
| `ImportError`, `AttributeError`, `TypeError` from a wrong call, a setup `ERROR` | The test or stub is broken | Fix it and run again |
| Passes | The assert checks nothing, or the behaviour already exists | Tighten it. If it is already exact, tell the user. Don't delete it |

A guard scenario, written to stop a fix from going too far, may pass from the start; say so in your report. Then run
the whole suite: the only failures must be the new ones.

## 9. Never do these

- Write tests from a feature that is not approved, or change an approved feature to fit the tests.
- Edit an expected value or a `match=` to make code pass, or weaken an assert to get green.
- Skip or xfail a new test.
- Add pytest-bdd, or any other dependency, without asking.

## 10. Check before you finish

- [ ] One test per scenario, in order, named and documented from the title.
- [ ] Every step line, Background included, is a comment above its code.
- [ ] One `When` call per test; no `if`, `for`, `while` or `try`.
- [ ] Every `Then` is an exact assert or a specific refusal, plus "nothing changed" where the feature says so.
- [ ] Background is a fixture; outlines are parametrize with one `id` per row.
- [ ] Every new test was seen failing for the missing behaviour, and the rest of the suite still passes.
