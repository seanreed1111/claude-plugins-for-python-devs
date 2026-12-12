---
name: gherkin-pytest-bdd
description: Use when writing or changing Gherkin .feature files and their pytest-bdd step definitions in a Python project. Covers what belongs in a feature versus a plain pytest test, writing readable scenarios, Scenario Outlines with Examples, Background and Rule, tags as pytest markers, sharing and reusing steps, and wiring features to tests.
---

# Gherkin features with pytest-bdd

Written against pytest-bdd 9 (the API below has been stable since 8.x). Check the installed version in `uv.lock` or `pip show pytest-bdd` if anything doesn't match.

## 0. Read the project first

The project's own rules win over this skill. Read:

- `pyproject.toml` → `[tool.pytest.ini_options]`: `testpaths`, `markers`, `--strict-markers`, and `bdd_features_base_dir` if the project sets one. By default leave it unset: `scenarios("features/<name>.feature")` then resolves relative to the test module, so features sit next to the tests that bind them.
- The project's `CLAUDE.md` for where features and step files live.
- The existing `.feature` files and step definitions. **Reuse existing step phrases before writing new ones**: `rg -n '@(given|when|then)\(' src` lists them.

## 1. Feature or plain pytest?

| Put it in a `.feature` | Keep it in plain pytest |
|---|---|
| Behaviour a user, product owner or domain expert would recognise | Internal logic, helpers, parsing details |
| A few representative examples of a rule | Exhaustive edge cases and long input tables |
| Outcomes in domain words ("the exposure is flagged") | Exact error codes, log fields, types |
| Cross-component flows through the public API | One class or function in isolation |

If no one outside the team would ever read the scenario, it's a unit test. Don't duplicate the same check in both.

## 2. Writing features

```gherkin
@items
Feature: Fetch items since a cutoff
  A source returns only the items published on or after the cutoff.

  Background:
    Given a source with these items:
      | id | published  |
      | a  | 2026-01-01 |
      | b  | 2026-06-01 |

  Scenario Outline: Cutoff filters older items
    When I fetch items since <cutoff>
    Then I get <count> items

    Examples:
      | cutoff     | count |
      | 2025-12-31 | 2     |
      | 2026-03-01 | 1     |
```

- One `Feature` per capability, one file per feature. Features live beside the code they describe, in that package's `tests/bdd/features/` folder (for `src/pkg/core/`: `src/pkg/core/tests/bdd/features/<capability>.feature`), grouped in sub-folders only when a package has many.
- A title and a one-line description saying why the feature exists.
- **Declarative, not procedural:** "When I submit the order", not "When I click the blue button and wait 2 seconds". No CSS selectors, URLs, SQL or class names.
- Each scenario tests one rule: a few `Given`, one `When`, then `Then` steps. Use `And` or `But` for extra steps of the same kind. Aim for 3 to 7 steps.
- `Background` holds only `Given` steps shared by every scenario in the file. Keep it short.
- `Rule:` groups scenarios that illustrate one business rule; tags on a Rule apply to everything under it.
- Use domain words the project already uses (check the glossary or `CLAUDE.md`).

## 3. Scenario Outlines

- `<name>` placeholders are filled from the `Examples` table and are only parsed in outlines.
- Values reach steps **through the step parser**, not as fixtures: write the step with `parsers.parse("I fetch items since {cutoff}")`, and the column value arrives as `cutoff`.
- Keep tables small and meaningful (the boundary cases). Long tables belong in a parametrized pytest test.
- You can have several `Examples` blocks, each tagged (`@positive`, `@negative`) and selectable with `-m` or `-k`.
- Empty cells arrive as `""`. If you need `None`, convert in the parser.

## 4. Tags

- Tags become pytest markers without the `@` (`@items` → `-m items`).
- With `--strict-markers`, **every tag must be registered** under `markers` in `pyproject.toml`, or the run fails. Add the marker in the same change as the tag.
- Reuse the project's existing markers (`slow`, `live`) for the same meaning.

## 5. Wiring features to tests

One small test module binds a folder or file of features:

```python
# src/pkg/items/tests/bdd/test_items.py
from pytest_bdd import scenarios

from pkg.items.tests.bdd.steps.item_steps import *  # the step modules register their fixtures in this module

scenarios("features")  # every feature under src/pkg/items/tests/bdd/features/, relative to this module
```

- Use `@scenario("file.feature", "Scenario name")` only when one scenario needs a custom test body; it must come before the `scenarios(...)` call in the module.
- Generate stubs instead of typing them: `pytest-bdd generate src/pkg/items/tests/bdd/features/fetch.feature`, and list unbound scenarios and missing steps with `pytest --generate-missing --feature src/pkg/items/tests/bdd/features src/pkg/items/tests/bdd`.

## 6. Step definitions

```python
# src/pkg/items/tests/bdd/steps/item_steps.py: step definitions for this package's features
from pytest_bdd import given, parsers, then, when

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

- **Steps are thin.** They call the app's public API or composition root and the project's fakes. No business logic, no branching, no loops beyond turning a table into objects.
- Pass state between steps with `target_fixture` (the step's return value becomes a fixture), not with globals or a shared dict.
- Layout per package: `tests/bdd/test_*.py` (binds features), `tests/bdd/features/*.feature`, `tests/bdd/steps/*_steps.py`. Every `tests/`, `bdd/` and `steps/` folder is a package (`__init__.py`) and all imports are absolute (`from pkg.items.tests.bdd.steps.item_steps import ...`).
- A test module star-imports the step modules it needs, so the fixtures register in that module. Steps used by several packages go in the lowest package that contains all their users, usually `src/pkg/tests/bdd/steps/`; a package's steps may be imported by tests of packages that depend on it. A `conftest.py` also works for steps that every test below it should see.
- **One phrase per meaning.** Before adding a step, search for an existing one that says the same thing and parametrize it (`{count:d}`) rather than adding a near-duplicate. Use the `parse` parser for typed placeholders, `cfparse` for cardinality fields such as `{values:Type+}` (with `extra_types`), and `re` only when you need a regex.
- `datatable` (a list of rows, each a list of cells) and `docstring` (one string) are reserved argument names for a step's table and doc string. Don't use them for anything else.
- Steps can use any pytest fixture (`tmp_path`, the project's settings or fakes).

## 7. Check before you finish

1. `uv run pytest src/pkg/items -q` (the package's tests, or the project's command), then the full suite.
2. `pytest --generate-missing --feature src/pkg/items/tests/bdd/features src/pkg/items/tests/bdd` reports nothing missing.
3. Every new tag is a registered marker; the run passes with `--strict-markers`.
4. Read the feature file aloud: it should make sense to someone who has never seen the code.
