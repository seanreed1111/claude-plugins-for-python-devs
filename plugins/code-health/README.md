# code-health

A Claude Code plugin that brings three CodeScene ideas to your Python repos, locally and offline: a per-file **health score**, **hotspots** from git history, and a **delta check** that flags when a change makes code worse, plus **change coupling**. It ships the `codehealth` stdio MCP server (in `server/`) and two skills that turn the numbers into reviews and refactoring targets. No account, no hosted service, no code leaves your machine.

This is v0 from the intent doc "Code health MCP server and plugin: intent" (December 2026).

For how it works inside, with diagrams and links into the code, see the [architecture reference](docs/ARCHITECTURE.md). It is one of two plugins in the `seanreed1111` marketplace; the [repository README](../../README.md) covers both.

## Contents

- [Install](#install)
- [What you get](#what-you-get)
  - [Try it on a repo](#try-it-on-a-repo)
- [Run it in CI](#run-it-in-ci)
- [How it scores](#how-it-scores)
- [Configuration](#configuration)
- [Troubleshooting](#troubleshooting)
- [Versions](#versions)
- [Not in v0](#not-in-v0)
- [Working on it](#working-on-it)

## Install

You need [uv](https://docs.astral.sh/uv/) on `PATH` and Python 3.12 or newer (uv fetches one if you have none; on Windows with Smart App Control, install Python from python.org instead, see [Troubleshooting](#troubleshooting)). In a Claude Code session:

```text
/plugin marketplace add seanreed1111/claude-plugins-for-python-devs
/plugin install code-health@seanreed1111
```

Or from a shell:

```bash
claude plugin marketplace add seanreed1111/claude-plugins-for-python-devs
claude plugin install code-health@seanreed1111
```

If you added the marketplace before this plugin existed, run `claude plugin marketplace update seanreed1111` first. The first time the server starts, `uv run` builds its environment inside the installed plugin from the committed `uv.lock` (a few seconds, needs the network once); after that it starts offline. Run `/mcp` to see `plugin:code-health:codehealth` connected.

It installs at user scope, so it works in every repo. Like `python-dev-toolkit`, it pins no version: each install tracks the latest commit on `main`, and `claude plugin update code-health@seanreed1111` (or the marketplace's auto-update) picks up new pushes. It is separate from `python-dev-toolkit` and works without it, but the skills hand test gaps to `python-dev-toolkit`'s `ai-code-test-gaps` skill and `ai-code-validator` agent when that plugin is installed, so install both.

## What you get

| Part | Name in Claude Code | What it does |
|---|---|---|
| MCP tool | `code_health_review` | Score (1 to 10, green/yellow/red) and smells per file: function, line, metric, value, threshold |
| MCP tool | `delta_review` | Changed files scored at the base and the target; smells added, made worse and fixed; functions that got worse; blocks that copy code found elsewhere; verdict `pass`, `warn` or `fail` |
| MCP tool | `list_hotspots` | Files ranked by change frequency x (10 - health), with commits, churn and trend over the window |
| MCP tool | `change_coupling` | File pairs that change together, and source files that changed without their tests |
| Skill | `/code-health:code-health-review` | Runs the delta before a commit or PR and explains each decline with a fix |
| Skill | `/code-health:hotspot-triage` | Top three refactoring targets with the reason and payoff |
| Command | `/code-health:health [staged \| <base-ref>]` | Shortcut for the review skill |
| Command | `/code-health:hotspots [glob \| since]` | Shortcut for triage |
| CI action | `plugins/code-health/action` | The delta check on every pull request and push, in warn or fail mode ([Run it in CI](#run-it-in-ci)) |

The tools only read. Their full names are `mcp__plugin_code-health_codehealth__<tool>`; to stop the permission prompts, add `"mcp__plugin_code-health_codehealth__*"` to `permissions.allow` in your settings. The two skills already pre-approve the tools they call.

### Try it on a repo

Open Claude Code in a clone, for example `seanreed1111/credit-risk-simulator`, and ask:

- "Where is my debt?" or `/code-health:hotspots`
- Make a change, then "is this change OK?" or `/code-health:health`
- "Which files usually change with this one?" while a file is open

The same analyses run in a terminal without Claude, straight from the plugin folder or a checkout:

```bash
uvx --from "git+https://github.com/seanreed1111/claude-plugins-for-python-devs#subdirectory=plugins/code-health/server" codehealth --help
codehealth review                      # every included file, worst first
codehealth review src/pkg --detail     # one folder, every smell
codehealth delta                       # this branch + uncommitted edits vs merge-base with main
codehealth delta --staged --gate-is-fail true  # before a commit; exits 1 on a failed file
codehealth hotspots --since "6 months ago"
codehealth coupling --path src/pkg/core.py
codehealth --repo ../other-repo review --format json
```

## Run it in CI

The same delta check runs in GitHub Actions through the composite action in [`action/`](action/action.yml), for repos and sessions where the plugin isn't installed. It scores the Python files each pull request or push changed, before and after, writes a table to the job summary and puts each new or worse smell, and each copied block, on the changed line as an annotation:

```yaml
  code-health:
    runs-on: ubuntu-latest
    env:
      CODEHEALTH_GATE_IS_FAIL: "false" # "true": fail the job when a file's health drops
    steps:
      - uses: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1 # v7.0.1
        with:
          fetch-depth: 0 # the delta compares with an earlier commit
          persist-credentials: false
      - name: code-health delta
        uses: seanreed1111/claude-plugins-for-python-devs/plugins/code-health/action@5ea14b244230a7e666479d549eaa1e4d76030d7d
```

- **What it compares:** a pull request with its base branch as merged, a push with the commit it replaced; otherwise the merge-base with `main`.
- **Warn or fail:** the gate is the [configuration](#configuration) setting `gate_is_fail`, so `CODEHEALTH_GATE_IS_FAIL` in the job, then `[tool.codehealth]`, then warn. Warn mode never fails the job. Fail mode fails it on a `fail` verdict. An error in codehealth itself always fails it.
- **Pinned by SHA:** the action runs the server in `server/` from its own commit, so one SHA pins both, and a later push here can't change another repo's CI. That is the opposite of the plugin itself, which tracks the latest commit; update the pin on purpose.

For a whole workflow to copy, with ruff and zizmor beside this job and comments on what to change, take [`templates/github-actions/python-checks.yml`](../../templates/github-actions/python-checks.yml). The `ci-checks` skill in `python-dev-toolkit` adds this job to every repo it sets up, in warn mode, and says how to switch it to fail mode and update the pin. This repository runs the action on its own changes from the commit under test (`uses: $/plugins/code-health/action` in `.github/workflows/checks.yml`).

## How it scores

Each function is parsed with Python's `ast`. The file score starts at 10 and loses a fixed penalty per smell, 1.5x when the smell is red (value at 1.5x its threshold or more), floored at 1. Green is 9 to 10, yellow 4 to 8.9, red below 4. The thresholds are the intent doc's defaults, not CodeScene's, and the scores make no claim to match CodeScene's.

| Smell | Measured as | Default threshold | Penalty |
|---|---|---|---|
| Complex method | Cyclomatic complexity | over 9 | 1.0 |
| Deep nesting | Max depth of if/for/while/with/try/match (an `elif` doesn't nest) | 4 or more | 1.0 |
| Bumpy road | Separate top-level blocks in one function reaching depth 2 | 2 or more | 0.75 |
| Complex conditional | `and`/`or` operators in one condition | 3 or more | 0.5 |
| Large method | Lines in one function | over 70 | 0.75 |
| Many arguments | Parameters, excluding `self`/`cls` | over 5 | 0.5 |
| Brain method | Complex, deeply nested and large at once (replaces those three) | all three | 2.0 |
| Large module | Lines in the file | over 600 | 1.0 |
| Large assertion block | Consecutive asserts in one test function | over 8 | 0.5 |

**Delta verdicts**, per file and overall: `fail` when the score drops, a new red smell appears or the file stops parsing; `warn` when an existing smell gets worse without changing the score, a new file has smells, or the change adds a block that copies code found elsewhere; `pass` otherwise. Penalties are steps rather than a slope precisely so "a bit worse" warns and "crossed a line" fails.

**Duplicate blocks**: the delta also warns when a change adds 6 or more statements in a row (`duplicate_statements`) that match code elsewhere in the repo, after renaming variables, and names the other copy so you can call it instead. Imports, docstrings, runs of plain fields or constants, and test files don't count. Moving code or keeping an existing copy is not reported, only new copies. It never changes a score. The first delta in a repo reads every file once to collect the windows; after that they come from the cache.

**Hotspots**: one `git log --numstat -M` pass over the window; renames are followed; commits touching more than 30 analysed Python files are skipped as bulk changes. `rank = commits / max commits x (10 - health)`. Trend compares today's health with the last commit before the window.

**Change coupling**: shared commits divided by the mean commit count of the two files, shown at 5 or more shared commits and 30 percent. A source file `x.py` (or `_x.py`) is matched to `test_x.py` or `x_test.py`, preferring the test folder that shares most of its path.

## Configuration

Everything has a default; a repo with no config works. Put overrides in the analysed repo's `pyproject.toml`, or set `CODEHEALTH_*` environment variables (for example `CODEHEALTH_GATE_IS_FAIL=true`, `CODEHEALTH_THRESHOLDS__NESTING=5`), which win over the file:

```toml
[tool.codehealth]
include = ["src/**/*.py", "tests/**/*.py"]   # default: every .py file
exclude = ["**/migrations/**"]               # replaces the default list (.venv, venv, build, dist, migrations, ...)
hotspot_window = "12 months ago"             # any git --since value
gate_is_fail = false                         # true: codehealth delta exits 1 on a failed file
bulk_commit_files = 30
coupling_min_shared = 5
coupling_min_percent = 30
base_branches = ["main", "master", "origin/main", "origin/master"]
cache = true

[tool.codehealth.thresholds]
cyclomatic = 9
nesting = 4
bumps = 2
bool_ops = 3
function_lines = 70
arguments = 5
module_lines = 600
asserts = 8
duplicate_statements = 6   # 0 turns the duplicate check off
```

The older `gate = "warn"` or `"fail"` (`CODEHEALTH_GATE`, `delta --gate`) is still read when `gate_is_fail` is not set anywhere.

An unknown key fails with error `CH003`, so typos don't pass silently. A `since` or `hotspot_window` git can't read fails with `CH004`.

**Cache**: one SQLite file per repo under `~/.cache/codehealth/<repo id>/`, keyed by git blob id plus the analyzer version and thresholds, so identical content is never analysed twice, across branches, history and uncommitted files. Nothing is written into the repo. Delete the folder to reset it; set `cache = false` to turn it off, or `cache_dir` (`CODEHEALTH_CACHE_DIR`) to keep it somewhere else.

## Troubleshooting

### `/mcp` shows `codehealth` as "Failed to connect: CONNECTION_CLOSED" on Windows

Check first: run the server by hand (Git Bash) and read the error.

```bash
uv run --frozen --project ~/.claude/plugins/cache/seanreed1111/code-health/<version>/server codehealth mcp < /dev/null
```

If it ends with `Failed to query Python interpreter at ...\server\.venv\Scripts\python.exe` and `An Application Control policy has blocked this file. (os error 4551)`, Windows Smart App Control is blocking the venv's `python.exe`. The cause is uv's own downloaded Pythons (python-build-standalone, unsigned): venvs built on them get a launcher that Smart App Control blocks. Reinstalling or updating the plugin does not help. A venv built on a python.org install of Python works, because its launcher is signed.

Fix, once per machine:

1. Install Python 3.12 or newer from python.org (the Python install manager is fine). Check that `uv python list --only-installed` shows it with a path that is not under `...\uv\python\`.
2. Tell uv to use only installed Pythons. Create `%APPDATA%\uv\uv.toml` (`C:\Users\<you>\AppData\Roaming\uv\uv.toml`) containing:

   ```toml
   python-preference = "only-system"
   ```

   This is global: uv no longer downloads Pythons for any project, and every new venv uses the python.org install. A per-plugin `--python` flag in `.mcp.json` is the narrower choice, but a plugin update overwrites it, so the user-level setting is the one that lasts. Do not set a user-level `UV_PYTHON` instead; it forces one interpreter on every uv project.
3. Delete the blocked venv so uv rebuilds it: remove `~/.claude/plugins/cache/seanreed1111/code-health/<version>/server/.venv`. uv cannot repair it, because it cannot start the interpreter inside it.
4. Run `claude mcp list`: `plugin:code-health:codehealth` should show Connected. Restart Claude Code; a session that started while the server was failing does not load its tools until then.

Do not turn off Smart App Control: Windows only lets you turn it off permanently.

## Versions

Checked December 2026. The server's dependencies are pinned in `server/uv.lock`.

| Package | Version | Role |
|---|---|---|
| Python | 3.12+ (tested on 3.12.3) | Runtime |
| uv | 0.11.32 | Runs the server from the plugin folder; project management |
| hatchling | 1.33.0 | Build backend |
| mcp | 2.3.0 | Official MCP Python SDK (`MCPServer`, stdio) |
| pydantic | 2.14.4 | Result models and tool schemas |
| pydantic-settings | 2.16.4 | Config from env and `[tool.codehealth]`; the CLI |
| structlog | 26.1.0 | Logs, to stderr only |
| anyio | 4.16.0 | Runs git and parsing off the event loop |
| pytest | 9.2.0 | Tests |
| pytest-bdd | 9.0.1 | The delta feature (`tests/features/delta.feature`) |
| ruff | 0.17.7 | Lint and format |
| ty | 1.4.0 | Type checking, every rule an error |
| git | 2.43.0 (any recent git) | History, called as a subprocess |
| Claude Code | 2.1.346 | `claude plugin validate` |

## Not in v0

From the intent doc's later phases: a pre-commit hook, `function_xray`, `health_trend`, goals, the `refactor-hotspot`, `coupling-check` and `health-gate-setup` skills, and the opt-in PostToolUse edit hook. Also not yet: a history cache (git log is re-read each call; it was well under a second on a 1,500-commit repo), cohesion smells, duplication as a scored smell (copied blocks only warn in the delta today), and other languages. The GitHub Actions action and job summary, once on this list, now ship in [`action/`](action/action.yml).

## Working on it

```bash
cd plugins/code-health/server
uv sync
uv run pytest -q          # 118 tests: analyzer, git adapter, analyses, MCP server in memory, CLI, BDD feature, regressions
uv run ruff check . && uv run ruff format --check .
uv run ty check
uv run codehealth --repo /path/to/repo review
claude plugin validate ..   # from server/, validates the plugin
claude --plugin-dir ..      # try this working copy for one session
python ../docs/build_architecture.py   # rebuild docs/ARCHITECTURE.md after moving code (CI checks it)
```

The [architecture reference](docs/ARCHITECTURE.md) walks through every module, with `path::line` links and diagrams.

Layout:

```text
plugins/code-health/
  .claude-plugin/plugin.json
  .mcp.json                     # uv run --project ${CLAUDE_PLUGIN_ROOT}/server codehealth mcp
  skills/code-health-review/SKILL.md
  skills/hotspot-triage/SKILL.md
  commands/health.md, hotspots.md
  action/action.yml, report.py  # the CI action: delta on each push and PR, job summary, annotations
  docs/ARCHITECTURE.md          # architecture reference (generated from ARCHITECTURE.src.md)
  server/                       # the codehealth uv project
    src/codehealth/
      analyzer.py   # ast metrics, smells, score (LanguageAnalyzer)
      git.py        # git subprocess adapter (HistorySource)
      cache.py      # SQLite by blob id (Cache)
      protocols.py  # the three seams
      analysis.py   # review, delta, hotspots, coupling
      config.py     # pydantic-settings: env + [tool.codehealth]
      server.py     # MCPServer, four read-only tools
      cli.py        # pydantic-settings CLI
      app.py        # composition root
    tests/
```

`.mcp.json` uses `uv run --project`, not `--directory`: `--project` leaves the working directory alone, so the server sees the repo Claude Code opened. The server picks the repo from, in order, the tool's `repo` argument, `codehealth mcp --repo`, `CLAUDE_PROJECT_DIR`, then its working directory.
