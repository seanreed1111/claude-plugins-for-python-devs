<!-- Generated from writing-skills-for-weak-agents.src.md by build_architecture.py. Edit the source, then run
     python3 docs/build_architecture.py -->

# Guidelines: writing Claude Code skills for weak coding agents

This is the repository's copy of the guidelines, first written as a Claude Doc on 22 December 2026. It is generated: edit `docs/writing-skills-for-weak-agents.src.md`, then run `python3 docs/build_architecture.py`, which also keeps every code reference pointing at the right line.

A skill a weak coding agent can follow puts its whole procedure on the first screen, writes every branch and stop down, proves each step with a command, and moves whatever must always happen into a script or a hook. This guide builds that up in seven steps on one real skill from `claude-plugins-for-python-devs`, then gives a template, a pre-ship checklist, options for the repo and a worked before-and-after example.

- [Why weak agents fail at skills, and what this guide does](#why-weak-agents-fail-at-skills-and-what-this-guide-does)
- [Step 1: the smallest good skill](#step-1-the-smallest-good-skill)
- [Step 2: the description that triggers it](#step-2-the-description-that-triggers-it)
- [Step 3: length, layout and the Quick path](#step-3-length-layout-and-the-quick-path)
- [Step 4: numbered steps with stop conditions](#step-4-numbered-steps-with-stop-conditions)
- [Step 5: verification gates](#step-5-verification-gates)
- [Step 6: move logic into scripts and hooks](#step-6-move-logic-into-scripts-and-hooks)
- [Step 7: failure handling and what is never left to judgment](#step-7-failure-handling-and-what-is-never-left-to-judgment)
- [Skill template](#skill-template)
- [Pre-ship checklist](#pre-ship-checklist)
- [Dos and don’ts](#dos-and-donts)
- [Options for this repo, and what was done](#options-for-this-repo-and-what-was-done)
  - [1. Check the skill shape in CI](#1-check-the-skill-shape-in-ci)
  - [2. Test skills with a weak model](#2-test-skills-with-a-weak-model)
  - [3. Where these guidelines live](#3-where-these-guidelines-live)
  - [4. Claude Code’s newer skill features](#4-claude-codes-newer-skill-features)
- [Worked example: from a strong-agent skill to a weak-agent skill](#worked-example-from-a-strong-agent-skill-to-a-weak-agent-skill)
  - [The starting skill, written for a strong agent](#the-starting-skill-written-for-a-strong-agent)
  - [Where a weak agent goes wrong, section by section](#where-a-weak-agent-goes-wrong-section-by-section)
  - [The revised skill](#the-revised-skill)
- [Sources and versions](#sources-and-versions)

## Why weak agents fail at skills, and what this guide does

A weak agent fails a skill in three ways: it drops instructions once there are many, it follows the top of a file better than the bottom, and it guesses wherever a step leaves a choice open. Every rule in this guide answers one of those three.

The evidence is measured, not anecdotal:

- **Instruction count.** In the IFScale benchmark, claude-3.5-haiku followed 98% of 10 instructions, 78% of 50 and 43.4% of 100. The best frontier models stayed near 98% at 100. Small models decay early and steeply ([IFScale, arXiv 2507.11538](https://arxiv.org/html/2507.11538v1)).
- **Position.** The same study found a primacy effect: earlier instructions are followed more reliably than later ones. At high load the main failure is **omission**, the instruction simply skipped, not a wrong attempt at it.
- **Stacking and the checklist fix.** At 20 stacked instructions, GPT-5-mini complied 20.1% of the time. Rewriting the same rules as one grouped, numbered checklist with explicit precedence raised its compliance by 11.0 points on average across 8 to 20 stacked instructions, and barely changed a strong model ([Instruction Stacking Collapse, arXiv 2608.02639](https://arxiv.org/pdf/2608.02639)).
- **Anthropic’s own advice** says to test a skill with Haiku as well as Sonnet and Opus, and asks of the weakest: “does the Skill provide enough guidance?” ([Skill authoring best practices](https://platform.claude.com/docs/en/agents-and-tools/agent-skills/best-practices)).

What that means for a skill:

| Weak-agent failure | What the skill does about it | Section |
| --- | --- | --- |
| Drops instructions under load | Few steps on the first screen; detail pushed down or out | Step 3 |
| Reads the top, skims the rest | A Quick path at the top, ending in a done-check | Step 3 |
| Guesses at open choices | Numbered steps with explicit branches and stop conditions | Step 4 |
| Says “done” without proof | A command after every step that proves it worked | Step 5 |
| Forgets what must always happen | Move it out of prose into a script or a hook | Step 6 |
| Fills gaps with invented facts | “Never invent” rules and a fixed way to mark unknowns | Step 7 |

The guide builds one real skill from this repository, `beads-setup`, from its smallest useful form to the version on `main`. Each step adds one thing and shows the updated flow. References are `filepath::linenum` links to the current line.

## Step 1: the smallest good skill

The smallest good skill does one job in three to six numbered steps and ends with one line that says how to tell it is done. Start there, make it work, then add only what a test run shows is missing.

Here is `beads-setup` cut to that size. It is 13 lines, against 129 for the version on `main`:

```markdown
---
name: beads-setup
description: Use when `bd --version` fails or the user asks to install Beads (the `bd` issue tracker). Installs `bd` and checks that it runs.
---

# Beads setup: check and install `bd`

1. Run `bd --version`. If it prints a version, go to step 4.
2. Install `bd`: in PowerShell on Windows, `irm https://raw.githubusercontent.com/gastownhall/beads/main/install.ps1 | iex`; with Homebrew, `brew install beads`; otherwise `curl -fsSL https://raw.githubusercontent.com/gastownhall/beads/main/scripts/install.sh | bash`.
3. Run `bd --version` again. If it still fails, stop and tell the user what the installer printed.
4. Report the version `bd --version` printed.

**Done when:** `bd --version` prints a version.
```

Five things make even this small version work for a weak agent:

1. **One job.** “Check and install `bd`” is the whole skill. Setting up a repository is a different job, and in the real skill it is handed to the standing rule ([`skills/beads-setup/SKILL.md::83`](../skills/beads-setup/SKILL.md#L83)).
2. **Every step starts with a verb** and names one action.
3. **Every branch is written down.** “If it prints a version, go to step 4” leaves nothing to decide.
4. **There is a stop condition.** Step 3 says what to do when the install fails: stop and report, not try something else.
5. **The done-check is a command a person can run**, not a feeling.

```mermaid
flowchart TB
    accTitle: The smallest beads-setup skill
    accDescr: Check for bd, install it once, check again, then report the version or stop and tell the user.
    s1["1. Run bd --version"] --> q1{"Prints a version?"}
    q1 -->|yes| s4["4. Report the version"]
    q1 -->|no| s2["2. Install bd for the OS"]
    s2 --> s3["3. Run bd --version again"]
    s3 --> q2{"Works now?"}
    q2 -->|yes| s4
    q2 -->|no| stop["Stop: tell the user<br/>what the installer printed"]
```

Two checks bracket the one risky action, and the only way out other than success is a stop that reports. Every later step keeps this shape and adds to it.

## Step 2: the description that triggers it

The description is the only part of a skill an agent sees before it loads, so it has to carry the exact words of the situations the skill is for. A weak agent does not reason about whether a skill might help; it matches words.

```mermaid
flowchart TB
    accTitle: How a skill loads, in three levels
    accDescr: The name and description are always in context; the SKILL.md body loads when a request matches; references load when a step names them.
    l1["Level 1, always in context:<br/>name and description"] -->|"the request matches<br/>the description"| l2["Level 2, on trigger:<br/>the SKILL.md body"]
    l2 -->|"a step names<br/>the file"| l3["Level 3, on demand:<br/>references, templates, scripts"]
```

- **Level 1:** every installed skill's description sits in the agent's context from the start. Claude Code's skill listing cuts `description` plus `when_to_use` at 1,536 characters.
- **Level 2:** the whole body loads. Anthropic's limit is 500 lines; this repo's skills run 60 to 251. The first screen is what a weak agent follows best: put the Quick path there.
- **Level 3:** files linked one level deep from `SKILL.md`, read only when a step says to. A script that is run, not read, costs only its output.

The description sits in context from the start; the body loads only on a match; references load only when a step names them.

Rules:

1. **Say what it does and when to use it.** This repo leads with “Use when...” ([`docs/ARCHITECTURE.src.md::204`](ARCHITECTURE.src.md#L204)). Anthropic’s guidance asks for third person, never “I can help you” ([best practices](https://platform.claude.com/docs/en/agents-and-tools/agent-skills/best-practices)).
2. **Put the main trigger in the first sentence.** The limit is 1,024 characters, and Claude Code’s listing cuts `description` plus `when_to_use` at 1,536 ([Claude Code skills docs](https://code.claude.com/docs/en/skills)). This repo’s longest is 802 (`features-with-pytest-bdd`).
3. **Use the words a user types and the errors an agent sees.** `beads-setup` names “`bd` is ‘command not found’” ([`skills/beads-setup/SKILL.md::3`](../skills/beads-setup/SKILL.md#L3)), so the failure itself triggers the fix.
4. **Name the boundary.** Say what the skill hands off, so two skills don’t both load. `beads-setup` ends by saying it hands off to the standing rule, which asks before `bd init`.
5. **One job per skill.** A description that needs “and also” twice is two skills.

The running example grows from the one-line trigger in Step 1 to the description on `main`:

```yaml
description: Use when work needs Beads (the `bd` issue tracker) and `bd` may not be installed - before tracking a plan or a new project's steps in beads, when `bd --version` fails or `bd` is "command not found", or when the user asks to install or set up beads. Checks whether `bd` is installed, installs it for the user's OS if it isn't, then hands off to the beads standing rule, which asks the user before `bd init`.
```

It adds the situation before the failure (“before tracking a plan”), the literal error, the user’s own words (“install or set up beads”) and the hand-off.

**When the agent should never pick a skill on its own**, Claude Code’s frontmatter has `disable-model-invocation: true`: the skill then runs only when the user types `/name`. No skill in this repo needs it today; keep it in mind for a skill whose first step can’t be undone.

## Step 3: length, layout and the Quick path

Put the whole procedure on the first screen as a Quick path of four to eight steps, and push everything a working agent doesn’t need below it or out to a reference file. A weak agent follows the top of a file best and drops instructions as their number grows (see the first section), so the order of a skill matters as much as its content.

**Count instructions, not lines.** Anthropic’s limit is 500 lines of body. For a weak agent the tighter limit is the number of things it must do on the path it follows. A working rule drawn from the two studies above: keep the Quick path and the steps it points to under about 20 imperative instructions. Background, history and options don’t count against it, but they do push the steps down, so keep them short or move them out.

**The shape this repo’s skills share** ([`docs/ARCHITECTURE.src.md::206`](ARCHITECTURE.src.md#L206)), in reading order:

| Part | What it holds | Why it helps a weak agent |
| --- | --- | --- |
| Frontmatter | `name`, `description` | Decides whether the skill loads at all (Step 2) |
| Title and one-paragraph job | What the skill does, in one bold sentence | Sets the boundary before any step |
| Quick path | 4 to 8 numbered steps pointing into sections, then **Done when** | The full procedure on the first screen |
| Versions table | Each tool or package, its version, the date checked | Stops the agent installing whatever its training remembers |
| 0. Read the project first | Files to read; “the project’s rules win” | One generic skill, many projects |
| 1 to N. The steps | One section per step, with its commands and checks | Detail, found by number from the Quick path |
| Check before you finish | The commands that prove the job is done | Step 5 |
| Dos and don’ts | ✅ and ❌ lines | The mistakes worth naming twice |

**The Quick path block**, as it stands in the running example ([`skills/beads-setup/SKILL.md::10`](../skills/beads-setup/SKILL.md#L10)):

```markdown
## Quick path

Follow these steps in order. Each one points to the section with the detail.

1. Read the project (section 0).
2. Run `bd --version` (section 1).
3. Install `bd` for the OS if it's missing (section 2).
4. If there's no `.beads/`, ask the user before `bd init --non-interactive --skip-agents` (section 3).
5. File one issue per step and link the dependencies (section 3).

**Done when:** `bd --version` prints a version and, in a set-up repo, `bd ready` opens the database (section 4).
```

Rules for the block: each step starts with a verb and names one action; each points to its section by number; the done-check names a command or a file. PR #19 added this block to seven long skills and PR #25 to four more, and moved `pytest`’s 68-line router from the top to the end so that “Read the project first” comes first ([`skills/pytest/SKILL.md::8`](../skills/pytest/SKILL.md#L8)).

**Move out what a working agent never needs.** Put it in `references/<topic>.md`, one level deep from `SKILL.md`, and name the step that should read it (“before step 3, read `references/details.md`”). Anthropic warns that nested references get read partially, and asks for a table of contents in any reference over 100 lines. In this repo, PR #19 moved the hook detail out of `ai-code-test-gaps` word for word into `skills/ai-code-test-gaps/references/plugin-hooks.md`, keeping the section title and a short summary in place.

**Keep the words steady.** Pick one term for each thing and never vary it: a weak agent reads “issue”, “task” and “ticket” as three things. Avoid dated phrasing such as “if you’re on the old version”; put the date in the versions table instead.

## Step 4: numbered steps with stop conditions

Write every step as one action, every branch as an “if” with its destination, and every dead end as a stop that says what to report. A weak agent that meets an unwritten branch guesses; one that meets an unwritten dead end tries something else, often something worse.

The running example adds section 0 (read the project), a check for an existing `.beads/` folder, and a question to the user before `bd init`:

```mermaid
flowchart TB
    accTitle: beads-setup with every branch written down
    accDescr: Read the project, check bd, install if missing, then file issues, asking the user before bd init; the two other ways out are stops.
    s0["0. Read the project"] --> s1["1. Run bd --version"]
    s1 --> q1{"Prints a version?"}
    q1 -->|no| s2["2. Install for the OS"]
    s2 --> q2{"Works now?"}
    q2 -->|no| stopA["Stop: tell the user"]
    q1 -->|yes| q3{".beads/ exists?"}
    q2 -->|yes| q3
    q3 -->|yes| s3["3. File issues<br/>and link dependencies"]
    q3 -->|no| ask{"Ask the user:<br/>run bd init?"}
    ask -->|user says yes| s3
    ask -->|user says no| stopB["Stop: report the output"]
```

The agent never decides on its own whether to set up the repository: that branch goes through the user, and both ways out that aren’t success are stops.

Rules:

1. **One action per step, verb first.** “Run `bd --version`”, not “make sure bd is available”.
2. **Match on literal output.** [`skills/beads-setup/SKILL.md::44`](../skills/beads-setup/SKILL.md#L44) lists what success prints (`bd version 1.x.y`) and the three ways failure reads in bash, PowerShell and cmd. The agent compares strings instead of interpreting.
3. **Every branch names its destination.** “Go to section 3”, “If one is there, the fix is `PATH`, not a new install” ([`skills/beads-setup/SKILL.md::45`](../skills/beads-setup/SKILL.md#L45)).
4. **Every dead end is a stop with a report.** “If it still fails, stop and tell the user what happened, with the installer’s last lines. Don’t try another installer on top without saying so, and don’t switch to another tracker” ([`skills/beads-setup/SKILL.md::81`](../skills/beads-setup/SKILL.md#L81)).
5. **Anything that can’t be undone, or changes the user’s setup, waits for a yes, written as “wait for a yes”.** `bd init` changes git’s hooks path, so the skill asks first ([`skills/beads-setup/SKILL.md::87`](../skills/beads-setup/SKILL.md#L87); [`skills/python-project-setup/SKILL.md::51`](../skills/python-project-setup/SKILL.md#L51) says “ask the user... wait for a yes”).
6. **Spell out what is easy to get backwards.** “The first id is the issue that waits, the second is the one it waits for” ([`skills/beads-setup/SKILL.md::107`](../skills/beads-setup/SKILL.md#L107)), with a check that proves the order (`bd ready`).
7. **Fragile sequences get exact commands and no freedom.** Anthropic calls this low freedom: “Run exactly this script... Do not modify the command or add additional flags.” Keep freedom for steps where several answers are right.
8. **Never renumber sections other files point to.** The `ai-code-validator` agent is told to follow sections 0 to 4 of `ai-code-test-gaps` by number ([`agents/ai-code-validator.md::13`](../agents/ai-code-validator.md#L13)). Add a section at the end, or a lettered sub-step, instead.

A step written to these rules reads like this:

```markdown
2. **Install `bd`.** Say in one line what you're installing and how, then run the command for the OS below.
   Check: `bd --version` prints `bd version 1.`.
   If it still fails: stop, and give the user the installer's last lines. Don't try a second installer.
```

## Step 5: verification gates

After every step that changes something, the skill names a command whose output proves the step worked, and the agent does not start the next step until it passes. A weak agent’s most common false report is “done” with nothing behind it; a gate turns “I think it worked” into output it can quote.

```mermaid
flowchart TB
    accTitle: The gate pattern
    accDescr: Every step must pass its check before the next starts, with one retry, and done needs the done-check to pass.
    run["Run step N"] --> c{"Check passes?"}
    c -->|yes| next["Go to step N+1"]
    c -->|no| f{"First failure?"}
    f -->|yes| fix["Fix, then rerun step N once"]
    fix --> run
    f -->|no| stop["Stop: report the output"]
    next -->|after the last step| d{"Done-check passes?"}
    d -->|yes| done["Report done with proof"]
    d -->|no| failed["Report what failed"]
```

One retry, then a stop: the loop is bounded, and “done” needs the done-check’s output.

**What makes a good gate:**

1. **It checks the effect, not the action.** `git check-ignore .venv` prints `.venv` proves the ignore file works; “I added `.venv` to `.gitignore`” doesn’t ([`skills/python-project-setup/SKILL.md::48`](../skills/python-project-setup/SKILL.md#L48)).
2. **Its output can be matched literally.** “`grep -c ... pyproject.toml` prints 1” ([`skills/python-project-setup/SKILL.md::39`](../skills/python-project-setup/SKILL.md#L39)), “`bd ready` lists the filed issues” ([`skills/python-project-setup/SKILL.md::51`](../skills/python-project-setup/SKILL.md#L51)). All 12 steps of that skill’s new-project procedure end in a check, most as a `Check:` line ([`skills/python-project-setup/SKILL.md::29`](../skills/python-project-setup/SKILL.md#L29)).
3. **It can fail.** A test that never failed proves nothing, so `pytest`’s Quick path ends “Break the assert once to prove the test fails” ([`skills/pytest/SKILL.md::18`](../skills/pytest/SKILL.md#L18)).
4. **It is cheap.** Seconds, not minutes, so the agent never has a reason to skip it.

**Every skill ends with two gates.** A **Done when** line under the Quick path, and a **Check before you finish** section with the commands ([`skills/beads-setup/SKILL.md::111`](../skills/beads-setup/SKILL.md#L111)).

**Unrun is not passed.** Say it in words, because a weak agent fills a missing result with the hoped-for one: “If gitleaks can’t be installed, say so in your report. Never report the secret scan as passed” ([`skills/ci-checks/SKILL.md::64`](../skills/ci-checks/SKILL.md#L64)). The validator agent is held to the same rule: “A section marked `not run: <reason>` was **not** checked: say so” ([`agents/ai-code-validator.md::30`](../agents/ai-code-validator.md#L30)).

**Bound the fix loop.** Anthropic’s pattern is “run validator, fix errors, repeat” and “only proceed when validation passes”. For a weak agent, add two limits: one retry per step before stopping, and never make a check pass by weakening it (editing the test, adding a skip or a blanket `noqa`, loosening a config). When a suppression is legitimate, make it conditional on the check’s own output, as `features-with-pytest-bdd` does: add `# noqa: F403` “only if `uv run ruff check` reports `F403` there”.

**Plan, check, then act on many things at once.** For batch or destructive work, have the agent write the plan to a file, check the file, then run it. Anthropic calls this plan-validate-execute. No skill in this repo needs it yet; reach for it the first time a skill edits many files or deletes anything.

## Step 6: move logic into scripts and hooks

When a step must happen every time, is a long fragile sequence, or produces output that has to be compared, take it out of prose and put it in a script or a hook. Prose is advice the agent can drop; a hook runs on a Claude Code event whether the agent remembers it or not. Claude Code’s hooks guide puts it the same way: hooks give “deterministic control: certain actions always happen rather than relying on the LLM to choose to run them” ([hooks guide](https://code.claude.com/docs/en/hooks-guide)).

```mermaid
flowchart TB
    accTitle: Four places a rule can live
    accDescr: From advice to enforcement - prose, an exact command with a check, a script, and a hook - each rung less dependent on the agent remembering.
    r1["Prose rule in SKILL.md:<br/>may be skipped under load"] -->|"pin the command"| r2["Exact command with a check:<br/>output matched to a string"]
    r2 -->|"wrap the sequence"| r3["Script the skill runs:<br/>one call, a fixed report"]
    r3 -->|"attach it to an event"| r4["Hook on a Claude Code event:<br/>runs whatever the agent does"]
```

| Rung | Here |
| --- | --- |
| Prose rule | Ask the user before `bd init` ([`skills/beads-setup/SKILL.md::87`](../skills/beads-setup/SKILL.md#L87)) |
| Exact command with a check | `bd --version` prints `bd version 1.x.y` ([`skills/beads-setup/SKILL.md::44`](../skills/beads-setup/SKILL.md#L44)) |
| Script | `gate.py validate` for the validator; `check_post.py check` for blog posts |
| Hook | Stop runs `gate.py stop`; PostToolUse runs `gate.py edit` and `check_post.py` |

Each rung down costs flexibility and buys certainty. Put a rule on the highest rung that still makes it happen reliably.

**Which rung:**

| The rule | Rung | Example in this repo |
| --- | --- | --- |
| Several answers are right; needs judgment | Prose rule | “Choose needles that survive edits” ([`skills/architecture-reference/SKILL.md::145`](../skills/architecture-reference/SKILL.md#L145)) |
| Must be done the same way each time, and the output tells success from failure | Exact command with a check | `bd --version` ([`skills/beads-setup/SKILL.md::38`](../skills/beads-setup/SKILL.md#L38)) |
| Several commands, parsing, or a fixed report the agent must read | Script | `gate.py validate` runs diff, tests, ruff, ty and a PyPI lookup in parallel and prints one report, `gate validate report v1` ([`agents/ai-code-validator.md::21`](../agents/ai-code-validator.md#L21)) |
| Must happen after every edit or before every stop, whatever the agent does | Hook | PostToolUse on Edit or Write runs ruff, ty and the module’s tests ([`hooks/gate.py::450`](../hooks/gate.py#L450)); Stop blocks once until the validator has reviewed changed Python ([`hooks/gate.py::1084`](../hooks/gate.py#L1084)) |
| Needs a judgment the author’s context would bias | Subagent | `ai-code-validator`: fresh context, read-only (`disallowedTools: Edit, Write, NotebookEdit`) ([`agents/ai-code-validator.md::1`](../agents/ai-code-validator.md#L1)) |

**Write scripts a weak agent can’t misuse:**

1. **Say whether to run it or read it.** Anthropic: “Run `analyze_form.py` to extract fields” versus “See `analyze_form.py` for the extraction algorithm”.
2. **Handle the errors inside the script** (“solve, don’t defer”), and print errors that say what to do next, naming the file and the value.
3. **Use exit codes the harness understands.** `check_post.py` exits 2 on PostToolUse so the problem goes back to Claude in the same turn, and exits 1 from its `check` command for a shell or CI ([`plugins/dev-blog/scripts/check_post.py::1`](../plugins/dev-blog/scripts/check_post.py#L1), [`plugins/dev-blog/scripts/check_post.py::465`](../plugins/dev-blog/scripts/check_post.py#L465)).
4. **Keep dependencies at zero where you can.** The hook scripts here are standard library only, so they start on any machine ([`plugins/dev-blog/scripts/check_post.py::25`](../plugins/dev-blog/scripts/check_post.py#L25)).

**Write hooks that can’t trap the agent:**

1. **Block with a reason that names the next action.** `gate.py stop` says which files, which subagent to run, and the exact command to give it ([`hooks/gate.py::1134`](../hooks/gate.py#L1134)).
2. **Block once.** It reads `stop_hook_active` and lets the stop through when Claude is already continuing because of the hook ([`hooks/gate.py::1098`](../hooks/gate.py#L1098)). Claude Code overrides a Stop hook after eight blocks in a row with no tool call between ([hooks guide](https://code.claude.com/docs/en/hooks-guide)).
3. **Give every hook an off switch** that reads true when true, such as `DEV_BLOG_SKIPS_HOOKS=true` (`plugins/dev-blog/hooks/hooks.json`).

**Text a hook injects is a budget, not a dumping ground.** `hooks/standing-rules.md` goes into every session and subagent ([`hooks/gate.py::160`](../hooks/gate.py#L160)) and is about 8,130 of the 10,000 characters Claude Code allows for added context ([`docs/ARCHITECTURE.src.md::597`](ARCHITECTURE.src.md#L597)). A rule that only one skill needs belongs in that skill, where it loads only when used.

## Step 7: failure handling and what is never left to judgment

A weak agent that hits a failure improvises, and one that meets an open question invents an answer. The fix for both is the same: write the failure path and the answer into the skill, so the agent’s only job is to follow it.

**Write the failure path:**

1. **Give a fallback when a tool is missing**, with exact commands. `hotspot-triage` runs the same three steps through the CLI when its MCP tools aren’t loaded ([`plugins/code-health/skills/hotspot-triage/SKILL.md::21`](../plugins/code-health/skills/hotspot-triage/SKILL.md#L21)).
2. **Stop rather than switch.** “Don’t try another installer on top without saying so, and don’t switch to another tracker” ([`skills/beads-setup/SKILL.md::81`](../skills/beads-setup/SKILL.md#L81)); “Don’t fall back to markdown TODO lists or another tracker when `bd` won’t install; say so plainly” ([`skills/beads-setup/SKILL.md::129`](../skills/beads-setup/SKILL.md#L129)).
3. **Don’t work around a permission wall; hand it back.** When the GitHub settings can’t be changed with the token at hand, `ci-checks` says “don’t work around it” and ends the report with a checklist item naming the repository, both settings and the manual path ([`skills/ci-checks/SKILL.md::138`](../skills/ci-checks/SKILL.md#L138)).
4. **Fix the shape of a failure report:** what was run, its last lines of output, what was left untouched, and what the user has to do.

**Never leave these to judgment.** Each row is a place weak agents guess; each fix writes the answer down.

| Open question | Write this instead | Example in this repo |
| --- | --- | --- |
| A fact the agent doesn’t have (a time, a metric, a name) | “Never invent X; write `[unknown: ask <who>]`” | [`skills/postmortem-writing/SKILL.md::15`](../skills/postmortem-writing/SKILL.md#L15) |
| Which version to install | A versions table with the date it was checked | [`skills/beads-setup/SKILL.md::22`](../skills/beads-setup/SKILL.md#L22) |
| Where a file goes | The exact path, and where it must not go | [`skills/python-project-setup/SKILL.md::52`](../skills/python-project-setup/SKILL.md#L52): “there is no top-level `tests/`” |
| Argument order | Which argument is which, and a check that proves it | [`skills/beads-setup/SKILL.md::107`](../skills/beads-setup/SKILL.md#L107) |
| How to rank or break a tie | A rule with numbers | [`plugins/code-health/skills/hotspot-triage/SKILL.md::31`](../plugins/code-health/skills/hotspot-triage/SKILL.md#L31): top four by `rank`, move up or down one place by trend |
| Whether to ask before acting | “Ask the user ... wait for a yes” | [`skills/python-project-setup/SKILL.md::51`](../skills/python-project-setup/SKILL.md#L51) |
| What not to touch | Name it | “Leave beads’ configuration, its `.beads/` files and the git hooks path alone” ([`skills/beads-setup/SKILL.md::89`](../skills/beads-setup/SKILL.md#L89)) |
| Whether to fix what it found | “Offer the fixes; apply them only when the user asks” | [`plugins/code-health/skills/code-health-review/SKILL.md::71`](../plugins/code-health/skills/code-health-review/SKILL.md#L71) |
| Whether a check passed | The output that counts as a pass; unrun is not passed | [`skills/ci-checks/SKILL.md::64`](../skills/ci-checks/SKILL.md#L64) |
| Whose rules win | “The project’s own rules win over this skill” in section 0 | [`skills/pytest/SKILL.md::32`](../skills/pytest/SKILL.md#L32) |
| When it is finished | A **Done when** line and the commands that prove it | [`skills/beads-setup/SKILL.md::20`](../skills/beads-setup/SKILL.md#L20) |

**Name examples as examples.** A weak agent copies sample values into real output. `postmortem-writing` says it outright: “The numbers in the templates below are examples, not defaults” ([`skills/postmortem-writing/SKILL.md::15`](../skills/postmortem-writing/SKILL.md#L15)). Every copyable example must also run as written: PR #17 fixed a `features-with-pytest-bdd` step example that used names it never imported.

## Skill template

Copy this for a new skill in this repo. It follows the shared shape ([`docs/ARCHITECTURE.src.md::206`](ARCHITECTURE.src.md#L206)) and every rule above; replace each `<...>` and delete any section that doesn’t apply.

````markdown
---
name: <kebab-case-name>
description: Use when <the situation, in the user's words>, when <the error or symptom an agent sees>, or when the user asks to <verb phrase>. <What it does in one sentence>. <What it hands off, and to which skill or rule>.
---

# <Title: what the skill does>

<One paragraph: the job and its boundary.> **<The whole job in one bold sentence.>**

## Quick path

Follow these steps in order. Each one points to the section with the detail.

1. Read the project (section 0).
2. <Verb-first step> (section 1).
3. <Verb-first step> (section 2).
4. Ask the user before <irreversible action> if <condition>; wait for a yes (section 3).
5. Run the checks (section 4).

**Done when:** <a command and the output that proves it, or a file that exists>.

Versions this skill was checked against (<source>, <date>):

| Tool or package | Version | Role |
|---|---|---|
| `<name>` | <x.y.z> | <why the skill uses it> |

## 0. Read the project first

The project's own rules win over this skill. Before acting, read:

- `CLAUDE.md` (and `AGENTS.md`) for <what to look for>.
- `pyproject.toml` for <what to look for>.
- <Two or three existing files to copy the style of.>

## 1. <Step name>

```bash
<exact command>
```

- It prints `<literal success output>`: go to section 2.
- It prints `<literal failure output>`: <what that means>; <what to do>.

Check: `<command>` prints `<expected>`.
If it still fails: stop, and tell the user <what to report>. Don't <tempting workaround>.

## 2. <Step name>

<Same pattern: one action, literal branches, a Check line, a stop.>

## 3. <Step that changes something the user owns>

Ask the user before <action>, and wait for a yes. Never <action> unasked, <second forbidden case> or a second time.

## 4. Check before you finish

```bash
<command>   # <what its output proves>
<command>   # <what its output proves>
```

A check you couldn't run is not passed: say which one and why in your report.

## 5. Dos and don'ts

✅ <The step agents skip.>
✅ <The check agents forget.>

❌ Don't <the most likely wrong move>.
❌ Never invent <fact type>; write `[unknown: ask <who>]`.
````

What goes outside `SKILL.md`: copyable files in `templates/`, referenced as `${CLAUDE_PLUGIN_ROOT}/skills/<name>/templates/<file>`; long background in `references/<topic>.md`, one level deep, named by the step that reads it; any script the agent runs in `scripts/`, with “Run” or “Read” said plainly.

## Pre-ship checklist

A reviewer who didn’t write the skill runs this list against it before it merges; each item has one answer, yes or no. The last group is the real test: a run with a weak model.

**Trigger**

- [ ] The description says what the skill does and when to use it, leading with “Use when”, with the main trigger in the first sentence.
- [ ] It holds the user’s own words and at least one literal error or symptom an agent would see.
- [ ] It is under 1,024 characters and names what the skill hands off.
- [ ] No other skill’s description would match the same request.

**Layout**

- [ ] A Quick path of 4 to 8 verb-first steps sits on the first screen, each pointing to a numbered section.
- [ ] A **Done when** line follows it, naming a command or a file.
- [ ] Section 0 is “Read the project first” and says the project’s rules win.
- [ ] The body is under 500 lines; anything a working agent doesn’t need is in `references/`, one level deep.
- [ ] One term per thing, used the same way throughout.

**Steps**

- [ ] Each step is one action with an exact command where one exists.
- [ ] Every branch names its literal trigger (the output text) and its destination.
- [ ] Every dead end is a stop that says what to report.
- [ ] Every step that can’t be undone, or changes what the user owns, says “ask the user... wait for a yes”.
- [ ] Anything easy to get backwards (argument order, paths) is spelled out with a check that proves it.
- [ ] No section that another file references by number was renumbered.

**Gates**

- [ ] Every step ends with a `Check:` whose output can be matched literally, if it changes something; a step that only reads branches on its literal output instead.
- [ ] A “Check before you finish” section lists the final commands.
- [ ] The skill says a check that couldn’t run is not passed.
- [ ] The fix loop is bounded (one retry, then stop) and forbids weakening a check to pass it.

**Facts and examples**

- [ ] A versions table names every tool or package, with the date checked.
- [ ] “Never invent” covers each kind of fact the skill’s output contains, with the `[unknown: ...]` marker.
- [ ] Every copyable example runs as written; sample values are labeled as examples.

**Enforcement**

- [ ] Anything that must happen every time is a script or a hook, not a sentence (Step 6).
- [ ] Every hook has an off switch whose name reads true when true.
- [ ] Nothing skill-specific was added to `hooks/standing-rules.md`.

**Tested**

- [ ] At least three realistic requests were run with a small model (Haiku) and the skill loaded for each. For this repo's skills, `evals/run_evals.py` runs them and writes the grading sheets ([`evals/README.md`](../evals/README.md)).
- [ ] On each run, the agent followed the Quick path, ran every check and reported with proof.
- [ ] Each run’s mistakes were fixed in the skill, not just noted.

## Dos and don’ts

The rules above, reduced to the ones a reviewer should check first.

- ✅ Start from the smallest skill that works, test it with a weak model, and add only what the test run shows is missing.
- ✅ Put the trigger words, including a literal error message, in the description’s first sentence.
- ✅ Put a Quick path of 4 to 8 numbered steps and a **Done when** line on the first screen.
- ✅ Write every branch with its literal output and its destination, and every dead end as a stop with a report.
- ✅ End every step that changes something with a `Check:` command whose output proves the effect, and make at least one check fail on purpose.
- ✅ Write “ask the user... wait for a yes” before anything that can’t be undone or changes what the user owns.
- ✅ Pin versions in a table with the date checked (bd 1.4.0, pytest 9.2.0, gitleaks 8.30.1 in this repo on 22 December 2026).
- ✅ Move a must-always-happen rule into a hook, and a fragile sequence into a script with a fixed report.
- ✅ Say “Run `x.py`” or “Read `x.py`”, never just name the file.
- ✅ Keep reference files one level deep, named by the step that reads them.
- ❌ Don’t put background, history or alternatives above the first step.
- ❌ Don’t write “make sure”, “as needed” or “use your judgment” where one right answer exists; write the answer.
- ❌ Don’t leave a fact for the agent to fill in; write “never invent” and the `[unknown: ask <who>]` marker.
- ❌ Don’t let a check be passed by weakening it: no new skips, blanket `noqa` or loosened config.
- ❌ Don’t let “couldn’t run” become “passed”.
- ❌ Don’t renumber sections other files point to.
- ❌ Don’t add a skill-specific rule to `hooks/standing-rules.md`: it loads into every session and has about 1,870 characters left.
- ❌ Don’t ship an example that doesn’t run as written, or sample values that read as defaults.
- ❌ Don’t write a hook that can block forever: read `stop_hook_active` and block once.

## Options for this repo, and what was done

Four choices turn these guidelines from advice into practice here. The first three were taken on 22 December 2026; the fourth is a standing answer.

### 1. Check the skill shape in CI

| Option | What it is | Fit |
| --- | --- | --- |
| **A. A stdlib test in `tests/`** (taken) | [`tests/test_skill_shape.py`](../tests/test_skill_shape.py), run by the existing `python3 -m unittest discover -s tests` job: every `SKILL.md` has a `name` that matches its folder and a description under 1,024 characters that starts “Use when” or “Use before”; any skill over 135 lines has `## Quick path` in its first 40 lines and a `**Done when:**` line; bodies stay under 500 lines; every `references/` and `templates/` path a skill names exists | Same pattern as `tests/test_dev_blog_check_post.py` and `tests/test_architecture_builder.py`; no new dependency |
| B. Keep it a convention | The shape stays in [`docs/ARCHITECTURE.src.md::206`](ARCHITECTURE.src.md#L206) and this checklist | Works until someone forgets |
| C. A Claude Code hook on skill edits | A PostToolUse check when an agent edits a `SKILL.md` | Catches agent edits only, not human ones, and adds to `gate.py`, already over 1,600 lines |

**Done in PR #25.** It is the guidelines’ own Step 6 applied to the repo: a rule that must hold every time moves out of prose into a check. It keeps to mechanical facts (presence, length, paths); judgment items stay on the pre-ship checklist. The 135-line threshold comes from the weak-agent review, which found that skills over 135 lines put their first step 30 to 75 lines down. On `main` before that PR the test failed five skills: `unslop` and `features-with-plain-pytest` didn’t start with “Use when”, and `features-with-plain-pytest`, `features-with-pytest-bdd`, `gherkin-feature-files` and `protocol-adapter` were over 135 lines with no Quick path. The same PR brought all five into shape. `postmortem-writing`, also over 135 lines, keeps its own shape by design, so the test names it as the one exemption ([`tests/test_skill_shape.py::37`](../tests/test_skill_shape.py#L37)).

### 2. Test skills with a weak model

| Option | What it is | Fit |
| --- | --- | --- |
| **A. An `evals.json` per plugin, run by hand with Haiku** (taken) | Three prompts per skill, each with the behaviours a good run shows, run with Claude Code before a change merges | `plugins/dev-blog/evals/evals.json` already had this format |
| B. Automated runs in CI | Call a model from the workflow on each PR | Needs an API secret in CI that pull requests from forks can’t read, costs per run and gives noisy pass/fail |
| C. No model tests | Rely on review | The failures this guide targets only show up in a run |

**Done in PR #26**, starting with the three skills a weak agent is most likely to be handed: `pytest`, `python-project-setup` and `beads-setup`. [`evals/evals.json`](../evals/evals.json) holds the nine requests, and [`evals/run_evals.py`](../evals/run_evals.py) runs them on Haiku with the plugin and without it as a baseline, then writes a grading sheet per run ([`evals/README.md`](../evals/README.md)). Anthropic’s advice is the same: three scenarios, a baseline without the skill, and a run with Haiku.

### 3. Where these guidelines live

| Option | What it is | Fit |
| --- | --- | --- |
| A. The Claude Doc only | Shared by link | Agents working in the repo never see it |
| **B. Also a file in the repo** (taken) | This file, linked from “Add a skill” in [`docs/ARCHITECTURE.src.md::836`](ARCHITECTURE.src.md#L836) and from the README | Agents adding a skill already read that paragraph; code references stay checkable against the repo |
| C. A new skill, `writing-skills` | Loads when an agent writes a skill | Overlaps Anthropic’s own `skill-creator` skill, and adds another skill to keep current |

**Done in PR #27.** Its code references follow the repo’s `{{path|needle}}` convention, so they stay right as lines move. To build a second document, `docs/build_architecture.py` was replaced with a copy of the `architecture-reference` skill’s template, which builds every `docs/*.src.md` and also checks each document’s table of contents.

### 4. Claude Code’s newer skill features

| Feature | Use it here? | Why |
| --- | --- | --- |
| Dynamic context, `` !`command` `` in a skill body | **No**, for now | A failing command aborts the whole skill invocation ([skills docs](https://code.claude.com/docs/en/skills)). The checks in these skills are meant to fail visibly and send the agent down a written branch, as `bd --version` does |
| Skill-scoped `hooks` in frontmatter | **No** | The repo’s hooks live in one `hooks/hooks.json` with one set of off switches and unit tests in `tests/test_gate.py`; splitting them across skills loses both |
| `disable-model-invocation: true` | **Only** for a future skill whose first step can’t be undone | Keeps the agent from starting it on a loose match; no current skill qualifies |

## Worked example: from a strong-agent skill to a weak-agent skill

This example takes one complete skill that a strong agent handles well, finds where a weak agent goes wrong in each section, and ends with the single revised skill. The skill upgrades one dependency in a uv project, a job this repo’s skills don’t cover yet. Every uv command in the revised version was run with uv 0.11.32, the version the repo’s CI pins.

### The starting skill, written for a strong agent

```markdown
---
name: dependency-upgrade
description: Helps upgrade Python dependencies safely in uv projects.
---

# Upgrading dependencies

Upgrades break things in subtle ways, so treat each one as a small change with its own review. This skill covers single-package upgrades in projects managed with uv.

## Background

uv keeps exact versions in `uv.lock`, and `pyproject.toml` holds the ranges. Most of the time you want to move the lock, not the range. Major versions often carry breaking changes, so read the changelog. Prefer one package at a time so failures are easy to attribute.

## Process

Look at what the project pins and work out the target version. Check the changelog for breaking changes and adjust the code as needed. Update the lock with uv, run the tests and linters, and fix whatever breaks. If the upgrade turns out to be too big, it's fine to back out and recommend a plan instead.

## Notes

- Keep the change focused.
- Python version constraints can block an upgrade.
- Use your judgment on whether a major version is worth it.

When you're done, summarize what changed.
```

A strong agent fills every gap correctly from what it knows: it runs `uv lock --upgrade-package`, looks up the latest version, asks before a major jump and quotes its test run. A weak agent fills the same gaps with guesses.

### Where a weak agent goes wrong, section by section

**Frontmatter.**

- *What goes wrong:* the user says “bump httpx2 to the latest” and the skill never loads.
- *Why:* “Helps upgrade Python dependencies” has no “Use when”, none of the user’s words (bump, update, latest) and no boundary, so it also loads for “add a dependency”.
- *Fix (Step 2):* lead with “Use when”, the user’s words and the symptom; say what it is not for.

**Opening and Background.**

- *What goes wrong:* the agent edits `pyproject.toml` by hand to change the version, or upgrades several packages at once.
- *Why:* the two rules that matter (“move the lock, not the range”, “one package at a time”) are prose above any step, and say what to want, not what to run. Background before the first step is the part a weak agent skims.
- *Fix (Steps 1 and 3):* one bold sentence of job, then a Quick path; turn each background fact into the step that uses it.

**Process.**

- *What goes wrong:* the agent picks a version it remembers from training, runs `pip install -U` or `uv lock --upgrade` (which moves every package), “adjusts the code” across many files, and turns a failing test green by editing it.
- *Why:* six actions sit in two sentences with no numbers, no commands and no limits. “Work out the target version”, “as needed” and “fix whatever breaks” are open questions. “It’s fine to back out” has no condition, so it fires never or always.
- *Fix (Steps 4, 5 and 7):* numbered steps with exact commands; the version comes from a command, never memory; one fix attempt, then undo and stop; checks can’t be weakened.

**Notes.**

- *What goes wrong:* the agent jumps a major version without asking, and when the resolver fails it loosens other packages’ ranges until something resolves.
- *Why:* “Use your judgment” hands the riskiest decision to the agent least able to make it. “Constraints can block an upgrade” names a problem with no action.
- *Fix (Steps 4 and 7):* a major version waits for the user’s yes; a resolver failure is a stop with the resolver’s message.

**The ending.**

- *What goes wrong:* the agent reports “upgraded and tests pass” without having run them, or after a run it couldn’t finish.
- *Why:* “Summarize what changed” asks for a story, not proof, and nothing says what counts as done.
- *Fix (Step 5):* a **Done when** with commands, a report that quotes each check’s last line, and “a check you couldn’t run is not passed”.

**What’s missing altogether:** a section 0 (project’s own commands, a dirty working tree), a versions table, and dos and don’ts for the classic wrong commands.

### The revised skill

It is about five times as long as the original (924 words against 184), and the whole procedure is still on the first screen.

````markdown
---
name: dependency-upgrade
description: Use when the user asks to upgrade, update or bump one Python package in a uv project ("bump httpx2", "move pydantic-settings to the latest", "upgrade to 3.x"), or when `uv tree --outdated` shows `(latest: ...)` beside a package. Moves one package to a version taken from uv's own output, runs the project's checks, and stops for the user before a major-version jump. Not for adding a new dependency (`uv add`, as in python-project-setup) or upgrading every package at once.
---

# Upgrade one dependency in a uv project

Moves one package to a newer version, proves nothing broke, and reports. **One package, one version from uv's output, every check run and its output quoted.**

## Quick path

Follow these steps in order. Each one points to the section with the detail.

1. Read the project (section 0).
2. Find the current and latest versions (section 1).
3. Ask the user and wait for a yes if it's a major-version jump (section 2).
4. Move the lock to the target version (section 3).
5. Run the checks; on a failure, fix once or undo and stop (section 4).
6. Report with each check's output (section 5).

**Done when:** `uv tree --depth 1` shows the new version, `uv lock --check` exits 0, and the project's tests, `ruff check` and `ty check` pass.

Versions this skill was checked against (22 December 2026):

| Tool | Version | Role |
|---|---|---|
| `uv` | 0.11.32 | Lock, sync and run; `uv tree --outdated` lists newer versions |
| `pytest`, `ruff`, `ty` | The project's own, from `uv.lock` | The checks in section 4, run with `uv run` |

## 0. Read the project first

The project's own rules win over this skill. Read:

- `CLAUDE.md` for the test, lint and type-check commands. If it names none, use the ones in section 4.
- `pyproject.toml`: find the package's line in `[project] dependencies` or `[dependency-groups]`, and copy its specifier exactly (for example `httpx2>=2.18`).
- `git status --porcelain`: if it prints anything, stop and ask the user whether to go on, and wait for a yes. An upgrade on top of uncommitted work can't be told apart from it or undone cleanly.

## 1. Find the current and latest versions

```bash
uv tree --outdated --depth 1
```

Each direct dependency prints as `<name> v<current>`, followed by `(latest: v<newest>)` when a newer one exists. A package in a dependency group shows `(group: <name>)` between them.

- The package shows `(latest: ...)`: the target is that version, unless the user named one.
- It shows no `(latest: ...)`: it is current. Stop and report the line.
- It isn't listed: it isn't a direct dependency. Stop and ask the user which package they meant.

Never pick a version from memory. The target is the one the user named or the one this command printed.

## 2. A major version waits for the user

If the first number changes (2.18.1 to 3.0.0), or for a 0.x package the second number changes (0.11 to 0.12), ask: "<pkg> <current> to <target> is a major version, and its changelog may list breaking changes. Upgrade, or stay on <current>?" Wait for a yes, then go to section 3. On a no, stop and report that <pkg> stays on <current>.

## 3. Move the lock

Use the specifier from section 0:

- A range that allows the target (`>=2.18`, `~=2.18`, or none): run `uv lock --upgrade-package "<pkg>==<target>"`. `pyproject.toml` doesn't change.
- An exact pin (`==2.18.1`) or a range that excludes the target (`<3`): run `uv add "<pkg>>=<target>"`, with `--dev` or `--group <name>` if the package is in a group. This rewrites that one line (for example `uv add "httpx2>=3.0.0"`).

Check:

```bash
uv sync
uv tree --depth 1     # the package shows v<target>
uv lock --check       # exits 0
```

If uv prints "No solution found": stop and report the resolver's message. Don't change any other package's specifier to make it fit.

## 4. Check before you finish

Run the commands from `CLAUDE.md`, or:

```bash
uv run pytest -q
uv run ruff check
uv run ty check
```

- All pass: go to section 5.
- One fails: read the failure and the package's changelog entry for the target version. Make one fix, in the code that calls this package only, and rerun the failing command.
- It still fails: undo with `git restore pyproject.toml uv.lock <files you changed>` then `uv sync`, and stop. Report the command, its last 20 lines and the changelog line you followed.

Never make a check pass by editing or skipping a test, adding `noqa` or `type: ignore`, or loosening the ruff, ty or pytest settings.

## 5. Report

- `<pkg>`: `<old>` to `<new>`, and whether `pyproject.toml` changed.
- Each check command and the last line of its output (for example `42 passed in 3.10s`).
- Each check you couldn't run, and why. A check you couldn't run is not passed.
- Each code change, by file, with the changelog line that required it.

## 6. Dos and don'ts

✅ One package per run.
✅ Take the target version from the user or from `uv tree --outdated`.
✅ Quote each check's output in the report.

❌ Don't run `uv lock --upgrade` without a package name: it moves every package.
❌ Don't use `pip install -U`; a uv project changes through `uv add` and `uv lock`.
❌ Don't edit `uv.lock` by hand.
❌ Don't loosen another package's range to get past the resolver.
❌ Never invent a version, an output line or a changelog entry; write `[unknown: ask the user]`.
````

**What changed, in one line per guideline step:** the description carries the user’s words and a boundary (Step 2); a Quick path and done-check lead (Step 3); every branch matches literal uv output and ends at a stop or a section (Step 4); every step has a check and the report quotes output (Step 5); the version comes from a command, not memory (Steps 6 and 7); the major-version choice, the dirty tree and the resolver failure go to the user (Step 7).

## Sources and versions

Pages opened for this guide, read on 22 December 2026:

- [Skill authoring best practices](https://platform.claude.com/docs/en/agents-and-tools/agent-skills/best-practices), Anthropic: 500-line body, 1,024-character description, third person, references one level deep, degrees of freedom, validate-fix-repeat, testing with Haiku, Sonnet and Opus, evaluations first.
- [Extend Claude with skills](https://code.claude.com/docs/en/skills), Claude Code docs: frontmatter fields, the 1,536-character listing cut, `` !`command` `` injection and its abort-on-failure rule.
- [Automate actions with hooks](https://code.claude.com/docs/en/hooks-guide), Claude Code docs: deterministic control, exit code 2, `stop_hook_active` and the eight-block override.
- [How Many Instructions Can LLMs Follow at Once? (IFScale)](https://arxiv.org/html/2507.11538v1), arXiv 2507.11538: accuracy by instruction count for 20 models, primacy effect, omission errors.
- [Instruction Stacking Collapse](https://arxiv.org/pdf/2608.02639), Anand and Chattaraj, arXiv 2608.02639: compliance at 20 stacked instructions, and the numbered-checklist rewrite that helps weaker models most.
- The weak-agent review of this repo’s skills, *Can a weak coding agent use these skills?* (project files, 21 December 2026), and PRs #17 to #20 that carried out its plans; PRs #25 to #27 carried out the options above.

Repository: `seanreed1111/claude-plugins-for-python-devs`, first written against `main` at `deaf826`; the line links above are rebuilt from the current code. Tool versions named in the guide: Claude Code 2.1.355, uv 0.11.32, bd 1.4.0, pytest 9.2.0, gitleaks 8.30.1, ruff 0.17.7.
