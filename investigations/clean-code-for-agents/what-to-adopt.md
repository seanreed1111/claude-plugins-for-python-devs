# Investigation: Clean Code ideas worth adding to python-dev-toolkit

*Date: 2026-12-14. Status: on 2026-12-14 Sean chose all three additions in section 8; they are in the toolkit as described in section 9, with the duplicate check built straight away rather than after two weeks of use. Angle: which ideas from Robert C. Martin's* Clean Code *help a coding agent write, review or keep Python readable, and which of those fit `python-dev-toolkit` without making it heavy (more context in every session, slower hooks, more findings to wade through).*

## Contents

1. [Summary](#1-summary)
2. [The book, its second edition and its critics](#2-the-book-its-second-edition-and-its-critics)
3. [What the evidence says agents get wrong](#3-what-the-evidence-says-agents-get-wrong)
4. [What the toolkit already enforces](#4-what-the-toolkit-already-enforces)
5. [Idea by idea](#5-idea-by-idea)
6. [Where an idea belongs in the toolkit](#6-where-an-idea-belongs-in-the-toolkit)
7. [Measured: candidate ruff rules on this repository](#7-measured-candidate-ruff-rules-on-this-repository)
8. [Options and recommendation](#8-options-and-recommendation)
9. [Implementation sketch](#9-implementation-sketch)
10. [Rollout](#10-rollout)
11. [Cost of each addition](#11-cost-of-each-addition)
12. [Dos and don'ts](#12-dos-and-donts)
13. [Trade-offs and what was left out](#13-trade-offs-and-what-was-left-out)
14. [Sources](#14-sources)

## 1. Summary

Most of *Clean Code* is either already enforced by this toolkit (function size, nesting, arguments and complexity through `code-health`; error handling through the `ai-code-test-gaps` checklist and `structlog-errors`; naming and formatting through ruff) or is advice that the book's critics, and Martin himself in his 2024-2025 exchange with John Ousterhout, have walked back for real code (very small functions, comments as a failure). Three ideas are left that fit the evidence on what agents get wrong and can be checked cheaply:

| Clean Code idea | Why it matters for agents | Cheapest sound place in the toolkit |
|---|---|---|
| **Duplication** (G5: "DRY") | The best-measured agent problem: duplicated blocks up 81% since 2023 (GitClear), agent PRs 1.87x more semantically redundant than human PRs (MSR 2026) | A new checklist gap in `ai-code-test-gaps`, so the validator searches for an existing helper; later a duplicate-block smell in `code-health` |
| **Flag arguments** (F3) | A positional `True`/`False` hides meaning at the call site; Python has keyword-only parameters, so the fix is one `*` | ruff `FBT` rules (stable in ruff 0.17.7) in the project template and the validator's extra rules |
| **Commented-out code** (C5) | Agents leave the old version behind "for reference" | ruff `ERA001` (stable) in the same two places |

**Rule of thumb for the split:** ruff decides what a parser can see with almost no false alarms, the validator judges what needs the rest of the codebase (is there already a helper for this?), `code-health` measures structure across a change, and the standing rules stay Sean's own words.

**Recommendation:** adopt those three, in that form, and nothing else from the book for now. That adds no hook run time worth measuring (ruff with the two rule groups runs in well under a second), no words to the context of every session, and about 120 words to a skill that loads only when code is written or reviewed. Section 8 has the options and the reasons.

```mermaid
flowchart LR
    book["Clean Code ideas, about 60 heuristics"] --> q1{"Does it help an agent?"}
    q1 -- no or disputed --> rej["Leave out"]
    q1 -- yes --> q2{"Toolkit already checks it?"}
    q2 -- yes --> keep["Keep as is"]
    q2 -- no --> q3{"Cheap and low noise?"}
    q3 -- no --> rej
    q3 -- yes --> adopt["Adopt: duplication, flag arguments, commented-out code"]
```

## 2. The book, its second edition and its critics

### The first edition (2008)

*Clean Code: A Handbook of Agile Software Craftsmanship* (Prentice Hall, 2008) is a Java book. Its chapters on names, functions, comments, formatting, objects, error handling, boundaries, unit tests and classes end in chapter 17, "Smells and Heuristics": a catalogue of short coded rules (C1-C5 comments, F1-F4 functions, G1-G36 general, N1-N7 names, T1-T9 tests). This document uses those codes because they are the most precise way to name an idea.

> The heuristic codes are quoted from the 2008 edition. The second edition's table of contents (below) suggests the catalogue was reorganised; its numbering was not checked.

### The second edition (2025)

Addison-Wesley published a second edition on 30 September 2025 (ISBN 9780135398548, © 2026), described by the publisher as "a comprehensive rewrite." Verified from the publisher's page:

- **Languages:** examples in Java, JavaScript, Go, Python, Clojure, C# and C, no longer Java only.
- **Structure:** four parts (Code, Design, Architecture, Craftsmanship) in 37 chapters, absorbing material from *Clean Architecture* and *The Clean Coder*.
- **AI:** chapter 17 is "AIs, LLMs, and God Knows What". Its content is behind the paywall and was not read for this investigation.
- **An appendix, "The Clean Code Debate"**, which appears to be the Ousterhout exchange below.
- The Comments chapter still opens with comments as "at best, a necessary evil" (O'Reilly preview).

### The critics

- **qntm, "It's probably time to stop recommending Clean Code" (2020).** Keeps the advice that a function should not mix levels of abstraction (G34) and that names should be chosen with care; argues that much of the book's own example code is poor, and recommends Ousterhout's *A Philosophy of Software Design* instead.
- **Ousterhout and Martin, "APOSD vs. Clean Code" (written discussion, September 2024 to February 2025).** The sharpest split is comments: Ousterhout thinks missing comments cost far more than wrong ones; Martin calls every comment "potential misinformation" but says he is "very hostile to gratuitous comments", not to comments in general. On decomposition, Martin concedes the book gives little guidance on recognising over-decomposition, agrees that a hidden side effect in his own example was a mistake, and accepts that his split loops cost performance, while still preferring to "err on the side of decomposition."
- **bugzmanov, "Clean Code: Second Edition Critique" (2025).** Keeps: names matter, small safe extractions that remove duplication, deliberate error handling. Rejects: function size as a target, comments as a failure, moving parameters into instance fields to shorten argument lists (shared mutable state), "essay as a name". On flag arguments it agrees they are a problem but argues for enums over splitting the function, because splitting doesn't remove the two modes. It says the Python examples read as "Java with disclaimers."

What survives all three: **avoid duplication, name things with care, don't mix abstraction levels, avoid boolean flags, handle errors deliberately, delete dead code.** What does not: **tiny functions as a goal, comment minimalism, long descriptive names in place of comments, state in fields to shorten argument lists.**

## 3. What the evidence says agents get wrong

| Source | Finding | What it implies |
|---|---|---|
| GitClear, "The Maintainability Gap: AI Code Quality in 2026" (623 million changes, 2023-2026) | Duplicated blocks (5+ meaningful lines) up 81%, from 40.3 to 73.0 per million changed lines; moved (refactored) code down from 21% of changed lines in 2022 to 3.8% in 2026; developers now about 5x likelier to copy than to refactor; error-masking constructs up 47% | Duplication is the main structural regression. GitClear's own advice includes "set a tripwire on duplicate blocks." |
| Huang et al., "More Code, Less Reuse" (MSR 2026, arXiv 2601.21276) | Agent PRs are 1.87x more semantically redundant than human PRs (0.287 vs 0.153 mean max redundancy); agents "tend to generate redundant code instead of reusing existing code", producing Type-4 clones with different syntax. Size and cyclomatic complexity showed little difference | The redundancy is often semantic, so a text or AST clone detector will catch only part of it; the rest needs a "does this already exist?" search |
| Trivedi and Schmitt (SonarSource), "Does Code Cleanliness Affect Coding Agents?" (arXiv 2605.20049, 2026) | On six minimal-pair repos (three Python), cleaner code left the pass rate unchanged (0.913 vs 0.921) but cut input tokens 7.1%, output tokens 8.5% and file revisits 33.8%. Comment volume was **not** the cause | Readability pays the agent back in cost, not in correctness. Comment rules are not where the gain is |
| Kraishan, "Not All Agents Are Equal" (arXiv 2609.17598, September 2026) | Claude Code diffs had a median comment ratio of 0.076 (humans: 0), the deepest median nesting (4 vs 3) and the highest branch density; per changed line, no agent carried a higher maintenance burden than humans | Agents over-comment and nest, but nesting is already scored by `code-health`; comments are a style cost, not a defect |
| GitClear (above) | Error-masking constructs up 47% | Already gap 5 ("silent failures") in `ai-code-test-gaps` |

> Treat the GitClear numbers as a vendor's: it sells the measurement. The MSR paper covers one Python repository (crewAI) for its redundancy figure. Both point the same way, which is why duplication leads this document.

## 4. What the toolkit already enforces

```mermaid
flowchart TB
    subgraph always["Every session and subagent"]
        sr["Standing rules, 299 words: options with a recommendation, architecture references, two-way env vars are booleans"]
    end
    subgraph edit["After each .py edit, gate.py edit"]
        rc["ruff check and format with the project's config"]
        ty["ty check"]
        mt["the module's tests"]
    end
    subgraph stopg["Before Claude stops, gate.py stop"]
        val["ai-code-validator: 13 gaps, extra ruff rules S, DTZ, ASYNC, BLE, PT, RUF006"]
    end
    subgraph ch["code-health plugin, on request"]
        sm["Smells: complexity over 9, nesting 4, bumpy road, 3 and-or, 70 lines, 5 args, brain method, 600-line module, 8 asserts"]
        dl["delta check: pass, warn, fail per changed file"]
    end
    subgraph tpl["New projects, python-project-setup template"]
        rt["ruff extend-select I, B, UP, TID251, TID252; ty with every rule an error"]
    end
    sr --> edit --> stopg
    stopg -.-> ch
    tpl -.-> rc
```

Mapped against the book:

| Clean Code idea | Already covered by |
|---|---|
| F1 too many arguments | `code-health` many arguments (over 5) |
| G30 do one thing, "small functions" | `code-health` large method (over 70 lines), complex method (complexity over 9), brain method |
| G34 one level of abstraction | Approximated by `code-health` bumpy road and deep nesting |
| G28 encapsulate conditionals | `code-health` complex conditional (3+ `and`/`or`) |
| Ch. 7 error handling, "don't return null" | Gap 5 silent failures, `structlog-errors`, ty with every rule an error for `Optional` misuse |
| Ch. 9 clean tests, F.I.R.S.T. | `pytest` skill, gaps 1, 2 and 13, `code-health` large assertion block |
| Formatting chapter | `ruff format` |
| Unused variables and imports | ruff defaults `F401`, `F841` |
| Dependency inversion (SOLID) | `protocol-adapter` skill |

Not covered anywhere: **duplication or reuse of existing code, boolean flag arguments, commented-out code.**

## 5. Idea by idea

Scored for agents: does it change what an agent writes or what a reviewer catches, and can it be checked deterministically?

| Idea (2008 code) | Value for agents | Deterministic check | Python note | Verdict |
|---|---|---|---|---|
| **Duplication** (G5) | High: the measured top regression | Partly: exact and renamed clones by AST; semantic clones need search and judgment | Same | **Adopt** (checklist now, AST smell later) |
| **Flag arguments** (F3) | Medium: boolean blindness at call sites, common in generated signatures | Yes: ruff `FBT001`, `FBT002`, `FBT003`, stable | Fix with a keyword-only `*` or a `Literal`/`Enum`, not by splitting the function | **Adopt** |
| **Commented-out code** (C5, G9) | Medium: agents keep "old version" blocks | Yes: ruff `ERA001`, stable | Same | **Adopt** |
| Dead functions (F4) | Low to medium | vulture 2.16 finds them but needs whitelists for fixtures, CLI entry points and framework hooks | Dynamic dispatch makes false alarms common | Leave out: whitelist upkeep is the heavy part |
| Unused arguments | Low | ruff `ARG` | Fires on protocol implementations, null objects and pytest hooks (see section 7) | Leave out |
| Magic numbers (G25) | Low | ruff `PLR2004` | Fires on HTTP status codes and tuple indices | Leave out |
| Small functions, one thing (G30) | Disputed; over-decomposition scatters logic an agent must re-read | Already measured | | Keep `code-health` thresholds; adopt nothing more |
| Few comments (C1-C4, ch. 4) | Low: comment volume did not drive agent cost | No | Docstrings are API in Python (`help()`, IDEs, agents read them) | Leave out |
| Names (ch. 2, N1-N7) | Low for agents, which name things plausibly; the real issue is inconsistent vocabulary across files | Only PEP 8 casing (`N` rules), rarely broken by agents | | Leave out |
| No side effects, command-query separation | Medium, but judgment only | No | | Leave out for now; gap 12 already looks at callers |
| Law of Demeter (G36) | Low | No ruff rule | Duck typing and fluent APIs make it noisy | Leave out |
| Boy Scout rule ("leave it cleaner") | **Negative** for agents: unrelated edits widen the diff a person must review | | | Leave out deliberately; the validator already reviews only the change |
| Fields instead of parameters | Negative: shared mutable state | | Gap 7 already flags shared mutable state | Leave out |

## 6. Where an idea belongs in the toolkit

Each layer has a different cost, so the same idea costs very different amounts depending on where it lands.

```mermaid
flowchart TD
    idea["A candidate idea"] --> d1{"Can a parser see it, with few false alarms?"}
    d1 -- yes --> ruff["ruff rule: in the project template for new repos, and in the validator's extra rules for changes"]
    d1 -- no --> d2{"Is it a structural metric across a change?"}
    d2 -- yes --> chs["code-health smell, scored in the delta check"]
    d2 -- no --> d3{"Does judging it need the rest of the codebase?"}
    d3 -- yes --> gap["ai-code-test-gaps checklist item, applied by the validator"]
    d3 -- no --> d4{"Is it Sean's own rule for every repo?"}
    d4 -- yes --> std["standing rule, injected into every session"]
    d4 -- no --> none["Leave it out"]
```

Boundary rules:

1. **Standing rules hold Sean's own words only.** They are injected into every session and every subagent, so each line costs context everywhere, including repos without Python. Book advice does not go there.
2. **The edit hook keeps using the project's own ruff config.** The toolkit adds rules to new projects through the template, not by overriding an existing project's choices on every edit.
3. **The validator's extra rules apply to changed files only**, so a new rule never floods a review with findings in code nobody touched.
4. **The validator reports defects, not style.** Duplication qualifies because a bug fixed in one copy stays in the other; comment taste does not.
5. **A new skill is the wrong home for this.** A "clean code" skill would load only when a request matches its description, which ordinary coding requests rarely do.

## 7. Measured: candidate ruff rules on this repository

Run on 2026-12-14 with ruff 0.17.7 over this repository's Python as of commit 4b7b1db (`hooks/`, `plugins/code-health/server/src`, `skills/*/templates`, `tests/`, `docs/build_architecture.py`: about 5,100 lines), with the candidate rules only:

| Rule | Hits | Real problems among them |
|---|---|---|
| `PLR2004` magic value | 13 | None: HTTP 404 and 200, `split` indices, health-band limits that are already named in docs |
| `FBT001` bool positional parameter | 10 | Most: e.g. `detail: bool = False` in the middle of `codehealth` signatures |
| `FBT002` bool default positional | 5 | Same signatures as above |
| `FBT003` bool positional in a call | 14 | All of them: four are `ErrorSpec(Category.CONFIG, False, "...")` in the `structlog-errors` template, where `False` means "not retryable" and nothing at the call site says so; ten are `is_on(name, True)` calls in `tests/test_gate.py` |
| `ARG001`, `ARG002`, `ARG005` | 10 | None: a `NullCache` that implements a protocol, test stand-ins, an ASGI handler signature |
| `C901`, `PLR0913`, `PLR0917` | 10 | Duplicates of `code-health` smells |
| `ERA001` commented-out code | 0 | (clean repo; this rule's value is in agent diffs) |

The whole run took 57 ms, most of it the `uvx` launcher. pylint 4.2.0's `duplicate-code` check (minimum 6 similar lines) found nothing in `hooks/` and the `codehealth` source and took 3.2 s, plus a new dependency.

> This repository is small and hand-reviewed, so it is a check of noise, not of value. The FBT findings in the `structlog-errors` template matter more than their count: every project that copies the template copies the positional booleans.

## 8. Options and recommendation

```mermaid
quadrantChart
    title Value for agents against cost to the toolkit
    x-axis Low cost --> High cost
    y-axis Low value --> High value
    quadrant-1 Worth it later
    quadrant-2 Adopt now
    quadrant-3 Leave out
    quadrant-4 Avoid
    Reuse checklist gap: [0.2, 0.85]
    Duplicate block smell: [0.6, 0.75]
    FBT rules: [0.1, 0.55]
    ERA001: [0.08, 0.45]
    Clean code skill: [0.45, 0.2]
    Standing rule digest: [0.7, 0.3]
    PLR2004 and ARG: [0.15, 0.1]
    pylint duplicate-code: [0.75, 0.35]
    vulture: [0.6, 0.3]
```

### Option A: a "clean-code" skill that distils the book

A new skill with the surviving heuristics. **Against:** it loads only when a request names something like it, so it would rarely be in context while code is written; it overlaps `code-health` and the checklist; and it is the broad port Sean asked to avoid.

### Option B: a standing rule with a short Clean Code digest

About 100 words added to `hooks/standing-rules.md`. **Against:** paid in every session and subagent in every repo; standing rules are Sean's own words, not a book's; and a list of advice with no check behind it is the kind of instruction agents follow unevenly.

### Option C: extend the existing layers (three small additions)

1. **Gap 14, "Duplicated logic", in `ai-code-test-gaps`**, with one step in "Writing new code": before writing a helper, search for one that already does it. The validator applies it to changes.
2. **ruff `FBT` and `ERA001`** in the `python-project-setup` template, and `FBT001`, `FBT002`, `ERA001` in the validator's extra rules.
3. **Later, a duplicate-block smell in `code-health`**: normalised-AST windows hashed per function, compared against the rest of the repo, so the delta check warns when a change adds a copy.

### Option D: an external clone detector in the hooks

pylint 4.2.0 `duplicate-code`, or jscpd 5.4.3 (Node). **Against:** a new dependency the hook would have to find or install (the toolkit never installs), seconds per run instead of milliseconds, and text-level matching that misses the renamed and semantic clones the MSR study found.

### Recommendation

**Option C, parts 1 and 2 now; part 3 after part 1 has run on a few real changes.** Part 1 goes straight at the best-documented agent problem and costs one search per review. Part 2 is deterministic, stable, runs in milliseconds and already finds real issues in the toolkit's own template. Part 3 is the "tripwire on duplicate blocks" GitClear recommends and fits `code-health`'s existing delta model with no new dependency, but it is a real feature to build and test, so it should wait for evidence that the checklist step alone isn't enough. Options A, B and D add weight without adding checks.

## 9. Implementation sketch

Illustrative; nothing here is applied yet.

### Gap 14 in `skills/ai-code-test-gaps/SKILL.md`

```markdown
14. **Duplicated logic.** Look for: a new function, method or block that does what an existing one
    already does under another name (parsing, validation, retries, formatting, path handling); a
    second copy of a constant or regex; a fix applied to one copy of logic that exists twice. Search
    with `rg -n '<distinctive call or literal>' src` and by the obvious verb names. Suggest: call the
    existing helper, or move both into one and test it once; a test that runs the shared behaviour
    through each caller.
```

And step 0 of "Writing new code": *"Before you write a helper, search the project for one that already does it (`rg` for the key call or literal), and reuse or extend it."*

### ruff in the `python-project-setup` template (ruff 0.17.7)

```toml
[tool.ruff.lint]
extend-select = ["I", "B", "UP", "TID251", "TID252", "FBT", "ERA001"]

[tool.ruff.lint.per-file-ignores]
# pytest passes parametrized and fixture values by keyword, so a bool test parameter is no trap.
"**/test_*.py" = ["FBT001", "FBT002"]
```

A project whose code calls a third-party function with a positional `bool` can list it under `[tool.ruff.lint.flake8-boolean-trap] extend-allowed-calls`.

### Validator extra rules in `hooks/gate.py`

```python
# was "S,DTZ,ASYNC,BLE,PT,RUF006"
EXTRA_RUFF_RULES = "S,DTZ,ASYNC,BLE,PT,RUF006,FBT001,FBT002,ERA001"
```

`FBT003` stays out of the validator list because it fires on calls into third-party code the change can't fix; the template has it because a project can allow-list those calls. The skill's section 3 command and `tests/test_gate.py` would change with it, and `docs/ARCHITECTURE.md` would be regenerated.

### The fix ruff would ask for

```python
# before: what does False mean here?
ErrorSpec(Category.CONFIG, False, "Set {key} in {file} or as env var {env_var}.")

# after: keyword-only after the category
@dataclass(frozen=True)
class ErrorSpec:
    category: Category
    _: KW_ONLY
    retryable: bool
    remediation: str

ErrorSpec(Category.CONFIG, retryable=False, remediation="Set {key} in {file} or as env var {env_var}.")
```

### Duplicate-block smell in `code-health` (part 3)

```mermaid
flowchart LR
    f["Changed file at target"] --> p["Parse with ast"]
    p --> n["Normalise: names to placeholders, constants kept, docstrings dropped"]
    n --> w["Windows of 6 or more consecutive statements"]
    w --> h["Hash each window"]
    repo["Other files, from the blob cache"] --> rh["Same hashes"]
    h --> cmp{"Hash seen elsewhere, and not at the base?"}
    rh --> cmp
    cmp -- yes --> warn["New smell: duplicated block, file and line of the other copy"]
    cmp -- no --> ok["No finding"]
```

It would reuse the SQLite blob cache, so unchanged files are hashed once, and it would follow the existing verdict rules: a new duplicate in a changed file is `warn`, never `fail`, until the false-alarm rate is known. A threshold `duplicate_statements = 6` would join `[tool.codehealth.thresholds]`.

## 10. Rollout

```mermaid
gantt
    title Clean Code additions, if chosen
    dateFormat YYYY-MM-DD
    section Now
    Gap 14 and reuse step in ai-code-test-gaps :a1, 2026-12-15, 1d
    FBT and ERA001 in template and validator, fix structlog-errors template :a2, after a1, 1d
    Regenerate ARCHITECTURE.md, CI green :a3, after a2, 1d
    section Watch
    Use on real changes and read validator findings :b1, after a3, 14d
    section Later
    Duplicate-block smell in code-health, warn only :c1, after b1, 4d
```

1. Add gap 14 and the reuse step; bump nothing (the plugin tracks the latest commit).
2. Add the ruff rules to the template and the validator, fix the four `FBT003` positions and the `ErrorSpec` signature in the `structlog-errors` template, update `tests/test_gate.py` and the skill's section 3 command.
3. Regenerate `docs/ARCHITECTURE.md` and keep the CI jobs green.
4. After two weeks of real use, decide on part 3 from how often gap 14 found a duplicate.

## 11. Cost of each addition

| Addition | Context cost | Run-time cost | Noise risk | Upkeep |
|---|---|---|---|---|
| Gap 14 + reuse step | About 120 words in a skill loaded on demand; 0 in every session | One or two `rg` calls per review | Low: the validator judges, and must name the other copy | None |
| `FBT`, `ERA001` in template | 0 | Well under a second per check | Low; `FBT003` allow-list for third-party calls | Per project, in its own config |
| `FBT001`, `FBT002`, `ERA001` in validator | A few words in the agent's command line | Well under a second | Low; changed files only | Keep in step with the skill's command |
| Duplicate-block smell | 0 | Cached per blob; first run hashes the repo once | Medium until tuned, so `warn` only | A new analyser, tests, config key |
| Option B standing rule (not recommended) | About 100 words in every session and subagent | 0 | Not checkable | Drifts from the checks |

## 12. Dos and don'ts

✅ **Do** search for an existing helper before writing a new one, and reuse or extend it.
✅ **Do** make boolean parameters keyword-only (`def fetch(url, *, follow_redirects: bool = False)`) or use a `Literal`/`Enum` when the two modes may grow, per ruff 0.17.7 `FBT001`/`FBT002`.
✅ **Do** delete replaced code; git keeps the old version (ruff `ERA001`).
✅ **Do** keep one level of abstraction per function and let `code-health` flag the extremes (complexity over 9, nesting 4, 70 lines).
✅ **Do** write comments and docstrings that say why, what a caller must know, and what isn't obvious from the code.
✅ **Do** keep a change's diff to the task; propose clean-ups of nearby code separately.

❌ **Don't** split a function just to make it shorter; an agent pays for every extra hop in re-reads.
❌ **Don't** move parameters into instance attributes to shorten an argument list; it creates shared mutable state.
❌ **Don't** treat comments as a failure, or replace them with very long names.
❌ **Don't** copy a block and edit it when a shared function would do; a bug fixed in one copy stays in the other.
❌ **Don't** turn on `PLR2004`, `ARG` or `C901`/`PLR0913` for this purpose: the first two are noisy here and the last two duplicate `code-health`.
❌ **Don't** add book advice to the standing rules; they cost context in every session and are for Sean's own rules.
❌ **Don't** follow the Boy Scout rule inside an agent's change; unrelated edits make review harder.

## 13. Trade-offs and what was left out

- **The checklist step can't prove a negative.** The validator can miss a duplicate it didn't search for. That is why part 3 exists, and why part 3 alone isn't enough either: an AST hash misses the semantic (Type-4) clones the MSR study found.
- **`FBT` will flag existing code in older projects** that adopt the template later. The template only affects new projects; existing ones opt in.
- **Comments were left out on purpose.** Agents do over-comment (Kraishan), but the controlled study found comment volume didn't drive agent cost, and the critics and Martin agree only on "no gratuitous comments", which no tool checks reliably.
- **Simpler alternative:** do only part 2. It costs almost nothing, but it misses the problem with the strongest evidence.
- **The second edition's AI chapter was not read** (paywalled). If Sean has the book, chapter 17 may add ideas worth a second look.
- **Vendor sources:** GitClear and SonarSource both sell code-quality measurement; the SonarSource study is controlled and its headline result (no change in pass rate) runs against its sellers' interest, which is a point in its favour.

**Recommendation:** Option C parts 1 and 2 now (gap 14 with the reuse step; `FBT` and `ERA001` in the template and the validator, with the `structlog-errors` template fixed), part 3 only if two weeks of use show the checklist alone misses duplicates.

## 14. Sources

- [Pearson: Clean Code, 2nd Edition (2025)](https://www.pearson.com/en-us/subject-catalog/p/clean-code-a-handbook-of-agile-software-craftsmanship-2nd-edition/P200000013239/9780135398548)
- [O'Reilly: Clean Code 2nd edition, Comments chapter preview](https://www.oreilly.com/library/view/clean-code-a/9780135398586/ch05.xhtml)
- [John Ousterhout and Robert C. Martin: APOSD vs. Clean Code](https://github.com/johnousterhout/aposd-vs-clean-code)
- [qntm: It's probably time to stop recommending Clean Code (Goodreads copy)](https://www.goodreads.com/author_blog_posts/20045870-it-s-probably-time-to-stop-recommending-clean-code)
- [bugzmanov: Clean Code, Second Edition Critique](https://bugzmanov.github.io/cleancode-critique/print.html)
- [GitClear: The Maintainability Gap, AI Code Quality in 2026](https://gitclear.com/the_ai_code_quality_maintainability_gap)
- [The New Stack: AI coding duplication rose](https://thenewstack.io/ai-coding-duplication-rose/)
- [Huang et al.: More Code, Less Reuse (arXiv 2601.21276, MSR 2026)](https://arxiv.org/html/2601.21276v1)
- [Trivedi and Schmitt: Does Code Cleanliness Affect Coding Agents? (arXiv 2605.20049)](https://arxiv.org/pdf/2605.20049)
- [Kraishan: Not All Agents Are Equal (arXiv 2609.17598)](https://arxiv.org/pdf/2609.17598)

Tool versions checked on 2026-12-14 against PyPI and npm: ruff 0.17.7 (rule codes and stable status from `ruff rule`), ty 1.4.0, pylint 4.2.0, vulture 2.16, jscpd 5.4.3, @mermaid-js/mermaid-cli 12.2.0.
