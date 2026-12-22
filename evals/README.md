# Skill evals: run three skills with a small model, by hand

These evals check that a weak model, Claude Haiku, can follow the three skills it is most likely to be
handed: `pytest`, `python-project-setup` and `beads-setup`. Each skill has three realistic requests in
[`evals.json`](evals.json), each with the behaviours a good run shows. Run them before a change to one
of these skills merges, once with the plugin and once without it, and compare.

They are run by hand, not in CI: a model call needs an API key or a Claude login, costs money, and
gives a result a person has to read. The checks that need no model, such as the skill shape, run in CI
(`tests/test_skill_shape.py`).

## What's here

| Path | What it is |
|---|---|
| [`evals.json`](evals.json) | Nine evals: id, name, skill, fixture, prompt, expected behaviours (`git: true` when the run needs a git repository) |
| [`fixtures/shop/`](fixtures/shop) | A small uv package: money parsing, a receipt with a time-dependent test, an async exchange-rate client, pydantic-settings |
| [`fixtures/empty/`](fixtures/empty) | An empty folder, for the eval that starts a new project |
| [`run_evals.py`](run_evals.py) | The runner: prepares a scratch copy of the fixture, runs Claude Code, writes a grading sheet. Standard library only |

## How to run them

1. **See the evals and the exact command for one.** Neither calls a model.

   ```bash
   python3 evals/run_evals.py list
   python3 evals/run_evals.py command 1
   ```

2. **Run with the plugin.** Each run works in a scratch copy of its fixture, with the plugin loaded
   from this checkout (`--plugin-dir`), and is capped at $0.50 by Claude Code's `--max-budget-usd`.
   Nothing runs without `--confirm-paid-run`.

   ```bash
   python3 evals/run_evals.py run 1 2 3 --confirm-paid-run          # one skill
   python3 evals/run_evals.py run all --confirm-paid-run            # all nine
   ```

3. **Run the baseline** (the same requests without the plugin). Run it on a machine or profile where
   the plugin isn't installed, or the baseline loads it anyway.

   ```bash
   python3 evals/run_evals.py run all --baseline --confirm-paid-run
   ```

4. **Grade.** Each run leaves a folder in `evals/results/` (ignored by git) with `transcript.jsonl`
   and `sheet.md`. The sheet already says whether the skill loaded, what the run cost, and which shell
   commands it used; read the transcript and tick each expected behaviour that happened. A behaviour
   the run couldn't reach (for example, `bd` isn't installed) is not ticked: note why beside it.

5. **Fix the skill, not the eval.** Every unticked behaviour in a plugin run is a gap in the skill:
   change the skill so the next run does it, and run again.

To try one by hand in an interactive session instead, `python3 evals/run_evals.py prepare 1 --dest
/tmp/eval-1`, then start `claude --model haiku --plugin-dir <this repo>` in that folder and paste the
prompt.

## What a run may do

Runs use `--permission-mode acceptEdits`, so they edit files only inside the scratch folder, and allow
shell commands only for the tools these skills use (`uv`, `uvx`, `python3`, `bd`, `git`, and read-only
`ls`, `cat`, `rg`, `grep`, `which`). Installers are left out on purpose, so no eval installs software on
the machine that runs it: a `beads-setup` run on a machine without `bd` should name the installer and
stop, which is what its expected behaviours look for.

## Cost

Claude Haiku 5.5 is listed at $0.10 per million input tokens and $0.50 per million output tokens
(Anthropic's model table, December 2026). A Claude Code run of 10 to 20 turns reads a few hundred
thousand tokens, most of them cached, so a run should cost a few cents; the runner prints each run's
cost from the transcript. Every run is capped at `--budget-usd` (default $0.50), so nine plugin runs and
nine baseline runs can't pass $9.00. With a Claude subscription login instead of an API key, runs use
the plan's limits rather than dollars.

## Versions checked

| Tool | Version | Role |
|---|---|---|
| Claude Code | 2.1.355 | `claude -p`, `--plugin-dir`, `--max-budget-usd`, `--output-format stream-json` |
| Model | `haiku` alias (Claude Haiku 5.5, `claude-haiku-5-5`) | The weak model the evals target |
| uv | 0.11.32 | Runs the `shop` fixture's tests |
| pytest | 9.2.0 | The fixture's test runner |
| httpx2 | 2.18.1 | The fixture's HTTP client |
| pydantic-settings | 2.16.4 | The fixture's settings |

## Dos and don'ts

- ✅ Run the baseline too: a behaviour the model shows without the skill says nothing about the skill.
- ✅ Add an eval when a real session shows a skill being misread, with that request as the prompt.
- ✅ Keep each expected behaviour to one thing a reader can see in the transcript.
- ❌ Don't loosen an expected behaviour to make a run pass.
- ❌ Don't add an installer to the allowed tools; an eval never installs software on the machine running it.
- ❌ Don't commit `evals/results/`: transcripts can hold paths and output from the machine that ran them.
