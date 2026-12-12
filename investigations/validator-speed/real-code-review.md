# Why the validator took over 120 s on real code, and what to change

Date: 2026-12-12. Evidence: the five `ai-code-validator` runs of one session in
`credit-risk-simulator` (session `458692c0`, 14:07 to 14:36), read from their
transcripts, plus a timed run of `gate.py validate` on the same repo.

This started as a review, not a change. The change set it recommends (B1, B3, C, E, F) is implemented; see [Status](#status-2026-12-12) at the end. D, B2 and the measurement are not.

## Summary

- The runs took 96, 178, 237, 135 and 29 s. Together that is 675 s (11 min) of
  a 29-minute session.
- **None of the speed work was running.** The installed plugin is `a1cf55f`.
  Everything from `d324419` on (one-call evidence, per-file review state,
  `effort: medium`) is only in the repo. The Stop hook text in the session
  still says "diff against HEAD", which is the old wording.
- **The time is the model thinking, not the tools.** 77% of the wall time is
  model generation and 23% is tool calls. About 70% of the output tokens are
  hidden reasoning. All five runs inherited `effort: high` from the session.
  You have now saved `xhigh` as the default, so the old plugin would inherit
  that.
- **The brief sets the cost more than the plugin does.** The same agent took
  29 s on a six-file re-check and 237 s on a four-area review. Three of the
  five runs were re-reviews of code already reviewed, and they were 51% of the
  validator time.
- Evidence gathering is not the problem. `gate.py validate` took 12.6 s on this
  repo (module tests 3.8 s, whole suite 8.8 s, ruff and ty 0.1 s each).

## Evidence

| Run | What it was | Wall | Tools | Model | Turns | Output tokens | Result |
|---|---|---|---|---|---|---|---|
| 1 | first review, contracts | 96 s | 22 s | 75 s | 7 | 11,415 | 9 rows |
| 2 | re-review after fixes | 178 s | 58 s | 120 s | 8 | 16,470 | 7 rows |
| 3 | first review, whole restructure, four focus areas | 237 s | 30 s | 207 s | 20 | 27,957 | 12 rows |
| 4 | re-review after fixes | 135 s | 41 s | 94 s | 11 | 13,117 | 7 rows, one proved bug |
| 5 | narrow re-check, six files | 29 s | 5 s | 24 s | 2 | 3,330 | PASS |

Where the output tokens went (estimated: the transcripts hide the reasoning
text, so reasoning is the output total minus the visible tool input and report):

| Share of output tokens | Runs 1 to 5 |
|---|---|
| Hidden reasoning | about 70% (53% to 78% per run) |
| Probe scripts and commands | about 15% |
| Final report (2.2k to 2.9k tokens, 7 to 9 KB, about 25 s) | about 15% |

Generation speed is the same in every run (about 140 tokens per second of
model time), so wall time follows the token count. The biggest single turns
were reasoning: 55 s (7,248 tokens) in run 3 before its first command, and 42 s
in run 2.

What was *not* slow:

- Reading files: 0.3 s per call. Cold start: under 3 s.
- `pytest` 4 to 8 s, ruff 1 to 9 s (first call), ty 5 s.
- The probes that did cost tool time: a 35 s import of the `anthropic` types,
  a 10.8 s scratch build, a wheel build in run 3.

The loop matters as much as the single run. In 29 minutes the session needed
five reviews: edits after a review make the file pending again, so each round
of fixes triggers another review. Three of the five Stop blocks (14:25:57,
14:32:17, 14:36:24) fired while a validator was still running, because the
agent starts it in the background and ends its turn. The hook cannot tell a
review is in flight, so the agent spent a turn each time saying "still
waiting".

## Causes, ranked

| # | Cause | Share of the problem | Evidence |
|---|---|---|---|
| 1 | Reasoning at inherited `high` (now `xhigh`) effort | largest, about 55% of wall time | 70% of output tokens; `"effort":"high"` in all five transcripts |
| 2 | Re-reviews are full reviews | 51% of validator time | runs 2, 4, 5; the run 5 brief was narrow and took 29 s |
| 3 | Broad first review with no budget | run 3 alone is 35% of the time | 20 turns, 16 Bash calls, four focus areas in the brief |
| 4 | Probes without a limit | about 15% of tokens plus 10 to 35 s tool calls | wheel build, PyPI loop, throwaway tests |
| 5 | Long report | about 15% of tokens | 7 to 9 KB each |
| 6 | Hook unaware of a review in flight | wasted turns, not validator time | three Stop blocks while a validator was running |
| 7 | Old plugin installed | multiplies all of the above | `installed_plugins.json` says `a1cf55f` |

## Options

Each option says where the change goes in the plugin. The hook (`hooks/gate.py`)
holds state and builds the Stop message. The agent prompt
(`agents/ai-code-validator.md`) holds behaviour. Both are already tested in
`tests/test_gate.py`.

**A. Install the current plugin.** No code. Run
`claude plugin marketplace update seanreed1111`, then
`claude plugin update python-dev-toolkit@seanreed1111` and
`claude plugin update code-health@seanreed1111`, then `/reload-plugins`.
`/reload-plugins` alone only reloads what is installed. Neither `plugin.json`
nor the marketplace entry sets a `version`, so every commit is a new version.
Brings the one-call evidence, per-file state, the 5-line floor and
`effort: medium`. Risk: none.

**B. Pin the effort and the model.**
- B1: keep `effort: medium` (done). It overrides the session level, which is
  what protects the validator from your `xhigh` default. Sonnet 5.5's own
  default is also medium. `CLAUDE_CODE_EFFORT_LEVEL`, if set, would override
  the frontmatter; it is not set here.
- B2: `effort: low`. Faster, but the proofs by probe that found the real bugs
  (the live-gate bypass, a scan that skipped `credsim` imports) need depth. Not
  measured on real code.
- B3: add `model: sonnet`. Today the validator runs on whatever model the
  session uses, so switching to Opus would make every review slower and dearer.
  Cheap and safe.

**C. A re-check mode with a budget.** The hook already knows which pending
files were reviewed before (they have a snapshot). Then:
1. The Stop message says "re-check" and names the files and the earlier
   findings to verify. `gate.py validate` prints `review: re-check`.
2. Its diff is already "since the last review", not "since HEAD".
3. The agent prompt gives a re-check budget: verify each earlier finding is
   fixed, review the diff, run the module tests, no builds, no network, no
   whole-file re-read except around a changed hunk, no new probes outside the
   diff, at most six tool calls.
Expected: 135 to 178 s down to 30 to 60 s. The basis is one run (run 5, 29 s).
Risk: a regression outside the diff. The report lists which files it did not
re-read, and the first review stays full.

**D. Split a large first review across parallel validators.** When the hook
sees many changed lines or files (suggest over about 400 lines or six files; the
numbers are guesses), the Stop message tells the agent to start two or three
validators, one per folder, in one message. Wall time becomes the slowest
shard, so run 3 would be about 90 to 100 s. Token cost is slightly higher.
Risk: a cross-file issue falls between shards, and the thresholds are
unmeasured. Do it after A to C, with data.

**E. A probe and report budget in the prompt.** After the evidence call, at
most one parallel batch of up to four throwaway probes, each under 20 s. No
`uv build`, no installs, no PyPI calls (the evidence step already did them).
A finding not proved inside the budget is marked "suspected". Report at most
eight rows, one sentence per cell. Saves 15 to 30 s per run. Risk: fewer
proofs, so keep one batch rather than none.

**F. Make the hook aware of a review in flight.** Register `SubagentStart` and
`SubagentStop` for `python-dev-toolkit:ai-code-validator`. While a review is
running the Stop hook does not block. A review is recorded as done only when
the validator stops, not when the agent stops twice in a row. That also closes
a gap: today the second stop accepts the state even if the validator never
returned. No validator time saved, but it removes the wasted turns. The hook
payload fields need checking first (the docs agent did not confirm them).

**G. A smaller model (`model: haiku`).** Faster per token. The bugs these
runs found were subtle (a regex that accepted `not  live` and `not(live)`; a
scan that skipped `credsim` imports). Not without an eval on tasks like these.

**H. A non-blocking review.** The Stop hook lets the turn end and a detached
process reviews and reports on the next prompt. Needs a headless Claude run,
process handling on Windows, and the findings arrive after you may have
committed. It also drops "fix before you finish". Too much for the gain.

**I. `maxTurns`.** A cap returns a partial result, possibly without the
report. A prompt budget (C and E) is safer.

**J. A fix-up allowance.** Changes made after a review, up to some number of
lines, do not trigger another review. It removes re-reviews entirely but lets
a fix introduce a bug unreviewed. C gets most of the saving and keeps the
review.

## Recommendation

1. **Now, by you: A.** Nothing else changes anything until the new plugin is
   installed, and with the `xhigh` default the old one is slower than before.
   After the update, `"effort":"medium"` should appear in the next validator
   transcript; if it says `high` or `xhigh`, the frontmatter is not being
   honoured and we look at that first.
2. **One change set: B1 and B3, C and E.** They are all prompt and hook text
   plus one report header line, they fit how the hook and agent already work,
   and they target causes 1 to 5. Add tests that the Stop message says
   "re-check" for a file with a snapshot and "first review" without one.
3. **Next, small: F.** It fixes a real gap (a review counted before it
   finished) and the wasted turns.
4. **After measuring: D, and B2 if medium is still too slow.**
5. **Not now: G, H, I, J.** Reasons above.

Estimate for the session as it happened, from these five runs: about 675 s
down to about 360 s with A to C and E (run 1 about 75 s, run 2 about 45 s,
run 3 about 170 s, run 4 about 45 s, run 5 about 25 s), and to about 280 s if D
also splits run 3. This is an estimate built on one 29 s re-check and the 20%
effort saving from the fixture runs, not a measurement. Large first reviews will
still be slower than 120 s until D exists.

How to measure it properly: run the new plugin on this repo's real pending
files, first review and a scripted small fix and re-check, at `medium` and
`low`, three or more runs per cell, one at a time (running six at once, as the
fixture rounds did, inflates wall time). Record wall time, tool time, output
tokens and findings, and compare findings against these five runs. Targets:
first review 90 s or less, re-check 45 s or less, no run over 120 s except a
large first review.

## Limits of this review

- Five runs, one project, one session. The re-check figure rests on one run.
- Reasoning tokens are estimated from output tokens, not read directly.
- The edit hook (a per-file `pytest -x` after each edit) was not measured from
  the log; module tests take about 4 s on this repo, so it is a smaller cost
  per edit but it adds up over a session.
- The whole suite in this repo is red while v0 is built (10 failed, 11 errors
  from unwritten modules). The brief told the validator so. `validate` will
  report "whole suite: failed" for such a repo, and the prompt should say not
  to chase failures outside the change.
- Whether a blocking Stop hook waits for a background subagent is not
  documented.

## Status (2026-12-12)

Implemented, not committed:

- **B1 and B3.** `agents/ai-code-validator.md` keeps `effort: medium` and adds `model: sonnet`.
- **C, re-check mode.** `gate.py stop` says "re-check" for pending files that have a snapshot and "first review" for the others, and names each group when mixed. `gate.py validate` prints `review: first review`, `re-check` or `mixed` (with the two file lists). The prompt has a "First review or re-check" section: verify each earlier finding against the diff, walk the checklist over the diff only, at most six tool calls after the evidence call, end with `Not re-read:`.
- **E, budget.** One parallel batch of at most four probes of under 20 s, no builds, installs, PyPI calls or scratch environments, unproved findings stay "suspected", at most eight report rows.
- **F, review in flight.** `review-start` and `review-stop` hooks on SubagentStart and SubagentStop for the validator (matcher `^(python-dev-toolkit:)?ai-code-validator$`). A running review stops the Stop hook from blocking, and the snapshots taken at its start are recorded when it stops. 70 tests pass on Windows and under WSL (Python 3.14.4) with no skips; five deliberate breakages of the new code were each caught by a test.

Differences from the plan above:

- **F does not close the "reviewed is trusted" gap for a skipped review.** If Claude ignores the block and no validator ever starts, the second stop still records the state as before. A validator that was started is now tracked. Making a skipped review stay pending would re-block every turn, which is the friction this work removes. The architecture doc's limit 4 says so.
- **F rests on three facts the docs do not give**: that SubagentStart and SubagentStop fire for background subagents, that their `agent_id` values match, and that Stop fires while a background subagent runs. The code needs none of them to be safe. With no events there is no record and the hook behaves as before; with different ids it takes the only review in flight; a record older than 15 minutes is ignored. The Stop blocks in the real session (5 to 38 s after a validator started) show Stop does fire in that situation.
- **The prompt's re-check budget has not been measured.** The 30 to 60 s target rests on one 29 s run.

To check it works on a real session after updating the plugin:

1. `"effort":"medium"` and the Sonnet model in the first validator transcript under `<session>/subagents/`.
2. While a validator runs, an `inflight/<agent_id>/` folder exists under `$CLAUDE_PLUGIN_DATA/gate/<session>/` (or the system temp folder's `python-dev-toolkit/gate/<session>/`), and it is gone, with the files in `reviewed-files/`, when the validator returns. If it never appears, the SubagentStart hook is not firing for background runs.
3. No Stop block in the transcript within a minute of a validator launch.
4. The `review:` line in the report of the second validator run of a session reads `re-check`.

Still to do: the measurement on real code (first review and re-check, at `medium` and `low`), D if a first review is still over 120 s, B2 if medium is still too slow.
