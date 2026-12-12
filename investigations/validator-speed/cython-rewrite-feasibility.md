# Investigation: making the validator subagent faster and less intrusive (and why not Cython)

*Date: 2026-12-12 (revised the same day after a review of the first draft)*

Written for: the maintainer of `claude-plugins-for-python-devs`, deciding where to spend effort on the slow validator.

## 1. Summary

**A Cython rewrite would not make the validator faster: there is no code in it to compile.** The "validator subagent" is `python-dev-toolkit:ai-code-validator`, defined in [agents/ai-code-validator.md](../../agents/ai-code-validator.md). It is a 36-line prompt for a Claude model with `Read, Grep, Glob, Bash` tools. Its wall time is model round trips plus the commands it chooses to run. Cython compiles Python source into C extension modules, which does nothing for a prompt.

The nearest compilable code is the `code-health` plugin's analyzer ([analyzer.py](../../plugins/code-health/server/src/codehealth/analyzer.py)). It is not slow either: about 335,000 lines in 5 s, cached by git blob id, and the validator never calls it.

The goal is less friction, not only less wall time. Friction comes from three places, in this order of size:

1. **How often the review runs.** The Stop hook keeps one fingerprint over *all* edited files. After a review, a one-line edit to any of them forces a full re-review of every file, and a two-line fix gets the same review as a new module.
2. **How many model turns each review takes.** The prompt lists about eight dependent steps and never says to batch them.
3. **How long the commands it runs take.** Linters are under 0.3 s; the test suite is the only expensive step.

| Question | Answer |
|---|---|
| Why does the review feel slow? | It runs too often and re-reviews unchanged files, and each run takes many sequential model turns |
| Which tool calls cost real time? | The project's test suite. Linters and git take well under a second |
| Is the analyzer a bottleneck? | No: about 15 µs per source line, cached, and not on the validator's path |
| Can Cython help? | No. Only the analyzer is compilable, and the gain would be tens of milliseconds |
| Can the validator skip what the edit hook already checked? | No. The edit hook runs different, weaker checks, per file, on an earlier state (section 3) |
| What should be done? | Review only what changed since the last review and skip tiny changes; gather all evidence in one script call; speed up this repo's own tests |

**Rule of thumb:** run the review only when it can find something new, let one script do the checking in one call, and leave the model the judgment work only it can do.

```mermaid
flowchart LR
    Q["Validator feels slow"] --> A{"Where is the cost?"}
    A -->|"Runs too often"| B["Per-file review state,<br/>minimum change size"]
    A -->|"Too many turns"| C["One validate script call"]
    A -->|"Slow commands"| D["Faster tests"]
    A -->|"Python hot loop"| X["Not the case here:<br/>no Cython"]
```

> **What is verified and what is not.** Measured on this machine today: the analyzer throughput, the subprocess timings in section 4 and the code-health test-suite profile. Read from the code: the Stop hook's single fingerprint and the edit hook's commands. **Not measured:** the validator's own wall time and turn count, which need a full model run. Section 8 gives a way to measure them.

## 2. What each component is

### The validator subagent

- **What it is:** a markdown agent file with frontmatter (`tools: Read, Grep, Glob, Bash`, `disallowedTools: Edit, Write, NotebookEdit`) and a prompt. No `model`, `effort` or `maxTurns` is set, so it runs on the session's model at default effort. The `SubagentStart` hook also adds `standing-rules.md` to its context.
- **What the prompt tells it to do**, in order:
  1. Read the 179-line `ai-code-test-gaps/SKILL.md` and follow sections 0 to 4.
  2. Run `git diff HEAD -- <files>` and `git status --porcelain`.
  3. Read every changed file in full, plus its tests, `conftest.py`, `pyproject.toml` and `CLAUDE.md`.
  4. Run the changed modules' tests with `-W error`, then "the whole suite if it is quick".
  5. Run `ruff check` with extra rules (`S,DTZ,ASYNC,BLE,PT,RUF006`), and the type checker.
  6. For each new dependency, `curl` PyPI.
  7. Optionally run mutmut, and write throwaway tests to prove suspected bugs.
  8. Return `PASS` or a findings table.

### The Stop hook that asks for it

`gate.py stop` ([hooks/gate.py](../../hooks/gate.py), `stop()`):

- Lists the Python files edited in this session (one marker file each) that still differ from `HEAD`.
- Hashes **all of them together** into one fingerprint and compares it with the single stored `reviewed` value.
- If they differ, it blocks the stop once and asks Claude to run the validator on all those files. When Claude stops again (`stop_hook_active`), it stores the new fingerprint.

So any change to any one file after a review makes every file "unreviewed" again, and there is no lower limit on change size.

### The edit hook

`gate.py edit` runs after every Edit or Write of a `.py` file: `ruff check` (default rules), `ruff format --check`, `ty check <file>` and the file's tests with `pytest -q -x`. Failures go back to Claude, with a note that failing tests can be expected while tests are written first.

### The `codehealth` analyzer (the only compilable candidate)

A pure-Python module that parses source with `ast` and computes complexity, nesting, line and argument counts per function. Results are cached in SQLite by blob id, analyzer version and thresholds. The `code-health` MCP server and CLI call it. The validator does not.

## 3. Why the validator cannot skip what the edit hook checked

The first draft proposed skipping checks on files the edit hook had already passed. That would hide real failures:

| | Edit hook | Validator |
|---|---|---|
| ruff | default rules | `--extend-select S,DTZ,ASYNC,BLE,PT,RUF006` |
| pytest | `-q -x`, no `-W error` | `-W error`, then the whole suite |
| type checker | `ty check <one file>` | the project's type checker |
| State checked | one file, when it was edited | the final state of all changed files |
| A failure means | a message Claude may defer ("expected while writing tests first") | a finding in the report |

A pass is also tied to one file's content. Edit `a.py`, then `b.py`: `a.py`'s tests may now fail, but `a.py`'s hash has not changed. The same holds for `ty`, whose result depends on other files. Only `ruff format --check` and default-rule `ruff check` depend on the file alone, and together they cost about 0.2 s, run in parallel with slower steps. Skipping them is not worth the extra state. **Recommendation: skip nothing.**

## 4. Where the time goes

### Measured subprocess costs

Measured 2026-12-12 on Windows 11, Python 3.14 from python.org, against `plugins/code-health/server` in this repo, environment built from `uv.lock`.

| Step the validator runs | Time | Note |
|---|---|---|
| `pytest -q -W error` on the code-health server | **25.2 s** | 98 tests, 97 pass, 1 fails (see below) |
| `ruff check` with the extra rules | 0.13 s | 4 findings on `src` |
| `ty check` | 0.22 s | passes |
| `curl` one PyPI package | 0.39 s | one model turn each if run one by one |
| `git status --porcelain`, `git diff HEAD --stat` | 0.08 s, 0.14 s | |
| `codehealth delta` through `uv run`, no changes | 1.57 s | mostly start-up |

The validator runs in *your* projects, so its test cost is each project's own suite. The 25 s figure is this repo's code-health suite, which matters in two places: when the validator reviews changes to this repo, and in the edit hook, which runs a module's tests after **every** edit. Its slowest tests take 0.8 to 2.0 s each. They use the `repo` fixture in `plugins/code-health/server/tests/conftest.py`, which runs `git init`, `git config` and commits through `subprocess` for every test. Process creation is slow on Windows, so the number of `git` calls is the likely cost. That is a hypothesis; confirm with `--durations` and a count of `git` invocations.

One test, `test_git.py::test_files_reads_worktree_index_and_ref`, fails here: the worktree blob id differs from `git_blob_id(b"x = 2\n")`. Not diagnosed. This machine has `core.autocrlf=input`, and the fixture repo inherits the global config, so line-ending conversion is the first candidate. A red suite also makes the validator spend turns investigating it.

### Model turns (read from the prompt, not timed)

```mermaid
sequenceDiagram
    participant M as Main Claude
    participant H as Stop hook
    participant V as Validator
    participant T as Shell and files
    M->>H: tries to stop
    H-->>M: block: run the validator on ALL edited files
    M->>V: start with files and spec
    V->>T: read SKILL.md
    V->>T: git diff and git status
    V->>T: read each changed file
    V->>T: read tests, conftest, pyproject, CLAUDE.md
    V->>T: pytest -W error, then the whole suite
    V->>T: ruff, then type checker
    V->>T: curl PyPI per new dependency
    V-->>M: PASS or findings table
    Note over M,V: one more edit to any file, and the whole review repeats
```

Independent calls can go in one turn, but nothing in the prompt says to batch them. I first estimated 10 to 20 sequential turns; **measured, the old prompt used 5 to 10 tool calls and 28 to 42 s** on three fixed diffs, because the model already batches ([measurements.md](measurements.md)). The completion notification reports `tool_uses` and `duration_ms`.

### The analyzer, measured

`PythonAnalyzer.analyze` over 720 standard-library files (335,166 lines): `ast.parse` alone 1.41 s, full analysis 5.02 s, so about 3.6 s of Python, or 15 µs per line. A ten-file, 5,000-line change is about 75 ms uncached and 0 ms cached. Caching `_own_nodes` per function gave no gain (5.22 s against 5.14 s, within noise).

## 5. What a Cython rewrite would take

For completeness, assuming someone compiles the analyzer anyway:

1. **Little to type.** Cython's pure Python mode gains about 20 to 50 percent on untyped code (per its docs). The analyzer walks `ast` node objects, which stay Python objects.
2. **Build backend.** The `hatch-cython` hook needs `setuptools` in `[build-system] requires`, against the standing no-setuptools rule (from search results, not verified).
3. **A compiler on every user's machine**, since the plugin builds its venv with `uv run` on first start, or a prebuilt-wheel release pipeline for a plugin installed from a git marketplace.
4. **Windows Smart App Control** already blocks unsigned Python launchers here; an unsigned `.pyd` is likely blocked too (not tested), so a pure-Python fallback and a doubled test matrix would be needed.
5. **Tooling.** `ruff` and `ty` do not check `.pyx`.

**Gain:** roughly 15 to 35 ms per typical change, usually zero because of the cache, on a tool the validator never calls.

## 6. Options

| Option | What it changes | Fits the codebase? | Expected effect | Cost and risk |
|---|---|---|---|---|
| **A. Cython rewrite of the validator** | Nothing: the validator is a prompt | No | None | Wasted work |
| **B. Cython for `analyzer.py`** | Build backend, CI, release | No: needs a setuptools exception, a compiler or wheels, and may hit Smart App Control | Tens of ms, usually none | High |
| **C. Per-file review state and a minimum change size** | `gate.py stop` keeps one reviewed snapshot per file and asks for review only of files changed since their last review. Changes under a line threshold (new setting `PYTHON_DEV_TOOLKIT_REVIEW_MIN_LINES`) pass without review, and stay pending so they are reviewed once they grow | Yes: `session_dir`, `write_atomic`, `setting` and the marker-file pattern exist; `tests/test_gate.py` covers the hook | Removes whole re-reviews after small follow-up edits, and reviews of trivial fixes | Low. A threshold set too high lets small bugs through; the default must be conservative |
| **D. `gate.py validate`: one script gathers the evidence** | A new `validate` mode runs diff, status, the changed modules' tests with `-W error`, extended ruff, `ty` and a PyPI check of new dependencies in parallel, then the whole suite under a time limit, and prints one report. The prompt runs it once | Yes: `run`, `tool`, `tests_for`, `changed_files` exist; stdlib only | Replaces roughly 6 to 12 sequential turns with 1 | Low to medium: logic moves from a prompt into tested code |
| **E. Tune `model`, `effort`, `maxTurns`** | Agent frontmatter | Yes | Lower per-turn latency | Quality risk; needs findings compared before and after |
| **F. Speed up this repo's code-health tests** | `plugins/code-health/server/tests/conftest.py` | Yes | Faster edit hook in this repo, faster reviews of this repo | Low. Fix the red test in the same change |
| **G. Skip checks the edit hook passed** | `gate.py` state | No: the checks differ and the state goes stale (section 3) | About 0.2 s | Hides real failures |

A test-only change is **not** a reason to skip review: AI-edited tests that were weakened to pass are one of the gaps the checklist looks for.

**Recommendation: C, then D, then measure and try E, with F alongside. No A, B or G.**

- **C first**, because it is the largest friction cut: it removes whole review runs rather than shortening them, and it is a small, testable change to `stop()`.
- **D second**, because it cuts the turns inside each remaining review and makes the "whole suite" rule explicit and bounded. Try the free version first: tell the validator in its prompt to send its independent commands in one batch.
- **E only with data**, because it trades quality for speed. Try `effort: medium` before changing `model`, on a fixed set of diffs.
- **F alongside**, because it is independent, makes the edit hook faster in this repo and turns the suite green.
- **Not A, B or G**, for the reasons in sections 3 and 5.

## 7. Proposed flow after C and D

```mermaid
sequenceDiagram
    participant M as Main Claude
    participant H as Stop hook
    participant V as Validator
    participant G as gate.py validate
    M->>H: tries to stop
    alt nothing changed since last review, or change below threshold
        H-->>M: allow stop
    else
        H-->>M: block: review only files changed since their last review
        M->>V: start with those files and the spec
        V->>G: one Bash call
        Note over G: parallel: diff since last review,<br/>module tests -W error, ruff, ty, PyPI;<br/>then whole suite under a time limit
        G-->>V: one compact report
        V->>V: read the changed code and tests against the spec
        V-->>M: PASS or findings table
    end
```

A step that times out or cannot run reports `not run: <reason>` instead of passing silently. The script never installs anything.

## 8. Rollout

1. **Baseline:** run the validator on three fixed diffs (small, medium, one with a new dependency) and record `duration_ms`, `tool_uses` and the findings.
2. Per-file review state and the threshold, with tests in `tests/test_gate.py`.
3. `gate.py validate` and the prompt change; re-measure.
4. Faster code-health tests and the red test fixed, alongside.
5. `effort` and `model` trials against the saved findings.

The implementation spec for steps 2 to 4 is [intent.md](intent.md).

## 9. Operational concerns

| Concern | Note |
|---|---|
| Quality vs speed | A faster validator that misses gaps is worse. Keep fixed diffs with known findings, including the `invoice_client_before.py` template (19 of its 20 tests fail on it) |
| Threshold | Too high and real bugs pass unreviewed. Default to a small number and document how to set it to 0 |
| Cost | Fewer review runs and fewer turns both lower usage |
| Windows | Process start is slow; parallel steps in `validate` help |
| Safety | The validator stays read-only and never installs; `validate` writes nothing outside the plugin's state folder |

## 10. Trade-offs and what the docs say

From the Claude Code documentation, as relayed by the guide agent and not independently re-read:

- Plugin agent frontmatter supports `model`, `effort` (`low` to `max`), `maxTurns`, `skills`, `tools` and `disallowedTools`, among others.
- A subagent starts with a fresh context and loads `CLAUDE.md` unless `omitClaudeMd: true`.
- The `skills` field injects the full skill at startup, replacing the validator's first read turn.

**Downsides of the recommendation.** C adds state to the Stop hook and a threshold that can be set wrong. D moves logic from a prompt into code that must be maintained, and the model loses some freedom over what to run; mutmut and throwaway tests stay model-driven.

## 11. Sources

- [agents/ai-code-validator.md](../../agents/ai-code-validator.md), [hooks/gate.py](../../hooks/gate.py), [hooks/hooks.json](../../hooks/hooks.json), [skills/ai-code-test-gaps/SKILL.md](../../skills/ai-code-test-gaps/SKILL.md), [tests/test_gate.py](../../tests/test_gate.py).
- [analyzer.py](../../plugins/code-health/server/src/codehealth/analyzer.py), [code-health README](../../plugins/code-health/README.md) (the Smart App Control note).
- [Cython: Pure Python Mode](https://cython.readthedocs.io/en/latest/src/tutorial/pure.html) and [Compiling with hatchling](https://cython.readthedocs.io/en/latest/src/userguide/compilation_hatchling.html) (from search summaries).
- [hatch-cython on PyPI](https://pypi.org/project/hatch-cython) (setuptools requirement, from search results, not verified).
- Claude Code docs, via the guide agent: [sub-agents](https://code.claude.com/docs/en/sub-agents.md), [plugin components](https://code.claude.com/docs/en/plugins/components.md), [hooks](https://code.claude.com/docs/en/hooks.md).
