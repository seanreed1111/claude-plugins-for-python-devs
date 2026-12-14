# python-dev-toolkit

A [Claude Code plugin](https://code.claude.com/docs/en/plugins/create.md) of reusable skills for Python projects. Install it once and every project gets the same conventions for tests, Gherkin features, adapters, project setup, async APIs and HTTP calls, CI and error handling, plus a skill and hooks that check AI-written code for the gaps its tests miss, skills for researched technical write-ups and for architecture references of your own code, and standing rules that options in docs always come with a recommendation, that architecture references are deep dives, and that an env var with only two possible values is a boolean named for what `true` means. Each project's own `CLAUDE.md` and skills still decide the details.

This repository is both the plugin and a [marketplace](https://code.claude.com/docs/en/plugins/create-marketplace.md) named `seanreed1111`, so it installs straight from GitHub. The marketplace also carries a second, separate plugin:

| Plugin | What it is |
|---|---|
| `python-dev-toolkit` | This one: skills, the validator agent and hooks, from the repository root |
| [`code-health`](plugins/code-health/README.md) | Local, CodeScene-style code health: an offline MCP server that scores Python files, checks whether a change made code worse, ranks hotspots from git history and finds change coupling, with review and hotspot-triage skills. Install it with `/plugin install code-health@seanreed1111`; it needs `uv`. Its skills hand test gaps to this toolkit's `ai-code-test-gaps` skill and `ai-code-validator` agent. |

For how the parts load, run and hand work to each other, see the [architecture reference](docs/ARCHITECTURE.md).

## Skills

| Skill | Claude uses it when you... |
|---|---|
| `pytest` | write or fix pytest tests: fixtures, in-memory fakes over mocks, naming, markers, parametrize, error paths |
| `gherkin-pytest-bdd` | write `.feature` files and pytest-bdd steps: features vs plain tests, Scenario Outlines, tags as markers, step reuse |
| `protocol-adapter` | add a `typing.Protocol` implementation end to end: Protocol, adapter, fake, tests, composition-root wiring |
| `python-project-setup` | start or align a project: uv, hatchling, hatch versioning, src layout, ruff, ty (every rule an error), pydantic-settings for config and CLI |
| `ci-checks` | add GitHub Actions for ruff, git-secrets, zizmor (workflow security audit) and code-health (did this change make the code worse, warn-only by default) on every PR and push to main, with pinned actions, and set a new repo's Actions security settings |
| `async-http` | build an API or make HTTP calls: async FastAPI with lifespan dependencies, one shared `httpx2.AsyncClient` (Pydantic's continuation of httpx) with timeouts, never `requests`, and async tests with `ASGITransport` and `MockTransport`, with the package versions it was checked against |
| `structlog-errors` | add error codes or logging: code, retryable flag, remediation, trace id, replay command, structlog setup |
| `ai-code-test-gaps` | review or harden code and tests, above all AI-written ones, or start new code: checks 14 gaps a green run hides (weak oracles, mock-only tests, invented APIs, swallowed errors, missing timeouts and idempotency, async, time and money, security, invented packages, edited tests, logic that duplicates an existing helper), reports each with a fix and the missing test, and writes gap tests first for new code |
| `create-investigation` | ask for an investigation, deep-dive or "how to set up X with Y and Z" write-up: researched from current sources, with Mermaid diagrams, tables and cited sources, saved under `investigations/` |
| `architecture-reference` | ask for an architecture reference, ARCHITECTURE.md, blueprint or "how does this code work" deep dive of your own repo: a linked table of contents, clear prose on how and why it works, `filepath::linenum` links generated from a source by a small script (shipped as a template) so they stay right, a CI check that fails when they go stale, and Mermaid diagrams, written for both people and agents and saved under `docs/` unless you say otherwise |
| `postmortem-writing` | ask for a postmortem, incident review or root cause analysis: blameless write-up with timeline, evidence-backed root cause (or "not yet confirmed"), 5 Whys and owned action items, plus a meeting guide; copied from [wshobson/agents](https://github.com/wshobson/agents) (MIT) |

Claude loads a skill by itself when your request matches its description, or you can call one directly as `/python-dev-toolkit:<skill>`, for example `/python-dev-toolkit:pytest`. Templates live next to the skills that use them (`skills/*/templates/`).

## Use code-health in your own CI

[`templates/github-actions/python-checks.yml`](templates/github-actions/python-checks.yml) is a ready-to-copy GitHub Actions workflow for any Python repository, no Claude Code needed: code-health in warn mode (each change's health score, reported in the job summary and on the changed lines), ruff and zizmor. Copy it to `.github/workflows/` in your repo; its comments say what to change. Every action is pinned by SHA, the token is read-only and it uses no `pull_request_target`. The `ci-checks` skill installs the fuller set, with a git-secrets scan, from `skills/ci-checks/templates/checks.yml`.

## Hooks and the validator agent

The plugin also ships a subagent and hooks that put the `ai-code-test-gaps` checks and a standing rule into every session:

| Part | What it does |
|---|---|
| `python-dev-toolkit:ai-code-validator` (agent) | A fresh-context reviewer: give it changed files and the request, and it returns `PASS` or a table of gaps with fixes and missing tests. Read-only. Pinned to `model: sonnet` and `effort: medium`, so a session on a larger model or a higher effort level does not slow it down. A file it reviewed earlier in the session gets a shorter re-check of what changed. Call it yourself with `@agent-python-dev-toolkit:ai-code-validator`, or let the Stop hook ask for it. |
| SessionStart and SubagentStart hooks | Add the standing rules in [`hooks/standing-rules.md`](hooks/standing-rules.md) to the context of every session (on start, resume, `/clear` and after compaction) and every subagent. Today there are three rules: when a doc gives options, including possible code additions, deletions or updates, they're only ones that are architecturally sound and fit the current codebase, and every set ends with a recommendation and its reason; and an architecture reference for code is a deep dive with a linked table of contents, clear prose, `filepath::linenum` links and Mermaid diagrams, saved under `docs/` by default; and an environment variable or setting that can only have two values is a boolean named for what `true` means, with whichever verb reads true (`LAYOUT_IS_HORIZONTAL`, not `LAYOUT=horizontal`; `CACHE_USES_REDIS`; `LOGIN_REQUIRES_MFA`), so only `true` or `false` reaches the app's config. A plugin can't ship a `CLAUDE.md`, and a skill only loads when a request matches it, so a hook is the way to have the rules apply everywhere. They add about 400 words. |
| PostToolUse hook (Edit, Write) | After each `.py` edit, runs `ruff check`, `ruff format --check`, `ty check` and that module's tests with the project's own tools (`.venv` or `PATH`; it never installs anything) and hands failures back to Claude. |
| Stop hook | When Python files edited in the session still differ from `HEAD`, blocks the first stop once and asks Claude to run the validator on them and fix what it finds. It honours `stop_hook_active`, so it can't loop, and it re-asks only when those files change again, as a re-check of what changed. |
| SubagentStart and SubagentStop hooks (validator only) | While the validator is running, the Stop hook does not block (Claude starts it in the background and ends its turn, so a block only cost a turn). The review is recorded when the validator stops. |

The hooks are on in every repo where the plugin is installed. The edit and Stop hooks return at once when no Python file was edited, and the edit checks take under a second on a small module. They need `python3` on `PATH`.

**Turn the edit and Stop hooks off in one repo** (skills, agent and standing rules stay on) with this in the repo's `.claude/settings.json` (everyone) or `.claude/settings.local.json` (just you), or by exporting the variable in your shell:

```json
{ "env": { "PYTHON_DEV_TOOLKIT_HOOKS_IS_ON": "false" } }
```

Set `PYTHON_DEV_TOOLKIT_RULES_IS_ON` to `false` the same way to leave out the standing rules in that repo. Set `PYTHON_DEV_TOOLKIT_MUTMUT_IS_ON` to `true` the same way to have the Stop hook also ask for mutation testing of the changed modules. Set `PYTHON_DEV_TOOLKIT_REVIEW_MIN_LINES` the same way to the number of changed lines (added plus removed, since the last review or `HEAD`) below which the Stop hook does not ask for a review; the default is `5`, and `0` reviews every change. To turn off the whole plugin in a repo instead, see [How projects override the toolkit](#how-projects-override-the-toolkit).

The on/off switches take `true` or `false`; any other value is ignored. The older names still work when the `_IS_ON` name is unset: `PYTHON_DEV_TOOLKIT_HOOKS=off`, `PYTHON_DEV_TOOLKIT_RULES=off` and `PYTHON_DEV_TOOLKIT_MUTMUT=1`.

## Install

In a Claude Code session:

```text
/plugin marketplace add seanreed1111/claude-plugins-for-python-devs
/plugin install python-dev-toolkit@seanreed1111
```

Or from a shell:

```bash
claude plugin marketplace add seanreed1111/claude-plugins-for-python-devs
claude plugin install python-dev-toolkit@seanreed1111
```

That installs at user scope, so it's on in every project on that machine. `seanreed1111` is the marketplace name from `.claude-plugin/marketplace.json`. If the repository is private, the add uses your existing git credentials (`gh auth login` or an SSH key).

### Turn it on for one repository

To have a repository ask for the plugin wherever it's cloned, commit this to its `.claude/settings.json`:

```json
{
  "extraKnownMarketplaces": {
    "seanreed1111": {
      "source": { "source": "github", "repo": "seanreed1111/claude-plugins-for-python-devs" }
    }
  },
  "enabledPlugins": {
    "python-dev-toolkit@seanreed1111": true
  }
}
```

Each clone still installs it once, with `claude plugin install python-dev-toolkit@seanreed1111 --scope project` ([details](https://code.claude.com/docs/en/plugins/install.md#choose-an-install-scope)).

### Cloud sessions

Plugins installed on your computer don't reach cloud sessions on claude.ai/code. Add the marketplace to your claude.ai account at [claude.ai/customize/plugins](https://claude.ai/customize/plugins) instead ([details](https://code.claude.com/docs/en/plugins/install.md)).

## How projects override the toolkit

The skills are written generically: each one starts by reading the project's `pyproject.toml`, `CLAUDE.md` and existing code for names, paths and commands, and says that the project's own rules win. So:

1. **Put project conventions in the project's `CLAUDE.md`**: package name, where Protocols and adapters live, test and check commands, marker names, error code prefixes. The skills read it first.
2. **Put project-only procedures in the project's `.claude/skills/`**, and have them build on these rather than repeat them ("follow `/python-dev-toolkit:protocol-adapter`, plus: ..."). Plugin skills are namespaced, so a project skill with the same short name doesn't clash.
3. **To turn the toolkit off in one repository**, set `"python-dev-toolkit@seanreed1111": false` under `enabledPlugins` in that repository's `.claude/settings.local.json` (just you) or `.claude/settings.json` (everyone).

## Updating

The plugin's version is the commit SHA (the same holds for `code-health`). Neither `plugin.json` nor `marketplace.json` sets `version`, so Claude Code versions the plugin by the commit it installed (for example `2208066eb203` in `claude plugin list`), and every push to `main` is a new version ([how versions work](https://code.claude.com/docs/en/plugins/loading.md#versions-and-updates)). CI fails if either file gains a `version`, because a pinned version would stop updates from reaching anyone.

To get each push automatically, turn on auto-update once per machine: run `/plugin`, open **Marketplaces**, select `seanreed1111` and turn on auto-update. Auto-update is off by default for marketplaces outside Anthropic's, and `marketplace.json` has no field to turn it on ([details](https://code.claude.com/docs/en/plugins/host-marketplace.md#turn-on-auto-update)). With it on, Claude Code checks for a new commit after each session starts. When it shows `Plugin updated`, run `/reload-plugins`, or just start the next session.

To update by hand instead:

```bash
claude plugin update python-dev-toolkit@seanreed1111
```

If you'd rather release on purpose later, add `"version": "1.0.0"` to `.claude-plugin/plugin.json`, drop the CI check below, and change the string on each release.

## Working on the skills

```bash
claude plugin validate .                         # manifests and skill layout
claude --plugin-dir .                             # try your local copy for one session
claude plugin marketplace add ./ && claude plugin install python-dev-toolkit@seanreed1111   # or install from the working tree
```

With the marketplace added from a local path, edits take effect at the next session or `/reload-plugins`, with no version bump.

Writing guidelines for a skill here:

- The `description` says *when* to use the skill; Claude decides from it alone, so lead with the trigger.
- Start with "read the project first" and let the project's `CLAUDE.md` win. Never hard-code a project's package name or paths.
- Keep `SKILL.md` short; put copyable files in `templates/` and reference them with `${CLAUDE_PLUGIN_ROOT}/skills/<skill>/templates/...`.
- Check tool behaviour against the tool's current docs before stating it.

Test a hook change by piping sample hook input into it, for example `echo '{"session_id":"t","stop_hook_active":false}' | python3 hooks/gate.py stop`, and run `python3 -m unittest discover -s tests -v` before pushing: hooks run in every repo that has the plugin.

CI (`.github/workflows/checks.yml`) runs ruff over the templates, the hook script and the codehealth server, git-secrets over the repository, zizmor over the workflows and the ci-checks template, code-health's CI action on the repo's own changes (warn mode), the codehealth server's tests and `ty check`, the tests in `tests/` (hooks, the architecture builder template and the code-health CI action), a check that each plugin's architecture reference is current, and a check that no manifest sets `version`, on every pull request and push to `main`.

`docs/ARCHITECTURE.md` is generated: edit `docs/ARCHITECTURE.src.md` and run `python3 docs/build_architecture.py`. CI fails when a code reference in it no longer resolves or the generated file is stale.

## Layout

```text
.claude-plugin/
  plugin.json          # the plugin manifest
  marketplace.json     # this repo as a marketplace: python-dev-toolkit (source "./") and code-health
skills/
  <skill>/SKILL.md
  <skill>/templates/   # files a skill copies into a project
agents/
  ai-code-validator.md # fresh-context reviewer the Stop hook asks for
hooks/
  hooks.json           # SessionStart, SubagentStart, SubagentStop, PostToolUse (Edit, Write) and Stop hooks
  gate.py              # what they run; standard library only
  standing-rules.md    # the user's standing rules, added to every session and subagent
tests/
  test_gate.py         # hook tests, standard library only
  test_architecture_builder.py  # tests for the architecture-reference skill's builder template
  test_code_health_action.py    # tests for code-health's CI action and the templates' pins
templates/
  github-actions/python-checks.yml  # a workflow anyone can copy: code-health, ruff, zizmor
docs/
  ARCHITECTURE.md      # architecture reference, generated from ARCHITECTURE.src.md by build_architecture.py
plugins/
  code-health/         # the separate code-health plugin and its codehealth MCP server (see its README)
```

## References

- [Plugins reference](https://code.claude.com/docs/en/plugins/manifest-reference.md), [marketplace reference](https://code.claude.com/docs/en/plugins/marketplace-reference.md), [skills](https://code.claude.com/docs/en/skills.md), [install and manage plugins](https://code.claude.com/docs/en/plugins/install.md)
- [uv](https://docs.astral.sh/uv/), [Hatch versioning](https://hatch.pypa.io/latest/version/), [Ruff](https://docs.astral.sh/ruff/), [ty](https://docs.astral.sh/ty/), [ruff-action](https://github.com/astral-sh/ruff-action)
- [FastAPI](https://fastapi.tiangolo.com/), [httpx2](https://pydantic.dev/docs/httpx2/), [AnyIO](https://anyio.readthedocs.io/)
- [Hooks](https://code.claude.com/docs/en/hooks.md), [subagents](https://code.claude.com/docs/en/sub-agents.md), [Hypothesis](https://hypothesis.readthedocs.io/), [mutmut](https://mutmut.readthedocs.io/)
- [pytest](https://docs.pytest.org/), [pytest-bdd](https://pytest-bdd.readthedocs.io/en/stable/), [pydantic-settings](https://docs.pydantic.dev/latest/concepts/pydantic_settings/), [structlog](https://www.structlog.org/), [git-secrets](https://github.com/awslabs/git-secrets), [zizmor](https://docs.zizmor.sh/)
