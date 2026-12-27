<!-- Generated from ARCHITECTURE.src.md by build_architecture.py. Edit the source, then run
     python3 docs/build_architecture.py -->

# python-dev-toolkit architecture reference

`python-dev-toolkit` is a Claude Code plugin that gives every Python project the same conventions and the same safety net. It is made of plain files that Claude Code reads: seventeen skills, one subagent, one command only the user can run, one that checks a downloaded skill before it is installed, seven hook events and one standard-library script that the hooks run (including a gitleaks scan before every `git commit` Claude runs), one mod (a small JavaScript module) that offers "Yes, for this session" at the permission prompt, plus a security policy ([`SECURITY.md`](../SECURITY.md)) for the MCP tools it approves. This document explains how those parts load, when each one runs, what state they keep and how they hand work to each other, so that a person or an agent can find their way around, change a part safely and add new ones.

**Covers:** the plugin at the commit that last changed this file (the plugin has no version number; see [section 3](#3-how-claude-code-loads-the-plugin)). The separate `code-health` plugin in the same repository has its own reference, [`plugins/code-health/docs/ARCHITECTURE.md`](../plugins/code-health/docs/ARCHITECTURE.md).

**How to read the code references.** A reference looks like `path::line`, for example [`hooks/gate.py::1263`](../hooks/gate.py#L1263). The path is relative to the repository root, which is also the plugin's root folder. Each one is a relative link, so it opens the file at that line on GitHub on the branch you are viewing, and it resolves in a local checkout too. Agents can turn `path::line` into a read of `<path>` starting at `line`.

**Why the line numbers are right.** This file is generated. Its source, `ARCHITECTURE.src.md`, names each reference by a piece of text on the line rather than by a number, and `build_architecture.py` finds the current line for each one; CI fails when this file is out of date. [Section 20](#20-keeping-this-document-accurate) explains how to edit it.

## Contents

1. [The big picture](#1-the-big-picture)
2. [Where things live](#2-where-things-live)
3. [How Claude Code loads the plugin](#3-how-claude-code-loads-the-plugin)
4. [Skills: how they trigger and the shape they share](#4-skills-how-they-trigger-and-the-shape-they-share)
5. [The skill map](#5-the-skill-map)
6. [Templates](#6-templates)
7. [The `ai-code-validator` subagent](#7-the-ai-code-validator-subagent)
8. [Hooks: one manifest, one script](#8-hooks-one-manifest-one-script)
9. [`gate.py`: entry point, project and off switches](#9-gatepy-entry-point-project-and-off-switches)
10. [Standing rules: the context hook](#10-standing-rules-the-context-hook)
11. [The edit hook: checks after every Python edit](#11-the-edit-hook-checks-after-every-python-edit)
12. [The Stop hook: one review per state of the code](#12-the-stop-hook-one-review-per-state-of-the-code)
13. [Session state on disk](#13-session-state-on-disk)
14. [The three layers of validation, together](#14-the-three-layers-of-validation-together)
15. [How it works with `code-health`](#15-how-it-works-with-code-health)
16. [CI](#16-ci)
17. [Extending the toolkit](#17-extending-the-toolkit)
18. [Known limits and sharp edges](#18-known-limits-and-sharp-edges)
19. [Quick index for agents](#19-quick-index-for-agents)
20. [Keeping this document accurate](#20-keeping-this-document-accurate)

---

## 1. The big picture

There is no server and no build step. Claude Code reads the plugin's files from its plugin cache: skill descriptions decide when Claude loads a skill, the agent file defines a subagent Claude can start, and `hooks.json` tells Claude Code to run `gate.py` at seven points in a session. `gate.py` is the main executable code, and it uses only the standard library; the mod ([`hooks/register.mjs`](../hooks/register.mjs)) is a few dozen lines of JavaScript that Claude Code loads in-process and that hands every decision to `gate.py`. Everything it runs against a project (ruff, ty, pytest, git, gitleaks) is the project's own copy or one already on `PATH`; it never installs anything.

### Context: what is around the plugin

```mermaid
flowchart TB
    accTitle: System context diagram for python-dev-toolkit
    accDescr: Who uses the python-dev-toolkit plugin, the Claude Code host that runs it, and the folders and services the plugin reads and writes.

    user(["Developer<br/>[Person]<br/>Asks Claude for work,<br/>answers prompts"]):::person
    market["Marketplace repo<br/>[External system: GitHub]<br/>The plugin's files at main"]:::external
    cc["Claude Code<br/>[External system: CLI]<br/>Runs the model, hooks<br/>and mods"]:::external
    toolkit["python-dev-toolkit<br/>[Software system]<br/>Skills, a reviewer agent,<br/>hooks and a mod"]:::system
    project[("The user's project<br/>[External: git repo]<br/>Code, tests, .venv,<br/>.claude/settings*.json")]:::external
    data[("Plugin data folder<br/>[External: CLAUDE_PLUGIN_DATA]<br/>Per-session state")]:::external
    pypi["PyPI<br/>[External system]<br/>Package metadata"]:::external

    user -->|"Asks for work, answers prompts"| cc
    cc -->|"Installs from, git over HTTPS"| market
    cc -->|"Loads skills, runs hooks<br/>and the mod"| toolkit
    toolkit -->|"Answers with context,<br/>blocks and decisions"| cc
    toolkit -->|"Runs ruff, ty, pytest,<br/>git, gitleaks in"| project
    toolkit -->|"Keeps edits, reviews<br/>and grants in"| data
    toolkit -->|"Looks up new<br/>dependencies, HTTPS"| pypi

    classDef person fill:#08427b,stroke:#052e56,color:#ffffff
    classDef system fill:#1168bd,stroke:#0b4884,color:#ffffff
    classDef external fill:#999999,stroke:#6b6b6b,color:#ffffff
```

| Key | Meaning |
|---|---|
| Dark blue, rounded ends | Person |
| Blue | The plugin, as one box |
| Grey | Outside the plugin: the host, a service or a folder it doesn't own |
| Grey cylinder | A folder of files the plugin reads or writes |

The plugin never runs on its own. Claude Code loads it and starts every hook, and the plugin answers only through what its hooks and its mod return. Outside itself it touches only the user's project, the data folder Claude Code gives it, and PyPI, which `gate.py validate` asks about newly added dependencies.

### Containers: what is inside the plugin

```mermaid
flowchart TB
    accTitle: Container diagram for python-dev-toolkit
    accDescr: The parts inside the plugin, how Claude Code starts each one, and what gate.py reads, runs and writes.

    cc["Claude Code<br/>[External system: CLI]<br/>Runs the model, hooks<br/>and mods"]:::external

    subgraph toolkit["System: python-dev-toolkit"]
        skills["Skills<br/>[Container: 17 SKILL.md]<br/>Guidance, plus templates"]:::container
        agent["ai-code-validator<br/>[Container: subagent .md]<br/>Read-only reviewer"]:::container
        manifest["hooks.json<br/>[Container: JSON manifest]<br/>7 events to gate.py modes"]:::container
        mod["register.mjs<br/>[Container: JavaScript mod]<br/>Asks Yes, for this session"]:::container
        gate["gate.py<br/>[Container: Python 3, stdlib]<br/>Every hook mode"]:::container
        scans["script_scan.py,<br/>diagram_check.py<br/>[Container: Python modules]<br/>Script and diagram checks"]:::container
        rules[("standing-rules.md<br/>[Container: Markdown]<br/>The user's rules")]:::datastore
        approved[("approved-mcp-servers.json<br/>[Container: JSON]<br/>MCP tools that skip<br/>the prompt")]:::datastore
    end

    project[("The user's project<br/>[External: git repo]<br/>Code, tests, settings")]:::external
    data[("Plugin data folder<br/>[External: CLAUDE_PLUGIN_DATA]<br/>Per-session state")]:::external

    cc -->|"Loads on a<br/>matching request"| skills
    cc -->|"Starts when the<br/>Stop hook asks"| agent
    cc -->|"Reads events<br/>and modules"| manifest
    cc -->|"Runs the named mode,<br/>JSON on stdin"| gate
    cc -->|"Calls tool.check,<br/>in-process"| mod
    mod -->|"Runs session-prompt,<br/>subprocess"| gate
    agent -->|"Follows<br/>ai-code-test-gaps"| skills
    agent -->|"Runs gate.py validate,<br/>Bash"| gate
    gate -->|"Answers: context,<br/>exit 2, block, allow"| cc
    gate -->|"Reads in<br/>context mode"| rules
    gate -->|"Reads in<br/>approve mode"| approved
    gate -->|"Loads for script<br/>and Markdown edits"| scans
    gate -->|"Runs ruff, ty, pytest,<br/>git, gitleaks"| project
    gate -->|"Writes edits,<br/>snapshots, grants"| data

    classDef container fill:#438dd5,stroke:#2e6295,color:#ffffff
    classDef datastore fill:#438dd5,stroke:#2e6295,color:#ffffff
    classDef external fill:#999999,stroke:#6b6b6b,color:#ffffff
```

| Key | Meaning |
|---|---|
| Mid blue | A file the plugin ships that Claude Code or `gate.py` reads or runs |
| Mid blue cylinder | A data file `gate.py` reads |
| Grey | Outside the plugin |
| Grey cylinder | A folder outside the plugin that `gate.py` runs tools in or writes to |
| Box with a `System:` label | Everything the plugin ships |

`gate.py` is the one part with logic: Claude Code runs it for every hook event, the mod and the validator both call it, and it reads the rules and approval files, runs the project's tools and keeps the session state. Skills and the agent are Markdown that Claude reads, and `hooks.json` only tells Claude Code which `gate.py` mode to run for each event. Three parts are left out to keep the diagram readable: the `allow-for-session` command ([section 8](#mcp-approvals-and-session-only-allows)), the `vet-skill` command and its script ([section 11](#a-downloaded-skill-the-check-before-installing-it)) and the two manifests Claude Code reads at install ([section 3](#3-how-claude-code-loads-the-plugin)).

The plugin works in two ways at once:

- **Pull:** the skills. Claude loads one when the user's request matches its `description`, or the user calls it by name (`/python-dev-toolkit:pytest`). Nothing happens unless a skill is relevant.
- **Push:** the hooks. They run on every session in every repo where the plugin is installed, whether or not any skill was loaded. They are built to return at once when there is nothing to do.

The subagent sits between the two: the Stop hook pushes Claude to start it, and it pulls in the `ai-code-test-gaps` skill as its checklist.

## 2. Where things live

| Path | What it is | Kind |
|---|---|---|
| [`.claude-plugin/plugin.json`](../.claude-plugin/plugin.json) | Plugin manifest: name, description, keywords. No `version`, on purpose | Manifest |
| [`.claude-plugin/marketplace.json`](../.claude-plugin/marketplace.json) | This repo as the `seanreed1111` marketplace, listing `python-dev-toolkit` (source `./`), `code-health` and `dev-blog` | Manifest |
| `skills/<name>/SKILL.md` | Seventeen skills; see [section 5](#5-the-skill-map) | Pull |
| `skills/<name>/templates/` | Files a skill copies into a project | Pull |
| [`agents/ai-code-validator.md`](../agents/ai-code-validator.md) | Fresh-context, read-only reviewer | Subagent |
| [`hooks/hooks.json`](../hooks/hooks.json) | Which events run `gate.py`, with which mode and timeout | Push |
| [`hooks/gate.py`](../hooks/gate.py) | The hook script: `context`, `edit`, `stop`, `review-start`, `review-stop`, `approve`, `secret-scan`, `session-allow`, `session-prompt`, `pre-run`, `skill-load` and `approve-skill` modes | Push |
| [`hooks/register.mjs`](../hooks/register.mjs) | The mod: a `tool.check` hook that asks Yes, Yes for this session or No in place of Claude Code's prompt for MCP tools and `Artifact` | Push |
| [`hooks/approved-mcp-servers.json`](../hooks/approved-mcp-servers.json) | The MCP servers and tools the plugin approves, and the ones that still ask; read by `gate.py approve` | Push |
| [`commands/allow-for-session.md`](../commands/allow-for-session.md) | `/python-dev-toolkit:allow-for-session`, which only the user can run; its hook records a session-only allow | Push |
| [`commands/vet-skill.md`](../commands/vet-skill.md), [`hooks/skill_vet.py`](../hooks/skill_vet.py) | `/python-dev-toolkit:vet-skill`: Claude runs the script on a downloaded skill's folder and passes on the report. No hook calls it | Pull |
| [`hooks/skill-load.json`](../hooks/skill-load.json) | The one hook on `PreSkillShellCommand`, in a file of its own ([`.claude-plugin/plugin.json::12`](../.claude-plugin/plugin.json#L12)) | Push |
| [`hooks/skill_code.py`](../hooks/skill_code.py) | Which commands run a skill's code, and which skill folders the user approved; `gate.py` loads it | Push |
| [`commands/approve-skill.md`](../commands/approve-skill.md) | `/python-dev-toolkit:approve-skill`, which only the user can run; its hook approves a skill folder until its files change | Push |
| [`SECURITY.md`](../SECURITY.md) | The security policy: the approved list and why, how approvals and session-only allows work, how to report a problem | Docs |
| [`hooks/standing-rules.md`](../hooks/standing-rules.md) | The user's standing rules, added to every session and subagent | Push |
| [`tests/test_gate.py`](../tests/test_gate.py) | Tests for `gate.py`, standard library only | Repo tooling |
| [`tests/test_skill_vet.py`](../tests/test_skill_vet.py) | Tests for `skill_vet.py`, with inert samples built in a temporary folder | Repo tooling |
| [`tests/test_skill_code.py`](../tests/test_skill_code.py) | Tests for `skill_code.py`, its `gate.py` modes and where they are registered | Repo tooling |
| [`tests/test_architecture_builder.py`](../tests/test_architecture_builder.py) | Tests for the `architecture-reference` skill's builder template, standard library only, and that `docs/build_architecture.py` is an exact copy of it | Repo tooling |
| [`tests/test_code_health_action.py`](../tests/test_code_health_action.py) | Tests for `code-health`'s CI action and for the two workflow templates sharing one pin | Repo tooling |
| [`tests/test_dev_blog_check_post.py`](../tests/test_dev_blog_check_post.py) | Tests for `dev-blog`'s save hook script, standard library only | Repo tooling |
| [`tests/test_skill_shape.py`](../tests/test_skill_shape.py) | Mechanical checks on every skill's shape: name, description, Quick path, length, named files | Repo tooling |
| [`tests/test_evals.py`](../tests/test_evals.py) | Tests for the skill evals' file and runner, with a stand-in `claude`; no model is called | Repo tooling |
| [`evals/run_evals.py`](../evals/run_evals.py), [`evals/evals.json`](../evals/evals.json) | Skill evals run by hand with Haiku, with and without the plugin ([`evals/README.md`](../evals/README.md)) | Repo tooling |
| [`templates/github-actions/python-checks.yml`](../templates/github-actions/python-checks.yml) | A workflow anyone can copy into their own repo: code-health in warn mode, ruff, zizmor | Template |
| [`ruff.toml`](../ruff.toml) | Ruff settings for the templates and scripts in this repo | Repo tooling |
| [`.github/workflows/checks.yml`](../.github/workflows/checks.yml) | CI for the whole repository, all three plugins | Repo tooling |
| [`docs/ARCHITECTURE.src.md`](ARCHITECTURE.src.md), [`docs/build_architecture.py`](build_architecture.py) | This document's source and its builder | Docs |
| [`docs/writing-skills-for-weak-agents.src.md`](writing-skills-for-weak-agents.src.md) | The guidelines for writing skills a weak coding agent can follow, built by the same builder | Docs |
| `plugins/code-health/` | The separate `code-health` plugin; see [section 15](#15-how-it-works-with-code-health) | Other plugin |
| `plugins/dev-blog/` | The separate `dev-blog` plugin for writing blog posts; shares no code or hooks with this one, and its [README](../plugins/dev-blog/README.md) explains it | Other plugin |

## 3. How Claude Code loads the plugin

The repository is both a marketplace and a plugin. [`.claude-plugin/marketplace.json::11`](../.claude-plugin/marketplace.json#L11) makes the repository root the `python-dev-toolkit` plugin, and [`.claude-plugin/marketplace.json::18`](../.claude-plugin/marketplace.json#L18) and [`.claude-plugin/marketplace.json::25`](../.claude-plugin/marketplace.json#L25) make subfolders the second and third plugins. Claude Code finds the plugin's parts by convention, from the root: `skills/`, `agents/` and `hooks/hooks.json`. The manifest only names and describes it ([`.claude-plugin/plugin.json::3`](../.claude-plugin/plugin.json#L3)).

```mermaid
sequenceDiagram
    accTitle: Dynamic diagram for installing the plugin and starting a session
    accDescr: The steps Claude Code takes to add the marketplace, install python-dev-toolkit from the head of main, and load its parts in each new session.

    actor U as User
    participant CC as Claude Code
    participant GH as GitHub repo
    participant C as Plugin cache
    U->>CC: /plugin marketplace add
    Note over U,CC: seanreed1111/claude-plugins-for-python-devs
    CC->>GH: reads marketplace.json
    U->>CC: /plugin install
    Note over U,CC: python-dev-toolkit@seanreed1111
    CC->>GH: fetches main's head
    CC->>C: copies the plugin root
    Note over CC,C: The cache folder is versioned by commit SHA
    Note over CC,C: Each new session
    CC->>C: reads skills, agents, hooks.json
    Note over CC: Registers the hooks with CLAUDE_PLUGIN_ROOT<br/>and CLAUDE_PLUGIN_DATA set
```

Three consequences matter for the rest of this document:

- **The version is the commit.** Neither manifest sets `version`, so Claude Code versions the plugin by the commit it installed, and every push to `main` is a new version. A CI job keeps it that way (see [section 16](#16-ci)). With auto-update turned on for the marketplace, each machine picks up the push after its next session starts.
- **Paths go through `${CLAUDE_PLUGIN_ROOT}`.** The plugin runs from a cache folder whose path changes with each version, so skills name their templates as `${CLAUDE_PLUGIN_ROOT}/skills/<skill>/templates/...` and `hooks.json` runs `${CLAUDE_PLUGIN_ROOT}/hooks/gate.py`. Claude Code substitutes the variable.
- **State goes in `CLAUDE_PLUGIN_DATA`.** Claude Code gives each plugin a data folder that survives updates and exports it to hook commands. `gate.py` keeps its per-session state there ([section 13](#13-session-state-on-disk)).

Because the plugin root is the repository root, the cached copy can also contain `plugins/code-health/`, `plugins/dev-blog/`, `docs/` and the CI files. Claude Code ignores them for this plugin: only the conventional folders are read.

## 4. Skills: how they trigger and the shape they share

A skill is one `SKILL.md` with YAML frontmatter. Claude sees only the `name` and `description` of every installed skill up front, and loads the body when a request matches the description. So the description is the trigger, and each one leads with "Use when..." followed by the situations, in the words a user would say. For example, [`skills/async-http/SKILL.md::3`](../skills/async-http/SKILL.md#L3) lists building an API, calling a service, scraping a URL and "code still uses requests".

The toolkit's own skills share one shape, which is a convention rather than code (`postmortem-writing`, copied from another repository, keeps its own, with a "Procedure for agents" section added on top). Keep it when adding a skill; [Writing skills for weak coding agents](writing-skills-for-weak-agents.md) explains why each part is there and how to write one:

1. **"Read the project first" is section 0.** The skill reads the project's `pyproject.toml`, `CLAUDE.md` and existing code before acting, and says the project's own rules win. Example: [`skills/pytest/SKILL.md::30`](../skills/pytest/SKILL.md#L30). This is how one generic plugin serves many projects: project specifics live in each project's `CLAUDE.md` and `.claude/skills/`, never in the toolkit.
2. **Numbered steps or a checklist**, then a **"Check before you finish"** section with the commands to run (for example [`skills/pytest/SKILL.md::153`](../skills/pytest/SKILL.md#L153)).
3. **Dos and don'ts** with ✅ and ❌ where the skill teaches a practice (for example [`skills/async-http/SKILL.md::94`](../skills/async-http/SKILL.md#L94)).
4. **Versions it was checked against**, as a table, where the skill names packages (for example the table under [`skills/ai-code-test-gaps/SKILL.md::35`](../skills/ai-code-test-gaps/SKILL.md#L35)). Skills tell Claude to check current release notes before stating version-specific behaviour.
5. **Templates referenced, not inlined**, through `${CLAUDE_PLUGIN_ROOT}` ([section 6](#6-templates)).
6. **A Quick path** at the top of a long skill: four to eight numbered steps pointing into its sections, and a done-check.

The parts a script can decide are checked in CI by [`tests/test_skill_shape.py`](../tests/test_skill_shape.py): the `name` matches the folder; the description is under 1,024 characters and starts "Use when" or "Use before"; a skill over 135 lines has `## Quick path` in its first 40 lines and a `**Done when:**` line ([`tests/test_skill_shape.py::37`](../tests/test_skill_shape.py#L37) names `postmortem-writing` as the one exemption); the body is under 500 lines; and every `references/` or `templates/` file a skill names exists.

What a script can't decide, whether a weak model actually follows a skill, is checked by hand: [`evals/evals.json`](../evals/evals.json) holds three requests each for `pytest`, `python-project-setup` and `beads-setup`, and [`evals/run_evals.py::237`](../evals/run_evals.py#L237) runs one with Claude Code in print mode on Haiku, with the plugin or without it as a baseline, in a scratch copy of a fixture. It keeps the transcript and writes a sheet with the expected behaviours to tick. It calls no model without `--confirm-paid-run`, caps each run with `--max-budget-usd`, and allows no installer ([`evals/run_evals.py::49`](../evals/run_evals.py#L49)).

Skills are namespaced by the plugin, so a project skill with the same short name never clashes, and a project skill can build on one ("follow `/python-dev-toolkit:protocol-adapter`, plus: ...").

## 5. The skill map

| Skill | Claude loads it when the user... | Templates | Points to |
|---|---|---|---|
| [`skills/pytest/SKILL.md`](../skills/pytest/SKILL.md) | writes, fixes or reviews pytest tests, and routes other testing tasks to their skill | none | `async-http`, `ai-code-test-gaps`, `gherkin-feature-files`, `features-with-pytest-bdd`, `features-with-plain-pytest` |
| [`skills/gherkin-feature-files/SKILL.md`](../skills/gherkin-feature-files/SKILL.md) | writes or reviews `.feature` files | none | `features-with-pytest-bdd`, `features-with-plain-pytest` |
| [`skills/features-with-pytest-bdd/SKILL.md`](../skills/features-with-pytest-bdd/SKILL.md) | binds approved features with pytest-bdd steps | none | `gherkin-feature-files`, `features-with-plain-pytest`, `pytest` |
| [`skills/features-with-plain-pytest/SKILL.md`](../skills/features-with-plain-pytest/SKILL.md) | binds approved features to plain pytest test functions | none | `gherkin-feature-files`, `features-with-pytest-bdd`, `pytest` |
| [`skills/protocol-adapter/SKILL.md`](../skills/protocol-adapter/SKILL.md) | adds a `typing.Protocol` or an implementation of one | none | `structlog-errors`, `pytest` |
| [`skills/python-project-setup/SKILL.md`](../skills/python-project-setup/SKILL.md) | starts or aligns a project: uv, hatch, ruff, ty, pydantic-settings, README | `pyproject-template.toml`, `settings.py`, `cli.py`, `README-template.md`, `test_settings.py`, `LICENSE-MIT` | `async-http`, `ai-code-test-gaps`, `ci-checks`, `beads-setup` |
| [`skills/beads-setup/SKILL.md`](../skills/beads-setup/SKILL.md) | needs `bd` or mentions beads: checks it's installed, installs it for the OS if not, then hands off to the beads standing rule (ask before `bd init`) | none | none |
| [`skills/ci-checks/SKILL.md`](../skills/ci-checks/SKILL.md) | adds GitHub Actions checks or sets up a new repo | `checks.yml`, `gitleaks.toml` | none (its template runs `code-health`'s CI action) |
| [`skills/async-http/SKILL.md`](../skills/async-http/SKILL.md) | builds an API or makes HTTP calls | `api.py`, `test_api.py` | `pytest` |
| [`skills/structlog-errors/SKILL.md`](../skills/structlog-errors/SKILL.md) | adds error codes or logging | `errors.py`, `logging_setup.py` | `pytest` |
| [`skills/ai-code-test-gaps/SKILL.md`](../skills/ai-code-test-gaps/SKILL.md) | reviews or hardens code and tests, or starts new code | `invoice_client_before.py`, `invoice_client.py`, `test_invoice_client.py`, `references/plugin-hooks.md` | `pytest`, `async-http`, the validator |
| [`skills/create-investigation/SKILL.md`](../skills/create-investigation/SKILL.md) | asks for a researched deep-dive or "how to set up X with Y" | `investigation-skeleton.md` | `architecture-analysis` (a brief made from sources), `architecture-diagrams` (every diagram) |
| [`skills/architecture-reference/SKILL.md`](../skills/architecture-reference/SKILL.md) | asks for an architecture reference, ARCHITECTURE.md or deep dive of the repository's own code | `build_architecture.py`, `ARCHITECTURE.src.md` | `architecture-analysis` (the brief, before writing), `architecture-diagrams` (every diagram), `create-investigation` (for topics outside the repo), `ci-checks` (for the check job) |
| [`skills/architecture-analysis/SKILL.md`](../skills/architecture-analysis/SKILL.md) | asks how a system is structured, or is about to draw an architecture diagram or write an architecture reference, investigation or plan | `architecture-brief.md` | `architecture-diagrams` (to draw from the brief's diagram plan) |
| [`skills/architecture-diagrams/SKILL.md`](../skills/architecture-diagrams/SKILL.md) | draws, fixes or reviews an architecture or other Mermaid diagram | `diagram-set.md`, `references/mermaid-recipes.md` | `architecture-analysis` (for the brief it starts from) |
| [`skills/postmortem-writing/SKILL.md`](../skills/postmortem-writing/SKILL.md) | asks for a postmortem, incident review or root cause analysis | `references/details.md`, `references/acceptance-examples.md` | none |
| [`skills/unslop/SKILL.md`](../skills/unslop/SKILL.md) | asks to unslop or tighten prose, or is about to hand over prose others will read | `references/patterns.md` | none |

The skills form two small graphs, one for testing and one for project setup and docs. In both, an arrow means "this skill tells Claude to follow that one", and its label says what for (for example [`skills/python-project-setup/SKILL.md::115`](../skills/python-project-setup/SKILL.md#L115) hands new repos to `ci-checks`). Rounded boxes are not skills: the Stop hook, the validator agent and the standing rules.

```mermaid
flowchart TB
    accTitle: Skill graph for the testing skills
    accDescr: Which testing skill tells Claude to follow which other one, and how the Stop hook and the validator agent reach the ai-code-test-gaps checklist.

    hook(["Stop hook"])
    val(["ai-code-validator<br/>agent"])
    gaps["ai-code-test-gaps<br/>the gap checklist"]
    pytest["pytest<br/>tests, and the router"]
    http["async-http<br/>APIs and HTTP calls"]
    gherkin["gherkin-feature-files<br/>writes .feature files"]
    bind["features-with-plain-pytest,<br/>features-with-pytest-bdd<br/>bind approved features"]
    adapter["protocol-adapter<br/>typing.Protocol seams"]
    errors["structlog-errors<br/>error codes and logs"]

    hook -->|"asks Claude to start"| val
    val -->|"uses as its checklist"| gaps
    gaps -->|"asks for a review"| val
    gaps -->|"for test style"| pytest
    gaps -->|"for HTTP fixes"| http
    pytest -->|"for gap tests"| gaps
    pytest -->|"for HTTP tests"| http
    http -->|"for test style"| pytest
    pytest -->|"for feature files"| gherkin
    pytest -->|"to bind features"| bind
    gherkin -->|"to bind"| bind
    bind -->|"sends a vague<br/>scenario back"| gherkin
    bind -->|"for test style"| pytest
    adapter -->|"for error codes"| errors
    adapter -->|"for fake tests"| pytest
    errors -->|"for test style"| pytest
```

Most arrows end at `pytest`, because the other testing skills send Claude there for test style. The review path is the top of the graph: the Stop hook or `ai-code-test-gaps` asks for the validator, and the validator uses `ai-code-test-gaps` as its checklist. The two feature-binding skills share one box because they have the same links; `features-with-plain-pytest` is the default.

```mermaid
flowchart TB
    accTitle: Skill graph for the project setup and docs skills
    accDescr: Which setup and documentation skill tells Claude to follow which other one, and the two skills the standing rules name.

    rules(["standing rules"])
    setup["python-project-setup<br/>new or aligned projects"]
    ci["ci-checks<br/>GitHub Actions checks"]
    beads["beads-setup<br/>installs bd"]
    testing["async-http,<br/>ai-code-test-gaps<br/>testing graph above"]
    arch["architecture-reference<br/>documents this repo's code"]
    inv["create-investigation<br/>researched deep-dives"]
    analysis["architecture-analysis<br/>writes the brief"]
    diagrams["architecture-diagrams<br/>draws from the brief"]

    rules -->|"names"| beads
    rules -->|"names"| arch
    setup -->|"for CI"| ci
    setup -->|"for issue tracking"| beads
    setup -->|"for HTTP code<br/>and gap tests"| testing
    arch -->|"for the check job"| ci
    arch -->|"for the brief"| analysis
    arch -->|"for every diagram"| diagrams
    inv -->|"for a brief<br/>from sources"| analysis
    inv -->|"for every diagram"| diagrams
    analysis -->|"hands the<br/>diagram plan to"| diagrams
    diagrams -->|"for the brief<br/>it starts from"| analysis
```

`architecture-analysis` and `architecture-diagrams` point to each other: the analysis ends in a diagram plan, and the diagram skill starts from that brief. `postmortem-writing` and `unslop` link to no other skill, so neither graph shows them.

`ai-code-test-gaps` is the hub. It holds the fourteen gaps ([`skills/ai-code-test-gaps/SKILL.md::78`](../skills/ai-code-test-gaps/SKILL.md#L78)), the automated checks, the findings-report format ([`skills/ai-code-test-gaps/SKILL.md::127`](../skills/ai-code-test-gaps/SKILL.md#L127)) and the "gap tests come first" procedure for new code ([`skills/ai-code-test-gaps/SKILL.md::68`](../skills/ai-code-test-gaps/SKILL.md#L68)). The validator agent and the hooks exist to apply that skill without anyone asking.

`gherkin-feature-files` writes the feature file and gets it approved. `features-with-plain-pytest` binds an approved one to plain pytest functions, which is the default; `features-with-pytest-bdd` binds it with pytest-bdd step definitions, only when the router says pytest-bdd fits and the user agrees. Both send a missing or vague scenario back. The router closes the `pytest` skill ([`skills/pytest/SKILL.md::161`](../skills/pytest/SKILL.md#L161)): it says which behaviour needs no feature file at all, and when a feature is worth pytest-bdd. `postmortem-writing` stands alone; `create-investigation` and `architecture-reference` start from an `architecture-analysis` brief and draw with `architecture-diagrams`. `create-investigation` writes to `investigations/` in the project unless the project's `CLAUDE.md` names another folder ([`skills/create-investigation/SKILL.md::25`](../skills/create-investigation/SKILL.md#L25)).

`architecture-reference` documents the repository's own code, where `create-investigation` researches a topic from outside sources; each description sends the other kind of request to the other skill. It writes to `docs/` at the repository root unless the user or the project names another folder ([`skills/architecture-reference/SKILL.md::43`](../skills/architecture-reference/SKILL.md#L43)), and a standing rule names it, so the user's rule for architecture references holds even when a request doesn't match its description ([section 10](#10-standing-rules-the-context-hook)). It ships a general copy of this document's builder ([`skills/architecture-reference/templates/build_architecture.py`](../skills/architecture-reference/templates/build_architecture.py)), which projects add with a CI job, so their references get the same guarantee as this one ([`skills/architecture-reference/SKILL.md::53`](../skills/architecture-reference/SKILL.md#L53)).

`architecture-analysis` and `architecture-diagrams` split thinking from drawing. The analysis skill writes an architecture brief: the reader's questions, the parts and boundaries by kind, the key flows and what shapes the design, each fact with evidence, ending in a diagram plan ([`skills/architecture-analysis/SKILL.md::110`](../skills/architecture-analysis/SKILL.md#L110)). The diagram skill starts from that brief, draws from tested Mermaid recipes ([`skills/architecture-diagrams/references/mermaid-recipes.md`](../skills/architecture-diagrams/references/mermaid-recipes.md)) and keeps a readability checklist between two marker comments ([`skills/architecture-diagrams/SKILL.md::133`](../skills/architecture-diagrams/SKILL.md#L133)), so a diagram is both meaningful and large enough to read on GitHub.

## 6. Templates

Templates are real files a skill copies into a project, not snippets in prose: a `pyproject.toml`, a pydantic-settings module, a FastAPI app with a shared `httpx2.AsyncClient`, a CI workflow, a structlog setup. Keeping them as files means:

- **They are linted.** CI runs ruff over the whole repository with [`ruff.toml`](../ruff.toml), which targets Python 3.12 and treats the placeholder package `yourpkg` as first-party ([`ruff.toml::9`](../ruff.toml#L9)). The one deliberately broken example is exempt from one rule ([`ruff.toml::13`](../ruff.toml#L13)).
- **The CI template is audited.** The repo's zizmor job also audits [`skills/ci-checks/templates/checks.yml`](../skills/ci-checks/templates/checks.yml), so a risky workflow pattern can't ship in the template ([section 16](#16-ci)). Its last job, [`skills/ci-checks/templates/checks.yml::77`](../skills/ci-checks/templates/checks.yml#L77), runs `code-health`'s CI action pinned to a commit of this repo, in warn mode ([section 15](#15-how-it-works-with-code-health)).
- **The worked example runs.** `ai-code-test-gaps` ships a "before" file with the gaps marked by number, the fixed file and the tests that catch the gaps. The skill states that 19 of the 20 tests fail on the "before" file and all pass on the fixed one ([`skills/ai-code-test-gaps/SKILL.md::33`](../skills/ai-code-test-gaps/SKILL.md#L33)).

- **The builder template is tested.** [`tests/test_architecture_builder.py`](../tests/test_architecture_builder.py) copies `architecture-reference`'s `build_architecture.py` into a temporary repository and runs it as a project would: links follow moved code, broken references and contents links fail, `--check` writes nothing.

Templates use a placeholder package name and paths; the skill's section 0 tells Claude to rename them to the project's.

## 7. The `ai-code-validator` subagent

[`agents/ai-code-validator.md`](../agents/ai-code-validator.md) defines a subagent Claude Code shows as `python-dev-toolkit:ai-code-validator`. Its whole point is a fresh context: it did not write the change, so it judges code and tests only against the spec and what it can run.

- **Read-only by construction.** Its frontmatter gives it [`agents/ai-code-validator.md::4`](../agents/ai-code-validator.md#L4) and removes [`agents/ai-code-validator.md::7`](../agents/ai-code-validator.md#L7). It may write throwaway tests only in a temporary directory, and must not install packages or push.
- **A pinned model and effort.** Its frontmatter sets [`agents/ai-code-validator.md::5`](../agents/ai-code-validator.md#L5) and [`agents/ai-code-validator.md::6`](../agents/ai-code-validator.md#L6). Without them the validator inherits the session's model and effort level, so a session on `xhigh` or on Opus would make every review slower and dearer; in a real session all five reviews ran at the inherited `high` and took 29 to 237 s ([real-code-review.md](../investigations/validator-speed/real-code-review.md)). In the 2026-12-12 measurement ([measurements.md](../investigations/validator-speed/measurements.md)) medium effort was about 20% faster than the default with the same seeded gaps found, at the cost of fewer minor findings and less proof by probe.
- **Its checklist is the skill.** The body tells it to read `${CLAUDE_PLUGIN_ROOT}/skills/ai-code-test-gaps/SKILL.md` and follow sections 0 to 4 ({{agents/ai-code-validator.md|Read `${CLAUDE_PLUGIN_ROOT}/skills/ai-code-test-gaps/SKILL.md`}}), in the same turn as its evidence call, so the read costs no extra turn. It does not use the `skills:` frontmatter field: the Claude Code docs do not say whether a plugin agent may list a skill of its own plugin, or in which name form, and a wrong name is skipped with only a debug-log warning. The agent file holds only what is specific to running as a reviewer: where the input comes from, what to run and the return format.
- **Input:** the changed files or a diff, plus the user's request as the spec. It also gets the change itself with `git diff HEAD` and `git status`.
- **Its evidence comes from one call.** Its first command is `gate.py validate` ([section 12](#12-the-stop-hook-one-review-per-state-of-the-code)): the diff since the last review, the changed modules' tests with `-W error`, the whole suite under a time limit, ruff with extra rule groups (`S`, `DTZ`, `ASYNC`, `BLE`, `PT`, `RUF006`, `FBT001`, `FBT002`, `ERA001`), `ty check` and a PyPI lookup of each added dependency, in one report ([`agents/ai-code-validator.md::21`](../agents/ai-code-validator.md#L21)). A step marked `not run` was not checked, and the agent says so. It runs mutmut only when asked, and writes throwaway tests only to prove a suspected bug ([`agents/ai-code-validator.md::44`](../agents/ai-code-validator.md#L44)).
- **A first review or a re-check.** The `validate` report's `review:` line says which ([`agents/ai-code-validator.md::32`](../agents/ai-code-validator.md#L32)). A first review is the full review. A re-check covers files reviewed earlier in the session: the prompt lists the earlier findings, the agent verifies each against the diff since that review, walks the checklist over the diff only, uses the report's results, makes at most six more tool calls and ends with a `Not re-read:` line. In the one measured case a narrow re-check took 29 s against 135 to 178 s for full re-reviews.
- **A budget.** After its evidence call and reads it may run one parallel batch of up to four throwaway probes of under 20 s, and no builds, installs, PyPI calls or scratch environments. A finding it could not prove in that batch stays "suspected". The report is at most eight rows ([`agents/ai-code-validator.md::51`](../agents/ai-code-validator.md#L51)). Reasoning, probes and the report were about 70%, 15% and 15% of the output tokens in the real session, and time followed tokens.
- **Output:** either `PASS` with one line, or `GAPS FOUND` and the skill's findings table, every row with a fix and the missing test ([`agents/ai-code-validator.md::59`](../agents/ai-code-validator.md#L59)).

It can be started three ways: by the Stop hook's request ([section 12](#12-the-stop-hook-one-review-per-state-of-the-code)), by the `ai-code-test-gaps` skill before finishing new code, or by the user with `@agent-python-dev-toolkit:ai-code-validator`.

## 8. Hooks: one manifest, one script

[`hooks/hooks.json`](../hooks/hooks.json) registers eleven hooks on seven events, and loads one mod ([`hooks/hooks.json::3`](../hooks/hooks.json#L3)). Each hook is a command hook in exec form (`command` plus `args`, no shell), and all eleven run the same script with a different mode. A twelfth is in [`hooks/skill-load.json`](../hooks/skill-load.json), because some Claude Code versions before 2.1.332 don't know its event and reject the whole file that names it:

| Event | Matcher | Command | Timeout | Purpose |
|---|---|---|---|---|
| [`hooks/hooks.json::5`](../hooks/hooks.json#L5) | none (start, resume, `/clear`, compaction) | `gate.py context` | 10 s | Add the standing rules |
| [`hooks/hooks.json::17`](../hooks/hooks.json#L17) | none (every subagent) | `gate.py context` | 10 s | Add the standing rules |
| [`hooks/hooks.json::17`](../hooks/hooks.json#L17) | the validator ([`hooks/hooks.json::29`](../hooks/hooks.json#L29)) | `gate.py review-start` | 10 s | Note that a review is running |
| [`hooks/hooks.json::40`](../hooks/hooks.json#L40) | the validator | `gate.py review-stop` | 10 s | Record the review |
| [`hooks/hooks.json::53`](../hooks/hooks.json#L53) | the allow command ([`hooks/hooks.json::55`](../hooks/hooks.json#L55)) | `gate.py session-allow` | 10 s | Record, list or clear a session-only allow |
| [`hooks/hooks.json::53`](../hooks/hooks.json#L53) | the approve command ([`hooks/hooks.json::66`](../hooks/hooks.json#L66)) | `gate.py approve-skill` | 10 s | Approve a skill folder's code until its files change |
| [`hooks/skill-load.json::4`](../hooks/skill-load.json#L4) | `Bash`, `PowerShell` | `gate.py skill-load` | 10 s | Check a command a skill runs while it loads; does nothing until the user's switch is on |
| [`hooks/hooks.json::77`](../hooks/hooks.json#L77) | MCP tools and `Artifact` ([`hooks/hooks.json::79`](../hooks/hooks.json#L79)) | `gate.py approve` | 10 s | Skip the prompt for an approved or session-allowed tool |
| [`hooks/hooks.json::77`](../hooks/hooks.json#L77) | `Bash` ([`hooks/hooks.json::90`](../hooks/hooks.json#L90)) | `gate.py secret-scan` | 200 s | Scan a `git commit` with gitleaks and stop it on a leak |
| [`hooks/hooks.json::77`](../hooks/hooks.json#L77) | `Bash`, `PowerShell`, `Edit`, `Write` ([`hooks/hooks.json::101`](../hooks/hooks.json#L101)) | `gate.py pre-run` | 10 s | Scan a command and the scripts it runs; guard the session allow files |
| [`hooks/hooks.json::112`](../hooks/hooks.json#L112) | `Edit|Write` ([`hooks/hooks.json::114`](../hooks/hooks.json#L114)) | `gate.py edit` | 300 s | ruff, ty and tests on the edited `.py` file |
| [`hooks/hooks.json::125`](../hooks/hooks.json#L125) | none | `gate.py stop` | 30 s | Ask once for a validator review |

Claude Code passes the event as JSON on stdin and reads three kinds of answer, all of which `gate.py` uses:

| Answer | Used by | Effect in Claude Code |
|---|---|---|
| JSON on stdout with `hookSpecificOutput.additionalContext` | `context` | The text is added to Claude's context |
| Exit code 2 with a message on stderr | `edit` | The message is fed back to Claude after the tool call |
| JSON on stdout with `"decision": "block"` and a `reason` | `stop` | Claude does not stop; it continues with the reason as its next instruction |
| The same, on UserPromptExpansion | `session-allow` | The command doesn't reach Claude; the user sees the reason |
| JSON on stdout with `hookSpecificOutput.permissionDecision: "allow"` | `approve` | The call runs without a permission prompt, unless a `deny` or `ask` rule matches it |
| The same with `"deny"` or `"ask"` and a `permissionDecisionReason` | `secret-scan` | `deny` stops the commit and tells Claude why; `ask` shows the user the reason and a prompt |

Why one script and not three: the modes share the off-switch logic, the settings reader and the project lookup, and a single file is easier to test by piping sample input into it (`echo '{...}' | python3 hooks/gate.py stop`). Why exec form: no shell means no quoting problems with paths, and `${CLAUDE_PLUGIN_ROOT}` is substituted inside `args`.

```mermaid
sequenceDiagram
    accTitle: Dynamic diagram for the context and edit hooks
    accDescr: How gate.py adds the standing rules at session start and runs the project's checks after Claude edits a Python file.

    participant M as Claude
    participant CC as Claude Code
    participant G as gate.py
    participant P as Project tools
    CC->>G: SessionStart, mode context
    G-->>CC: additionalContext
    Note over G,CC: the text of standing-rules.md
    CC->>M: rules in context
    M->>CC: Edit src/pkg/mod.py
    CC->>G: PostToolUse, mode edit
    Note over G: records a marker for mod.py<br/>in the plugin data folder
    G->>P: ruff, ty, pytest
    Note over G,P: ruff check, ruff format --check,<br/>ty check, pytest test_mod.py
    alt any check failed
        G-->>CC: exit 2, stderr
        CC->>M: failures after the result
    else all passed or nothing to run
        G-->>CC: exit 0
    end
```

Only the edit hook feeds anything back mid-turn, and only on failure: exit 2 puts the failures in front of Claude after the tool result. A check whose tool isn't installed is skipped, so a project with no ruff or ty still gets its tests run.

```mermaid
sequenceDiagram
    accTitle: Dynamic diagram for the Stop hook and the review it asks for
    accDescr: How gate.py decides at Stop whether to ask Claude for an ai-code-validator review, and how the review is recorded.

    participant M as Claude
    participant CC as Claude Code
    participant G as gate.py
    participant D as Plugin data
    M->>CC: about to stop
    CC->>G: Stop JSON, mode stop
    G->>D: edited, reviewed files
    Note over G: git status for the edited files
    alt a file changed enough since its review
        G-->>CC: decision block
        CC->>M: reason: run the validator
        M->>CC: runs it, fixes gaps
        M->>CC: about to stop again
        CC->>G: Stop, stop_hook_active true
        G->>D: snapshots of pending files
        G-->>CC: exit 0
    else a validator is already running
        G-->>CC: exit 0, no block
        CC->>G: SubagentStop, review-stop
        G->>D: snapshots to reviewed-files
    else nothing to review
        G-->>CC: exit 0
    end
```

The Stop hook blocks at most once for a state of the code. On the second Stop, `stop_hook_active` tells it Claude already acted on the block, so it records the files as reviewed and lets Claude stop; [section 12](#12-the-stop-hook-one-review-per-state-of-the-code) has the details.

### MCP approvals and session-only allows

[`hooks/gate.py::1529`](../hooks/gate.py#L1529) runs before every MCP tool call and every `Artifact` call. It looks the tool up in [`hooks/approved-mcp-servers.json`](../hooks/approved-mcp-servers.json) with [`hooks/gate.py::1486`](../hooks/gate.py#L1486): a tool matches by its full name (`Artifact`) or by a server's prefix (`mcp__claude_ai_Claude_Docs__`, `mcp__Claude_Docs__`, `mcp__claude-artifacts__`, `mcp__plugin_code-health_codehealth__`) followed by the tool's own name. A match outside the server's `always_ask` list gets `permissionDecision: "allow"`. Anything else is checked against this session's grants ([`hooks/gate.py::1505`](../hooks/gate.py#L1505), [`hooks/gate.py::1519`](../hooks/gate.py#L1519)), and with no grant the hook prints nothing, so the user's mode and rules decide exactly as before. Claude Code applies `deny` and `ask` rules over a hook's `allow`, so a user's stricter rule always wins. The prefixes are the names the Claude Code docs give: a claude.ai connector that Claude Code fetches itself is `mcp__claude_ai_<server>__<tool>`, a plugin's server is `mcp__plugin_<plugin>_<server>__<tool>`, and a cloud session passes connectors in under their own names. A connector delivered under any other name doesn't match, so it keeps its prompt: a miss fails closed.

[`hooks/gate.py::1869`](../hooks/gate.py#L1869) runs on UserPromptExpansion for [`commands/allow-for-session.md`](../commands/allow-for-session.md). That event fires only when a person types the command, and the command sets `disable-model-invocation: true`, so Claude can't grant itself a tool. [`hooks/gate.py::1774`](../hooks/gate.py#L1774) turns each comma-separated name into `mcp__<server>__<tool>`, `mcp__<server>__*` (a server's name as `/mcp` shows it is normalized the way Claude Code normalizes it, so `claude.ai Linear` becomes `mcp__claude_ai_Linear__*`) or `Artifact`, and refuses built-in tools and wildcards; one bad name means nothing is allowed. The grants go in the session's folder as `session-allowed-tools.json` (section 13), and the hook blocks the expansion with a `reason` that tells the user what is now allowed, so the command costs no turn. A whole-server grant leaves the approved list's `always_ask` tools out; only a grant naming that exact tool covers one. If the hook doesn't run, the command's text reaches Claude and tells it to say that nothing was allowed.

```mermaid
sequenceDiagram
    accTitle: Dynamic diagram for allowing an MCP server for one session
    accDescr: How the allow-for-session command records a grant, and how the approve hook then lets a matching tool call run with no prompt.

    actor U as User
    participant CC as Claude Code
    participant G as gate.py
    participant M as Claude
    U->>CC: types the allow command
    Note over U,CC: /python-dev-toolkit:allow-for-session<br/>claude.ai Linear
    CC->>G: UserPromptExpansion
    Note over G: mode session-allow adds<br/>mcp__claude_ai_Linear__* to<br/>session-allowed-tools.json
    G-->>CC: decision block
    CC->>U: shows the reason
    Note over U,CC: Allowed for the rest of this session
    M->>CC: calls a Linear tool
    Note over M,CC: mcp__claude_ai_Linear__list_issues
    CC->>G: PreToolUse, mode approve
    Note over G: reads this session's grants
    G-->>CC: permissionDecision allow
    CC->>M: tool result, no prompt
```

The grant is kept in this session's folder only, so it doesn't carry over to other sessions. The command sets `disable-model-invocation: true`, which is why only the user, never Claude, starts the first half of this flow.

[SECURITY.md](../SECURITY.md) is the policy behind the list, and a test ([`tests/test_gate.py::1547`](../tests/test_gate.py#L1547)) fails when a tool name or an `always_ask` entry in the JSON file is missing from it.

### "Yes, for this session" at the prompt: the mod

A command hook can't add an answer to Claude Code's permission prompt: Claude Code builds the prompt's choices itself, and a `PermissionRequest` hook can only answer for the user without showing anything. A mod can. [`hooks/register.mjs::101`](../hooks/register.mjs#L101) registers one `tool.check` hook for MCP tools and `Artifact` ([`hooks/register.mjs::18`](../hooks/register.mjs#L18)). `tool.check` runs after the `PreToolUse` hooks and before the prompt; [`hooks/register.mjs::72`](../hooks/register.mjs#L72) first calls `next(e)` to get Claude Code's own verdict, so an approved or session-allowed tool (already `allow` from `gate.py approve`) and a denied one pass through untouched.

[`hooks/register.mjs::26`](../hooks/register.mjs#L26) then decides whether the mod may ask in Claude Code's place. It needs a verdict of `ask` that no settings rule, `PreToolUse` hook, setting or other plugin made (the verdict's `rule`, `hook`, `setting` and `plugin` fields are empty), no organization ceiling of `ask`, a person as the approver, a real call from Claude (`tool_use_id`, and `next.origin` is the engine), and the `default` or `acceptEdits` mode, read from the engine's `mode` state. Anything else keeps Claude Code's own prompt or decider: the user's `ask` rules, auto mode's classifier, plan mode, `claude -p`.

The mod holds no policy of its own. It runs `python3 gate.py session-prompt` ([`hooks/gate.py::1958`](../hooks/gate.py#L1958)) with `{"action": "offer"}` and the environment from `$.process.hookEnv()`, so `CLAUDE_PLUGIN_DATA`, `CLAUDE_PROJECT_DIR` and the off switch work as for the command hooks. `gate.py` answers with the choices: Yes, Yes for this session and No, or Yes and No for an `always_ask` tool; nothing for a name [`hooks/gate.py::1774`](../hooks/gate.py#L1774) wouldn't accept as that exact tool, or when the hooks are off. The mod shows them with `$.ui.ask`. Yes returns `allow`; No, a typed answer (passed to Claude as the reason) or a closed question returns `deny`; "Yes, for this session" runs `session-prompt` again with `{"action": "grant"}`, which adds that exact tool name to `session-allowed-tools.json`, then returns `allow`. The next call to that tool is allowed by `gate.py approve` before the mod ever sees it. If any step fails (no mods API in this host, no `python3`, a timeout), [`hooks/register.mjs::96`](../hooks/register.mjs#L96) returns Claude Code's own verdict, so the user gets the normal prompt.

```mermaid
sequenceDiagram
    accTitle: Dynamic diagram for the mod's "Yes, for this session" answer
    accDescr: How register.mjs asks the user in place of Claude Code's prompt, has gate.py record a session grant, and how Claude's next call to the same tool runs with no prompt.

    participant CC as Claude Code
    participant G as gate.py
    participant Mod as register.mjs
    actor U as User
    Note over CC: Claude calls<br/>mcp__linear__create_issue
    CC->>G: PreToolUse, approve
    G-->>CC: no decision
    CC->>Mod: tool.check
    Mod->>CC: next(e)
    CC-->>Mod: ask
    Note over Mod: no rule, hook or<br/>ceiling made it
    Mod->>G: session-prompt, offer
    G-->>Mod: three choices
    Note over Mod: Yes, Yes for this<br/>session, No
    Mod->>U: Allow this tool?
    U-->>Mod: Yes, for this session
    Mod->>G: session-prompt, grant
    Note over G: adds mcp__linear__create_issue<br/>to session-allowed-tools.json
    Mod-->>CC: allow
    Note over CC: the tool runs, and Claude<br/>calls it again later
    CC->>G: PreToolUse, approve
    G-->>CC: allow, no prompt
```

`gate.py` holds the policy and the mod only asks: the mod writes nothing itself, and on the second call to the same tool `gate.py approve` has already allowed it, so the mod passes that verdict through without asking.

The mod's tests ([`tests/test_register.mjs`](../tests/test_register.mjs)) fake the mods API but run the real `gate.py`, so the answers offered and the grant written are checked end to end; CI runs them with `node --test`.

### The secret scan: gitleaks before every commit

[`hooks/gate.py::1703`](../hooks/gate.py#L1703) runs before every `Bash` call and does nothing unless the command runs `git commit`. [`hooks/gate.py::134`](../hooks/gate.py#L134) finds `git commit` anywhere in a chain (`git add -A && git commit`), with git's own options in between (`git -C repo commit`), and [`hooks/gate.py::1566`](../hooks/gate.py#L1566) follows `-C` to the repository the commit lands in. It then runs the project's `gitleaks` ([`hooks/gate.py::1717`](../hooks/gate.py#L1717)) over what the commit could take in:

| Scan | Why |
|---|---|
| `gitleaks git --pre-commit --staged` | What's staged now |
| `gitleaks git --pre-commit` | Tracked changes not yet staged, which `git commit -a` or a `git add` earlier in the chain would pick up |
| [`hooks/gate.py::1651`](../hooks/gate.py#L1651), only when the command also runs `git add` | New files that aren't ignored, copied to a temporary folder and scanned with `gitleaks dir`; capped at [`hooks/gate.py::129`](../hooks/gate.py#L129) files of up to [`hooks/gate.py::130`](../hooks/gate.py#L130) each |

[`hooks/gate.py::1589`](../hooks/gate.py#L1589) always passes `--redact`, so a secret never reaches Claude's context or a log, and `--ignore-gitleaks-allow`, so a `gitleaks:allow` comment Claude adds can't wave a secret through. The config is the repo's own `.gitleaks.toml` if it has one, else the plugin's template ([`hooks/gate.py::1581`](../hooks/gate.py#L1581)).

The answers:

- **A leak:** `deny`, with each finding as `file:line (rule)` and no value. The reason tells Claude to take the secret out, to put `FAKEFAKEFAKE` in a fake one, and not to add allowlist entries or `gitleaks:allow` but to ask the user.
- **gitleaks missing:** `ask`, with the install commands, so the user decides whether to commit unchecked.
- **gitleaks failed** (a bad config, a timeout): `ask` with the error.
- **Clean, or not a commit:** nothing, so Claude Code's usual permission flow decides.

The config ([`skills/ci-checks/templates/gitleaks.toml`](../skills/ci-checks/templates/gitleaks.toml)) extends gitleaks' 222 default rules ([`skills/ci-checks/templates/gitleaks.toml::16`](../skills/ci-checks/templates/gitleaks.toml#L16)) and adds one global allowlist, matched against the secret value only ([`skills/ci-checks/templates/gitleaks.toml::26`](../skills/ci-checks/templates/gitleaks.toml#L26)): a value that contains `FAKEFAKEFAKE` is a test fake. A file path or a comment with the marker excuses nothing. It also adds rules for what the defaults let through: Mistral keys, other AI providers' keys with no default rule, broad `sk-` keys, passwords in connection URLs and assignments, and Azure storage keys. The same file is the repo's own [`.gitleaks.toml`](../.gitleaks.toml), and the standing rule ([`hooks/standing-rules.md::11`](../hooks/standing-rules.md#L11)) and the `pytest` skill tell Claude to write fakes that way.

```mermaid
sequenceDiagram
    accTitle: Dynamic diagram for the secret scan before a commit
    accDescr: How gate.py secret-scan runs gitleaks over what a git commit would take in, and stops the commit when it finds a secret.

    participant M as Claude
    participant CC as Claude Code
    participant G as gate.py
    participant L as gitleaks

    M->>CC: Bash: git commit
    Note over M,CC: git add -A && git commit -m ...
    CC->>G: PreToolUse, secret-scan
    G->>L: two or three scans
    Note over G,L: git --pre-commit --staged,<br/>git --pre-commit, and dir on<br/>new files when git add runs
    alt a finding without FAKEFAKEFAKE
        L-->>G: exit 99, redacted report
        G-->>CC: deny, file:line (rule)
        CC-->>M: the reason, no commit
    else clean
        L-->>G: exit 0
        G-->>CC: nothing
        Note over CC: usual permission flow,<br/>the commit runs
    end
```

Tested in [`tests/test_secret_scan_hook.py`](../tests/test_secret_scan_hook.py) with a stand-in `gitleaks` that records its arguments, and in [`tests/test_gitleaks_config.py`](../tests/test_gitleaks_config.py) with the real one.

## 9. `gate.py`: entry point, project and off switches

[`hooks/gate.py::2293`](../hooks/gate.py#L2293) reads the mode from `argv[1]` and the event JSON from stdin. Bad or empty JSON returns 0, so a broken payload never blocks Claude. The project folder is `CLAUDE_PROJECT_DIR`, else the payload's `cwd`, else the current directory ([`hooks/gate.py::2304`](../hooks/gate.py#L2304)).

The dispatch order is the design:

1. [`hooks/gate.py::2307`](../hooks/gate.py#L2307) goes first, before the checks' off switch, so turning the checks off keeps the rules.
2. [`hooks/gate.py::2310`](../hooks/gate.py#L2310) sends an edit of a shell or PowerShell script to the dangerous-code scan ([section 11](#11-the-edit-hook-checks-after-every-python-edit)), before the hooks' off switch, so `PYTHON_DEV_TOOLKIT_HOOKS_IS_ON=false` does not turn the scan off. It has its own switch, `PYTHON_DEV_TOOLKIT_SKIPS_SCRIPT_SCAN` ([`hooks/gate.py::560`](../hooks/gate.py#L560)).
3. [`hooks/gate.py::2313`](../hooks/gate.py#L2313) sends the run-time script scan to [`hooks/gate.py::1034`](../hooks/gate.py#L1034), and a `script <path>` allow ([`hooks/gate.py::1805`](../hooks/gate.py#L1805)) to `session_allow`, before the hooks' off switch for the same reason: they follow `PYTHON_DEV_TOOLKIT_SKIPS_SCRIPT_SCAN`. [`hooks/gate.py::2316`](../hooks/gate.py#L2316) and [`hooks/gate.py::2318`](../hooks/gate.py#L2318) go here too: they follow a switch only the user can set ([section 11](#an-installed-skill-the-question-before-its-code-runs)).
4. [`hooks/gate.py::2325`](../hooks/gate.py#L2325) goes next, also before that switch, so turning the checks off keeps the secret scan. It has its own switch, `PYTHON_DEV_TOOLKIT_SKIPS_SECRET_SCAN`, read with [`hooks/gate.py::138`](../hooks/gate.py#L138) and true only for `true` in any case.
5. [`hooks/gate.py::2330`](../hooks/gate.py#L2330) then returns 0 for `edit`, `stop`, `review-start`, `review-stop`, `approve`, `session-allow` (apart from `script <path>`) and `session-prompt` when the hooks are off, so tool calls keep Claude Code's usual prompts (the mod gets no answers from `session-prompt` and leaves the prompt alone).
6. Unknown modes return 0.

**Reading a switch.** [`hooks/gate.py::138`](../hooks/gate.py#L138) looks in the environment first, then in the `env` block of the project's `.claude/settings.local.json`, then `.claude/settings.json`. That mirrors Claude Code's own precedence (local over shared), and it means a team can turn the hooks off for everyone in a committed file while one person can override it locally. Reading the files directly means the switch works whether or not Claude Code passes the settings' `env` block to the hook process. [`hooks/gate.py::155`](../hooks/gate.py#L155) reads an on/off switch: `<NAME>_IS_ON` set to `true` or `false` (any case) decides, and any other value is ignored. When it is unset, the older `<NAME>` still counts as it did before the switches were booleans: for HOOKS and RULES, one of [`hooks/gate.py::97`](../hooks/gate.py#L97) (`0`, `off`, `false`, `no`) turns them off; for MUTMUT, `1` turns it on. So the new name wins over the old one wherever each is set.

| Switch | Default | Effect when set |
|---|---|---|
| `PYTHON_DEV_TOOLKIT_HOOKS_IS_ON=false` (older: `PYTHON_DEV_TOOLKIT_HOOKS=off`) | true | `edit`, `stop`, `review-start`, `review-stop`, `approve`, `session-allow` and `session-prompt` return at once |
| `PYTHON_DEV_TOOLKIT_RULES_IS_ON=false` (older: `PYTHON_DEV_TOOLKIT_RULES=off`) | true | `context` adds nothing |
| `PYTHON_DEV_TOOLKIT_MUTMUT_IS_ON=true` (older: `PYTHON_DEV_TOOLKIT_MUTMUT=1`) | false | The Stop hook's request also asks for mutmut on the changed modules |
| `PYTHON_DEV_TOOLKIT_SKIPS_SCRIPT_SCAN=true` | false | `edit` skips the dangerous-code scan of `.sh`, `.bash`, `.ps1`, `.psm1` and `.psd1` files, `pre-run` scans nothing (the `SCAN004` guard included), and `script <path>` allows nothing. Only `true` (any case) skips; any other value scans |
| `PYTHON_DEV_TOOLKIT_ASKS_BEFORE_SKILL_CODE=true` | false | `pre-run` also asks before a command runs unapproved code from an installed skill, `skill-load` checks the commands a skill runs while it loads, and `approve-skill` can approve. Read by [`hooks/skill_code.py::192`](../hooks/skill_code.py#L192) from the environment and the user's own settings, so a project's `false` doesn't count |
| `PYTHON_DEV_TOOLKIT_SKIPS_SECRET_SCAN=true` | false | `secret-scan` returns at once, so commits aren't scanned. `PYTHON_DEV_TOOLKIT_HOOKS_IS_ON=false` doesn't turn the scan off |
| `PYTHON_DEV_TOOLKIT_REVIEW_MIN_LINES=<n>` | 5 | Changes of fewer lines pass without a review and stay pending. `0` reviews every change. A value that is not a non-negative integer means 5 |

## 10. Standing rules: the context hook

[`hooks/gate.py::173`](../hooks/gate.py#L173) prints the contents of [`hooks/standing-rules.md`](../hooks/standing-rules.md) as `additionalContext` for the event that called it ([`hooks/gate.py::188`](../hooks/gate.py#L188)). It does nothing for any other event ([`hooks/gate.py::178`](../hooks/gate.py#L178)), for a missing or empty rules file, or when `PYTHON_DEV_TOOLKIT_RULES` is off.

Why a hook rather than another mechanism, given what a plugin can ship:

| Mechanism | Why not for a rule that must always apply |
|---|---|
| A `CLAUDE.md` in the plugin | Plugins can't ship one; `claude plugin validate` warns about it |
| A skill | Loads only when a request matches its description |
| An output style forced by the plugin | Replaces the user's own output style and drops Claude Code's coding instructions |
| **A SessionStart and SubagentStart hook** | Runs on every session start, resume, `/clear` and compaction, and on every subagent. Chosen |

The rules file is written as facts about the user ("The user who installed... has this standing rule"), not as orders, which is how Claude Code's docs advise wording `additionalContext`. It is about 1,270 words today (8,130 characters), well under the 10,000-character cap on added context. Today it holds nine rules: options in docs are architecturally sound, fit the codebase and always end with a recommendation; an architecture reference for code is a deep dive with a linked table of contents, clear prose, `filepath::linenum` links and Mermaid diagrams drawn after an analysis with `architecture-analysis` and to `architecture-diagrams`' checklist, saved under `docs/` by default; and an environment variable or setting that can only have two values is a `bool` whose name reads true when it is `true`, with whichever verb fits (`LAYOUT_IS_HORIZONTAL`, `CACHE_USES_REDIS`, `LOGIN_REQUIRES_MFA`), `false` as the safe default and no negative names, while a choice that can grow past two (an adapter name) stays a `Literal[...]`; and a README is written for hiring managers first and developers second, in a fixed order (title and one plain sentence, "Why this exists", "Tech stack at a glance" with versions, then how it works, setup, usage, testing and CI, and the license), with every claim matching the code; and a tutorial is simple in language but never in substance, built on one running example, each section saying first what it will do, growing from the simplest working version one step at a time with an updated diagram after each step (drawn to `architecture-diagrams`' checklist), with current best practices, package versions and a ✅/❌ dos and don'ts section, saved where the user says; and planned work (a plan, design or task breakdown, or a new project's steps) is tracked in beads (`bd`): `bd` is installed first if it's missing, the user is asked before `bd init --non-interactive --skip-agents`, there is one issue per step with dependencies, and beads' configuration and git hooks path are left alone; and every document made, saved or renamed for the user has a file name and title that say plainly what it is (never `doc.md`, `notes`, `Untitled`, `draft` or `v2`), with names that a tool or convention fixes (`README.md`, `SKILL.md`) kept and existing files renamed only when the user asks; and any fake password, secret or API key in a test contains `FAKEFAKEFAKE`, which the gitleaks config lets through, and a false positive goes to the user rather than into an allowlist; and in Python code the user builds, all configuration is read by one pydantic-settings `Settings` object built once at startup and passed down, with no `os.environ`, `os.getenv`, `os.putenv`, `load_dotenv` or the like anywhere else, and tests pass a `Settings` built with arguments. Each rule is also written into the skills it shapes (the first into `create-investigation`, `python-project-setup`, `ai-code-test-gaps` and `architecture-reference`, the second into `architecture-reference`, the third into `python-project-setup`, its [`skills/python-project-setup/templates/settings.py`](../skills/python-project-setup/templates/settings.py) template and `protocol-adapter`, the fourth into `python-project-setup` and its [`skills/python-project-setup/templates/README-template.md`](../skills/python-project-setup/templates/README-template.md) template), so it holds even with `PYTHON_DEV_TOOLKIT_RULES_IS_ON=false`. The fifth, for tutorials, is also written into `dev-blog`'s Tutorial post type. The sixth, for beads, is also written into `python-project-setup` (its Beads step in [`skills/python-project-setup/SKILL.md::29`](../skills/python-project-setup/SKILL.md#L29) and its new-repo checklist), and it names [`skills/beads-setup/SKILL.md`](../skills/beads-setup/SKILL.md), which holds the check and the install commands for each OS. The seventh, for document names, is also written into `create-investigation`, where it names the file and the title ([`skills/create-investigation/SKILL.md::29`](../skills/create-investigation/SKILL.md#L29)). The eighth, for fake secrets, is also written into `pytest` ([`skills/pytest/SKILL.md::75`](../skills/pytest/SKILL.md#L75)) and is enforced by the commit scan ([section 8](#the-secret-scan-gitleaks-before-every-commit)). The ninth, for configuration, is also written into `python-project-setup` ([`skills/python-project-setup/SKILL.md::70`](../skills/python-project-setup/SKILL.md#L70)), whose pyproject template bans the environment calls with ruff's `TID251` outside `settings.py` ([`skills/python-project-setup/templates/pyproject-template.toml::65`](../skills/python-project-setup/templates/pyproject-template.toml#L65)), and into `async-http` (its template builds `Settings` in a lifespan dependency, [`skills/async-http/templates/api.py::26`](../skills/async-http/templates/api.py#L26)), `pytest` and `structlog-errors`. It is for the projects the toolkit builds; the rule itself exempts the plugin's own hook scripts (the user's choice, 2026-12-21), which are stdlib-only so they start anywhere with no installs, and read their switches from the environment.

## 11. The edit hook: checks after every Python edit

[`hooks/gate.py::463`](../hooks/gate.py#L463) runs after every `Edit` or `Write`. It returns 0 at once unless the tool wrote a `.py` file ([`hooks/gate.py::465`](../hooks/gate.py#L465)) that exists, is inside the project and is not under a skipped folder such as `.venv`, `node_modules` or mutmut's `mutants` ([`hooks/gate.py::98`](../hooks/gate.py#L98), applied at [`hooks/gate.py::474`](../hooks/gate.py#L474)).

```mermaid
flowchart TB
    accTitle: How the edit hook checks one Python edit
    accDescr: The decisions gate.py edit makes after an Edit or Write, from which files it skips to when it feeds failures back to Claude with exit 2.

    A["PostToolUse: Edit or Write"] --> B{"file_path ends in .py,<br/>exists, inside project,<br/>not in a skipped folder?"}
    B -->|"no"| Z0["exit 0"]
    B -->|"yes"| C["record_edit: marker file<br/>for this session"]
    C --> D{"ruff found?<br/>.venv then PATH"}
    D -->|"yes"| D1["ruff check --output-format concise<br/>ruff format --check"]
    D -->|"no"| E
    D1 --> E{"ty found?"}
    E -->|"yes"| E1["ty check file"]
    E -->|"no"| F
    E1 --> F{"tests_for finds tests<br/>and python or python3 found?"}
    F -->|"yes"| F1["python -m pytest -q -x<br/>on those test files"]
    F -->|"no"| G
    F1 --> G{"any failures?"}
    G -->|"no"| Z0
    G -->|"yes"| Z2["exit 2, failures on stderr"]
```

The pieces:

- **Record first, check second.** The edit is recorded for the Stop hook before any check runs ([`hooks/gate.py::240`](../hooks/gate.py#L240)). If recording fails, the checks still run and only the Stop review loses that file ([`hooks/gate.py::481`](../hooks/gate.py#L481)).
- **The project's own tools.** [`hooks/gate.py::389`](../hooks/gate.py#L389) looks for `.venv/bin/<name>` (or `Scripts\<name>.exe` on Windows), then `PATH`. It never installs anything, and a tool that isn't found is skipped, not reported. For the interpreter that runs the tests it tries `python`, then `python3` ([`hooks/gate.py::504`](../hooks/gate.py#L504)), because many systems have no `python` command.
- **Which tests.** [`hooks/gate.py::436`](../hooks/gate.py#L436) picks the edited file itself if it is a test (`test_*.py` or `*_test.py`, [`hooks/gate.py::432`](../hooks/gate.py#L432)), else `test_<name>.py` or `<name>_test.py` next to the module, in its own `tests/` folder (where `test_<name>_*.py` counts too, for behaviour specs), or anywhere under a top-level `tests/` or `test/`. It does not import anything or ask pytest to collect.
- **The checks.** ruff check with concise output ([`hooks/gate.py::487`](../hooks/gate.py#L487)), ruff format check ([`hooks/gate.py::492`](../hooks/gate.py#L492)), ty ([`hooks/gate.py::499`](../hooks/gate.py#L499)) and pytest with `-x` and the cache plugin off. Each step has a 60-second limit ([`hooks/gate.py::110`](../hooks/gate.py#L110)), and the hook's own limit is 300 seconds, so four slow steps can't hit the hook timeout.
- **Two pytest exits are not failures.** Exit 5 means no tests were collected, and "No module named pytest" means the interpreter has no pytest to run them with ([`hooks/gate.py::517`](../hooks/gate.py#L517), [`hooks/gate.py::519`](../hooks/gate.py#L519)).
- **Feedback.** Failures are joined, each trimmed to its last 3,000 characters ([`hooks/gate.py::109`](../hooks/gate.py#L109), [`hooks/gate.py::428`](../hooks/gate.py#L428)), and printed to stderr with exit 2 ([`hooks/gate.py::530`](../hooks/gate.py#L530)). The message tells Claude to fix them or say why not, and that failing tests are expected while it writes tests before code.

Subprocesses run with fixed tool paths, file paths as the only arguments, and no shell ([`hooks/gate.py::400`](../hooks/gate.py#L400)).

### Scripts: the dangerous-code scan

An `Edit` or `Write` of a `.sh`, `.bash`, `.ps1`, `.psm1` or `.psd1` file goes to [`hooks/gate.py::599`](../hooks/gate.py#L599) instead of `edit`. It loads [`hooks/script_scan.py`](../hooks/script_scan.py) by file path ([`hooks/gate.py::545`](../hooks/gate.py#L545)), so the scanner is one stdlib-only module that both the hook and CI run, and its rules from [`hooks/script-danger-rules.toml`](../hooks/script-danger-rules.toml).

```mermaid
flowchart TB
    accTitle: How the dangerous-code scan checks one script edit
    accDescr: The steps gate.py edit_script and script_scan.py take after an edit of a shell or PowerShell script, and which findings block Claude.

    A["PostToolUse: Edit or Write<br/>of a .sh .bash .ps1 .psm1 .psd1"] --> B{"PYTHON_DEV_TOOLKIT_SKIPS_SCRIPT_SCAN<br/>= true?"}
    B -->|"yes"| Z0["exit 0"]
    B -->|"no"| C["decode: UTF-16 or UTF-8 BOM, else UTF-8"]
    C --> D["suppressions: allow[ID] reason<br/>on the line or the line above"]
    D --> E["raw rules on each physical line"]
    D --> F["logical lines: comments dropped,<br/>continuations joined;<br/>PowerShell normalized"]
    F --> G["normalized rules on each logical line"]
    E --> H{"worst unsuppressed finding"}
    G --> H
    H -->|"high or critical"| Z2["exit 2: findings and<br/>linter warnings on stderr"]
    H -->|"medium, or linter warnings"| Z1["exit 0 with additionalContext"]
    H -->|"none"| Z0
```

- **Rules are data.** Each `[[rule]]` has an id (`SH001` to `SH013`, `PS001` to `PS013`), a shell, a severity (`medium`, `high`, `critical`), a stage and a Python regex. [`hooks/script_scan.py::95`](../hooks/script_scan.py#L95) refuses the whole file, with exit 2 from the hook and the CLI, when an entry has an unknown shell, severity or stage, a malformed id, a regex that doesn't compile, or the same id and pattern twice. Two entries may share an id with different patterns and severities (`SH002`, `PS006`: deleting `/` is critical, deleting an unguarded `$VAR/` is high).
- **Two stages.** `normalized` rules see logical lines from [`hooks/script_scan.py::203`](../hooks/script_scan.py#L203): full-line comments and PowerShell `<# #>` blocks dropped, lines ending in `\` or a backtick joined, keeping the first line's number. For PowerShell the line is then lower-cased, backticks inside words are removed and the common aliases are expanded ([`hooks/script_scan.py::232`](../hooks/script_scan.py#L232), [`hooks/script_scan.py::46`](../hooks/script_scan.py#L46)). `raw` rules see each physical line as written; only `PS009` (obfuscation by backticks or string-built names) needs that, since normalizing would remove the very thing it looks for.
- **One finding per rule per line.** [`hooks/script_scan.py::238`](../hooks/script_scan.py#L238) keeps the worst severity when both entries of a rule match the same line.
- **Suppressions.** [`hooks/script_scan.py::173`](../hooks/script_scan.py#L173) reads `# python-dev-toolkit: allow[ID, ...] reason`. Without a reason it does not apply and adds `SCAN003`. A suppressed finding is kept, marked suppressed, and printed, so CI shows every one.
- **Scanner findings.** `SCAN001` (file over 1 MB, not scanned), `SCAN002` (unreadable) and `SCAN003` are medium, so they never block.
- **Linters ride along.** [`hooks/gate.py::571`](../hooks/gate.py#L571) adds ShellCheck warnings (`--severity=warning`) or PSScriptAnalyzer warnings (through `pwsh`, [`hooks/gate.py::536`](../hooks/gate.py#L536) seconds) when the tool is installed. Their warnings never block on their own; a missing tool or a timeout adds nothing.
- **The CLI.** [`hooks/script_scan.py::381`](../hooks/script_scan.py#L381) scans files and folders for CI: exit 1 on a high or critical finding, exit 2 on a usage error, `--exclude` globs on the path relative to the current folder, `--ignore-suppressions` for scripts someone else wrote, `--list FILE` to write the scanned scripts for the linters, `::error`/`::warning` annotations and a Markdown table in `GITHUB_STEP_SUMMARY` under GitHub Actions. The composite action [`actions/script-scan/action.yml`](../actions/script-scan/action.yml) runs it, then ShellCheck (its archive checked against [`actions/script-scan/action.yml::70`](../actions/script-scan/action.yml#L70)) and PSScriptAnalyzer over the listed files in warn mode, and only then fails the job with the scanner's exit code ([`actions/script-scan/action.yml::129`](../actions/script-scan/action.yml#L129)), so the warnings show even when the scan fails.

### Commands: the scan before a command runs

[`hooks/gate.py::1034`](../hooks/gate.py#L1034) runs on `PreToolUse` for `Bash`, `PowerShell`, `Edit` and `Write`. For a command it scans the text with `scan_text`, then each script the command runs, found by [`hooks/gate.py::776`](../hooks/gate.py#L776): the command is split on `&&`, `||`, `;`, `|` and new lines ([`hooks/gate.py::682`](../hooks/gate.py#L682)), each part with `shlex` (POSIX rules for `Bash`, Windows rules for `PowerShell`), and [`hooks/gate.py::730`](../hooks/gate.py#L730) picks the file out of `bash`/`sh`/`zsh`/`dash` (skipping their options, and nothing after `-c`), `source`, `.`, `&`, `pwsh`/`powershell` with `-File` or a `.ps1`, or a first word ending in a script extension, after any `VAR=value`, `sudo`, `env` or `exec` in front. A script handed to an interpreter is read as that interpreter reads it, through `scan_file`'s `shell` argument, so `bash install` is a shell script. A part `shlex` can't split is skipped; the text scan still covers it. Nothing is expanded or run.

```mermaid
flowchart TB
    accTitle: How the run-time scan answers one command
    accDescr: The steps gate.py pre_run takes before a Bash or PowerShell command, from the guard to the deny, ask or note it prints.

    A["PreToolUse: Bash or PowerShell"] --> B{"names an allow file?"}
    B -->|"yes"| X["deny: SCAN004"]
    B -->|"no"| C["scan the command text,<br/>its own suppressions ignored"]
    C --> D["find and scan the scripts it runs,<br/>their suppressions ignored"]
    D --> E["drop findings the session<br/>allows for that file and hash"]
    E --> F{"worst finding left"}
    F -->|"critical"| X2["deny"]
    F -->|"high"| Q["ask the user"]
    F -->|"medium"| N["note for Claude"]
    F -->|"none"| Z["no output"]
```

- **Never allow.** The answers are deny, ask, `additionalContext` or nothing ([`hooks/gate.py::1694`](../hooks/gate.py#L1694)), so the hook can only add caution to the user's permission rules. Any failure, such as a bad rules file, prints an ask with the error ([`hooks/gate.py::1135`](../hooks/gate.py#L1135)).
- **The reason.** [`hooks/gate.py::919`](../hooks/gate.py#L919) lists up to five findings, worst first, each with `(file:line)` or `(command)`, then `, and N more`.
- **Nothing can allow itself.** Suppressions in the command's own text and in the scripts it runs are ignored ([`hooks/gate.py::962`](../hooks/gate.py#L962)), through the `ignore_suppressions` argument of `scan_text` and `scan_file`. A downloaded script's author wrote its comments too. They still count after an edit and in CI, where the diff shows who added them.
- **Session allows for scripts.** `/python-dev-toolkit:allow-for-session script <path>` goes to [`hooks/gate.py::1814`](../hooks/gate.py#L1814), which scans the file, its suppressions ignored, and, when it has high or critical findings, appends its resolved path, SHA-256 and those rule ids to [`hooks/gate.py::654`](../hooks/gate.py#L654) in the session folder. [`hooks/gate.py::868`](../hooks/gate.py#L868) drops a script's findings only for the same path and the same hash, so an edited file is checked again. `list` shows the entries and `clear` deletes the file.
- **The guard.** [`hooks/gate.py::880`](../hooks/gate.py#L880) denies a command that names either allow file or a `session-allowed-*` glob ([`hooks/gate.py::656`](../hooks/gate.py#L656)) and could write it: a redirect into it ([`hooks/gate.py::661`](../hooks/gate.py#L661)), `sed -i` or `-OutFile` ([`hooks/gate.py::676`](../hooks/gate.py#L676)), or a writing command or interpreter as the first word of any part of the command, subshells included ([`hooks/gate.py::667`](../hooks/gate.py#L667)). Reading the files, searching for their names or naming them in a commit message goes through. An `Edit` or `Write` inside [`hooks/gate.py::197`](../hooks/gate.py#L197) is caught by [`hooks/gate.py::908`](../hooks/gate.py#L908). Both give `SCAN004`, critical, which no suppression or session allow covers.
- **Two hooks on `Bash`.** `secret-scan` and `pre-run` both run before a `Bash` call. Claude Code runs them in parallel and takes the strictest answer.

Tested in [`tests/test_gate.py::1193`](../tests/test_gate.py#L1193), [`tests/test_gate.py::1378`](../tests/test_gate.py#L1378) and [`tests/test_gate.py::1477`](../tests/test_gate.py#L1477).

### A downloaded skill: the check before installing it

`/python-dev-toolkit:vet-skill <folder>` ([`commands/vet-skill.md`](../commands/vet-skill.md)) has Claude run [`hooks/skill_vet.py`](../hooks/skill_vet.py) on a folder that is on disk and not installed yet, and pass the report on. No hook runs it. It also works alone from a terminal: `python3 -I hooks/skill_vet.py [--show-text] [--all] PATH`, or with `--expect FINGERPRINT` to compare a copy.

- **It only reads.** [`hooks/skill_vet.py::1278`](../hooks/skill_vet.py#L1278) walks the folder with `lstat`, opens regular files only, and never follows a link. It loads `script_scan.py` by path, and `python3 -I` keeps a planted module out of the import path.
- **It fails closed.** A file it can't judge is a finding of severity `review` ([`hooks/skill_vet.py::1091`](../hooks/skill_vet.py#L1091)), and so is one that is too big or unreadable. A file whose patterns take over [`hooks/skill_vet.py::59`](../hooks/skill_vet.py#L59) seconds is `high`, and what was found by then is kept. Exit 0 means only text and data with nothing worse than a note.
- **Three kinds of checks.** Structure: front matter keys ([`hooks/skill_vet.py::701`](../hooks/skill_vet.py#L701)), manifests ([`hooks/skill_vet.py::776`](../hooks/skill_vet.py#L776)), files that act by themselves ([`hooks/skill_vet.py::184`](../hooks/skill_vet.py#L184)). Text that hides ([`hooks/skill_vet.py::574`](../hooks/skill_vet.py#L574), [`hooks/skill_vet.py::614`](../hooks/skill_vet.py#L614)). Patterns: its own table ([`hooks/skill_vet.py::245`](../hooks/skill_vet.py#L245)) and the shell and PowerShell rules of `script_scan.py`, on every line of every text file ([`hooks/skill_vet.py::834`](../hooks/skill_vet.py#L834)).
- **Encoded text is joined first.** [`hooks/skill_vet.py::908`](../hooks/skill_vet.py#L908) reads strings next to each other as one, so a block cut into short pieces counts as much as a long line, and [`hooks/skill_vet.py::888`](../hooks/skill_vet.py#L888) tells it from a list of words by its mix of letters and digits, one stretch at a time, so ordinary words around a block don't dilute it ([`hooks/skill_vet.py::899`](../hooks/skill_vet.py#L899)).
- **The run step matters more than the disguise.** Number lists and ciphers have no end of forms, so `VET010` looks for what turns them into running code: the plain calls, a call looked up under a name built from pieces, and, as a note, a script that runs a file it wrote ([`hooks/skill_vet.py::983`](../hooks/skill_vet.py#L983)). A long list of numbers in a data file is one for a reader ([`hooks/skill_vet.py::959`](../hooks/skill_vet.py#L959)).
- **Files the text names come from paths, not wording.** [`hooks/skill_vet.py::1210`](../hooks/skill_vet.py#L1210) matches every path-like word in the Markdown with the files a person has to read, so a new way to say "run this" changes nothing.
- **The fingerprint covers what was read.** [`hooks/skill_vet.py::1354`](../hooks/skill_vet.py#L1354) hashes each file's path and SHA-256, taken from the same read as the check ([`hooks/skill_vet.py::1144`](../hooks/skill_vet.py#L1144)). There is none when part of the folder is out of sight (unreadable, a `.git` folder, a link that leads outside), and `--expect` ([`hooks/skill_vet.py::1370`](../hooks/skill_vet.py#L1370)) takes only a whole value.
- **Disguises are undone first.** The patterns run on the text without its hidden characters, on whole paragraphs for sentences that run over a line end ([`hooks/skill_vet.py::859`](../hooks/skill_vet.py#L859)), and again on JSON strings and Markdown entities once decoded ([`hooks/skill_vet.py::1029`](../hooks/skill_vet.py#L1029)).
- **The report is safe to read.** It never quotes the files without `--show-text`, names are escaped and quoted ([`hooks/skill_vet.py::545`](../hooks/skill_vet.py#L545)), and each section is sorted worst first and capped ([`hooks/skill_vet.py::1389`](../hooks/skill_vet.py#L1389)), so a flood of findings can't bury one. The command tells Claude not to open the folder's files.

Its limits are in [`SECURITY.md::158`](../SECURITY.md#L158), and the `KnownMisses` tests hold some of them. Tested in [`tests/test_skill_vet.py`](../tests/test_skill_vet.py).

### An installed skill: the question before its code runs

With `PYTHON_DEV_TOOLKIT_ASKS_BEFORE_SKILL_CODE=true` in the user's own settings, [`hooks/gate.py::1006`](../hooks/gate.py#L1006) adds a second question to `pre-run`, answered by [`hooks/skill_code.py`](../hooks/skill_code.py): does this command run code from an installed skill or plugin folder that the user hasn't approved as it is now?

```mermaid
flowchart TB
    accTitle: How the question about skill code answers one command
    accDescr: The steps skill_code_decision and skill_code.py take before a Bash or PowerShell command, from the switch to an ask, a deny or nothing.

    A["PreToolUse: Bash or PowerShell"] --> B{"switch on in the<br/>user's settings?"}
    B -->|"no"| Z["nothing added"]
    B -->|"yes"| C{"could it write<br/>the approvals?"}
    C -->|"yes"| X["deny"]
    C -->|"no"| D{"runs or copies out code<br/>from a skill folder?"}
    D -->|"no"| Z
    D -->|"yes, or can't tell"| E["take the folder's fingerprint"]
    E --> F{"same as the<br/>approved one?"}
    F -->|"yes"| Z
    F -->|"no"| Q["ask the user"]
```

- **It judges where code comes from, not what it looks like.** [`hooks/skill_code.py::380`](../hooks/skill_code.py#L380) splits the command into its simple commands ([`hooks/skill_code.py::538`](../hooks/skill_code.py#L538)), here-documents taken out first ([`hooks/skill_code.py::509`](../hooks/skill_code.py#L509)). It follows `cd`, subshells, pipes, loops and variables set in the same command. After an `if`, a `case` or `||` it keeps every value and every skill folder the branches could have left, since it can't tell which one ran. [`hooks/skill_code.py::244`](../hooks/skill_code.py#L244) maps each path to the skill or plugin that holds it, links resolved. [`hooks/skill_code.py::956`](../hooks/skill_code.py#L956) decides what each program does with it: one that only reads or edits files is quiet ([`hooks/skill_code.py::107`](../hooks/skill_code.py#L107), [`hooks/skill_code.py::120`](../hooks/skill_code.py#L120)), any other that names the folder counts as running it, and a skill folder it can't tell counts too.
- **It answers in time or asks.** Claude Code runs a command whose hook ran out of time, so the reader stops after 2 seconds ([`hooks/skill_code.py::34`](../hooks/skill_code.py#L34)), the fingerprints of one command share 4 ([`hooks/skill_code.py::36`](../hooks/skill_code.py#L36)), an alarm ends the whole question after 7 ([`hooks/skill_code.py::1359`](../hooks/skill_code.py#L1359); Windows has none), and what wasn't read asks. The script scan goes first ([`hooks/gate.py::1124`](../hooks/gate.py#L1124)), so it can still stop the command.
- **An approval is a fingerprint.** `/python-dev-toolkit:approve-skill` goes to [`hooks/skill_code.py::1471`](../hooks/skill_code.py#L1471), which saves the same value `vet-skill` prints in the plugin's data folder ([`hooks/skill_code.py::1378`](../hooks/skill_code.py#L1378)). Any file added, removed or edited gives another value, `__pycache__` included, so changed code asks again.
- **Only the user can give one.** The event fires only for a typed command. A hosted run (`claude -p`) is refused ([`hooks/skill_code.py::1478`](../hooks/skill_code.py#L1478)), because Claude could start one, and [`hooks/skill_code.py::832`](../hooks/skill_code.py#L832) finds commands that could write the file or type the command for the user.
- **A project can't turn it off.** [`hooks/skill_code.py::192`](../hooks/skill_code.py#L192) reads the user's settings file itself, since a project's `env` block overrides the environment a hook sees, and the question ignores the script scan's switch, which a project can set.
- **Commands a skill runs while it loads** never reach `PreToolUse`. [`hooks/gate.py::1054`](../hooks/gate.py#L1054) puts them through the same [`hooks/gate.py::1103`](../hooks/gate.py#L1103). `PreSkillShellCommand` takes a deny and no question, so an ask becomes a deny there.
- **Off means off.** With the switch off, both parts return before they look at the command, and the two hook files keep an older Claude Code from losing the other hooks. The new event has no `onFailure` setting for the same reason: a missing `python3` must not block a skill for someone who never turned this on.

Its limits are in [`SECURITY.md::222`](../SECURITY.md#L222). Tested in [`tests/test_skill_code.py`](../tests/test_skill_code.py).

### Markdown: the diagram check

[`hooks/diagram_check.py`](../hooks/diagram_check.py) checks Mermaid diagrams against the readability checklist in the `architecture-diagrams` skill ([`skills/architecture-diagrams/SKILL.md::133`](../skills/architecture-diagrams/SKILL.md#L133)). Like the script scan, it is one standard-library module with a `check` command for CI ([`hooks/diagram_check.py::824`](../hooks/diagram_check.py#L824)) and functions the hooks can import ([`hooks/diagram_check.py::731`](../hooks/diagram_check.py#L731)).

- **What it reads.** Every ```` ```mermaid ```` fence in `.md` and `.mdx` files, and whole `.mmd` files ([`hooks/diagram_check.py::167`](../hooks/diagram_check.py#L167)). In a `.src.md` file, the builder's double-brace references become their bare path first ([`hooks/diagram_check.py::162`](../hooks/diagram_check.py#L162)).
- **How it parses.** Line by line, not with a Mermaid grammar: quoted label text is numbered out of the way ([`hooks/diagram_check.py::333`](../hooks/diagram_check.py#L333)), then each statement is walked node, arrow, node ([`hooks/diagram_check.py::359`](../hooks/diagram_check.py#L359)), so `a & b --> c --> d` counts three edges. A line it can't read is a `DG000` warning naming the line, never a crash.
- **The rules.** `DG001` to `DG012`, one per checkable checklist item ([`hooks/diagram_check.py::67`](../hooks/diagram_check.py#L67)). Errors: no `accTitle` or `accDescr`, over 15 nodes or 20 edges, an unlabelled or two-way arrow, a subgraph without a `System:`, `Container:`, `Layer:`, `Deployment:` or `Trust:` label, and the diagram types and settings GitHub renders badly. Warnings: a node with no `[type]` line, a wide `LR` layout, `style` lines or colours with no key table, more than 5 sequence participants, and no prose after the diagram. Every arrow needs a label only in an architecture-style flowchart (one with a subgraph or a recipe `classDef`); in a process flowchart only the arrows leaving a decision do ([`hooks/diagram_check.py::592`](../hooks/diagram_check.py#L592)).
- **The render check.** With `--render` and the `mermaid` CLI (npm package `mermaid` 13.0.0) it renders each block: `DG100` when that fails, `DG101` when the font size the SVG declares, times 900, divided by its `viewBox` width is under 12 px ([`hooks/diagram_check.py::681`](../hooks/diagram_check.py#L681)). Without the CLI it prints a note and skips both.
- **Exceptions.** `%% python-dev-toolkit: allow[DG002] reason` inside a block turns that rule off for that block; without a reason it is a `DG000` error and does not apply ([`hooks/diagram_check.py::228`](../hooks/diagram_check.py#L228)).
- **In the edit hook.** An `Edit` or `Write` of a `.md`, `.mdx` or `.mmd` file goes to [`hooks/gate.py::1173`](../hooks/gate.py#L1173) instead of `edit` ([`hooks/gate.py::2333`](../hooks/gate.py#L2333)), after the hooks' off switch, so `PYTHON_DEV_TOOLKIT_HOOKS_IS_ON=false` turns it off with the Python checks. It loads the checker by path ([`hooks/gate.py::1150`](../hooks/gate.py#L1150)), skips a file with no Mermaid block, runs the static rules and the render check when a `mermaid` CLI is on `PATH`, and prints the findings as `additionalContext`. It always exits 0, so a diagram mid-draft never blocks an edit, and it fails open if the checker raises. A Markdown edit never reaches `edit()`, so it is not recorded for the Stop review.
- **Exit codes.** 0 with no errors (warnings allowed), 1 with any error, 2 on a usage error, as for the script scan. Its tests, [`tests/test_diagram_check.py`](../tests/test_diagram_check.py), run each fixture in `tests/fixtures/diagrams/bad/` (one rule each, named on its first line) and expect the good fixtures and the skill's recipes to pass.

## 12. The Stop hook: one review per state of the code

[`hooks/gate.py::1263`](../hooks/gate.py#L1263) decides whether Claude may stop. It asks for a review only when all of these hold:

1. Python files were edited in this session through Edit or Write ([`hooks/gate.py::245`](../hooks/gate.py#L245)).
2. Some of them still differ from `HEAD`, including new, deleted and renamed files ([`hooks/gate.py::1228`](../hooks/gate.py#L1228)). Outside git, every edited file that still exists counts.
3. Some of those files are **pending**: they have no reviewed snapshot, or their bytes differ from it ([`hooks/gate.py::290`](../hooks/gate.py#L290)). The state is one snapshot per file, not one fingerprint for the whole set, so after a review an edit to one file makes only that file pending.
4. The pending files changed by at least `PYTHON_DEV_TOOLKIT_REVIEW_MIN_LINES` lines (default 5) in total: lines added plus lines removed, counted against each file's last reviewed snapshot, else its content at `HEAD`, else nothing ([`hooks/gate.py::349`](../hooks/gate.py#L349), [`hooks/gate.py::370`](../hooks/gate.py#L370)). A smaller change lets Claude stop, records nothing and stays pending, so later edits add to it. `0` reviews every change.

Then it prints a block decision ({{hooks/gate.py|print(json.dumps({"decision": "block", "reason": reason}))}}). The reason names only the pending files, lists the files reviewed earlier and unchanged (not to be reviewed again), and tells Claude to run `python-dev-toolkit:ai-code-validator` on them with the user's request as the spec, using the exact `gate.py validate` command it gives (with `--project`, so it works from any working directory) ([`hooks/gate.py::1254`](../hooks/gate.py#L1254)). A file that has a snapshot was reviewed earlier in the session, so its review is a **re-check**: the reason says so, asks Claude to tell the validator which earlier findings the edits were meant to fix and to have it verify each one and review only what changed since ([`hooks/gate.py::296`](../hooks/gate.py#L296)). When some files are re-checks and some are new, it names each group. Claude is told to fix the gaps that belong to this task and tell the user about any it leaves. With `PYTHON_DEV_TOOLKIT_MUTMUT=1` the reason also asks for mutmut ([`hooks/gate.py::1293`](../hooks/gate.py#L1293)).

**A review in flight does not block.** Claude Code starts the validator in the background, so Claude ends its turn to wait, and the Stop hook used to block that turn: three of five blocks in a real session came 5 to 38 s after Claude had started a validator, each costing a turn that said "still waiting". `review-start` ([`hooks/gate.py::1334`](../hooks/gate.py#L1334)) runs on SubagentStart for the validator. It creates `inflight/<agent_id>/` and keeps each pending file as it is at that moment. While a record younger than 15 minutes exists ([`hooks/gate.py::318`](../hooks/gate.py#L318)), `stop` lets Claude stop without a block and without recording anything ([`hooks/gate.py::1273`](../hooks/gate.py#L1273)). `review-stop` ([`hooks/gate.py::1417`](../hooks/gate.py#L1417)) runs on SubagentStop and moves those snapshots into `reviewed-files/`, so a review counts as done when the validator ends, and for the state it was started on. A file edited after the start stays pending and is re-checked later. A validator that ended with an empty final message records nothing, unless it handed its report back with the `SubagentHandback` tool ([`hooks/gate.py::1407`](../hooks/gate.py#L1407)). A subagent that reports that way, as subagents do in auto mode, ends on the tool call rather than on words, so its `last_assistant_message` is empty although Claude got the report. `review-stop` then reads the end of the validator's transcript (`agent_transcript_path`) and counts the review when it finds a `SubagentHandback` call with a non-empty `message` whose result is not an error ([`hooks/gate.py::1381`](../hooks/gate.py#L1381)). Without that check the review went unrecorded and the Stop hook asked for a second one. If the two events carry different ids, the only review in flight is used. If the events never arrive, nothing changes from before: there is no record, so the hook blocks and accepts as described next. The payload fields come from the hooks reference (`agent_id`, `agent_type`, `last_assistant_message`, `agent_transcript_path`); that the events fire for background subagents and that the ids match are not documented, so the code does not rely on either.

**How it can't loop.** When Claude Code calls the Stop hook again while Claude is already continuing because of a block, the payload has `stop_hook_active: true`. The hook then accepts the review Claude just ran, saves a snapshot of every pending file and lets Claude stop ([`hooks/gate.py::1277`](../hooks/gate.py#L1277)). It asks again only if one of those files changes after that, and by enough lines.

**`gate.py validate`: the evidence in one call.** [`hooks/gate.py::2264`](../hooks/gate.py#L2264) is not a hook. The validator runs it from a shell: `gate.py validate [--session <id>] [--project <dir>] [--] <files>`. It takes arguments, not hook JSON, and runs even with `PYTHON_DEV_TOOLKIT_HOOKS=off`. It never installs anything and exits 0 whenever it printed a report. [`hooks/gate.py::2142`](../hooks/gate.py#L2142) runs these in parallel threads, each with the 60 s step limit: the diff since the last review (with `--session`) or `HEAD`, the changed modules' tests with `-W error`, ruff with the extra rules, `ruff format --check`, `ty check`, and a PyPI lookup of each dependency added to `pyproject.toml` since `HEAD`. Then it runs the whole suite, only if the module tests passed. Every step ends as `passed`, `failed` with the output, or `not run: <reason>` (tool missing, timed out, no network, no tests): a step is `passed` only if it ran and exited cleanly ([`hooks/gate.py::2002`](../hooks/gate.py#L2002)). The report starts with `gate validate report v1`.

```mermaid
stateDiagram-v2
    accTitle: State diagram for one session's Stop review
    accDescr: The states the Stop hook moves a session through, from no edits to a recorded review, and which events move it.

    [*] --> NoEdits
    NoEdits --> Edited: .py edited
    Edited --> Committed: files match HEAD
    Committed --> Edited: edited again
    Edited --> Blocked: Stop, pending, big enough
    Blocked --> Reviewed: Stop with stop_hook_active
    Edited --> InFlight: validator starts
    Blocked --> InFlight: validator starts
    InFlight --> Reviewed: stops with a report
    InFlight --> Edited: ends with no report
    InFlight --> InFlight: Stop allowed
    Reviewed --> Edited: a reviewed file changes
    Reviewed --> Reviewed: Stop, nothing pending
    NoEdits --> NoEdits: Stop allowed
    Committed --> Committed: Stop allowed
```

**Reading git safely.** `changed_files` asks `git rev-parse --show-toplevel` whether this is a git repo, then runs `git status --porcelain -z --untracked-files=all -- <edited paths>` ([`hooks/gate.py::1237`](../hooks/gate.py#L1237)). The `-z` output gives raw paths, so names with spaces or non-ASCII letters are not quoted or escaped. A rename or copy entry is followed by its original path, which the loop skips ([`hooks/gate.py::1224`](../hooks/gate.py#L1224)). Paths are compared after `resolve()` against the repo's top level, so a project that is a subfolder of a repo works.

**What "reviewed" means.** The hook can't see whether the validator ran; it trusts that Claude acted on the block. "Reviewed" means "Claude was asked once for this state of this file and chose to stop". That trade keeps the hook simple and loop-free; see [section 18](#18-known-limits-and-sharp-edges).

## 13. Session state on disk

All state lives under `CLAUDE_PLUGIN_DATA/gate/`, or the system temp folder's `python-dev-toolkit/gate/` when the variable is missing ([`hooks/gate.py::200`](../hooks/gate.py#L200)). [`hooks/gate.py::206`](../hooks/gate.py#L206) creates one folder per session:

```text
$CLAUDE_PLUGIN_DATA/gate/
  <session_id>/                 # only letters, digits, - and _ kept; "unknown" if empty
    edited/
      <sha256 of the path>      # one marker per edited file; its content is the absolute path
    reviewed-files/
      <sha256 of the path>      # one JSON snapshot per reviewed file: path, sha256, content
    inflight/
      <agent_id>/               # a validator that started and has not stopped; same snapshots,
        <sha256 of the path>    # moved to reviewed-files/ when it stops, deleted after 15 minutes
    session-allowed-tools.json  # MCP tools the user allowed for this session (the command or the
                                # mod's "Yes, for this session"); a JSON list of
                                # mcp__server__tool, mcp__server__* or Artifact
    session-allowed-scripts.json # scripts the user let through with `script <path>`; a JSON list
                                # of {path, sha256, rules}
```

Claude must not write these two allow files itself, so the run-time scan's `SCAN004` guard denies a command that names them and could write them, and an `Edit` or `Write` anywhere under this folder ([section 11](#11-the-edit-hook-checks-after-every-python-edit)).

- **One marker file per edited path** ([`hooks/gate.py::241`](../hooks/gate.py#L241)). Claude can run several edits at once, and so several edit hooks at once. With one file per path there is no read-modify-write of a shared file, so no edit's record can overwrite another's. An earlier version kept one JSON file per session and lost edits under parallel hooks; a test run found it and commit `6b89ba9` replaced it.
- **Atomic writes with a temp file of their own** ([`hooks/gate.py::228`](../hooks/gate.py#L228)): `mkstemp` in the same folder, then `os.replace`, so two writers never share a temp name and a reader never sees half a file.
- **Cleanup by age.** Every call removes session folders older than seven days ([`hooks/gate.py::108`](../hooks/gate.py#L108)) and touches its own folder so an active session never ages out ([`hooks/gate.py::224`](../hooks/gate.py#L224)).

## 14. The three layers of validation, together

The toolkit checks AI-written Python at three points, each catching what the one before can't:

| Layer | When | Where | Catches | Cost |
|---|---|---|---|---|
| 1. Gap tests first | Before the code exists | `ai-code-test-gaps`, "Writing new code" | Missing failure paths, boundaries, timeouts, concurrency, time and money cases | Claude's time, only when the skill is loaded |
| 2. Edit checks | After every `.py` edit | PostToolUse hook | Lint, format, type errors, the module's tests going red | Under a second on a small module |
| 3. Fresh-context review | Once per state of a file, and only for changes of 5 lines or more, before Claude stops | Stop hook + validator agent | Weak oracles, mocked-away behaviour, invented APIs, edited tests, spec drift | One subagent run per changed state |

```mermaid
flowchart TB
    accTitle: The three layers of validation in one change
    accDescr: Where each layer of validation runs while Claude turns a user request into code, and where each sends Claude back to fix it.

    Req["User request<br/>= the spec"] --> L1["Layer 1<br/>gap tests from the spec"]
    L1 --> Code["Claude writes code"]
    Code --> L2["Layer 2<br/>ruff, ty, module tests<br/>after each edit"]
    L2 -->|"exit 2: fix"| Code
    L2 -->|"all pass"| Done["Claude wants to stop"]
    Done --> L3["Layer 3<br/>ai-code-validator,<br/>fresh context"]
    L3 -->|"gaps: fix"| Code
    L3 -->|"done"| Stop["Stop, with gaps<br/>fixed or reported"]
```

The layers are independent: layer 2 and 3 run without the skill being loaded, and layer 1 works with the hooks off. The design choice behind layer 3 is that a model reviewing its own change in the same context tends to agree with itself; a subagent that starts with only the diff and the spec does not share that context.

## 15. How it works with `code-health`

`code-health` is a separate plugin in the same marketplace ([`.claude-plugin/marketplace.json::18`](../.claude-plugin/marketplace.json#L18)), with its own MCP server and its own reference. The two plugins share no code. The link is one-way and only in prose: `code-health`'s skills hand test gaps to this toolkit when it is installed.

- [`plugins/code-health/skills/code-health-review/SKILL.md::61`](../plugins/code-health/skills/code-health-review/SKILL.md#L61) tells Claude to follow `/python-dev-toolkit:ai-code-test-gaps` for a function that got more complex, and to ask the `ai-code-validator` agent for a review, noting that the Stop hook may already have asked.
- [`plugins/code-health/skills/hotspot-triage/SKILL.md::55`](../plugins/code-health/skills/hotspot-triage/SKILL.md#L55) does the same for hotspot refactors.

In CI the link runs the other way, and as a pinned commit rather than prose: the `ci-checks` template's [`skills/ci-checks/templates/checks.yml::77`](../skills/ci-checks/templates/checks.yml#L77) job runs `code-health`'s composite action, [`plugins/code-health/action/action.yml`](../plugins/code-health/action/action.yml), at the SHA in [`skills/ci-checks/templates/checks.yml::87`](../skills/ci-checks/templates/checks.yml#L87). [`skills/ci-checks/SKILL.md::91`](../skills/ci-checks/SKILL.md#L91) explains warn and fail mode and why the pin is a SHA while the plugins track the latest commit. Moving the pin is a deliberate edit to the template; nothing updates it automatically. [`templates/github-actions/python-checks.yml`](../templates/github-actions/python-checks.yml), the workflow for people outside this marketplace, carries the same pin, and [`tests/test_code_health_action.py::217`](../tests/test_code_health_action.py#L217) fails when the two differ.

So `code-health` measures structure, and `python-dev-toolkit` judges tests. Either works without the other.

## 16. CI

[`.github/workflows/checks.yml`](../.github/workflows/checks.yml) runs on every pull request and every push to `main`, with a read-only token ([`.github/workflows/checks.yml::11`](../.github/workflows/checks.yml#L11)) and every action pinned by SHA with `persist-credentials: false`. The jobs that cover this plugin:

| Job | What it checks for python-dev-toolkit |
|---|---|
| [`.github/workflows/checks.yml::14`](../.github/workflows/checks.yml#L14) | `ruff check` and `ruff format --check` over the repo: templates, `gate.py`, this document's builder |
| [`.github/workflows/checks.yml::34`](../.github/workflows/checks.yml#L34) | No secrets in tracked files or history: gitleaks 8.30.1 (checked against its release checksum) scans the whole history with [`.gitleaks.toml`](../.gitleaks.toml), then [`tests/test_gitleaks_config.py`](../tests/test_gitleaks_config.py) runs the real gitleaks against built-at-runtime secrets and `FAKEFAKEFAKE` fakes |
| [`.github/workflows/checks.yml::61`](../.github/workflows/checks.yml#L61) | The repo's workflows, the ci-checks template workflow and [`templates/github-actions/python-checks.yml`](../templates/github-actions/python-checks.yml) |
| [`.github/workflows/checks.yml::175`](../.github/workflows/checks.yml#L175) | No `version` in any `plugin.json` or the marketplace, so the commit stays the version |
| [`.github/workflows/checks.yml::151`](../.github/workflows/checks.yml#L151) | The tests in `tests/` (`gate.py`, the skill check [`tests/test_skill_vet.py`](../tests/test_skill_vet.py), the diagram checker [`tests/test_diagram_check.py`](../tests/test_diagram_check.py) and the two copies of its checklist [`tests/test_diagram_checklist_sync.py`](../tests/test_diagram_checklist_sync.py), the skill shape [`tests/test_skill_shape.py`](../tests/test_skill_shape.py), the skill evals' runner [`tests/test_evals.py`](../tests/test_evals.py), the `architecture-reference` builder template, `code-health`'s CI action report, the two workflow templates pinning the same commit, and `dev-blog`'s save hook script), run with `unittest` so they need nothing installed |
| [`.github/workflows/checks.yml::112`](../.github/workflows/checks.yml#L112) | The dangerous-code scan over the repo's scripts with [`actions/script-scan/action.yml`](../actions/script-scan/action.yml), from the commit under test ([`.github/workflows/checks.yml::121`](../.github/workflows/checks.yml#L121)), leaving out the dangerous fixtures. Fails on high or critical findings; ShellCheck and PSScriptAnalyzer only warn |
| [`.github/workflows/checks.yml::131`](../.github/workflows/checks.yml#L131) | Every Mermaid diagram in the README, `docs/`, `plugins/` and `skills/` (and the checker's good fixtures) passes [`hooks/diagram_check.py`](../hooks/diagram_check.py) with `--render`, using the `mermaid` 13.0.0 CLI installed by `npm ci --ignore-scripts` from [`.github/diagram-render/package-lock.json`](../.github/diagram-render/package-lock.json) on the runner's Node. `investigations/` and the generated `ARCHITECTURE.md` copies are left out. Fails on errors, prints warnings |
| [`.github/workflows/checks.yml::164`](../.github/workflows/checks.yml#L164) | This document and the skill-writing guidelines are current, every code reference resolves, and every contents entry points at a heading |

The `codehealth` job covers the other plugin only. The [`.github/workflows/checks.yml::97`](../.github/workflows/checks.yml#L97) job runs `code-health`'s CI action on this repo's own changes, from the commit under test ([`.github/workflows/checks.yml::107`](../.github/workflows/checks.yml#L107)), in warn mode: it reports in the job summary and never fails the run. The `hooks` job runs `gate.py` as Claude Code does, with hook JSON on stdin and a `PATH` holding only stand-in tools, so far for how the edit hook finds Python. Other hook behaviour is still tested by piping sample payloads into `gate.py` before pushing, as the README says, and the separate `claude-plugin-sandbox` repository holds scenario runs for a signed-in Claude Code.

## 17. Extending the toolkit

**Add a skill.** Read [Writing skills for weak coding agents](writing-skills-for-weak-agents.md) first, and run its pre-ship checklist before you merge. Create `skills/<name>/SKILL.md` with `name` and a `description` that leads with "Use when..." and the user's words. Follow the shape in [section 4](#4-skills-how-they-trigger-and-the-shape-they-share): read the project first, steps, check before you finish, dos and don'ts, versions. Put copyable files in `templates/` and reference them with `${CLAUDE_PLUGIN_ROOT}`. Then add it to the README's skill table, the descriptions in `plugin.json` and `marketplace.json`, any skill that should point to it, and [section 5](#5-the-skill-map) of this document. Run `claude plugin validate .`.

**Add a standing rule.** Add a bullet to [`hooks/standing-rules.md`](../hooks/standing-rules.md), worded as a fact about the user. Keep the file short, since it is added to every session and every subagent. If the rule shapes what a skill produces, also write it into that skill, so it holds when `PYTHON_DEV_TOOLKIT_RULES` is off.

**Add an edit check.** Add a step in [`hooks/gate.py::463`](../hooks/gate.py#L463) after the ty step: find the tool with `tool()`, run it with `run()`, append to `failures` on a non-zero exit. Keep the rules the existing steps follow: the project's own copy or `PATH`, skip silently when missing, no shell, output through `tail()`. If the step can be slow, check that the steps' worst case stays under the hook timeout in [`hooks/hooks.json::120`](../hooks/hooks.json#L120). Add a test to [`tests/test_gate.py`](../tests/test_gate.py) with a stand-in tool on `PATH`, as the existing tests do with [`tests/test_gate.py::59`](../tests/test_gate.py#L59).

**Add a hook event.** Add the event to `hooks.json` with `gate.py <mode>`, add the mode to `main()`, and decide whether `PYTHON_DEV_TOOLKIT_HOOKS` turns it off (place it after [`hooks/gate.py::2330`](../hooks/gate.py#L2330)) or it gets its own switch (place it before, as `context` does).

**Change what the validator does.** Change the checklist in `ai-code-test-gaps` when the change is about what a review looks for, since the agent, the skill's users and `code-health` all read it. Change [`agents/ai-code-validator.md`](../agents/ai-code-validator.md) only for how it runs as a reviewer: inputs, commands, return format.

Options for where a new piece of behaviour goes, and the recommendation:

| Behaviour | Fits as | Recommendation |
|---|---|---|
| Guidance Claude needs only for some tasks | A skill | Default. Costs nothing until a request matches |
| A rule that must hold in every session | A line in `standing-rules.md` | Only for rules the user has stated as standing; every line costs context in every session and subagent |
| A mechanical check on each edit | A step in `gate.py edit` | Only if it is fast and uses the project's own tools |
| A judgement call on finished work | The validator's checklist (in `ai-code-test-gaps`) | Prefer this over new hook logic: the hook stays a trigger, the skill holds the judgement |

**Recommendation:** put new behaviour in a skill unless it must run without being asked. Hooks are pushed into every session of every repo with the plugin, so they should stay small triggers around tools and skills, not hold judgement themselves.

## 18. Known limits and sharp edges

Found while writing this document or since. The first, seventh and eighth are fixed; the rest are documented with a recommendation.

**1. Fixed: tests were skipped when only `python3` was on `PATH`.** With no project `.venv`, the edit hook looked only for an executable named `python`, so on a machine with `python3` but no `python` (stock Debian and Ubuntu without `python-is-python3`) the module's tests never ran after an edit, silently. Reproduced on 2026-12-12 with a failing test. The hook now falls back to `python3` ([`hooks/gate.py::504`](../hooks/gate.py#L504)), keeping the "project's copy, else `PATH`" order; `sys.executable` was ruled out because it is whatever runs `gate.py`, not the project's interpreter. Regression test: [`tests/test_gate.py::104`](../tests/test_gate.py#L104).

**2. A global ruff applies its defaults to projects that don't use ruff.** When a project has no ruff of its own but one is on `PATH`, the edit hook runs it with ruff's default rules and format, which can fight a project formatted with black at another line length.

**Recommendation:** leave it, and document it. The skills standardise on ruff, the off switch exists for projects that don't, and skipping ruff when the project has no `[tool.ruff]` or `ruff.toml` would also skip it in new projects that rely on ruff's defaults.

**3. Only Edit and Write are tracked.** Files changed through shell commands, notebook edits or other tools are not checked after the edit and are not part of the Stop review. The README and the skill say so.

**4. "Reviewed" is trusted, not verified.** The Stop hook marks a state reviewed when Claude stops again with `stop_hook_active`, whether or not it started the validator. A validator that is running is now tracked (section 12), but a review is still recorded without one when Claude ignores the block.

| Option | Fits because | Trade-off |
|---|---|---|
| Keep trusting Claude, as now | Loop-free by construction, no transcript parsing | A model can skip the review once per state |
| Read the transcript (`transcript_path`) for a validator run before accepting | The payload carries the path | Ties the hook to the transcript format, which can change between Claude Code versions; a missed match would loop or block |

**Recommendation:** keep trusting Claude. The block's reason is explicit, the state is re-checked on every change, and a hook that can block a stop must never be able to loop.

**5. A missing `session_id` shares one folder.** Sessions without an id all write to `gate/unknown/`, so edits from one could trigger a review in another. Claude Code always sends `session_id` today, so this only matters for hand-run tests.

**6. Small doc drift.** The README's layout block lists `hooks.json` as "PostToolUse (Edit, Write) and Stop hooks" and leaves out `standing-rules.md`, and the `ai-code-test-gaps` skill speaks of "two hooks" (it means the two that run its checks). Updated in the README with this document; the skill's wording is accurate for its scope.

**7. Fixed: the plugin's own switches predated the two-way env var rule.** `PYTHON_DEV_TOOLKIT_HOOKS` and `PYTHON_DEV_TOOLKIT_RULES` took `off` and `PYTHON_DEV_TOOLKIT_MUTMUT` took `1`, though each has only two values. The user chose, on 2026-12-14, to add true/false names and keep reading the old ones: `PYTHON_DEV_TOOLKIT_HOOKS_IS_ON`, `PYTHON_DEV_TOOLKIT_RULES_IS_ON` and `PYTHON_DEV_TOOLKIT_MUTMUT_IS_ON`, read by [`hooks/gate.py::155`](../hooks/gate.py#L155) (section 9), with the old names used only when the new one is unset, so no repo that set them changes behaviour. Tested in [`tests/test_gate.py::911`](../tests/test_gate.py#L911). The `code-health` plugin's `CODEHEALTH_GATE=warn|fail` got the same treatment as `CODEHEALTH_GATE_IS_FAIL`.

**8. Fixed: a validator that reported through `SubagentHandback` was not recorded.** In auto mode a subagent hands its report back with the `SubagentHandback` tool, so it ends on that tool call and SubagentStop's `last_assistant_message` is empty. `review-stop` took the empty message as "ended without a report", recorded nothing, and the Stop hook asked for a second review of files the validator had just reviewed. Found on 2026-12-19 while planning the plan-review gate. `review-stop` now also counts a review when the validator's transcript shows a `SubagentHandback` call with a non-empty `message` whose result is not an error ([`hooks/gate.py::1381`](../hooks/gate.py#L1381)). This reads the transcript format, which can change between Claude Code versions (the trade-off limit 4 names), but here a missed match can't loop: it only falls back to the old behaviour, one block and then acceptance on `stop_hook_active`. Not yet seen in a real session: whether a report that auto mode withheld shows as an error result in the transcript. Tests: [`tests/test_gate.py::759`](../tests/test_gate.py#L759).

## 19. Quick index for agents

| If you need to... | Start at |
|---|---|
| Change when a skill triggers | the `description` line of that `SKILL.md` |
| Change what a review looks for | [`skills/ai-code-test-gaps/SKILL.md::78`](../skills/ai-code-test-gaps/SKILL.md#L78) |
| Change the findings report format | [`skills/ai-code-test-gaps/SKILL.md::127`](../skills/ai-code-test-gaps/SKILL.md#L127) |
| Change how the validator runs | [`agents/ai-code-validator.md`](../agents/ai-code-validator.md) |
| Change how architecture references are written or built | [`skills/architecture-reference/SKILL.md`](../skills/architecture-reference/SKILL.md), [`skills/architecture-reference/templates/build_architecture.py`](../skills/architecture-reference/templates/build_architecture.py) |
| Add or change a standing rule | [`hooks/standing-rules.md`](../hooks/standing-rules.md) |
| Change which events run the hooks, or their timeouts | [`hooks/hooks.json`](../hooks/hooks.json) |
| Change an off switch or how it is read | [`hooks/gate.py::138`](../hooks/gate.py#L138), [`hooks/gate.py::155`](../hooks/gate.py#L155) |
| Change the checks after an edit | [`hooks/gate.py::463`](../hooks/gate.py#L463) |
| Change or add a dangerous-code rule | [`hooks/script-danger-rules.toml`](../hooks/script-danger-rules.toml), with a fixture in `tests/fixtures/scripts/dangerous/` |
| Change how scripts are read or suppressions work | [`hooks/script_scan.py::238`](../hooks/script_scan.py#L238), [`hooks/script_scan.py::173`](../hooks/script_scan.py#L173) |
| Change which commands count as running a skill's code | [`hooks/skill_code.py::956`](../hooks/skill_code.py#L956), [`hooks/skill_code.py::107`](../hooks/skill_code.py#L107), [`hooks/skill_code.py::120`](../hooks/skill_code.py#L120) and the lists in [`tests/test_skill_code.py`](../tests/test_skill_code.py) |
| Change what the check of a downloaded skill looks for | [`hooks/skill_vet.py::245`](../hooks/skill_vet.py#L245), [`hooks/skill_vet.py::200`](../hooks/skill_vet.py#L200) and the table in [`SECURITY.md`](../SECURITY.md) |
| Change which scripts a command is found to run | [`hooks/gate.py::730`](../hooks/gate.py#L730), [`hooks/gate.py::776`](../hooks/gate.py#L776) |
| Change what the edit hook does with script findings | [`hooks/gate.py::599`](../hooks/gate.py#L599) |
| Change which tests run for a module | [`hooks/gate.py::436`](../hooks/gate.py#L436) |
| Change how tools are found | [`hooks/gate.py::389`](../hooks/gate.py#L389) |
| Change when Claude is asked for a review | [`hooks/gate.py::1263`](../hooks/gate.py#L1263), [`hooks/gate.py::1228`](../hooks/gate.py#L1228) |
| Change the review request text | [`hooks/gate.py::1313`](../hooks/gate.py#L1313) |
| Change where state is kept | [`hooks/gate.py::206`](../hooks/gate.py#L206) |
| Approve another MCP server, or keep a tool asking | [`hooks/approved-mcp-servers.json`](../hooks/approved-mcp-servers.json) and [`SECURITY.md`](../SECURITY.md), together |
| Change what the commit secret scan checks or how it answers | [`hooks/gate.py::1703`](../hooks/gate.py#L1703), [`hooks/gate.py::1589`](../hooks/gate.py#L1589) |
| Change which secrets gitleaks catches, or the `FAKEFAKEFAKE` allowlist | [`skills/ci-checks/templates/gitleaks.toml`](../skills/ci-checks/templates/gitleaks.toml) and [`.gitleaks.toml`](../.gitleaks.toml), together (a test keeps them identical) |
| Change how approvals or session-only allows are decided | [`hooks/gate.py::1529`](../hooks/gate.py#L1529), [`hooks/gate.py::1774`](../hooks/gate.py#L1774) |
| Change when the mod asks in Claude Code's place, or its answers | [`hooks/register.mjs::26`](../hooks/register.mjs#L26), [`hooks/gate.py::1958`](../hooks/gate.py#L1958) |
| Change a project template | `skills/<skill>/templates/` |
| Change CI | [`.github/workflows/checks.yml`](../.github/workflows/checks.yml) |

When you change behaviour, keep these in step: the README's skill and hooks tables, the descriptions in `plugin.json` and `marketplace.json`, the "The plugin's hooks" section of `ai-code-test-gaps` and its `references/plugin-hooks.md`, the `gate.py` docstring, `code-health`'s hand-off sections if the validator's name or the skill's name changes, and this document's references.

## 20. Keeping this document accurate

`ARCHITECTURE.md` is generated; edit [`docs/ARCHITECTURE.src.md`](ARCHITECTURE.src.md) and rebuild. The same holds for `writing-skills-for-weak-agents.md` and its source, [`docs/writing-skills-for-weak-agents.src.md`](writing-skills-for-weak-agents.src.md). In the source, a code reference names a file and a piece of text on the line it should point to, rather than a line number, and [`docs/build_architecture.py`](build_architecture.py) turns each one into a `path::line` link. Its docstring gives the exact syntax.

```bash
python3 docs/build_architecture.py          # rebuild every docs/*.src.md
python3 docs/build_architecture.py --check  # what CI runs
```

The build stops, listing every problem, when a referenced file is gone, a piece of text is no longer found, or it now matches more than one line. CI runs `--check` in the `toolkit-architecture` job, so a change that moves a referenced line fails until the document is rebuilt and committed. The `diagrams` CI job checks this document's Mermaid diagrams with `hooks/diagram_check.py --render` and fails on an error, such as a diagram too wide to read; run `python3 hooks/diagram_check.py check --render docs/ARCHITECTURE.src.md` with the `mermaid` 13.0.0 CLI before pushing a changed one.

The builder is a copy of the `architecture-reference` skill's template ([`skills/architecture-reference/templates/build_architecture.py`](../skills/architecture-reference/templates/build_architecture.py)), and [`tests/test_architecture_builder.py::187`](../tests/test_architecture_builder.py#L187) fails if the two differ. It finds the repository root from `.git`, builds every `*.src.md` in `docs/`, accepts a backslash before a reference to show the syntax literally, and also fails when a contents link points to no heading or a `##` section is missing from the contents. It replaced the older copy of `code-health`'s builder on 22 December 2026, when a second document needed building; the rebuilt `ARCHITECTURE.md` kept every line link and changed only the header's command and two links to files in `docs/`.

`code-health` keeps its own builder ([`plugins/code-health/docs/build_architecture.py`](../plugins/code-health/docs/build_architecture.py)), because that plugin installs on its own and its docs stay inside its folder.

| Option | Fits because | Trade-off |
|---|---|---|
| Keep `code-health`'s builder as it is | It works and CI is green on it | Two builders to keep in step, and `code-health`'s document misses the contents check |
| Replace it with a copy of the template the next time it needs a change | One version of the builder, and `code-health`'s document gains the contents check | The copy still lives inside the plugin |

**Recommendation:** replace `code-health`'s builder with a copy of the template the next time it needs a change, as was done here. On 2026-12-12 the template built `code-health`'s document with every line link unchanged (with `--root plugins/code-health`).
