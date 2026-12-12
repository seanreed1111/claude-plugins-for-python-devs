# Intent: a faster, less intrusive validator review

*Date: 2026-12-12. Background and measurements: [cython-rewrite-feasibility.md](cython-rewrite-feasibility.md).*

## Goal

Cut the friction of the `python-dev-toolkit:ai-code-validator` review without weakening it:

1. **Review less often:** only the files that changed since their last review, and not at all for tiny changes.
2. **Take fewer turns per review:** one script call gathers the evidence; the model does the reading and judging.
3. **Make this repo's own tests fast and green**, which speeds up the edit hook here and reviews of this repo.

Success means: after a review, a small follow-up edit no longer triggers a full re-review; a typical review makes one evidence-gathering tool call instead of six to twelve; the code-health suite is green and at least twice as fast on the same machine.

## Scope

Three work items, each shippable on its own, in this order: **W1** (review state), **W2** (`gate.py validate`), **W3** (code-health tests). W3 is independent and can go in parallel.

Everything in `hooks/gate.py` stays **standard library only, Python 3.11+**, and every new behaviour gets a test in `tests/test_gate.py` (unittest, run with `python3 -m unittest discover -s tests -v`). Tests that need stand-in tools stay POSIX-only like the existing ones; pure functions are tested by importing `gate.py`, as the file already does.

## W1. Per-file review state and a minimum change size

### Behaviour

`gate.py stop` decides, per file, whether it needs review:

- **Pending** = an edited file that still differs from `HEAD` (as today, via `changed_files`) **and** whose current content differs from the snapshot stored when it was last reviewed in this session (or that has no snapshot).
- **No pending files:** allow the stop.
- **Changed lines** = the sum, over pending files, of added plus removed lines between each file's *baseline* and its current content, counted with `difflib`:
  - baseline = the last reviewed snapshot if there is one,
  - else the file at `HEAD` (`git show HEAD:<path relative to the repo root>`),
  - else empty (a new file, or outside git).
  - A deleted file counts its baseline's lines as removed.
- **Changed lines below the threshold:** allow the stop **without** recording a snapshot, so the change stays pending and is reviewed once the total grows past the threshold.
- **Otherwise:** block once, as today, naming only the pending files. The reason also names the files reviewed earlier in this session that are unchanged since (as context, not to review), and gives the exact `gate.py validate` command from W2 including `--session <id>`.
- **On `stop_hook_active`:** store a snapshot of every file that was pending, as today's code stores the fingerprint.

### Setting

`PYTHON_DEV_TOOLKIT_REVIEW_MIN_LINES`, read with the existing `setting()` (environment, then the repo's `.claude/settings*.json` `env` block).

- Default **5**: a one-line fix or a typo passes; anything larger is reviewed.
- `0` reviews every change (today's behaviour apart from the per-file state).
- A value that is not a non-negative integer falls back to the default.

### State

- Snapshots live in the session folder from `session_dir()`, under a new `reviewed-files/` directory: one JSON file per path, named by `sha256(path)` like the `edited/` markers, holding `{"path": ..., "sha256": ..., "content": <text, or null if deleted>}`. Written with `write_atomic`.
- File content is read as bytes; `sha256` is over the bytes; `content` is decoded UTF-8 with `errors="replace"` for diffing.
- The old single `reviewed` file is no longer read or written. Old session folders age out after `STATE_MAX_AGE` as now; no migration.

### Tests (`tests/test_gate.py`)

- After a review, editing one of two files makes only that file pending, and the block reason names only it.
- A file edited back to its reviewed content is not pending.
- A pending change below the threshold allows the stop and records no snapshot; further edits that push the total over the threshold block, and the diff is counted from the last snapshot or `HEAD`, not from the previous small edit.
- Threshold `0` blocks on a one-line change; an invalid value behaves as the default.
- A new untracked file counts all its lines; a deleted file counts its removed lines.
- Outside a git repo, the baseline is empty and the hook still works.
- `stop_hook_active` stores snapshots for exactly the pending files, and a second stop with no edits is allowed.

## W2. `gate.py validate`: one call gathers the evidence

### Command

```
python3 <plugin root>/hooks/gate.py validate [--session <id>] [--project <dir>] [--] <file> ...
```

- Arguments come from `argv`, not stdin. `main()` dispatches `validate` before it reads stdin.
- `--project` defaults to `CLAUDE_PROJECT_DIR`, then the current directory.
- With no files, it uses the `.py` files `git status --porcelain` reports as changed.
- It runs even when `PYTHON_DEV_TOOLKIT_HOOKS=off`: it is invoked on purpose, not as a hook.
- It never installs anything and writes nothing outside the plugin's state folder. Exit code 0 whenever it printed a report (findings are in the report, not the exit code); 2 on bad arguments.

### Steps

Group 1 runs in parallel threads, each through the existing `run()` with `STEP_TIMEOUT`:

| Step | Command or source | Notes |
|---|---|---|
| Diff | since the last reviewed snapshot (with `--session`) or `HEAD`, per file, via `difflib`; plus `git status --porcelain` | Total diff output capped (about 20,000 characters) with a "truncated: read the file" note |
| Module tests | `python -m pytest -q -W error --no-header -p no:cacheprovider <tests_for(each file)>` | Same Python lookup as `edit` (`python`, then `python3`). Exit 5 reports "no tests" |
| Lint | `ruff check --output-format concise --extend-select S,DTZ,ASYNC,BLE,PT,RUF006 --extend-per-file-ignores '**/tests/**:S101' <files>` | The glob matches co-located `tests/` folders |
| Format | `ruff format --check <files>` | |
| Types | `ty check <files>` | |
| New dependencies | `pyproject.toml` at `HEAD` vs the working tree, parsed with `tomllib`: `[project].dependencies`, `[project.optional-dependencies]`, `[dependency-groups]`, names normalized per PEP 503 | Each new name is looked up at `https://pypi.org/pypi/<name>/json` with `urllib`, 5 s timeout: found (latest version, number of releases, first upload date) or not found. New imports without a dependency change stay the model's job |

Group 2 runs after group 1: the **whole suite** (`python -m pytest -q -W error --no-header -p no:cacheprovider`) under `STEP_TIMEOUT`. It is skipped, with the reason, when the module tests failed or pytest is missing. A timeout reports `not run: whole suite took over 60 s`.

### Report

Plain text, first line `gate validate report v1`, then one section per step with a status of `passed`, `failed` (with the output `tail()`), or `not run: <reason>` (tool missing, timed out, no network, no tests). A step never reports `passed` unless it ran and exited cleanly.

### Agent prompt (`agents/ai-code-validator.md`)

- First action: run the `gate.py validate` command given in the prompt **once** (or build it as `python3 ${CLAUDE_PLUGIN_ROOT}/hooks/gate.py validate -- <files>` when none is given), and treat its report as the results of the checks. Re-run a single command only to confirm a specific suspicion.
- Then read the changed files, their tests, `conftest.py`, `pyproject.toml` and `CLAUDE.md`, **in one batch of parallel reads**, and walk the checklist.
- Replace "then the whole suite if it is quick" with: the script runs it under a time limit; if it reports `not run`, say so in the result.
- Keep: read-only, never install, throwaway tests only in a temp folder, mutmut only when asked, the `PASS` / `GAPS FOUND` format.
- Load the checklist with the `skills:` frontmatter field instead of a read turn **if** the current Claude Code docs confirm plugin agents can name the plugin's own skill there (check with the `claude-code-guide` agent, not from memory). Otherwise keep the read.

### Docs

Update in the same change: the "The plugin's hooks" section of `skills/ai-code-test-gaps/SKILL.md`, the settings paragraph in `README.md`, and `docs/ARCHITECTURE.src.md` (then regenerate `docs/ARCHITECTURE.md` with `docs/build_architecture.py`), for W1's setting and W2's command.

### Tests (`tests/test_gate.py`)

- Report sections and statuses with stand-in `ruff`, `ty` and `python` that pass, fail and are missing; a missing tool is `not run`, never `passed`.
- A step that exceeds the timeout reports `not run: timed out` (use a small timeout in the test).
- The whole suite is skipped when module tests fail.
- `validate` runs with `PYTHON_DEV_TOOLKIT_HOOKS=off` and reads no stdin.
- The dependency diff, by importing `gate.py`: added, removed, renamed-by-normalization and group dependencies; the PyPI lookup takes the fetch function as a parameter so tests need no network, and a fetch error reports `not run: no network`.
- With `--session`, the diff is against the stored snapshot; without it, against `HEAD`.

## W3. Fast, green code-health tests

In `plugins/code-health/server/tests/`:

1. **Measure first:** `uv run pytest --durations=15` and the number of `git` subprocesses per test; record both in the PR.
2. **Fix the red test** `test_git.py::test_files_reads_worktree_index_and_ref`. Diagnose before changing anything. The first candidate is the machine's global `core.autocrlf=input` leaking into the fixture repo; if so, make the fixture repo independent of global and system git config (for example `GIT_CONFIG_GLOBAL` and `GIT_CONFIG_NOSYSTEM` in the fixture's environment, plus `core.autocrlf=false`). If the cause is a real bug in `codehealth.git`, fix the code and keep the test as it is.
3. **Fewer `git` processes:** build one template repository per session (session-scoped fixture: `git init`, config, identity) and give each test a `shutil.copytree` of it; set identity through environment variables instead of `git config` calls.
4. **Target:** the suite at most half of the 25.2 s baseline on the same Windows machine, all green with `-W error`, no test behaviour changed. Report before and after numbers.

Follow the repo's test layout and toolchain for the code-health server (src layout, tests beside the code, ruff and ty with every rule an error).

## Non-goals

- **No Cython** or other compiled code anywhere (feasibility doc, section 5).
- **No skipping of validator checks because the edit hook passed** (feasibility doc, section 3). The edit hook's checks are weaker, per file and on an earlier state.
- **No skipping review for test-only changes:** weakened tests are one of the checklist's gaps.
- **No change to `model`, `effort` or `maxTurns`** in this round. That comes after the baseline measurement, against saved findings.
- No change to the edit hook's checks.

## Acceptance

- `python3 -m unittest discover -s tests -v` passes, with the new tests above.
- The code-health server's ruff, ty and pytest pass; the suite timing is reported.
- Measured on three fixed diffs (small, medium, one with a new dependency), before and after W1 and W2: `duration_ms`, `tool_uses` and the findings from the agent's completion notification. The findings must not get worse; the `invoice_client_before.py` template still yields its known gaps.

## Status (2026-12-12)

- **W1 done.** Per-file snapshots in `reviewed-files/`, `PYTHON_DEV_TOOLKIT_REVIEW_MIN_LINES` (default 5), 14 tests in `tests/test_gate.py`.
- **W2 done.** `gate.py validate`, the validator prompt and the docs (`README.md`, the skill's hooks section, `ARCHITECTURE.src.md` and the rebuilt `ARCHITECTURE.md`). 46 tests pass on Windows and, with no skips, under WSL (Python 3.14).
  - **Not done: the `skills:` frontmatter field.** The Claude Code docs do not say whether a plugin agent may list a skill of its own plugin, or in which name form, and a wrong name is skipped with only a debug-log warning. The agent reads `SKILL.md` in the same turn as the `validate` call instead. Revisit when the docs say.
  - `validate` is only as good as the tools it finds: with no `.venv` tools and none on `PATH`, its sections read `not run: tool missing`, which is the intended behaviour.
- **W3 done in part.**
  - **The red test was a fixture bug, not a `codehealth.git` bug.** `Repo.write` used `Path.write_text`, which writes `\r\n` on Windows, so the test hashed `x = 2\r\n` against the id of `x = 2\n`. Fixed in `tests/conftest.py` with `newline=""`. One consequence worth knowing, not changed here: `GitHistory.files(None)` hashes raw working-tree bytes, so with `core.autocrlf` and CRLF files the id differs from the one git would commit, which costs only a cache miss.
  - **Fewer git processes.** Git settings now come from environment variables (`GIT_CONFIG_GLOBAL` empty, `GIT_CONFIG_NOSYSTEM`, `core.autocrlf=false`, `core.fsync=none`, `gc.auto=0`), so the tests no longer depend on the machine's git config. One template repo is copied per test instead of `git init` plus `git config`, and the commit id is read from `.git` instead of `git rev-parse`. This removed about 100 of 377 git processes.
  - **Timing, same machine, `pytest -q -W error`:** 18.1 to 19.0 s before today's changes (25.2 s in the first measurement), 11.1 to 13.2 s after. That is about 30% faster than the same-day baseline and **does not reliably meet the target** of half of 25.2 s (12.6 s). The rest is the 196 git processes that `codehealth` itself starts, which tests should not skip. The follow-up is a separate issue.
  - 98 tests pass; ruff, ruff format and ty pass for the server.

- **Measured (2026-12-12), see [measurements.md](measurements.md).** On the three fixed diffs the new prompt found the same gaps as the old one, with 20 tool calls against 22 and 96.7 s against 108.6 s: within noise at one run per cell. The old prompt already used only 5 to 10 tool calls, so `validate` saves less per review than estimated. W1's effect (fewer reviews) is not covered by this measurement.
- **Medium effort (same day):** about 20% faster in both arms, same seeded gaps found, fewer minor findings and less proof by probe in the new prompt. See the round 2 section of [measurements.md](measurements.md). `effort: medium` is now set in the agent file, and `validate_command` passes `--project`.
