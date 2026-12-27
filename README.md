# Claude Code plugins for Python developers

This repository is a [Claude Code plugin marketplace](https://code.claude.com/docs/en/plugins/create-marketplace.md) named `seanreed1111` with three plugins: two for Python work and one for writing a developer blog. Install any of them straight from GitHub.

**Blog post:** [A Claude Code plugin that checks the Python it writes](https://seanreed1111.github.io/blog/python-dev-toolkit/) explains what python-dev-toolkit does, why I built it and how to use it.

| Plugin | What it gives you | Install | Needs |
|---|---|---|---|
| [`python-dev-toolkit`](#python-dev-toolkit) | 17 skills for tests, Gherkin, adapters, project setup, async APIs and HTTP, CI, errors, AI-code review, investigations, architecture analysis, references and diagrams, postmortems, Beads setup and plain-prose editing; a validator agent; hooks that lint, type-check and test each Python edit, stop a `git commit` that holds a secret (gitleaks), and ask for a review before Claude stops; standing rules added to every session; and no permission prompts for the Claude Docs and claude.ai artifacts tools ([security policy](SECURITY.md)), plus a command, and a "Yes, for this session" answer at the permission prompt, to allow any MCP server or tool for one session, and a command that checks a downloaded skill before you install it | `/plugin install python-dev-toolkit@seanreed1111` | `python3` on `PATH` for the hooks |
| [`code-health`](#code-health) | Local, CodeScene-style code health: an offline MCP server that scores Python files, checks whether a change made code worse, ranks hotspots from git history and finds change coupling, with review and hotspot-triage skills, two commands and a GitHub Actions action | `/plugin install code-health@seanreed1111` | [`uv`](https://docs.astral.sh/uv/) and Python 3.12+ |
| [`dev-blog`](#dev-blog) | Write and check software blog posts and project pages for an Astro site: a writing skill that opens each project post with a plain-language brief a hiring manager can follow and drafts the rest from repo evidence, a plain-prose editing skill, a read-only reader subagent, and a hook that checks each post on save | `/plugin install dev-blog@seanreed1111` | `python3` 3.11+ on `PATH` for the hook |

The two Python plugins work on their own and together: code-health's skills hand test gaps to the toolkit's `ai-code-test-gaps` skill and `ai-code-validator` agent when both are installed.

## Contents

- [Install](#install)
  - [Turn it on for one repository](#turn-it-on-for-one-repository)
  - [Cloud sessions](#cloud-sessions)
- [Updating](#updating)
- [python-dev-toolkit](#python-dev-toolkit)
  - [Skills](#skills)
  - [Hooks and the validator agent](#hooks-and-the-validator-agent)
  - [Approved MCP tools and session-only allows](#approved-mcp-tools-and-session-only-allows)
  - [Settings](#settings)
  - [How projects override the toolkit](#how-projects-override-the-toolkit)
  - [Package versions the skills cite](#package-versions-the-skills-cite)
- [code-health](#code-health)
- [dev-blog](#dev-blog)
- [Use code-health in your own CI](#use-code-health-in-your-own-ci)
- [Working on the skills](#working-on-the-skills)
  - [CI checks](#ci-checks)
- [Layout](#layout)
- [Architecture references](#architecture-references)
- [References](#references)
- [License](#license)

## Install

In a Claude Code session, add the marketplace once, then install the plugins you want:

```text
/plugin marketplace add seanreed1111/claude-plugins-for-python-devs
/plugin install python-dev-toolkit@seanreed1111
/plugin install code-health@seanreed1111
/plugin install dev-blog@seanreed1111
```

Or from a shell:

```bash
claude plugin marketplace add seanreed1111/claude-plugins-for-python-devs
claude plugin install python-dev-toolkit@seanreed1111
claude plugin install code-health@seanreed1111
claude plugin install dev-blog@seanreed1111
```

That installs at user scope, so each plugin is on in every project on that machine. `seanreed1111` is the marketplace name from `.claude-plugin/marketplace.json`. If the repository is private, the add uses your existing git credentials (`gh auth login` or an SSH key). If you added the marketplace before a plugin existed, run `claude plugin marketplace update seanreed1111` first.

code-health builds its server's environment from the committed `uv.lock` the first time it starts (a few seconds, needs the network once). Run `/mcp` to see `plugin:code-health:codehealth` connected; its [README](plugins/code-health/README.md#install) has the details and a Windows fix.

### Turn it on for one repository

To have a repository ask for the plugins wherever it's cloned, commit this to its `.claude/settings.json` (drop the line for a plugin you don't want):

```json
{
  "extraKnownMarketplaces": {
    "seanreed1111": {
      "source": { "source": "github", "repo": "seanreed1111/claude-plugins-for-python-devs" }
    }
  },
  "enabledPlugins": {
    "python-dev-toolkit@seanreed1111": true,
    "code-health@seanreed1111": true,
    "dev-blog@seanreed1111": true
  }
}
```

Each clone still installs them once, for example with `claude plugin install python-dev-toolkit@seanreed1111 --scope project` ([details](https://code.claude.com/docs/en/plugins/install.md#choose-an-install-scope)).

### Cloud sessions

Plugins installed on your computer don't reach cloud sessions on claude.ai/code, and cloud sessions don't install from a repository's `extraKnownMarketplaces`. Add the marketplace to your claude.ai account at [claude.ai/customize/plugins](https://claude.ai/customize/plugins) instead ([details](https://code.claude.com/docs/en/plugins/install.md)).

## Updating

No plugin here pins a version. No `plugin.json` and no entry in `marketplace.json` sets `version`, so Claude Code versions each plugin by the commit it installed (for example `2208066eb203` in `claude plugin list`), and every push to `main` is a new version ([how versions work](https://code.claude.com/docs/en/plugins/loading.md#versions-and-updates)). CI fails if any manifest gains a `version`, because a pinned version would stop updates from reaching anyone.

To get each push automatically, turn on auto-update once per machine: run `/plugin`, open **Marketplaces**, select `seanreed1111` and turn on auto-update. Auto-update is off by default for marketplaces outside Anthropic's, and `marketplace.json` has no field to turn it on ([details](https://code.claude.com/docs/en/plugins/host-marketplace.md#turn-on-auto-update)). With it on, Claude Code checks for a new commit after each session starts. When it shows `Plugin updated`, run `/reload-plugins`, or just start the next session.

To update by hand instead:

```bash
claude plugin update python-dev-toolkit@seanreed1111
claude plugin update code-health@seanreed1111
claude plugin update dev-blog@seanreed1111
```

If you'd rather release on purpose later, add `"version": "1.0.0"` to the plugin's `plugin.json`, drop the `version-follows-commit` CI job, and change the string on each release.

code-health's GitHub Actions action is the one exception: other repositories pin it to a commit SHA, so a push here never changes their CI (see [Use code-health in your own CI](#use-code-health-in-your-own-ci)).

## python-dev-toolkit

A plugin of reusable skills for Python projects, from the repository root. Install it once and every project gets the same conventions for tests, Gherkin features, adapters, project setup, async APIs and HTTP calls, CI and error handling, Beads issue tracking, plus a skill and hooks that check AI-written code for the gaps its tests miss, skills for researched technical write-ups, architecture references and postmortems, and standing rules that apply in every session. Each project's own `CLAUDE.md` and skills still decide the details.

### Skills

| Skill | Claude uses it when you... |
|---|---|
| `pytest` | write or fix pytest tests: fixtures, in-memory fakes over mocks, naming, markers, parametrize, error paths; it ends with a router: which behaviour needs no feature file, and when a feature is worth pytest-bdd instead of plain pytest |
| `gherkin-feature-files` | write and review `.feature` files: scenarios vs unit tests, a coverage table from the requirements, the axes that find missing scenarios, approval before tests |
| `features-with-plain-pytest` | bind approved features to tests (the default, with no BDD library): one test per scenario named from its title, every step as a comment, Background as a fixture, outlines as parametrize, proving each new test fails first |
| `features-with-pytest-bdd` | bind approved features with pytest-bdd, when non-developers edit and run the scenarios or the feature must not drift from its tests, and you agree: wiring, step definitions and reuse, tags as markers, proving each new scenario fails first |
| `protocol-adapter` | add a `typing.Protocol` implementation end to end: Protocol, adapter, fake, tests, composition-root wiring |
| `python-project-setup` | start or align a project: uv, hatchling, hatch versioning, src layout, ruff, ty (every rule an error), pydantic-settings for config and CLI |
| `beads-setup` | need the `bd` issue tracker: checks that it's installed, installs it for your OS if it isn't (PowerShell installer on Windows, Homebrew or Beads' install script on macOS and Linux), then asks before `bd init --non-interactive --skip-agents` in a repo without `.beads/` |
| `ci-checks` | add GitHub Actions for ruff, gitleaks (secrets in files and history, with fake test secrets marked `FAKEFAKEFAKE` let through), zizmor (workflow security audit) and code-health (did this change make the code worse, warn-only by default) on every PR and push to main, with pinned actions, and set a new repo's Actions security settings |
| `async-http` | build an API or make HTTP calls: async FastAPI with lifespan dependencies, one shared `httpx2.AsyncClient` (Pydantic's continuation of httpx) with timeouts, never `requests`, and async tests with `ASGITransport` and `MockTransport`, with the package versions it was checked against |
| `structlog-errors` | add error codes or logging: code, retryable flag, remediation, trace id, replay command, structlog setup |
| `ai-code-test-gaps` | review or harden code and tests, above all AI-written ones, or start new code: checks 14 gaps a green run hides (weak oracles, mock-only tests, invented APIs, swallowed errors, missing timeouts and idempotency, async, time and money, security, invented packages, edited tests, logic that duplicates an existing helper), reports each with a fix and the missing test, and writes gap tests first for new code |
| `create-investigation` | ask for an investigation, deep-dive or "how to set up X with Y and Z" write-up: researched from current sources, with Mermaid diagrams, tables and cited sources, saved under `investigations/` |
| `architecture-reference` | ask for an architecture reference, ARCHITECTURE.md, blueprint or "how does this code work" deep dive of your own repo: a linked table of contents, clear prose on how and why it works, `filepath::linenum` links generated from a source by a small script (shipped as a template) so they stay right, a CI check that fails when they go stale, and Mermaid diagrams, written for both people and agents and saved under `docs/` unless you say otherwise |
| `architecture-analysis` | ask how a system is structured, what its parts or boundaries are, or are about to draw an architecture diagram or write an architecture reference, investigation or design plan: works out the reader's questions, the parts, the boundaries by kind (code, run time, deployment, trust), the key flows and what shapes the design, each fact backed by a `path::line` or a source link, and ends with a plan of one diagram per question |
| `architecture-diagrams` | draw, fix or review an architecture or other Mermaid diagram: starts from that analysis, plans the set top down (context, containers, components, one sequence diagram per key flow), draws from tested recipes with labelled boundaries and arrows, at most 15 nodes and `flowchart TB`, and checks each one renders large enough to read on GitHub |
| `postmortem-writing` | ask for a postmortem, incident review or root cause analysis: blameless write-up with timeline, evidence-backed root cause (or "not yet confirmed"), 5 Whys and owned action items, plus a meeting guide; copied from [wshobson/agents](https://github.com/wshobson/agents) (MIT) |
| `unslop` | ask to unslop, tighten or humanize prose, and on its own before Claude hands over text others will read (README, docs, PR description, commit message, UI copy): removes generic, padded, AI-sounding patterns while every number, name, link, quote and code block stays unchanged; skips code, quotes, legal and medical wording and text that is already plain; reports flags or changes with a number-preservation check. Built from the public [theclaymethod/unslop](https://github.com/theclaymethod/unslop), pstack and wcz-layout skills |

Claude loads a skill by itself when your request matches its description, or you can call one directly as `/python-dev-toolkit:<skill>`, for example `/python-dev-toolkit:pytest`. Templates live next to the skills that use them (`skills/*/templates/`).

### Hooks and the validator agent

The plugin also ships a subagent and hooks that put the `ai-code-test-gaps` checks and the standing rules into every session:

| Part | What it does |
|---|---|
| `python-dev-toolkit:ai-code-validator` (agent) | A fresh-context reviewer: give it changed files and the request, and it returns `PASS` or a table of gaps with fixes and missing tests. Read-only. Pinned to `model: sonnet` and `effort: medium`, so a session on a larger model or a higher effort level does not slow it down. A file it reviewed earlier in the session gets a shorter re-check of what changed. Call it yourself with `@agent-python-dev-toolkit:ai-code-validator`, or let the Stop hook ask for it. |
| SessionStart and SubagentStart hooks | Add the standing rules in [`hooks/standing-rules.md`](hooks/standing-rules.md) to the context of every session (on start, resume, `/clear` and after compaction) and every subagent. Today there are nine rules: when a doc gives options, including possible code additions, deletions or updates, they're only ones that are architecturally sound and fit the current codebase, and every set ends with a recommendation and its reason; and an architecture reference for code is a deep dive with a linked table of contents, clear prose, `filepath::linenum` links and Mermaid diagrams drawn after an analysis with `architecture-analysis` and to `architecture-diagrams`' checklist, saved under `docs/` by default; and an environment variable or setting that can only have two values is a boolean named for what `true` means, with whichever verb reads true (`LAYOUT_IS_HORIZONTAL`, not `LAYOUT=horizontal`; `CACHE_USES_REDIS`; `LOGIN_REQUIRES_MFA`), so only `true` or `false` reaches the app's config; and a README is written for hiring managers first and developers second, in a fixed order that makes the project's purpose and problem clear on the first screen; and a tutorial is a deep dive in simple language, built on one running example that grows one step at a time with an updated diagram after each step, drawn to `architecture-diagrams`' checklist; and planned work is tracked in beads (`bd`), installing `bd` first if it's missing and asking before `bd init` is run; and every document's file name and title say plainly what it is, never a generic name like `doc.md`, `notes`, `Untitled` or `v2`; and any fake password, secret or API key in a test contains `FAKEFAKEFAKE`, so gitleaks lets it through; and all configuration in Python code you build comes from one pydantic-settings `Settings` object built once at startup, with no `os.environ`, `os.getenv` or `load_dotenv` anywhere else (the plugin's own stdlib hook scripts are exempt). A plugin can't ship a `CLAUDE.md`, and a skill only loads when a request matches it, so a hook is the way to have the rules apply everywhere. They add about 1,270 words. |
| PostToolUse hook (Edit, Write) | After each `.py` edit, runs `ruff check`, `ruff format --check`, `ty check` and that module's tests with the project's own tools (`.venv` or `PATH`; it never installs anything) and hands failures back to Claude. After each `.sh`, `.bash`, `.ps1`, `.psm1` or `.psd1` edit, runs the dangerous-code scan in [`hooks/script_scan.py`](hooks/script_scan.py): a high or critical finding (such as a download piped into a shell, a recursive delete of `/`, or a reverse shell) goes back to Claude to change or explain, a medium one is a note. ShellCheck or PSScriptAnalyzer warnings are added when the tool is installed. See [SECURITY.md](SECURITY.md#dangerous-code-scan-for-scripts). After each `.md`, `.mdx` or `.mmd` edit that holds a Mermaid diagram, runs the readability check in [`hooks/diagram_check.py`](hooks/diagram_check.py) (missing titles, over 15 nodes, unlabelled or two-way arrows, unnamed boundaries, wide layouts; with the `mermaid` CLI on `PATH`, also diagrams that don't render or whose text would be too small on GitHub) and hands findings back as a note. It never blocks an edit. |
| Stop hook | When Python files edited in the session still differ from `HEAD`, blocks the first stop once and asks Claude to run the validator on them and fix what it finds. It honours `stop_hook_active`, so it can't loop, and it re-asks only when those files change again, as a re-check of what changed. |
| SubagentStart and SubagentStop hooks (validator only) | While the validator is running, the Stop hook does not block (Claude starts it in the background and ends its turn, so a block only cost a turn). The review is recorded when the validator stops. |
| PreToolUse hook (`Bash`, `git commit`) | Before Claude runs `git commit`, scans the staged changes, the unstaged tracked changes and (when the command also runs `git add`) new files with your [gitleaks](https://github.com/gitleaks/gitleaks), using the repo's `.gitleaks.toml` or the plugin's. A finding stops the commit and names the file, line and rule, never the value. A value containing `FAKEFAKEFAKE` is a test fake and passes. With no gitleaks installed you're asked whether to commit unchecked. It stays on when `PYTHON_DEV_TOOLKIT_HOOKS_IS_ON=false`. |
| PreToolUse hook (`Bash`, `PowerShell`, `Edit`, `Write`) | Before Claude runs a command, scans the command and any script it runs (`bash x.sh`, `./x.sh`, `source x`, `pwsh -File x.ps1`, `& x.ps1`) with the same rules as the edit scan: a critical finding stops the command, a high one asks you, a medium one is a note for Claude, and nothing flagged changes nothing. An `allow[...]` comment in a script doesn't count here, since whoever wrote the script wrote the comment. It never allows anything, so your own permission rules still decide the rest. A flagged script can run for the rest of the session with `/python-dev-toolkit:allow-for-session script <path>`, until the file changes; a command typed out in full is always checked. Claude can't write that record itself: a command that could write the allow files (a redirect into one, `cp`, `tee`, `sed -i`, `Set-Content`, an interpreter such as `python3`), or an `Edit` or `Write` inside the plugin's state folder, is stopped (`SCAN004`). Reading them or searching for their names is not. It follows `PYTHON_DEV_TOOLKIT_SKIPS_SCRIPT_SCAN`, not `PYTHON_DEV_TOOLKIT_HOOKS_IS_ON`. See [SECURITY.md](SECURITY.md#before-a-command-runs). |
| PreToolUse hook (MCP tools and `Artifact`) | Lets a call to an approved MCP tool, or one you allowed for this session, run without a permission prompt. See [Approved MCP tools and session-only allows](#approved-mcp-tools-and-session-only-allows). |
| UserPromptExpansion hook (`/python-dev-toolkit:allow-for-session`) | Records, lists or clears the MCP servers and tools you allowed for the rest of this session, and with `script <path>`, a script the script scan flagged (by its SHA-256). |
| PreToolUse and PreSkillShellCommand hooks, off by default (`PYTHON_DEV_TOOLKIT_ASKS_BEFORE_SKILL_CODE`) | Ask before Claude runs code from an installed skill or plugin folder you haven't approved as it is now, and block such a command, or a flagged one, when a skill runs it while loading (Claude Code 2.1.332 or later). The common commands that read and edit skills don't ask. See [SECURITY.md](SECURITY.md#ask-before-an-installed-skills-code-runs). |
| UserPromptExpansion hook (`/python-dev-toolkit:approve-skill`) | Approves an installed skill or plugin folder until its files change, or lists or removes approvals. Only you can run it, and it does something only with the switch above on. |
| Mod ([`hooks/register.mjs`](hooks/register.mjs), `tool.check`) | When Claude Code would ask you about an MCP tool or `Artifact`, asks in its place with **Yes**, **Yes, for this session** and **No**. Needs Claude Code v2.1.287 or later; elsewhere you get Claude Code's own prompt. |

**Before you install a skill someone else wrote**, download it to a folder and run `/python-dev-toolkit:vet-skill <folder>`. It lists every file and flags hidden characters, permissions and hooks the skill gives itself, dangerous commands inside its Markdown, orders to run something on install, bundled packages, and code it can't judge, lists the scripts the skill's text names so you know what to read first, and runs nothing in the folder. It also gives a fingerprint, so you can confirm that the copy you install is the one you checked. Nothing found is not proof that a skill is safe: [SECURITY.md](SECURITY.md#check-a-skill-before-you-install-it) says what it can and can't see. For the code it can't judge, you can also have Claude Code [ask before an installed skill's code runs](SECURITY.md#ask-before-an-installed-skills-code-runs).

The hooks are on in every repo where the plugin is installed. The edit and Stop hooks return at once when no Python file, script or Markdown file with a Mermaid diagram was edited, and the edit checks take under a second on a small module. They need `python3` on `PATH`. Only edits made with the Edit and Write tools are tracked; files changed by shell commands or notebook edits are not checked or reviewed.

### Approved MCP tools and session-only allows

[SECURITY.md](SECURITY.md) is the policy. In short:

- **Approved, no prompt:** Claude Docs (`mcp__claude_ai_Claude_Docs__*` in the terminal and IDEs, `mcp__Claude_Docs__*` in cloud sessions), claude.ai artifacts (the built-in `Artifact` tool, and `mcp__claude-artifacts__*` where artifacts come as an MCP server) and this repo's own read-only `code-health` server. Their delete tools still ask. The list is [`hooks/approved-mcp-servers.json`](hooks/approved-mcp-servers.json).
- **Allowed for this session only:** type `/python-dev-toolkit:allow-for-session <server or tool>`, for example `/python-dev-toolkit:allow-for-session claude.ai Linear`, and that server's tools stop asking until the session ends. `list` shows what's allowed and `clear` ends it now. Only you can run it; Claude can't, and built-in tools such as `Bash` can't be allowed this way. `/python-dev-toolkit:allow-for-session script <path>` lets one script that the script scan flagged run for the rest of the session, until the file changes.
- **Or answer at the prompt:** when Claude Code would ask about an MCP tool or `Artifact`, the plugin's mod asks instead, with a third answer, **Yes, for this session**, that stops the prompts for that one tool until the session ends. Your own `ask` rules, your organization's connector settings, auto and plan mode, and the delete tools keep Claude Code's normal prompt.
- **Your rules still win:** a `deny` or `ask` rule in your settings beats the hook's approval, and `PYTHON_DEV_TOOLKIT_HOOKS_IS_ON=false` turns approvals off in a repo.

### Settings

Each setting is read from the environment, or from the `env` block of the repo's `.claude/settings.json` (everyone) or `.claude/settings.local.json` (just you). The on/off switches take `true` or `false`; any other value is ignored.

| Variable | Default | Effect |
|---|---|---|
| `PYTHON_DEV_TOOLKIT_HOOKS_IS_ON` | `true` | `false` turns off the Python edit checks, the diagram check after Markdown edits, the Stop review, the MCP approvals, the session-only allows of MCP tools and the mod's question in this repo. Skills, agent, standing rules, the script scan (with its `script <path>` allow) and the secret scan stay on. |
| `PYTHON_DEV_TOOLKIT_SKIPS_SCRIPT_SCAN` | `false` | `true` turns off the dangerous-code scan of shell and PowerShell scripts in this repo, both after an edit and before a command. `PYTHON_DEV_TOOLKIT_HOOKS_IS_ON=false` does not turn it off. |
| `PYTHON_DEV_TOOLKIT_ASKS_BEFORE_SKILL_CODE` | `false` | `true` asks before code from an installed skill or plugin runs, until you approve that folder. Set it in your own `~/.claude/settings.json`: a repo's `false` doesn't turn it off, and neither do the other switches. |
| `PYTHON_DEV_TOOLKIT_RULES_IS_ON` | `true` | `false` leaves out the standing rules in this repo. |
| `PYTHON_DEV_TOOLKIT_SKIPS_SECRET_SCAN` | `false` | `true` stops the gitleaks scan before commits in this repo. It's separate from `PYTHON_DEV_TOOLKIT_HOOKS_IS_ON`, so turning the other hooks off keeps it. |
| `PYTHON_DEV_TOOLKIT_MUTMUT_IS_ON` | `false` | `true` has the Stop hook also ask for mutation testing of the changed modules. |
| `PYTHON_DEV_TOOLKIT_REVIEW_MIN_LINES` | `5` | Changed lines (added plus removed, since the last review or `HEAD`) below which the Stop hook does not ask for a review. `0` reviews every change. |

For example, to turn the edit and Stop hooks off in one repo:

```json
{ "env": { "PYTHON_DEV_TOOLKIT_HOOKS_IS_ON": "false" } }
```

The older names still work when the `_IS_ON` name is unset: `PYTHON_DEV_TOOLKIT_HOOKS=off`, `PYTHON_DEV_TOOLKIT_RULES=off` and `PYTHON_DEV_TOOLKIT_MUTMUT=1`. To turn off the whole plugin in a repo instead, see [How projects override the toolkit](#how-projects-override-the-toolkit). code-health has its own settings, such as `CODEHEALTH_GATE_IS_FAIL`; see its [configuration](plugins/code-health/README.md#configuration).

### How projects override the toolkit

The skills are written generically: each one starts by reading the project's `pyproject.toml`, `CLAUDE.md` and existing code for names, paths and commands, and says that the project's own rules win. So:

1. **Put project conventions in the project's `CLAUDE.md`**: package name, where Protocols and adapters live, test and check commands, marker names, error code prefixes. The skills read it first.
2. **Put project-only procedures in the project's `.claude/skills/`**, and have them build on these rather than repeat them ("follow `/python-dev-toolkit:protocol-adapter`, plus: ..."). Plugin skills are namespaced, so a project skill with the same short name doesn't clash.
3. **To turn the toolkit off in one repository**, set `"python-dev-toolkit@seanreed1111": false` under `enabledPlugins` in that repository's `.claude/settings.local.json` (just you) or `.claude/settings.json` (everyone).

### Package versions the skills cite

The skills cite the versions they were checked against, and each skill's own table is the source. The main ones, checked December 2026:

| Package or tool | Version | Cited by |
|---|---|---|
| `fastapi` | 0.167.0 | `async-http` |
| `httpx2` | 2.18.1 | `async-http`, `ai-code-test-gaps` |
| `anyio` | 4.16.0 | `async-http`, `ai-code-test-gaps` |
| `pytest` | 9.2.0 | `async-http`, `ai-code-test-gaps` |
| `hypothesis` | 6.173.0 | `ai-code-test-gaps` |
| `mutmut` | 3.10.0 | `ai-code-test-gaps` |
| `ruff` | 0.17.7 | `ai-code-test-gaps`, this repo's CI and `templates/github-actions/python-checks.yml` |
| `zizmor` | 1.33.1 (`zizmor-action` v0.9.2) | `ci-checks` template, this repo's CI |
| `gitleaks` | 8.30.1 | the commit hook, `ci-checks` template, this repo's CI (checked against the release's SHA-256) |
| `actions/checkout` | v7.0.1 | every workflow and template, pinned by SHA |
| Mermaid (npm `mermaid`, with its `mermaid render` CLI) | 13.0.0 | `architecture-diagrams`, `architecture-reference`, `create-investigation`, `diagram_check.py --render` (GitHub itself rendered Mermaid 12.3.0 on 2026-12-22) |

## code-health

A separate plugin in [`plugins/code-health`](plugins/code-health/README.md) that brings three CodeScene ideas to your Python repos, locally and offline: a per-file health score, hotspots from git history and a delta check that flags when a change makes code worse, plus change coupling. No account, no hosted service, no code leaves your machine.

| Part | Name |
|---|---|
| MCP tools (read-only) | `code_health_review`, `delta_review`, `list_hotspots`, `change_coupling` |
| Skills | `/code-health:code-health-review`, `/code-health:hotspot-triage` |
| Commands | `/code-health:health [staged \| <base-ref>]`, `/code-health:hotspots [glob \| since]` |
| CLI | `codehealth review \| delta \| hotspots \| coupling`, the same analyses in a terminal |
| CI action | `plugins/code-health/action`, the delta check on every pull request and push |

Settings go in the analysed repo's `[tool.codehealth]` table or in `CODEHEALTH_*` environment variables, for example `CODEHEALTH_GATE_IS_FAIL=true` to make `codehealth delta` exit 1 on a failed file. Its [README](plugins/code-health/README.md) covers install, scoring, configuration and troubleshooting, and its [architecture reference](plugins/code-health/docs/ARCHITECTURE.md) walks through every module.

## dev-blog

A separate plugin in [`plugins/dev-blog`](plugins/dev-blog/README.md) for writing a software blog that developers find worth reading and that hiring managers understand from each project post's first few paragraphs. It is built for an Astro site with posts in `src/content/`, and reads the blog repo's own `CLAUDE.md` and content config for paths and frontmatter.

| Part | Name |
|---|---|
| Skills | `/dev-blog:writing-tech-posts` (intake, project brief, evidence, draft, checks, hand-off as a draft on a branch), `/dev-blog:plain-prose-pass` (strips AI-sounding phrasing, never touches quotes, numbers or claims) |
| Subagent | `blog-reader`: a read-only reader test as a hiring manager and as a developer |
| Hook | `PostToolUse` on `Edit` and `Write`: `scripts/check_post.py` checks frontmatter, the plain-prose opening, code-fence languages and internal links of each post under `src/content/`, and warns on tell phrases |

Turn the hook off in one repo with `DEV_BLOG_SKIPS_HOOKS=true` in its `.claude/settings.json` `env`. Its [README](plugins/dev-blog/README.md) covers the workflow, the project brief, the hook's checks and running the script in CI.

## Use code-health in your own CI

[`templates/github-actions/python-checks.yml`](templates/github-actions/python-checks.yml) is a ready-to-copy GitHub Actions workflow for any Python repository, no Claude Code needed: code-health in warn mode (each change's health score, reported in the job summary and on the changed lines), ruff and zizmor. Copy it to `.github/workflows/` in your repo; its comments say what to change. Every action is pinned by SHA, the token is read-only and it uses no `pull_request_target`. The `ci-checks` skill installs the fuller set, with a gitleaks scan, from `skills/ci-checks/templates/checks.yml`.

To fail the job when a file's health drops, set `CODEHEALTH_GATE_IS_FAIL: "true"` in the job's `env`. Both templates pin the action to the same commit, and a test fails if they drift apart; move the pin by hand. code-health's README has the job on its own in [Run it in CI](plugins/code-health/README.md#run-it-in-ci).

## Working on the skills

```bash
claude plugin validate .                         # manifests and skill layout
claude --plugin-dir .                             # try your local copy for one session
claude plugin marketplace add ./ && claude plugin install python-dev-toolkit@seanreed1111   # or install from the working tree
```

With the marketplace added from a local path, edits take effect at the next session or `/reload-plugins`, with no version bump. code-health has its own commands in its [README](plugins/code-health/README.md#working-on-it).

Writing guidelines for a skill here (the full version, with a template, a pre-ship checklist and a worked example, is [Writing skills for weak coding agents](docs/writing-skills-for-weak-agents.md)):

- The `description` says *when* to use the skill; Claude decides from it alone, so lead with the trigger.
- Start with "read the project first" and let the project's `CLAUDE.md` win. Never hard-code a project's package name or paths.
- Keep `SKILL.md` short; put copyable files in `templates/` and reference them with `${CLAUDE_PLUGIN_ROOT}/skills/<skill>/templates/...`.
- Check tool behaviour against the tool's current docs before stating it, and cite the version you checked.
- When you add a skill, add it to the skill table above, the descriptions in `plugin.json` and `marketplace.json`, and `docs/ARCHITECTURE.src.md`.
- Put a `## Quick path` of four to eight numbered steps and a `**Done when:**` line in the first 40 lines of any skill over 135 lines, and lead the description with "Use when" or "Use before". `tests/test_skill_shape.py` checks this, the description's length, that `name` matches the folder, and that every `references/` and `templates/` file a skill names exists.
- Before a change to `pytest`, `python-project-setup` or `beads-setup` merges, run its evals with Haiku, with and without the plugin, and grade the sheets: see [`evals/README.md`](evals/README.md). Runs cost money, so they're by hand, not in CI.

Test a hook change by piping sample hook input into it, for example `echo '{"session_id":"t","stop_hook_active":false}' | python3 hooks/gate.py stop`, and run `python3 -m unittest discover -s tests -v` and `node --test tests/test_register.mjs` before pushing: hooks run in every repo that has the plugin.

`docs/ARCHITECTURE.md` and `docs/writing-skills-for-weak-agents.md` are generated: edit their `.src.md` sources and run `python3 docs/build_architecture.py`, which builds every `docs/*.src.md`. CI fails when a code reference in it no longer resolves or the generated file is stale. The same holds for `plugins/code-health/docs/ARCHITECTURE.md`.

### CI checks

`.github/workflows/checks.yml` runs on every pull request and push to `main`:

| Job | What it checks |
|---|---|
| `ruff` | `ruff check` and `ruff format --check` (ruff 0.17.7) over the templates, both hook scripts and the codehealth server |
| `secret-scan` | No secrets in tracked files or history (gitleaks 8.30.1 with `.gitleaks.toml`), then the config's tests against the real gitleaks |
| `zizmor` | Workflow security audit (zizmor 1.33.1) of `.github/workflows/`, the `ci-checks` template and `templates/github-actions/python-checks.yml` |
| `codehealth` | The codehealth server's tests, `ty check`, and that `plugins/code-health/docs/ARCHITECTURE.md` is current (uv 0.11.32) |
| `code-health` | code-health's CI action on this repo's own changes, from the commit under test, in warn mode |
| `script-scan` | The dangerous-code scan ([`actions/script-scan`](actions/script-scan/action.yml), from the commit under test) over this repo's shell and PowerShell scripts: fails on high or critical findings, lists suppressions in the job summary, and adds ShellCheck 0.12.0 and PSScriptAnalyzer 1.25.0 findings as warnings |
| `hooks` | The tests in `tests/`: the toolkit's hooks and its mod (Node's test runner), the script scan and its CI action, the check of a skill before you install it, dev-blog's save hook, the architecture builder template, the code-health CI action and the templates' pins, the shape of every skill, and the skill evals' file and runner (no model is called) |
| `toolkit-architecture` | That `docs/ARCHITECTURE.md` and `docs/writing-skills-for-weak-agents.md` are current |
| `version-follows-commit` | That no `plugin.json` or `marketplace.json` entry sets `version` |

## Layout

```text
.claude-plugin/
  plugin.json          # the python-dev-toolkit manifest
  marketplace.json     # this repo as a marketplace: python-dev-toolkit (source "./"), code-health and dev-blog
skills/
  <skill>/SKILL.md
  <skill>/templates/   # files a skill copies into a project
agents/
  ai-code-validator.md # fresh-context reviewer the Stop hook asks for
hooks/
  hooks.json           # SessionStart, SubagentStart, SubagentStop, PostToolUse (Edit, Write), Stop, PreToolUse (MCP, Bash, and Bash, PowerShell, Edit, Write for the script scan) and UserPromptExpansion hooks, and the mod
  register.mjs         # the mod: asks Yes / Yes, for this session / No in place of Claude Code's prompt for MCP tools
  gate.py              # what they run; standard library only
  script_scan.py       # the dangerous-code scan of shell and PowerShell scripts (hook and CLI); standard library only
  script-danger-rules.toml  # its rules: SH001-SH013 and PS001-PS013
  skill_vet.py         # the check of a downloaded skill before you install it (/python-dev-toolkit:vet-skill and CLI); standard library only
  skill_code.py        # which commands run a skill's code, and which folders the user approved; standard library only
  skill-load.json      # the PreSkillShellCommand hook, apart from hooks.json for older Claude Code versions
  standing-rules.md    # the user's standing rules, added to every session and subagent
  approved-mcp-servers.json  # the MCP tools approved without a prompt (SECURITY.md explains each)
commands/
  allow-for-session.md # /python-dev-toolkit:allow-for-session, a session-only allow only the user can run
  approve-skill.md     # /python-dev-toolkit:approve-skill, which only the user can run
  vet-skill.md         # /python-dev-toolkit:vet-skill, runs hooks/skill_vet.py on a downloaded skill
tests/
  test_gate.py         # hook tests, standard library only
  test_script_scan.py  # the script scan's tests, run against tests/fixtures/scripts/
  test_skill_vet.py    # the skill check's tests; every sample is inert text built in a temporary folder
  test_skill_code.py   # the question before a skill's code runs, and its approvals
  test_register.mjs    # the mod's tests (node --test)
  test_secret_scan_hook.py  # the commit secret scan, with a stand-in gitleaks
  test_gitleaks_config.py   # .gitleaks.toml against the real gitleaks: real-looking secrets caught, FAKEFAKEFAKE fakes pass
  test_architecture_builder.py  # tests for the architecture-reference skill's builder template
  test_code_health_action.py    # tests for code-health's CI action and the templates' pins
  test_dev_blog_check_post.py   # tests for dev-blog's save hook script
  test_skill_shape.py           # every SKILL.md: name, description, Quick path, length, named files
  test_evals.py                 # evals/evals.json and its runner, with a stand-in claude
actions/
  script-scan/action.yml  # CI action: the dangerous-code scan, with ShellCheck and PSScriptAnalyzer warnings
templates/
  github-actions/python-checks.yml  # a workflow anyone can copy: code-health, ruff, zizmor
docs/
  ARCHITECTURE.md      # architecture reference, generated from ARCHITECTURE.src.md by build_architecture.py
  writing-skills-for-weak-agents.md  # how to write a skill a weak coding agent can follow, generated the same way
evals/
  evals.json           # nine requests for pytest, python-project-setup and beads-setup, each with the behaviours a good run shows
  run_evals.py         # runs them by hand with Haiku (claude -p), with and without the plugin, and writes grading sheets
  fixtures/            # the folders the evals run in: a small uv package and an empty folder
investigations/        # researched write-ups made with the create-investigation skill
.gitleaks.toml         # gitleaks rules for this repo; the same file as skills/ci-checks/templates/gitleaks.toml
SECURITY.md            # security policy: approved MCP tools, session-only allows, reporting a vulnerability
plugins/
  code-health/         # the separate code-health plugin: MCP server, skills, commands, CI action (see its README)
  dev-blog/            # the separate dev-blog plugin: writing and editing skills, reader subagent, save hook (see its README)
```

## Architecture references

- [python-dev-toolkit architecture](docs/ARCHITECTURE.md): how the skills, agent, hooks and standing rules load, run and hand work to each other.
- [code-health architecture](plugins/code-health/docs/ARCHITECTURE.md): every module of the codehealth server, with `path::line` links and diagrams.
- [dev-blog: how the pieces fit](plugins/dev-blog/README.md#how-the-pieces-fit): a small plugin, so its README holds the diagram and the split between skills, subagent and hook.

## References

- [Plugins reference](https://code.claude.com/docs/en/plugins/manifest-reference.md), [marketplace reference](https://code.claude.com/docs/en/plugins/marketplace-reference.md), [skills](https://code.claude.com/docs/en/skills.md), [install and manage plugins](https://code.claude.com/docs/en/plugins/install.md)
- [uv](https://docs.astral.sh/uv/), [Hatch versioning](https://hatch.pypa.io/latest/version/), [Ruff](https://docs.astral.sh/ruff/), [ty](https://docs.astral.sh/ty/), [ruff-action](https://github.com/astral-sh/ruff-action)
- [FastAPI](https://fastapi.tiangolo.com/), [httpx2](https://pydantic.dev/docs/httpx2/), [AnyIO](https://anyio.readthedocs.io/)
- [Hooks](https://code.claude.com/docs/en/hooks.md), [permissions](https://code.claude.com/docs/en/permissions.md), [MCP and claude.ai connectors](https://code.claude.com/docs/en/mcp.md), [subagents](https://code.claude.com/docs/en/sub-agents.md), [Hypothesis](https://hypothesis.readthedocs.io/), [mutmut](https://mutmut.readthedocs.io/)
- [pytest](https://docs.pytest.org/), [pytest-bdd](https://pytest-bdd.readthedocs.io/en/stable/), [pydantic-settings](https://docs.pydantic.dev/latest/concepts/pydantic_settings/), [structlog](https://www.structlog.org/), [gitleaks](https://github.com/gitleaks/gitleaks), [zizmor](https://docs.zizmor.sh/)

## License

[MIT](LICENSE). The `postmortem-writing` skill is copied from [wshobson/agents](https://github.com/wshobson/agents) and keeps its own MIT license in [`skills/postmortem-writing/LICENSE`](skills/postmortem-writing/LICENSE).
