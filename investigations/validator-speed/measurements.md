# Measurement: the validator before and after (2026-12-12)

Acceptance step of [intent.md](intent.md). One run per cell, so treat every number as a single sample.

## Setup

- **Fixtures:** [bench/make_fixtures.py](bench/make_fixtures.py) builds a small `shop` project (uv, hatchling, src layout, ruff, ty, pytest) with the change left uncommitted:
  - **a, small:** `apply_discount` and one happy-path test, 10 lines.
  - **b, medium:** a new `orders.py` module and its tests, 57 lines, with naive `datetime.now`, float money, a swallowed exception and weak assertions.
  - **c, new dependency:** `report.py` using `tabulate`, added to `pyproject.toml` but not to `uv.lock`, 21 lines. It also fails its own test, because `tabulate` turns `"3.00"` into `3`.
- **Before:** the validator prompt from `c5e1c5d` (the commit before this work). **After:** the prompt in `d324419`, with the exact `gate.py validate` command that the Stop hook would give it.
- **Agents:** the plugin's installed copy may not match this repo, so each run is a `general-purpose` subagent given the prompt as a file (same model as this session, Sonnet 5.5). Reading that file is one extra tool call in every run. All six ran at the same time on one machine, each on its own copy of the fixture.
- `duration_ms`, `tool_uses` and tokens come from each agent's completion notice.

## Results

| Diff | Prompt | Tool calls | Duration | Tokens | Findings |
|---|---|---|---|---|---|
| a small | before | 5 | 28.1 s | 59,280 | 4 |
| a small | after | 9 | 26.3 s | 59,660 | 4 |
| b medium | before | 10 | 38.7 s | 62,102 | 6 |
| b medium | after | 6 | 41.5 s | 61,797 | 6 |
| c dependency | before | 7 | 41.7 s | 61,010 | 5 |
| c dependency | after | 5 | 28.9 s | 60,095 | 5 |
| **Total** | before | 22 | 108.6 s | 182,392 | 15 |
| **Total** | after | 20 | 96.7 s | 181,552 | 15 |

## Round 2: the same runs at `effort: medium`

Same fixtures, prompt files and setup as above; each agent was started with `effort: medium`. One run per cell, all six at once.

| Diff | Prompt | Tool calls | Duration | Tokens | Findings |
|---|---|---|---|---|---|
| a small | before | 4 | 19.9 s | 57,978 | 3 |
| a small | after | 6 | 25.5 s | 59,724 | 4 |
| b medium | before | 7 | 30.5 s | 59,622 | 7 |
| b medium | after | 4 | 22.0 s | 58,742 | 5 |
| c dependency | before | 5 | 38.2 s | 61,262 | 7 |
| c dependency | after | 5 | 25.8 s | 59,454 | 5 |
| **Total** | before | 16 | 88.6 s | 178,862 | 17 |
| **Total** | after | 15 | 73.3 s | 177,920 | 14 |

- **Against default effort:** the old prompt went from 108.6 s to 88.6 s (18% faster) and the new one from 96.7 s to 73.3 s (24% faster).
- **Between prompts:** the new one was 17% faster in total, but slower on diff a. One sample per cell, so this is within noise.
- **Findings:** every seeded gap was still found by both prompts. The new prompt reported fewer (14 against 17), all of the difference being minor items (duplicated subtotal, a typing note, extra boundary cases).
- **Proof:** on diff b the new prompt proved nothing with a probe and marked all five findings suspected; the old prompt proved most of its findings. At medium effort the new prompt leans on the script's report instead of confirming suspicions itself.
- **Environment:** the old-prompt run on diff b hit the Smart App Control block on `uv run` (error 4551) and worked around it with `.venv/Scripts/python.exe -m pytest`.

## What this shows

- **Findings did not change.** On each diff both prompts reported the same gaps (a: percent range, rounding, weak oracle, types; b: swallowed exception, float money, naive datetime, weak tests, `add_line` validation, duplicated subtotal; c: tabulate number parsing, red test, stale `uv.lock`, weak tests, style). The new prompt lost nothing, and its `gate.py validate` report reached the agent intact (including `not run` for the whole suite when the module tests failed).
- **The speed-up is not shown.** The new prompt made 2 fewer tool calls (20 against 22) and was 11% faster in total (96.7 s against 108.6 s), but it was slower on b (+2.8 s) and used more calls on a (9 against 5). With one sample per cell and six runs sharing the machine and the API, that difference is inside the noise.
- **The premise was wrong.** The investigation expected 10 to 20 sequential turns for the old prompt. The old prompt used 5 to 10 tool calls and took 28 to 42 s, because the model already batches independent commands. `gate.py validate` therefore has less to save than estimated, per review.
- **Tokens are flat** (about 60,000 a run in both arms), so cost per review did not change either. Most of that is context, not tool output.

## What this does not show

- **How often the review runs.** W1 (per-file review state and the 5-line minimum) removes whole reviews, and a per-review benchmark cannot measure that. Its effect needs a session-level count of Stop-hook blocks, with and without W1.
- **The real hook flow.** Each prompt carried its command. The command that `validate_command` generates has no `--project`, so it relies on `CLAUDE_PROJECT_DIR` or the working directory being the project; this run passed `--project` explicitly. Check that the Bash tool of a subagent has the right directory before relying on it.
- **Repeatability.** Run each cell at least five times, one run at a time, before claiming a difference of under about 30%.

## Recommendation

1. Keep W1: it is the only change aimed at the largest cost, and it does not depend on this result.
2. Keep W2 for its explicit `not run` reporting and the single evidence report, but do not claim a speed-up for it until a repeat of this measurement shows one.
3. `effort: medium` is about 20% faster in both arms with the same seeded gaps found, but with less proof by probe. It is now set in the agent file; repeat the measurement five times per cell to confirm the proof behaviour.
4. Done: `validate_command` passes `--project`, so the command works from any working directory.
