---
name: gherkin-feature-files
description: Use when writing, reviewing or extending Gherkin .feature files (acceptance scenarios, Given/When/Then, Scenario Outlines, Rule, Background) in a Python project, whatever binds them to tests. Covers which cases are scenarios and which are unit tests, tracing every requirement to a scenario, the axes that find missing scenarios (count, boundary, input class, failure partway, every effect and more), readable declarative scenarios, and approval before any test is written. Binding approved features to tests is the features-with-plain-pytest skill by default; features-with-pytest-bdd only when the pytest skill's router says pytest-bdd fits and the user agrees.
---

# Writing complete Gherkin feature files

## Quick path

Follow these steps in order. Each one points to the section with the detail.

1. Read the requirements, the project's `CLAUDE.md` and the existing feature files (section 0).
2. Decide for each case whether it is a scenario or a unit test (section 1).
3. Write each rule as one plain sentence, then build the coverage table (section 2, steps 1 and 2).
4. Try each rule along every axis that applies (section 4).
5. Write the feature, grouped by `Rule:`, with a Background and Scenario Outlines for repeats (sections 3 and 5).
6. Run the review checklist and fix every miss (section 7).
7. Show the feature file and the coverage table to the requirements' owner, then stop: no tests until they approve (section 2, steps 7 and 8).

**Done when:** every box in section 7 is ticked and the feature file and coverage table were sent to the owner for approval.

A feature file is a specification a domain reader can check, and it is also the list of tests that will be written.
Two things make it useful: each scenario reads clearly, and no requirement is left without one. Most of this skill is
about the second, because a clear, well-written feature file that misses a case passes review and lets the defect
through.

This skill covers writing the feature file. Binding it to tests is
[`features-with-plain-pytest`](../features-with-plain-pytest/SKILL.md) by default: plain pytest test functions with no
BDD library. Use [`features-with-pytest-bdd`](../features-with-pytest-bdd/SKILL.md) only when the
[router in the `pytest` skill](../pytest/SKILL.md#which-testing-skill-the-router) says pytest-bdd fits and the user agrees.

## 0. Read the project first

The project's own rules win over this skill. Read:

- **The requirements** the feature serves: the spec, issue, ADR, brief or acceptance criteria. Scenarios trace to
  their sentences, so find them before writing anything.
- The project's `CLAUDE.md` for where features live and who approves them.
- The existing `.feature` files, so the new one reuses their phrases and domain words.

## 1. Scenario or unit test?

| Put it in a `.feature` | Keep it in a unit test |
|---|---|
| Behaviour a user, product owner or domain expert would recognise | Internal logic, helpers, parsing details |
| A few representative examples of a rule | Exhaustive edge cases and long input tables |
| Outcomes in domain words ("the exposure is flagged") | Exact error codes, log fields, types |
| Cross-component flows through the public API | One class or function in isolation |

If no one outside the team would ever read the scenario, it's a unit test. Don't duplicate the same check in both.
The [router in the `pytest` skill](../pytest/SKILL.md#which-testing-skill-the-router) lists, by kind of thing under test, what needs no feature file at all.

**Sending a case to a unit test does not excuse it.** The coverage table (section 2) names, for every requirement,
the scenario *or* the unit test that covers it. An edge case that belongs in a unit test still has to exist.

## 2. Workflow

1. **Find the behaviour.** Ask what a user, a caller or another system gets out of it, and under what conditions.
   Write each rule in one plain sentence before any Gherkin. If you cannot, ask.
2. **Build the coverage table.** List every requirement sentence this capability must make true, one row each,
   quoted, with the scenario or unit test that covers it. A row with neither is marked out of scope, with the
   reason. A sentence that spans two components (what one side states and what the other enforces) gets a row on
   each side. For the worked feature in section 3:

   | Requirement (quoted) | Covered by | Notes |
   |---|---|---|
   | "returns the items published on or after the cutoff" | Scenario Outline "Cutoff filters older items" | The four cutoffs cover before, on, between and after |
   | "oldest first" | Unit test `test_fetch_returns_items_oldest_first` | Ordering is a detail of the code, not a business rule |
   | "the cache is refreshed hourly" | Out of scope | Owned by the cache feature, not by fetching |
3. **Try each rule along the axes** in [section 4](#4-finding-every-scenario) and write an example for every axis that
   applies.
4. **Write the feature** (section 3): group the examples by `Rule:`, one behaviour per scenario.
5. **Pull out repeats.** Shared `Given` steps go in a `Background`; near-identical examples become a
   `Scenario Outline` (section 5).
6. **Run the review checklist** (section 7) and fix every miss.
7. **Get approval before tests.** Show the feature file and its coverage table together to the person who owns the
   requirements. Tests are written only for an approved file. Then end your turn. Write no tests until the owner
   approves.
8. **Report** the file paths, the coverage table, and every behaviour you could not pin down, as questions, not
   guesses. Do not invent behaviour the requirements do not state.

## 3. Writing features

```gherkin
@items
Feature: Fetch items since a cutoff
  A source returns only the items published on or after the cutoff.

  Sources: SPEC.md "Fetching" ("returns the items published on or after the cutoff, oldest first").

  Background:
    Given a source with these items:
      | id | published  |
      | a  | 2026-01-01 |
      | b  | 2026-06-01 |

  Rule: An item published on or after the cutoff is returned

    Scenario Outline: Cutoff filters older items
      When I fetch items since <cutoff>
      Then I get <count> items

      Examples:
        | cutoff     | count |
        | 2025-12-31 | 2     |
        | 2026-01-01 | 2     |
        | 2026-03-01 | 1     |
        | 2026-07-01 | 0     |
```

- One `Feature` per capability, one file per feature, in the folder the project names (for a `src/` layout: the
  package's `tests/features/`, or `tests/bdd/features/` in a pytest-bdd project).
- A title, a one-line description saying why the feature exists, and a `Sources:` line naming the requirement
  sections it serves.
- **Declarative, not procedural:** "When I submit the order", not "When I click the blue button and wait 2 seconds".
  No CSS selectors, URLs, SQL or class names.
- Each scenario tests one behaviour: a few `Given`, one `When`, then `Then` steps. Use `And` or `But` for extra steps
  of the same kind. Aim for 3 to 7 steps.
- `Given` is a state, `When` is one event, `Then` is something a caller can observe: a response, a message, a
  recorded value. Not a private attribute.
- `Background` holds only `Given` steps shared by every scenario in the file. Keep it short.
- `Rule:` groups the scenarios that illustrate one business rule.
- Use the domain words the project already uses (its glossary or `CLAUDE.md`), one phrase per meaning.
- Each `Then` has an exact, checkable value. "It works" and "the result is correct" are not outcomes.

## 4. Finding every scenario

A rule with one happy-path example is not covered. Defects hide in the cases the first example didn't need, and
a scenario written from the design shares the design's blind spots. For each rule, write an example along every axis
below that applies, or say in the feature description why it doesn't.

| Axis | Ask | Example |
|---|---|---|
| Count | What happens with 0, 1 and several? | A source with no items, one item, many; a reply with several tool calls |
| Across | Does the rule hold across other records, users, tenants, runs, not only the current one? | An id unique across every source, not only within one |
| Boundary | Where does the outcome flip? Use the spec's or the code's own constants, not round numbers. | An item published exactly at the cutoff; one second less than the timeout |
| Input class | Valid, valid but the wrong shape, invalid, empty? | A cutoff of `2026-13-01`, `""`, or a datetime with a timezone; JSON that is a list, not an object |
| Failure partway | What if a call raises halfway through? Is everything opened also closed, and nothing half-written? | The source fails on the third item: nothing is saved and the connection is closed |
| Every effect | For each outcome, what does the caller get **and** what is stored, logged, traced or emitted? | A refused order returns the reason, stores nothing and logs one warning |
| Contract | Is what one side states the same as what the other side enforces? | The API docs list every field the validator rejects; a prompt states every rule its validator checks |
| Next step | Can the reader of the result act on it without guessing? | A cut page of results names the next cursor |
| Shared resources | Is a limit shared fairly among the parts that use it? | A rate limit shared across workers is not used up by the first one |
| Named faults | Does every failure that the spec, the upstream API or the test harness names have a scenario? | 429 with and without `Retry-After`, 503, a timeout, an empty reply |

Two rules about where the expected values and the gaps come from:

- **Expected values come from an independent source.** A `Then` takes its value from the requirements, a reference
  dataset, or code that existed before this change, quoted. It never takes it from the design being tested. Mark any
  value that is a design choice as such in the feature description ("a design choice; the spec gives no number").
- **Open questions about limits block approval.** A question about time, size, rate, money, security or what is
  recorded is answered by the requirements' owner before the feature is approved. Approving a batch of features is
  not an answer to the questions inside them. Other questions may take a default, written down with its reason.

Every real run or incident feeds back: each unexpected behaviour becomes a scenario in the feature of the component
responsible, before any code changes.

Requirements that are not code get scenarios too. A required document, a deliverable or a rule such as "no secret
in the logs" can be checked by a scenario that reads the repository's own files. Write it at the start, so it stays
red until the work is done.

## 5. Scenario Outlines

- `<name>` placeholders are filled from the `Examples` table, which names one column per placeholder.
- Use an outline for the same behaviour with different data. Each row is a distinct case: one row per side of a
  boundary, one per input class. Rows that test the same thing are cut.
- Keep tables small. Long tables belong in a parametrized pytest test.
- Never mix rows that succeed with rows that are refused in one outline: the test would need an `if`. Split them
  into two outlines.
- Several `Examples` blocks may each carry a tag (`@positive`, `@negative`).

## 6. Tags

- Tags are short, lowercase, and name a capability or a speed (`@items`, `@slow`). Reuse the project's existing tags
  for the same meaning.
- Don't put requirement ids in tags or step text; the `Sources:` line carries them.
- Under pytest-bdd every tag becomes a pytest marker and must be registered: [`features-with-pytest-bdd`](../features-with-pytest-bdd/SKILL.md),
  section 5. Under plain pytest tags are not turned into markers.

## 7. Review checklist

Run it before you report, and when you review someone else's feature file.

- [ ] One `Feature` per file, with a title, a one-line reason, and a `Sources:` line.
- [ ] Every scenario title states one behaviour, with one `When` and an exact, observable `Then`.
- [ ] No UI or implementation words; the wording would survive a change of implementation.
- [ ] The coverage table quotes every requirement sentence for this capability, and each has a scenario, a unit
      test, or a stated reason.
- [ ] Each rule is tried along every axis in section 4 that applies (count, across, boundary, input class, failure
      partway, every effect, contract, next step, shared resources, named faults).
- [ ] Every expected value is quoted from an independent source, or marked as a design choice.
- [ ] No open question about a limit is left to a default.
- [ ] Someone other than the author of the design checked the scenarios against the coverage table: the
      requirements' owner, or a fresh session given the requirements and the feature file, not the design.
- [ ] Read aloud, the file makes sense to someone who has never seen the code.
