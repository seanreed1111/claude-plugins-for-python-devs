<!-- Generated from ARCHITECTURE.src.md by build_architecture.py. Edit the source, then run
     python plugins/code-health/docs/build_architecture.py -->

# codehealth architecture reference

`codehealth` is the local, offline engine behind the `code-health` Claude Code plugin. It reads a Python git repository and answers four questions: how healthy is each file, did this change make anything worse, where does debt cost the most, and which files change together. This document explains how it does that, from the moment Claude Code starts the server to the last line of a tool's reply, so that a person or an agent can find their way around the code, change it safely and extend it.

**Covers:** codehealth `0.1.0`, the plugin's v0, including the December 2026 fixes listed in [section 21](#21-known-limits-and-sharp-edges).

**How to read the code references.** A reference looks like `path::line`, for example [`server/src/codehealth/analysis.py::118`](../server/src/codehealth/analysis.py#L118). The path is relative to the plugin folder, `plugins/code-health/`. Each one is a relative link, so it opens the file at that line on GitHub on the branch you are viewing, and it resolves in a local checkout too. Agents can turn `path::line` into a read of `plugins/code-health/<path>` starting at `line`.

**Why the line numbers are right.** This file is generated. Its source, `ARCHITECTURE.src.md`, names each reference by a piece of code rather than a number, and `build_architecture.py` finds the current line for each one; CI fails when this file is out of date. [Section 23](#23-keeping-this-document-accurate) explains how to edit it.

## Contents

1. [The big picture](#1-the-big-picture)
2. [Where things live](#2-where-things-live)
3. [Layers and the one dependency rule](#3-layers-and-the-one-dependency-rule)
4. [Startup: from `/plugin install` to a running server](#4-startup-from-plugin-install-to-a-running-server)
5. [A tool call from end to end](#5-a-tool-call-from-end-to-end)
6. [Configuration](#6-configuration)
7. [The analyzer: from source text to a score](#7-the-analyzer-from-source-text-to-a-score)
8. [The git adapter](#8-the-git-adapter)
9. [File health and the cache](#9-file-health-and-the-cache)
10. [`code_health_review`: the state of the code](#10-code_health_review-the-state-of-the-code)
11. [`delta_review`: did this change make it worse?](#11-delta_review-did-this-change-make-it-worse)
12. [Reading history: renames and bulk commits](#12-reading-history-renames-and-bulk-commits)
13. [`list_hotspots`: where debt costs the most](#13-list_hotspots-where-debt-costs-the-most)
14. [`change_coupling`: files that move together](#14-change_coupling-files-that-move-together)
15. [Result models](#15-result-models)
16. [Errors](#16-errors)
17. [The CLI](#17-the-cli)
18. [The plugin surface: skills, commands and python-dev-toolkit](#18-the-plugin-surface-skills-commands-and-python-dev-toolkit)
19. [How it is tested](#19-how-it-is-tested)
20. [Extending codehealth](#20-extending-codehealth)
21. [Known limits and sharp edges](#21-known-limits-and-sharp-edges)
22. [Quick index for agents](#22-quick-index-for-agents)
23. [Keeping this document accurate](#23-keeping-this-document-accurate)

---

## 1. The big picture

There are three front doors and one engine. Claude Code talks to the engine over MCP (stdio), a person talks to it through the `codehealth` CLI, and the plugin's skills tell Claude when to use which tool and how to turn numbers into advice. Underneath, a single class, `CodeHealth`, does all four analyses by talking to three small interfaces: one for the language (Python's `ast`), one for history (the `git` CLI) and one for the cache (SQLite). Nothing leaves the machine and nothing is written into the analysed repository.

```mermaid
flowchart TB
    accTitle: System context diagram for code-health
    accDescr: Who uses the code-health plugin, what starts it, what it reads, and the plugin it hands test work to.

    dev(["Developer<br/>[Person]<br/>Changes Python code"]):::person
    claude["Claude Code<br/>[External system]<br/>Loads plugins, runs MCP servers"]:::external
    actions["GitHub Actions<br/>[External system]<br/>Runs CI on push and PR"]:::external
    ch["code-health<br/>[Software system]<br/>Scores Python files and<br/>judges each change"]:::system
    repo[("Analysed repository<br/>[External: git repo]<br/>History, files, pyproject.toml")]:::external
    toolkit["python-dev-toolkit<br/>[External system: plugin]<br/>Test-gap skill, validator"]:::external

    dev -->|"Asks for a review, chat"| claude
    dev -->|"Runs codehealth, terminal"| ch
    claude -->|"Calls 4 read-only tools,<br/>MCP over stdio"| ch
    actions -->|"Runs the delta,<br/>composite action"| ch
    ch -->|"Reads history and files,<br/>git subprocess"| repo
    ch -->|"Hands test gaps to,<br/>if installed"| toolkit

    classDef person fill:#08427b,stroke:#052e56,color:#ffffff
    classDef system fill:#1168bd,stroke:#0b4884,color:#ffffff
    classDef external fill:#999999,stroke:#6b6b6b,color:#ffffff
```

| Key | Meaning |
|---|---|
| Dark blue, rounded ends | Person |
| Blue | The system this diagram is about |
| Grey | External system or plugin, outside code-health |
| Grey cylinder | The repository being analysed |

The plugin is one box with three ways in: a person in a terminal, Claude Code over MCP and GitHub Actions in CI. It only reads the analysed repository, and it reaches python-dev-toolkit only by naming that plugin's skills in its own.

Inside the box, the same `codehealth` package serves every way in:

```mermaid
flowchart TB
    accTitle: Container diagram for code-health
    accDescr: What the code-health plugin is made of, how Claude Code, a terminal and GitHub Actions reach the codehealth engine, and what the engine reads and writes.

    dev(["Developer<br/>[Person]<br/>Changes Python code"]):::person
    claude["Claude Code<br/>[External system]<br/>Loads plugins, runs MCP servers"]:::external
    actions["GitHub Actions<br/>[External system]<br/>Runs CI on push and PR"]:::external

    subgraph plugin["System: code-health plugin"]
        skills["Skills and commands<br/>[Container: Markdown]<br/>When to measure, how to explain"]:::container
        ciaction["CI action<br/>[Container: composite action]<br/>action.yml, report.py"]:::container
        subgraph pkg["Container: codehealth, a Python package run by uv"]
            mcpserver["MCP server<br/>[Component: server.py, MCP SDK]<br/>4 read-only tools"]:::component
            cli["CLI<br/>[Component: cli.py]<br/>review, delta, hotspots,<br/>coupling, mcp"]:::component
            engine["Engine<br/>[Component: app.py, analysis.py]<br/>CodeHealth: the 4 analyses"]:::component
            adapters["Adapters<br/>[Component: analyzer, git, cache]<br/>ast, git CLI, SQLite"]:::component
        end
        cachedb[("Score cache<br/>[Container: SQLite]<br/>~/.cache/codehealth")]:::datastore
    end

    repo[("Analysed repository<br/>[External: git repo]<br/>History, files, pyproject.toml")]:::external
    toolkit["python-dev-toolkit<br/>[External system: plugin]<br/>Test-gap skill, validator"]:::external

    dev -->|"Asks for a review, chat"| claude
    dev -->|"Runs codehealth, terminal"| cli
    claude -->|"Loads and follows"| skills
    claude -->|"Starts codehealth mcp<br/>with uv, .mcp.json"| cli
    cli -->|"Runs, for mcp"| mcpserver
    claude -->|"Calls tools,<br/>MCP over stdio"| mcpserver
    actions -->|"Runs on push and PR"| ciaction
    ciaction -->|"Runs codehealth delta,<br/>JSON out"| cli
    mcpserver -->|"Builds one per call,<br/>worker thread"| engine
    cli -->|"Builds and calls"| engine
    engine -->|"Calls through<br/>3 Protocols"| adapters
    adapters -->|"Reads history and files,<br/>git subprocess"| repo
    adapters -->|"Reads and writes<br/>scores, SQL"| cachedb
    skills -->|"Hands test gaps to,<br/>if installed"| toolkit

    classDef person fill:#08427b,stroke:#052e56,color:#ffffff
    classDef container fill:#438dd5,stroke:#2e6295,color:#ffffff
    classDef component fill:#85bbf0,stroke:#5d82a8,color:#000000
    classDef datastore fill:#438dd5,stroke:#2e6295,color:#ffffff
    classDef external fill:#999999,stroke:#6b6b6b,color:#ffffff
```

| Key | Meaning |
|---|---|
| Dark blue, rounded ends | Person |
| Mid blue | Container: part of the plugin that Claude Code or GitHub Actions loads or runs |
| Mid blue cylinder | The SQLite score cache the plugin owns |
| Light blue | Component inside the codehealth package |
| Grey | External system or plugin, outside code-health |
| Box with a `System:` label | Everything the plugin folder holds or creates |
| Box with a `Container:` label | The codehealth package, one process per `codehealth` run |

Claude Code, a terminal and the CI action all reach the same engine through the CLI or the MCP server, so a score is computed the same way everywhere. The engine touches git, the analyzer and the SQLite cache only through the adapters, and the cache lives under `~/.cache/codehealth`, outside the analysed repository.

The four analyses, and what each one costs:

| Tool | Question | Reads | Main code |
|---|---|---|---|
| `code_health_review` | How healthy is each file now (or at a ref)? | Every selected file's content | [`server/src/codehealth/analysis.py::118`](../server/src/codehealth/analysis.py#L118) |
| `delta_review` | Did this change make code worse? | Only the changed files, at two points | [`server/src/codehealth/analysis.py::160`](../server/src/codehealth/analysis.py#L160) |
| `list_hotspots` | Which often-changed files are unhealthy? | One `git log` pass, then the touched files | [`server/src/codehealth/analysis.py::288`](../server/src/codehealth/analysis.py#L288) |
| `change_coupling` | Which files change together, and which change without their tests? | One `git log` pass | [`server/src/codehealth/analysis.py::363`](../server/src/codehealth/analysis.py#L363) |

## 2. Where things live

```text
plugins/code-health/
  .claude-plugin/plugin.json     plugin manifest (no "version": CI forbids it)
  .mcp.json                      how Claude Code starts the server
  action/action.yml              the CI action: codehealth delta on each pull request and push
  action/report.py               turns the delta's JSON into a job summary and annotations
  commands/health.md             /code-health:health, a shortcut into the review skill
  commands/hotspots.md           /code-health:hotspots, a shortcut into the triage skill
  skills/code-health-review/     "is this change OK?" playbook
  skills/hotspot-triage/         "where is my debt?" playbook
  docs/ARCHITECTURE.md           this document (generated; do not edit by hand)
  docs/ARCHITECTURE.src.md       its source, with code references by content
  docs/build_architecture.py     builds this document and checks it in CI
  server/                        the codehealth uv project (pyproject.toml, uv.lock)
    src/codehealth/
    tests/
```

| Module | Role | Layer |
|---|---|---|
| [`server/src/codehealth/server.py`](../server/src/codehealth/server.py) | `MCPServer` with four read-only tools; picks the repo; turns errors into tool errors | Front door |
| [`server/src/codehealth/cli.py`](../server/src/codehealth/cli.py) | `codehealth` command line, built on pydantic-settings | Front door |
| [`server/src/codehealth/app.py`](../server/src/codehealth/app.py) | Composition root: the only place adapters are chosen | Wiring |
| [`server/src/codehealth/analysis.py`](../server/src/codehealth/analysis.py) | `CodeHealth`: review, delta, hotspots, coupling, plus pure helpers and summaries | Core |
| [`server/src/codehealth/models.py`](../server/src/codehealth/models.py) | Pydantic result models shared by MCP and CLI | Core |
| [`server/src/codehealth/protocols.py`](../server/src/codehealth/protocols.py) | The three seams: `LanguageAnalyzer`, `HistorySource`, `Cache` | Core |
| [`server/src/codehealth/config.py`](../server/src/codehealth/config.py) | `Settings`, `Thresholds`, `LaunchEnv`; the only module that reads configuration | Core |
| [`server/src/codehealth/globs.py`](../server/src/codehealth/globs.py) | `**`-aware glob matching for repo paths | Core |
| [`server/src/codehealth/errors.py`](../server/src/codehealth/errors.py) | `CodeHealthError` with stable codes CH001 to CH003 | Core |
| [`server/src/codehealth/analyzer.py`](../server/src/codehealth/analyzer.py) | Python metrics, smells and the score, from `ast` | Adapter |
| [`server/src/codehealth/git.py`](../server/src/codehealth/git.py) | `git` subprocess adapter | Adapter |
| [`server/src/codehealth/cache.py`](../server/src/codehealth/cache.py) | SQLite cache keyed by blob id, or a no-op cache | Adapter |
| [`server/src/codehealth/logging_setup.py`](../server/src/codehealth/logging_setup.py) | structlog to stderr | Support |

## 3. Layers and the one dependency rule

The design is a small ports-and-adapters layout. The core (`analysis.py`) never imports `git.py`, `cache.py` or `analyzer.py` for their behaviour; it receives objects that satisfy three `typing.Protocol` classes and calls only their methods. That is why the analyses can be tested over in-memory fakes, and why adding a language or a different history source does not touch the analyses.

- [`server/src/codehealth/protocols.py::34`](../server/src/codehealth/protocols.py#L34): `analyze(path, source, thresholds) -> FileHealth`, plus a `version` string that goes into the cache key.
- [`server/src/codehealth/protocols.py::40`](../server/src/codehealth/protocols.py#L40): files at a ref, blob reads, diffs, the log, merge-base and ref resolution. Its docstring fixes the ref convention used everywhere: `None` is the working tree and `":"` is the index.
- [`server/src/codehealth/protocols.py::72`](../server/src/codehealth/protocols.py#L72): `get` and `put` of a `FileHealth` by blob id and key.

The one exception to "the core imports no adapter" is a pure function: `analysis.py` imports `is_test_file` from `analyzer.py` to classify paths ([`server/src/codehealth/analysis.py::12`](../server/src/codehealth/analysis.py#L12)). It carries no state and no I/O.

The adapters are picked in exactly one place, [`server/src/codehealth/app.py::14`](../server/src/codehealth/app.py#L14): it finds the repo root, loads that repo's settings and hands `CodeHealth` a `GitHistory`, a `PythonAnalyzer` and whatever `open_cache` returns.

```mermaid
flowchart TB
    accTitle: Which modules choose and build the adapters
    accDescr: The two front doors import the composition root app.py, and app.py is the only module that imports the engine and all three adapters.

    subgraph doors["Layer: Front doors"]
        cli["cli.py<br/>[Module: pydantic-settings]<br/>The codehealth command"]:::component
        server["server.py<br/>[Module: MCP SDK]<br/>4 read-only tools"]:::component
    end
    subgraph wiring["Layer: Wiring"]
        app["app.py<br/>[Module: composition root]<br/>build()"]:::component
    end
    subgraph core["Layer: Core"]
        analysis["analysis.py<br/>[Module]<br/>CodeHealth"]:::component
    end
    subgraph adapters["Layer: Adapters"]
        analyzer["analyzer.py<br/>[Module: ast]<br/>PythonAnalyzer"]:::component
        git["git.py<br/>[Module: git CLI]<br/>GitHistory"]:::component
        cache["cache.py<br/>[Module: sqlite3]<br/>open_cache()"]:::component
    end

    cli -->|"Imports lazily, for mcp"| server
    cli -->|"Imports build"| app
    server -->|"Imports build"| app
    server -->|"Imports for type hints"| analysis
    app -->|"Builds CodeHealth"| analysis
    app -->|"Picks analyzer"| analyzer
    app -->|"Picks history"| git
    app -->|"Picks cache"| cache

    classDef component fill:#85bbf0,stroke:#5d82a8,color:#000000
```

| Key | Meaning |
|---|---|
| Light blue | A module in `server/src/codehealth/` |
| Box with a `Layer:` label | A code layer from the table in [section 2](#2-where-things-live) |

Only `app.py` imports the engine and all three adapters; `server.py` imports `CodeHealth` for type hints alone, and `cli.py` loads `server.py` only for the `mcp` subcommand. Not drawn: `app.py` also imports `load_settings` from `config.py`.

```mermaid
flowchart TB
    accTitle: What the engine and the adapters import
    accDescr: analysis.py and the three adapters depend on the same shared modules of types and settings; analysis.py takes only one pure function from an adapter.

    subgraph engine["Layer: Core, the engine"]
        analysis["analysis.py<br/>[Module]<br/>CodeHealth"]:::component
    end
    subgraph adapters["Layer: Adapters"]
        analyzer["analyzer.py<br/>[Module: ast]<br/>PythonAnalyzer"]:::component
        git["git.py<br/>[Module: git CLI]<br/>GitHistory"]:::component
        cache["cache.py<br/>[Module: sqlite3]<br/>SqliteCache"]:::component
    end
    subgraph shared["Layer: Core, shared types"]
        protocols["protocols.py<br/>[Module: Protocol]<br/>The 3 seams"]:::component
        config["config.py<br/>[Module: pydantic]<br/>Settings"]:::component
        models["models.py<br/>[Module: pydantic]<br/>Result models"]:::component
    end

    analysis -->|"Takes is_test_file only"| analyzer
    analysis -->|"Calls only these"| protocols
    analysis -->|"Reads Settings"| config
    analysis -->|"Builds results"| models
    analyzer -->|"Reads Thresholds"| config
    analyzer -->|"Returns FileHealth"| models
    git -->|"Returns Commit, DiffEntry"| protocols
    cache -->|"Stores FileHealth"| models
    protocols -->|"Names Thresholds"| config
    protocols -->|"Names FileHealth"| models

    classDef component fill:#85bbf0,stroke:#5d82a8,color:#000000
```

| Key | Meaning |
|---|---|
| Light blue | A module in `server/src/codehealth/` |
| Box with a `Layer:` label | A code layer from the table in [section 2](#2-where-things-live) |

The arrows from `analysis.py` end at the Protocols, settings and result models, never at an adapter's behaviour; the one arrow into the adapters layer is the pure `is_test_file` function. Not drawn, to keep the diagram readable: `analysis.py` also imports `globs.py`; `git.py` and `config.py` raise errors from `errors.py`; `server.py` imports `errors.py`, `config.py` and `models.py`; and `cli.py` imports `errors.py` and `logging_setup.py`.

Two smaller rules hold the design together:

- **Only `config.py` reads configuration.** Ruff bans `os.environ` and `os.getenv` everywhere else ([`server/pyproject.toml::47`](../server/pyproject.toml#L47)). Even `CLAUDE_PROJECT_DIR` goes through a settings class, [`server/src/codehealth/config.py::122`](../server/src/codehealth/config.py#L122).
- **stdout belongs to MCP.** Logs go to stderr only ([`server/src/codehealth/logging_setup.py::20`](../server/src/codehealth/logging_setup.py#L20)), because one stray `print` on stdout would corrupt the JSON-RPC stream.

## 4. Startup: from `/plugin install` to a running server

Installing the plugin copies `plugins/code-health/` into Claude Code's plugin cache. When a session starts, Claude Code reads [`.mcp.json::4`](../.mcp.json#L4) and runs:

```bash
uv run --quiet --frozen --project ${CLAUDE_PLUGIN_ROOT}/server codehealth mcp
```

Each flag is there for a reason:

- `--project` points uv at the server's `pyproject.toml` **without changing the working directory**. Claude Code starts MCP servers in the project folder, so the server's `cwd` stays the user's repo, which is the last fallback when choosing the repo. (`--directory` would have moved `cwd` into the plugin.)
- `--frozen` installs exactly what `uv.lock` says and never rewrites it, so every user gets the tested dependency set. The first start builds a virtual environment inside the installed plugin (needs the network once); later starts are offline.
- `--quiet` keeps uv's own output off the stream.

The `codehealth` entry point is [`server/pyproject.toml::17`](../server/pyproject.toml#L17), which runs the pydantic-settings CLI ([`server/src/codehealth/cli.py::139`](../server/src/codehealth/cli.py#L139)). The `mcp` subcommand imports the server lazily, so the CLI's other commands never load the MCP SDK ([`server/src/codehealth/cli.py::84`](../server/src/codehealth/cli.py#L84)), then calls [`server/src/codehealth/server.py::136`](../server/src/codehealth/server.py#L136), which records an explicit `--repo` if one was given and calls `mcp.run()` (stdio).

```mermaid
sequenceDiagram
    accTitle: Startup, from a Claude Code session to a running MCP server
    accDescr: Claude Code runs uv, uv runs the codehealth CLI in the user's repo, the CLI starts the MCP server on stdio, and Claude Code then lists its four tools.

    participant CC as Claude Code
    participant UV as uv
    participant CLI as cli.main()
    participant S as server.py

    CC->>UV: uv run ... codehealth mcp
    Note over CC,UV: Flags come from .mcp.json
    UV->>UV: Syncs .venv, first run only
    UV->>CLI: codehealth mcp
    Note over UV,CLI: cwd stays the user's repo
    CLI->>CLI: configure_logging(WARNING)
    CLI->>S: run(--repo or None)
    S->>S: set_default_repo()
    S->>S: mcp.run() on stdio
    CC->>S: initialize, tools/list
    S-->>CC: 4 read-only tools
    Note over CC,S: Each tool has an output schema
```

The server is created at import time ([`server/src/codehealth/server.py::30`](../server/src/codehealth/server.py#L30)) with `instructions` that tell Claude when to reach for `delta_review` and `list_hotspots`. Every tool carries the same annotations ([`server/src/codehealth/server.py::41`](../server/src/codehealth/server.py#L41)): read-only, not destructive, idempotent, closed world.

### Which repository a call analyses

The server holds no repository state between calls. On every call [`server/src/codehealth/server.py::52`](../server/src/codehealth/server.py#L52) picks the repo in this order and builds a fresh `CodeHealth` for it:

```mermaid
flowchart TB
    accTitle: How the server chooses the repository for one call
    accDescr: The server takes the first of four sources that gives a path, then finds that path's git root and loads that repo's settings.

    A{"Tool argument<br/>repo given?"} -- yes --> USE["use it"]
    A -- no --> B{"codehealth mcp --repo<br/>given at start?"}
    B -- yes --> USE
    B -- no --> C{"CLAUDE_PROJECT_DIR set?<br/>(LaunchEnv)"}
    C -- yes --> USE
    C -- no --> D["Path.cwd()<br/>(Claude Code starts the server in the project)"]
    D --> USE
    USE --> R["find_repo_root: git rev-parse --show-toplevel"]
    R --> L["load_settings(root): that repo's [tool.codehealth]"]
```

Because the service is rebuilt per call, a change to the repo's `[tool.codehealth]` takes effect on the next call without restarting the server, and one server can analyse several repos if Claude passes `repo`.

## 5. A tool call from end to end

All four tools follow the same path. The tool function is a thin `async` wrapper that hands a lambda to [`server/src/codehealth/server.py::61`](../server/src/codehealth/server.py#L61). `_call` runs both the build (finding the repo, loading settings, opening the cache) and the analysis in a worker thread with `anyio.to_thread.run_sync` ([`server/src/codehealth/server.py::65`](../server/src/codehealth/server.py#L65), via [`server/src/codehealth/server.py::57`](../server/src/codehealth/server.py#L57)), so no git subprocess, parsing or SQLite work ever blocks the event loop, and converts the one known error type into an MCP tool error ([`server/src/codehealth/server.py::67`](../server/src/codehealth/server.py#L67)). The return type is a pydantic model, so the SDK publishes an output schema for the tool and returns the result as structured content.

```mermaid
sequenceDiagram
    accTitle: A tool call, from Claude to the worker thread and back
    accDescr: The delta_review tool hands its work to _call, which runs the build and the analysis in a worker thread and returns a pydantic result as structured content.

    participant C as Claude
    participant T as delta_review
    participant W as _call
    participant H as Worker thread

    C->>T: tools/call delta_review
    Note over C,T: For example target "staged"
    T->>W: _call(repo, s.delta(...))
    W->>H: anyio run_sync
    Note over W,H: Runs _build_and_run
    H->>H: build(chosen repo)
    H->>H: CodeHealth.delta(...)
    H-->>W: DeltaResult
    W-->>T: DeltaResult
    T-->>C: Structured content
    Note over C,W: A CodeHealthError becomes a ToolError
```

The event loop only awaits: `build()` and the analysis both run in the worker thread, so no git, parsing or SQLite work blocks the event loop. Inside that thread, `CodeHealth` reaches git, the cache and the analyzer only through its three seams:

```mermaid
sequenceDiagram
    accTitle: Inside the worker thread, how CodeHealth scores the changed files
    accDescr: CodeHealth asks git what changed, reads cached scores, reads only the missing blobs in one batch, analyzes them and writes them back to the cache with one flush.

    participant H as CodeHealth
    participant G as GitHistory
    participant K as Cache
    participant A as PythonAnalyzer

    H->>G: default_base, diff, blob_at
    H->>K: get(blob, key) per file
    H->>G: read_blobs(misses)
    Note over H,G: One git cat-file --batch
    H->>A: analyze(path, source)
    H->>K: put(blob, key, health)
    H->>K: flush(), once
    Note over H: Builds the DeltaResult
```

Every result model ends with a short markdown `summary` written by a helper at the bottom of `analysis.py` ([`server/src/codehealth/analysis.py::575`](../server/src/codehealth/analysis.py#L575), [`server/src/codehealth/analysis.py::592`](../server/src/codehealth/analysis.py#L592), [`server/src/codehealth/analysis.py::613`](../server/src/codehealth/analysis.py#L613), [`server/src/codehealth/analysis.py::622`](../server/src/codehealth/analysis.py#L622)). Claude can quote the summary as is and reason over the structured fields for anything deeper; the CLI prints the summary in text mode.

## 6. Configuration

Configuration is a pydantic-settings model, [`server/src/codehealth/config.py::55`](../server/src/codehealth/config.py#L55), with every field defaulted, so a repo with no configuration works. Sources, highest priority first, are fixed in [`server/src/codehealth/config.py::92`](../server/src/codehealth/config.py#L92):

```mermaid
flowchart TB
    accTitle: Configuration sources, highest priority first
    accDescr: Settings come from init overrides, then CODEHEALTH_ environment variables, then the analysed repo's pyproject.toml, then field defaults; dotenv and secrets files are never read.

    I["1. init overrides<br/>(e.g. CLI --gate-is-fail)"] --> E["2. CODEHEALTH_* env<br/>nested with __"]
    E --> P["3. [tool.codehealth] in the<br/>analysed repo's pyproject.toml"]
    P --> D["4. field defaults"]
    X["dotenv and secrets files:<br/>not read"]
```

Dotenv and secret-file sources are deliberately left out of the returned tuple ([`server/src/codehealth/config.py::103`](../server/src/codehealth/config.py#L103)).

**Reading the right `pyproject.toml`.** pydantic-settings builds sources inside a classmethod, which has no way to receive the repo root as an argument. `load_settings` solves this with a context variable: it sets `_REPO_ROOT` to the analysed repo, constructs `Settings`, and resets it in `finally` ([`server/src/codehealth/config.py::113`](../server/src/codehealth/config.py#L113)). The source factory reads the variable ([`server/src/codehealth/config.py::22`](../server/src/codehealth/config.py#L22)) and falls back to `cwd`. A missing `pyproject.toml` simply reads as empty.

**Strictness.** `Settings` and `Thresholds` forbid unknown keys ([`server/src/codehealth/config.py::60`](../server/src/codehealth/config.py#L60)), and any validation error becomes `CH003` with the pydantic message folded onto one line ([`server/src/codehealth/config.py::117`](../server/src/codehealth/config.py#L117)). A typo such as `treshold` fails loudly instead of being ignored.

| Setting | Default | Used by |
|---|---|---|
| `include` / `exclude` | `**/*.py` / `.venv`, `venv`, `node_modules`, `migrations`, `build`, `dist`, `__pycache__` | file selection ([`server/src/codehealth/analysis.py::72`](../server/src/codehealth/analysis.py#L72)) |
| `hotspot_window` | `12 months ago` | hotspots, coupling |
| `gate_is_fail` | `false` | CLI exit code for `delta`. The older `gate = "warn"\|"fail"` is still read when `gate_is_fail` is not set in any source ([`server/src/codehealth/config.py::84`](../server/src/codehealth/config.py#L84)) |
| `bulk_commit_files` | 30 | history filter |
| `coupling_min_shared` / `coupling_min_percent` | 5 / 30.0 | coupling |
| `base_branches` | `main`, `master`, `origin/main`, `origin/master` | default delta base |
| `cache` / `cache_dir` | `true` / `~/.cache/codehealth` | [`server/src/codehealth/cache.py::72`](../server/src/codehealth/cache.py#L72) |
| `thresholds.*` | see [section 7](#7-the-analyzer-from-source-text-to-a-score) | the analyzer |

**The fingerprint.** [`server/src/codehealth/config.py::105`](../server/src/codehealth/config.py#L105) hashes only the thresholds, because they are the only settings that change a single file's score. Include and exclude globs, windows and the gate change which files are looked at, not what a file scores, so they stay out of the cache key and changing them never invalidates the cache.

## 7. The analyzer: from source text to a score

[`server/src/codehealth/analyzer.py::324`](../server/src/codehealth/analyzer.py#L324) is the `LanguageAnalyzer` for Python. It uses only the standard library's `ast`, so it needs no third-party parser and handles any syntax the running Python understands.

```mermaid
flowchart TB
    accTitle: How PythonAnalyzer turns source text into FileHealth
    accDescr: The analyzer counts lines, parses with ast, measures each function, turns metrics into smells, scores the file and hashes statement windows for the duplicate check.

    S["source text: count lines"] --> P{"ast.parse ok?"}
    P -- "SyntaxError / ValueError" --> ERR["FileHealth(score=None, band=None,<br/>error='cannot parse: ...')"]
    P -- yes --> C["_Collector walks the tree<br/>qualified names: Class.method, outer.inner"]
    C --> M["measure() each function:<br/>lines, cyclomatic, nesting, bumps,<br/>bool ops, arguments, consecutive asserts"]
    M --> F["function_smells() per function"]
    F --> MOD{"lines > module_lines?"}
    MOD -- yes --> LM["add large_module"]
    MOD -- no --> SORT
    LM --> SORT["sort smells: biggest penalty first, then line"]
    SORT --> SC["score = max(1, 10 - sum of penalties)<br/>band = band_for(score)"]
    SC --> BH["block_hashes(): every run of<br/>duplicate_statements statements, hashed<br/>(none in test files)"]
    BH --> FH["FileHealth"]
```

The entry point is [`server/src/codehealth/analyzer.py::329`](../server/src/codehealth/analyzer.py#L329). A file that does not parse is not an exception: it comes back with `score=None` and an `error` string ([`server/src/codehealth/analyzer.py::333`](../server/src/codehealth/analyzer.py#L333)), sorts first in reviews and fails a delta.

### Collecting functions

[`server/src/codehealth/analyzer.py::131`](../server/src/codehealth/analyzer.py#L131) is an `ast.NodeVisitor` that keeps a scope stack of `(name, is_class)`. Every function, sync or async, is recorded with its qualified name and whether it sits directly in a class (which decides whether a leading `self` or `cls` is ignored). When a qualified name repeats, as with a property's getter and setter, `@overload` stubs or a function defined twice, the repeats are numbered `C.x`, `C.x#2`, `C.x#3` ([`server/src/codehealth/analyzer.py::146`](../server/src/codehealth/analyzer.py#L146)). Names must be unique because the delta matches smells and functions by name. Nested functions are recorded separately, and each function's metrics cover **its own body only**: [`server/src/codehealth/analyzer.py::45`](../server/src/codehealth/analyzer.py#L45) walks the body but stops at nested functions, lambdas and classes, so an inner helper's complexity is not charged to its parent.

### The metrics

| Metric | How it is computed | Code |
|---|---|---|
| Lines | `end_lineno - lineno + 1`, so decorators are excluded and the body, comments and blank lines included | [`server/src/codehealth/analyzer.py::164`](../server/src/codehealth/analyzer.py#L164) |
| Cyclomatic | 1 + each `if`, ternary, `for`, `while`, `except`, `case`; each comprehension `for` and its `if`s; each extra operand of `and`/`or` | [`server/src/codehealth/analyzer.py::58`](../server/src/codehealth/analyzer.py#L58) |
| Nesting | Deepest stack of `if`/`for`/`while`/`with`/`try`/`match` blocks; an `elif` continues its `if` instead of nesting under it | [`server/src/codehealth/analyzer.py::84`](../server/src/codehealth/analyzer.py#L84) |
| Bumps | Top-level statements of the function whose own nesting reaches 2 or more | [`server/src/codehealth/analyzer.py::101`](../server/src/codehealth/analyzer.py#L101) |
| Bool ops | Most `and`/`or` operators in a single `if`, `while`, ternary or `assert` condition | [`server/src/codehealth/analyzer.py::106`](../server/src/codehealth/analyzer.py#L106) |
| Arguments | Positional-only + positional + keyword-only, minus a leading `self`/`cls` in a class; `*args` and `**kwargs` not counted | [`server/src/codehealth/analyzer.py::115`](../server/src/codehealth/analyzer.py#L115) |
| Consecutive asserts | Longest run of `assert` statements directly in the function body | [`server/src/codehealth/analyzer.py::122`](../server/src/codehealth/analyzer.py#L122) |

The `elif` rule is the subtle one. `ast` represents `elif` as an `If` alone inside the parent's `orelse`, which would make a ten-branch `if/elif` ladder look ten levels deep. [`server/src/codehealth/analyzer.py::92`](../server/src/codehealth/analyzer.py#L92) detects that shape and subtracts the level back.

### From metrics to smells

[`server/src/codehealth/analyzer.py::194`](../server/src/codehealth/analyzer.py#L194) compares each function's metrics with the thresholds. A smell records the function, line, metric, value, threshold, severity and penalty ([`server/src/codehealth/models.py::46`](../server/src/codehealth/models.py#L46)).

```mermaid
flowchart TB
    accTitle: How one function's metrics become smells
    accDescr: A function that is complex, deep and large at once gets one brain_method instead of three smells; the other checks run on their own.

    M["FunctionMetrics"] --> Q{"complex AND deep AND large?"}
    Q -- yes --> BR["brain_method (always red)"]
    Q -- no --> SEP["each of complex_method, deep_nesting,<br/>large_method on its own"]
    BR --> REST
    SEP --> REST["then independently:<br/>bumpy_road, complex_conditional,<br/>many_arguments"]
    REST --> T{"test file AND name starts with test<br/>AND asserts over threshold?"}
    T -- yes --> LAB["large_assertion_block"]
    T -- no --> OUT["smells for this function"]
    LAB --> OUT
```

A brain method **replaces** its three parts ([`server/src/codehealth/analyzer.py::199`](../server/src/codehealth/analyzer.py#L199)) so one bad function is charged once, heavily, rather than four times.

Severity is decided in [`server/src/codehealth/analyzer.py::179`](../server/src/codehealth/analyzer.py#L179): a smell is `red` when its value is at least 1.5 times its threshold ([`server/src/codehealth/analyzer.py::33`](../server/src/codehealth/analyzer.py#L33)), and a brain method is always red. With the default thresholds that gives:

| Smell | Weight ([`server/src/codehealth/analyzer.py::22`](../server/src/codehealth/analyzer.py#L22)) | Appears when | Turns red when | Penalty warn / red |
|---|---|---|---|---|
| `complex_method` | 1.0 | cyclomatic over 9 | 14 or more | 1.0 / 1.5 |
| `deep_nesting` | 1.0 | nesting 4 or more | 6 or more | 1.0 / 1.5 |
| `bumpy_road` | 0.75 | 2 or more bumps | 3 or more | 0.75 / 1.125 (shown 1.12) |
| `complex_conditional` | 0.5 | 3 or more `and`/`or` | 5 or more | 0.5 / 0.75 |
| `large_method` | 0.75 | over 70 lines | 105 or more | 0.75 / 1.125 (shown 1.12) |
| `many_arguments` | 0.5 | over 5 | 8 or more | 0.5 / 0.75 |
| `brain_method` | 2.0 | all of the first, second and fifth rows | always | 3.0 |
| `large_module` | 1.0 | over 600 lines | 900 or more | 1.0 / 1.5 |
| `large_assertion_block` | 0.5 | over 8 asserts in a row, in a test | 12 or more | 0.5 / 0.75 |

### Statement windows for the duplicate check

[`server/src/codehealth/analyzer.py::288`](../server/src/codehealth/analyzer.py#L288) records, for every statement list in a non-test file (module, class and function bodies, and the blocks inside `if`, `for`, `try` and the rest), each run of `duplicate_statements` consecutive statements (6 by default) as a `BlockHash`: a short hash, the first and last line, the enclosing function and a window number. Imports and docstrings are left out first ([`server/src/codehealth/analyzer.py::251`](../server/src/codehealth/analyzer.py#L251)), and a window made only of fields or constants, such as a run of `name: str = Field(...)` lines, is not recorded ([`server/src/codehealth/analyzer.py::259`](../server/src/codehealth/analyzer.py#L259)).

The hash is taken over each statement's `ast.dump` with variable and parameter names blanked ([`server/src/codehealth/analyzer.py::222`](../server/src/codehealth/analyzer.py#L222)), plus the first-seen number of each name across the window ([`server/src/codehealth/analyzer.py::279`](../server/src/codehealth/analyzer.py#L279)). So a copy that only renamed its variables, consistently, has the same hash, while names that are called, attribute names and constants must match. Each statement is turned into a template once, so the cost is linear in the file. The windows carry no score; [section 11](#11-delta_review-did-this-change-make-it-worse) uses them.

Penalties are rounded to two places when stored ([`server/src/codehealth/analyzer.py::190`](../server/src/codehealth/analyzer.py#L190)), which is why 1.125 shows as 1.12.

### The score and the bands

[`server/src/codehealth/analyzer.py::320`](../server/src/codehealth/analyzer.py#L320) starts at 10, subtracts every penalty, floors at 1 and rounds to one decimal. [`server/src/codehealth/models.py::37`](../server/src/codehealth/models.py#L37) maps 9 to 10 to green, 4 to 8.9 to yellow and below 4 to red.

Two worked examples:

- A file whose only problem is one function nested 5 deep: one warn `deep_nesting`, 10 - 1.0 = **9.0, green**. One ordinary smell is tolerated.
- Nest that function one level deeper: the value reaches 6, the smell turns red, 10 - 1.5 = **8.5, yellow**.

The penalties are **steps, not a slope**, and that choice is what makes the delta check work. Going from nesting 4 to 5 changes no penalty, so the score is unchanged and the delta can call it a `warn`; going from 5 to 6 crosses into red, the score drops and the delta calls it a `fail`. The module docstring states this intent ([`server/src/codehealth/analyzer.py::4`](../server/src/codehealth/analyzer.py#L4)).

## 8. The git adapter

[`server/src/codehealth/git.py::41`](../server/src/codehealth/git.py#L41) implements `HistorySource` with the `git` command line rather than GitPython or pydriller, to keep the install small. Every command goes through [`server/src/codehealth/git.py::45`](../server/src/codehealth/git.py#L45), which adds `-c core.quotepath=off` so non-ASCII paths come back as text, and raises `CH002` with git's stderr when a checked command fails.

### Three kinds of "ref"

Everything that reads files takes a `ref` that means one of three things, defined at the top of the module ([`server/src/codehealth/git.py::17`](../server/src/codehealth/git.py#L17), [`server/src/codehealth/git.py::18`](../server/src/codehealth/git.py#L18)):

| `ref` value | Meaning | `files(ref)` uses | `blob_at(ref, path)` uses |
|---|---|---|---|
| `None` | Working tree, including untracked files that are not ignored | `git ls-files --cached --others --exclude-standard`, then hashes each file | hashes the file on disk |
| `":"` | The index (what `git commit` would record) | `git ls-files --stage` | `git rev-parse :path` |
| anything else | A commit-ish (branch, tag, SHA) | `git ls-tree -r <commit>` | `git rev-parse <ref>:path` |

The working-tree case is the clever one. [`server/src/codehealth/git.py::22`](../server/src/codehealth/git.py#L22) computes the id git **would** give a file's bytes (`sha1("blob <size>\0" + bytes)`). So an uncommitted file that is byte-identical to a committed version has the same id, and shares the same cache entry, as that commit's blob. When the content is genuinely new, the id is not in git's object store; `cat-file` reports it missing and the core falls back to reading the file from disk (see [section 9](#9-file-health-and-the-cache)).

### Commands used

| Method | git command | Notes |
|---|---|---|
| [`server/src/codehealth/git.py::27`](../server/src/codehealth/git.py#L27) | `rev-parse --show-toplevel` | Any failure, including git missing, becomes `CH001` |
| [`server/src/codehealth/git.py::80`](../server/src/codehealth/git.py#L80) | `cat-file --batch` | One process for any number of blobs; parses `<sha> <type> <size>` headers and skips `missing` |
| [`server/src/codehealth/git.py::110`](../server/src/codehealth/git.py#L110) / [`server/src/codehealth/git.py::113`](../server/src/codehealth/git.py#L113) | `rev-parse --verify <ref>^{commit}` | `resolve` raises, `try_resolve` returns `None` |
| [`server/src/codehealth/git.py::117`](../server/src/codehealth/git.py#L117) | `merge-base a b` | |
| [`server/src/codehealth/git.py::120`](../server/src/codehealth/git.py#L120) | `diff --name-status -z -M` (plus `--cached` for the index) | Renames detected; for the working tree, untracked files are appended as `added` ([`server/src/codehealth/git.py::142`](../server/src/codehealth/git.py#L142)) |
| [`server/src/codehealth/git.py::146`](../server/src/codehealth/git.py#L146) | `rev-parse --since=<window>` | git reads a date it cannot parse as "now", which would silently empty the window, so a window that resolves to now raises `CH004` |
| [`server/src/codehealth/git.py::153`](../server/src/codehealth/git.py#L153) | `log --no-merges -M --numstat -z --format=%x1e%H %at HEAD --since=<window>` | Checks the window first; merges skipped so a merge does not double-count its branch |
| [`server/src/codehealth/git.py::168`](../server/src/codehealth/git.py#L168) | `rev-list -1 --before=<window> HEAD` | The commit hotspot trends compare against |
| [`server/src/codehealth/git.py::172`](../server/src/codehealth/git.py#L172) | `rev-parse --is-shallow-repository` | Reported so the triage skill can warn about cut-off history |

### Parsing the log

[`server/src/codehealth/git.py::176`](../server/src/codehealth/git.py#L176) splits the output on the record separator `0x1E` that the format string puts before each commit. Within a record the header (`<sha> <unix time>`) ends at the first NUL, and then each numstat entry is either one NUL-terminated token `added<TAB>deleted<TAB>path`, or, for a rename, `added<TAB>deleted<TAB>` followed by two more tokens, the old path and the new path. Binary files report `-` for the counts, which parse as 0. The result is a list of `Commit(sha, timestamp, changes)` with each `FileChange` carrying `old_path` for renames ([`server/src/codehealth/protocols.py::13`](../server/src/codehealth/protocols.py#L13)).

## 9. File health and the cache

Every analysis funnels file scoring through one method, [`server/src/codehealth/analysis.py::75`](../server/src/codehealth/analysis.py#L75). It takes a mapping of path to blob id and returns path to `FileHealth`:

```mermaid
flowchart TB
    accTitle: How health_of scores a batch of files
    accDescr: Cached results are copied; misses are read from git in one batch, or from disk for new content, analyzed, stored and flushed once.

    IN["{path: blob id}"] --> LOOP{"cache.get(blob, key)?"}
    LOOP -- hit --> COPY["copy result, set path<br/>(same content may live at another path)"]
    LOOP -- miss --> MISS["collect misses"]
    MISS --> BATCH["history.read_blobs(misses)<br/>one git cat-file --batch"]
    BATCH --> FOUND{"blob in object store?"}
    FOUND -- yes --> AN["analyzer.analyze()"]
    FOUND -- "no (new worktree content)" --> DISK["history.read_worktree(path)"]
    DISK --> AN
    AN --> PUT["cache.put(blob, key, health)"]
    PUT --> FL["cache.flush(): one commit for the batch"]
    FL --> OUT["{path: FileHealth}"]
    COPY --> OUT
```

The cache key ([`server/src/codehealth/analysis.py::68`](../server/src/codehealth/analysis.py#L68)) is the blob id plus three parts:

```text
<blob sha1>  +  "<analyzer version>:<thresholds fingerprint>:<src|test>"
```

- the **analyzer version** ([`server/src/codehealth/analyzer.py::20`](../server/src/codehealth/analyzer.py#L20)) so a change to the rules invalidates old results; bump it whenever a metric or smell changes;
- the **thresholds fingerprint** so per-repo thresholds never mix;
- **src or test**, because the same bytes score differently in a test file (`large_assertion_block` only applies to tests).

Bytes are decoded as UTF-8 with replacement, so an odd encoding degrades instead of crashing. Writes are batched: `put` stages a row and `health_of` calls `flush` once at the end, in a `finally` so a failure part way still keeps what was analysed ([`server/src/codehealth/analysis.py::98`](../server/src/codehealth/analysis.py#L98)).

[`server/src/codehealth/cache.py::29`](../server/src/codehealth/cache.py#L29) stores the `FileHealth` as JSON in one table keyed by `(blob, key)` ([`server/src/codehealth/cache.py::41`](../server/src/codehealth/cache.py#L41)). The database file is per repository, under `cache_dir/<sha256 of the repo path, 16 hex>/cache.sqlite3` ([`server/src/codehealth/cache.py::76`](../server/src/codehealth/cache.py#L76)), never inside the repo. [`server/src/codehealth/cache.py::72`](../server/src/codehealth/cache.py#L72) keeps one `SqliteCache`, and so one connection, per database file for the life of the process, so repeated tool calls reuse it instead of opening a new connection each time. Calls run in whichever worker thread anyio picks, so the connection is opened with `check_same_thread=False` and every statement runs under a lock. If the cache cannot be opened (read-only home, corrupt file), [`server/src/codehealth/cache.py::83`](../server/src/codehealth/cache.py#L83) logs a warning and falls back to [`server/src/codehealth/cache.py::18`](../server/src/codehealth/cache.py#L18): slower, never broken. `cache = false` selects `NullCache` directly.

Because the key is content-based, the cache is shared across branches, across history (hotspot trends score old blobs) and across the working tree: switching branches and back costs nothing.

### Choosing files

[`server/src/codehealth/analysis.py::72`](../server/src/codehealth/analysis.py#L72) keeps a path when it ends in `.py`, matches an `include` glob and matches no `exclude` glob. The glob engine is [`server/src/codehealth/globs.py::31`](../server/src/codehealth/globs.py#L31), a tiny translator to regular expressions where `**/` means "zero or more directories" ([`server/src/codehealth/globs.py::36`](../server/src/codehealth/globs.py#L36)), `*`, `?` and character classes such as `[ab]`, `[a-z]` and `[!ab]` stop at `/` ([`server/src/codehealth/globs.py::22`](../server/src/codehealth/globs.py#L22)), an unclosed `[` is literal, and everything else is literal too. It exists because `fnmatch` lets `*` cross directories and `PurePath.full_match` is not available on Python 3.12.

When a caller passes explicit `paths`, [`server/src/codehealth/analysis.py::102`](../server/src/codehealth/analysis.py#L102) narrows the selection: each entry, with any leading `./` or trailing `/` removed, is a glob if it contains `*`, `?` or `[`, otherwise an exact file or a folder prefix, and it is matched only against files that `include` and `exclude` already allow. Naming an excluded file therefore returns nothing rather than bringing it back.

## 10. `code_health_review`: the state of the code

[`server/src/codehealth/analysis.py::118`](../server/src/codehealth/analysis.py#L118) lists the files at `ref` (working tree by default), selects them, scores them through `health_of` and sorts **worst first**, with unparseable files (score `None`, sorted as 0) at the very top. It returns:

- `files_analysed`, `average_score` and a count per band over **all** selected files;
- the first `limit` files (default 20) as `FileSummary`, each trimmed to its three worst smells unless `detail` is on ([`server/src/codehealth/analysis.py::132`](../server/src/codehealth/analysis.py#L132));
- the thresholds actually used, so a skill can quote them instead of defaults from memory;
- a summary that lists up to five files and stops at the first green one.

Pass `ref` to see the code as it was at a tag or commit; the cache makes repeated looks at history cheap.

## 11. `delta_review`: did this change make it worse?

The delta is the heart of the plugin: it judges a change against where it started, not against an absolute bar. [`server/src/codehealth/analysis.py::160`](../server/src/codehealth/analysis.py#L160) runs this pipeline:

```mermaid
flowchart TB
    accTitle: The delta_review pipeline
    accDescr: The delta picks a base and a target, diffs them, scores the changed files before and after, counts duplicate windows, then gives each file and the change a verdict.

    A{"base given?"} -- yes --> RB["resolve(base)"]
    A -- no --> DB["default_base():<br/>first of base_branches that resolves,<br/>merge-base with HEAD;<br/>else HEAD"]
    RB --> T["target: worktree -> None,<br/>staged -> ':', else a ref"]
    DB --> T
    T --> D["history.diff(base, target)<br/>keep entries whose new or old path is selected"]
    D --> BL["blob_at(base, old path) unless added<br/>blob_at(target, path) unless deleted"]
    BL --> H["health_of(before), health_of(after)"]
    H --> DU["_duplicates(): health_of(unchanged files),<br/>count each window at base and target"]
    DU --> CF["compare_file() per entry"]
    CF --> S["sort fail, warn, pass; overall verdict = worst"]
    S --> R["DeltaResult with gate from settings"]
```

**The default base** ([`server/src/codehealth/analysis.py::151`](../server/src/codehealth/analysis.py#L151)) is the merge-base of `HEAD` with the first of `main`, `master`, `origin/main`, `origin/master` that exists. On a feature branch this covers everything the branch did plus uncommitted edits. On `main` itself the merge-base is `HEAD`, so the delta shows only uncommitted work. With none of those branches, it falls back to `HEAD`.

**Targets.** `worktree` (the default) compares the base with the files on disk, so committed and uncommitted changes and new untracked files are all included. `staged` compares with the index, which is what a pre-commit check wants. Any other value is treated as a ref, which is how a pull request is checked (`base=main`, `target=feature`). Only changed files are scored, which is why the delta is fast on large repos. The duplicate check also reads the windows of the unchanged files, from the cache after the first run, so the first delta in a repo analyses every file once.

### The verdict for one file

[`server/src/codehealth/analysis.py::497`](../server/src/codehealth/analysis.py#L497) matches smells before and after by their key, the pair `(kind, qualified function name)` ([`server/src/codehealth/models.py::59`](../server/src/codehealth/models.py#L59)), and sorts them into added, fixed and worse (same key, higher value). Then:

```mermaid
flowchart TB
    accTitle: The verdict for one changed file
    accDescr: A deleted file passes; a score drop, a new red smell or a file that stops parsing fails; any other smell change or copied statements warns; otherwise it passes.

    D{"status deleted?"} -- yes --> PASS["pass"]
    D -- no --> F{"score dropped?<br/>OR a new red smell?<br/>(added red, or worse and newly red)<br/>OR stopped parsing?"}
    F -- yes --> FAIL["fail"]
    F -- no --> W{"any smell worse<br/>OR any smell added<br/>OR statements copied?"}
    W -- yes --> WARN["warn"]
    W -- no --> PASS
```

The `fail` checks are at [`server/src/codehealth/analysis.py::525`](../server/src/codehealth/analysis.py#L525) and [`server/src/codehealth/analysis.py::518`](../server/src/codehealth/analysis.py#L518); `warn` is [`server/src/codehealth/analysis.py::532`](../server/src/codehealth/analysis.py#L532). Because penalties are steps, the realistic cases are:

| Change | Score | Verdict |
|---|---|---|
| A function's nesting goes 4 to 5 (still warn) | unchanged | `warn`: existing smell got worse |
| Nesting goes 5 to 6 (crosses red) | drops 0.5 | `fail` |
| A new function adds a warn smell to an existing file | drops | `fail` |
| A new file with a warn smell | no before score | `warn` |
| A new file with a red smell | no before score | `fail` |
| A smell is fixed | rises | `pass`, with the fix listed |
| The file no longer parses | becomes `None` | `fail` |
| The change copies 6 or more statements of code found elsewhere | unchanged | `warn`, naming the other copy |

Note that a new warn smell in an existing file **fails** rather than warns, because it lowers the score. The `warn` for an added smell is reached for new files, or when another smell was fixed in the same change so the score did not drop.

**Functions that got worse.** Separately from smells, [`server/src/codehealth/analysis.py::552`](../server/src/codehealth/analysis.py#L552) lists functions whose cyclomatic complexity, nesting, length, arguments, bool ops or bumps went up **and** now sit at 80 percent or more of their threshold ([`server/src/codehealth/analysis.py::565`](../server/src/codehealth/analysis.py#L565)). This catches a function creeping towards a smell before it becomes one. Without `detail`, five are kept per file.

### Duplicate blocks

[`server/src/codehealth/analysis.py::215`](../server/src/codehealth/analysis.py#L215) answers "did this change add a copy of code the repo already has?". Unchanged files are the same at the base and the target, so their windows (one cached `health_of` pass) count toward both; the changed files' windows count toward the base before the change and toward the target after it. [`server/src/codehealth/analysis.py::449`](../server/src/codehealth/analysis.py#L449) then keeps a window of a changed file only when:

- it occurs at least twice at the target and more often than at the base, so moving a function to another file, or keeping an old copy, is never reported;
- it is one of the file's new copies: as many copies of that window as the file had at the base are treated as old, first ones first;
- another copy lies outside the block itself, which a run of same-shaped statements would otherwise match.

Overlapping windows (a copied run of 8 statements is three windows of 6) are merged into one `DuplicateBlock` with the first and last line, and a block inside another reported block is dropped. Each block names one other copy (`other_path`, `other_line`), preferring an unchanged file. The check only ever warns: it changes no score and adds no smell, because a repeated block is sometimes right and the person reading the review decides. `duplicate_statements = 0` turns it off, and test files never take part.

**Verdict and gate are different things.** The verdict describes the change; the gate decides what the CLI does about it. `DeltaResult` carries both, and `codehealth delta` exits 1 only when the gate is `fail` (`gate_is_fail = true`; the result reports it as `gate: "fail"`) and the verdict is `fail` ([`server/src/codehealth/cli.py::110`](../server/src/codehealth/cli.py#L110)). The MCP tool never fails a call because of the verdict.

## 12. Reading history: renames and bulk commits

Hotspots and coupling share [`server/src/codehealth/analysis.py::257`](../server/src/codehealth/analysis.py#L257), which reads the log once and prepares it:

1. **Renames.** The log is newest first, so a rename `old -> new` is seen before any commit that touched `old`. Each rename records `alias[old] = current(new)` ([`server/src/codehealth/analysis.py::275`](../server/src/codehealth/analysis.py#L275)), where `current` follows the chain to the newest name and guards against cycles ([`server/src/codehealth/analysis.py::263`](../server/src/codehealth/analysis.py#L263)). After the pass, every old name maps to today's name, so `a.py -> b.py -> c.py` all count towards `c.py`.
2. **Bulk commits.** A commit that touches more than `bulk_commit_files` analysed files (default 30) is dropped ([`server/src/codehealth/analysis.py::277`](../server/src/codehealth/analysis.py#L277)). Only selected Python files count, so a commit with two Python files and forty docs is kept. A mass reformat or a vendored import would otherwise make every file look hot and coupled to every other. Renames inside a bulk commit are still recorded first, so a large move does not break the rename chain.

```mermaid
flowchart TB
    accTitle: How the history reader treats each commit
    accDescr: Each commit's renames are recorded first, then a commit that touches more than 30 analysed files is skipped as bulk; the rest are kept.

    LOG["git log (newest first)"] --> R{"commit has renames?"}
    R -- yes --> AL["alias old -> current(new)"]
    R -- no --> B
    AL --> B{"more than 30 analysed files?"}
    B -- yes --> SK["skip, count as bulk"]
    B -- no --> KEEP["keep"]
    KEEP --> OUT["kept commits + renamed map"]
    SK --> OUT
```

Both analyses then keep only files that still exist in the working tree and are selected, so deleted files never show up.

## 13. `list_hotspots`: where debt costs the most

[`server/src/codehealth/analysis.py::288`](../server/src/codehealth/analysis.py#L288) counts, per current file, the commits and churn (lines added plus deleted) in the window, scores those files now, and ranks them:

```text
rank = (commits / commits of the most-changed file) x (10 - health)
```

([`server/src/codehealth/analysis.py::306`](../server/src/codehealth/analysis.py#L306)). The first factor is change frequency scaled to 0..1, the second is how unhealthy the file is. A red file nobody touches ranks low; a yellow file edited every week ranks high; a perfectly healthy file ranks 0 however often it changes. Because the scale is relative to the busiest file in this result, ranks compare files within one call, not across calls with a different `since` or `path_glob`.

The top `limit` files then get a **trend** from [`server/src/codehealth/analysis.py::331`](../server/src/codehealth/analysis.py#L331). It finds the last commit before the window ([`server/src/codehealth/analysis.py::332`](../server/src/codehealth/analysis.py#L332)), scores each hotspot's blob at that commit (trying today's name first, then each earlier name, nearest rename first, so `a.py -> b.py -> c.py` is found under whichever name it had then), and compares:

```mermaid
stateDiagram-v2
    accTitle: How a hotspot's trend is decided
    accDescr: With no commit before the window every hotspot is new; otherwise the file's health at that commit is compared with its health now.

    [*] --> NoStart: no commit before the window
    NoStart --> new
    [*] --> HasStart: commit before the window exists
    HasStart --> new: file absent at start
    HasStart --> unknown: unparseable then or now
    HasStart --> up: health now higher
    HasStart --> down: health now lower
    HasStart --> flat: same health
```

The result also reports `commits_analysed`, `bulk_commits_skipped` and `shallow_clone`, which the triage skill uses to say when history is too short or cut off.

## 14. `change_coupling`: files that move together

[`server/src/codehealth/analysis.py::363`](../server/src/codehealth/analysis.py#L363) turns each kept commit into the set of current, selected files it touched, then counts every file and every unordered pair ([`server/src/codehealth/analysis.py::384`](../server/src/codehealth/analysis.py#L384)). Coupling strength is

```text
percent = shared commits / mean(commits of a, commits of b) x 100
```

([`server/src/codehealth/analysis.py::389`](../server/src/codehealth/analysis.py#L389)). Pairs are shown when they share at least `min_shared` commits (default 5) **and** reach `min_percent` (default 30). The minimum count stops two files that changed together once from reading as 100 percent coupled. Pass `path` to see only pairs that include one file; a leading `./` or trailing `/` is removed first.

The same pass answers a second question: **which source files change without their tests?** [`server/src/codehealth/analysis.py::424`](../server/src/codehealth/analysis.py#L424) walks the same commit sets, skips test files, `__init__.py` and `conftest.py`, and for each source file finds its test file with [`server/src/codehealth/analysis.py::414`](../server/src/codehealth/analysis.py#L414): `x.py` (or `_x.py`) maps to `test_x.py` or `x_test.py`, and when several match, the one whose folders share the most path parts with the source wins. Each commit where the source changed and that test did not is counted. A source with no test file at all counts every commit.

```mermaid
flowchart TB
    accTitle: How change_coupling reads the kept commits
    accDescr: One pass over the kept commits gives per-file counts, pair counts filtered by the two thresholds, and the source files that changed without their matching test.

    C["kept commits"] --> SET["files per commit<br/>(current + selected, renamed to newest)"]
    SET --> PF["per-file commit counts"]
    SET --> PR["pair counts: combinations(sorted files, 2)"]
    PR --> FIL{"shared >= min_shared AND<br/>percent >= min_percent?"}
    FIL -- yes --> PAIRS["pairs, strongest first"]
    SET --> SRC["for each source file in the commit:<br/>did its matching test change too?"]
    SRC --> MISS["changed_without_tests, most first"]
```

Pairs and `changed_without_tests` come from the same commit sets, so one call reads the history once and answers both questions.

## 15. Result models

All results are pydantic models in [`server/src/codehealth/models.py`](../server/src/codehealth/models.py). The MCP SDK derives each tool's output schema from them, the CLI serialises them with `--format json`, and the `Field` descriptions become schema descriptions that Claude reads.

```mermaid
classDiagram
    accTitle: What one file scores, and the review result
    accDescr: FileHealth holds a file's smells and function metrics; ReviewResult lists FileSummary rows, each with its worst smells.

    class FileHealth {
        +str path
        +float score
        +Band band
        +int lines
        +list~Smell~ smells
        +list~FunctionMetrics~ functions
        +str error
    }
    class Smell {
        +SmellKind kind
        +str function
        +int line
        +str metric
        +int value
        +int threshold
        +str severity
        +float penalty
        +key()
    }
    class FunctionMetrics {
        +str name
        +int line
        +int lines
        +int cyclomatic
        +int nesting
        +int bumps
        +int max_bool_ops
        +int arguments
        +int max_consecutive_asserts
    }
    class ReviewResult {
        +str ref
        +int files_analysed
        +float average_score
        +dict bands
        +list~FileSummary~ files
        +str summary
    }
    class FileSummary {
        +str path
        +float score
        +int smell_count
        +list~Smell~ smells
    }
    FileHealth "1" *-- "many" Smell
    FileHealth "1" *-- "many" FunctionMetrics
    ReviewResult "1" *-- "many" FileSummary
    FileSummary "1" *-- "many" Smell
```

`ReviewResult` carries one `FileSummary` per file, trimmed to its three worst smells unless `detail` is on; the full `FileHealth`, with every function's metrics, stays inside the server.

```mermaid
classDiagram
    accTitle: The delta result
    accDescr: DeltaResult holds one FileDelta per changed file, with the smells added, fixed and worse, the functions that got worse and the copied blocks.

    class DeltaResult {
        +str base
        +str base_label
        +str target
        +str verdict
        +str gate
        +list~FileDelta~ files
        +str summary
    }
    class FileDelta {
        +str path
        +str status
        +float score_before
        +float score_after
        +list~Smell~ smells_added
        +list~Smell~ smells_fixed
        +list~Smell~ smells_worse
        +list~FunctionChange~ functions_worse
        +list~DuplicateBlock~ duplicates_added
        +str verdict
    }
    class Smell
    class FunctionChange {
        +str function
        +str metric
        +int before
        +int after
    }
    class DuplicateBlock {
        +int line
        +int end_line
        +str function
        +str other_path
        +int other_line
    }
    DeltaResult "1" *-- "many" FileDelta
    FileDelta "1" *-- "many" Smell
    FileDelta "1" *-- "many" FunctionChange
    FileDelta "1" *-- "many" DuplicateBlock
```

`Smell` has the fields shown in the first diagram. A `FileDelta` keeps the smells added, fixed and worse in three lists, so a review can say what changed and not only how the score moved.

```mermaid
classDiagram
    accTitle: The hotspot and coupling results
    accDescr: HotspotsResult lists Hotspot rows; CouplingResult lists coupled pairs and the source files that changed without their tests.

    class HotspotsResult {
        +str since
        +int commits_analysed
        +int bulk_commits_skipped
        +bool shallow_clone
        +list~Hotspot~ hotspots
        +str summary
    }
    class Hotspot {
        +str path
        +int commits
        +int churn
        +float health
        +float rank
        +str trend
        +float health_at_start
    }
    class CouplingResult {
        +str since
        +list~CouplingPair~ pairs
        +list~MissingTestChange~ changed_without_tests
        +str summary
    }
    class CouplingPair {
        +str a
        +str b
        +int shared_commits
        +float percent
    }
    class MissingTestChange {
        +str source
        +str test
        +int source_commits
        +int commits_without_test
    }
    HotspotsResult "1" *-- "many" Hotspot
    CouplingResult "1" *-- "many" CouplingPair
    CouplingResult "1" *-- "many" MissingTestChange
```

`FileHealth` is internal: it is what the analyzer returns and the cache stores. The four `*Result` models are what leaves the server; each also carries `repo` and, for review and delta, the `thresholds` in force. The diagrams leave out a few fields for space; [`server/src/codehealth/models.py::95`](../server/src/codehealth/models.py#L95) through [`server/src/codehealth/models.py::203`](../server/src/codehealth/models.py#L203) have them all.

## 16. Errors

There is one error type, [`server/src/codehealth/errors.py::6`](../server/src/codehealth/errors.py#L6), with a stable code, a message and a remediation, all in the exception text so Claude can act on it.

| Code | Raised when | Factory |
|---|---|---|
| `CH001` | The path is not inside a git repository, or git is not installed | [`server/src/codehealth/errors.py::14`](../server/src/codehealth/errors.py#L14) |
| `CH002` | A checked git command failed, for example an unknown ref | [`server/src/codehealth/errors.py::22`](../server/src/codehealth/errors.py#L22) |
| `CH003` | `[tool.codehealth]` or a `CODEHEALTH_*` variable is invalid | [`server/src/codehealth/errors.py::30`](../server/src/codehealth/errors.py#L30) |
| `CH004` | A `since` or `hotspot_window` value is not a date git understands | [`server/src/codehealth/errors.py::38`](../server/src/codehealth/errors.py#L38) |

Over MCP a `CodeHealthError` becomes a `ToolError`, so the call returns `isError` with the message instead of crashing the server. In the CLI it prints `codehealth: <message>` to stderr and exits 2 ([`server/src/codehealth/cli.py::96`](../server/src/codehealth/cli.py#L96)). Some git calls run unchecked on purpose (`blob_at`, `try_resolve`, `merge_base`, `commit_before`, `is_shallow`) and return `None` or empty on failure, because "not there" is a normal answer for them. `log` runs unchecked too (a repo with no commits has no history), but only after `check_since` has rejected an unreadable window.

## 17. The CLI

[`server/src/codehealth/cli.py::68`](../server/src/codehealth/cli.py#L68) is a pydantic-settings `BaseSettings` with one `CliSubCommand` per analysis plus `mcp`, so every option is a typed flag in kebab case. Global options are `--repo` (default `.`) and `--log-level`. [`server/src/codehealth/cli.py::100`](../server/src/codehealth/cli.py#L100) dispatches on the subcommand type and calls the same `build()` and `CodeHealth` methods as the server; `delta` also accepts `--staged` and `--gate-is-fail true|false` (or the older `--gate warn|fail`), which [`server/src/codehealth/cli.py::123`](../server/src/codehealth/cli.py#L123) passes to `build` as an override. [`server/src/codehealth/cli.py::132`](../server/src/codehealth/cli.py#L132) prints the markdown summary, or the whole model with `--format json`.

| Exit code | Meaning |
|---|---|
| 0 | Success, including a failed delta under `gate_is_fail = false` |
| 1 | `delta` with `gate_is_fail = true` and a failing file |
| 2 | A `CodeHealthError` (CH001 to CH004) |

The CLI is also reachable without installing the plugin: `uvx --from "git+https://github.com/seanreed1111/claude-plugins-for-python-devs#subdirectory=plugins/code-health/server" codehealth --help`.

### In CI: the composite action

Cloud coding sessions can't install plugins, so the delta also runs in GitHub Actions, where it checks every push whoever wrote it. [`action/action.yml::20`](../action/action.yml#L20) is a composite action with two steps: it installs a pinned uv ([`action/action.yml::23`](../action/action.yml#L23)), then runs the CLI from the `server/` folder next to it ([`action/action.yml::66`](../action/action.yml#L66)) with `--format json`, and hands the result to [`action/report.py`](../action/report.py).

```mermaid
flowchart TB
    accTitle: What the composite action does on each push and pull request
    accDescr: After a full checkout the action picks a base from the event, runs codehealth delta against HEAD, and report.py turns the JSON into a job summary and annotations; the step exits with the CLI's code.

    EV["pull_request or push"] --> CO["actions/checkout<br/>fetch-depth: 0"]
    CO --> BASE{"event"}
    BASE -- "pull_request" --> PR["base = HEAD^1<br/>(the merge commit's base side)"]
    BASE -- "push" --> PU["base = github.event.before"]
    BASE -- "other, or no earlier commit" --> DEF["no --base: merge-base with main"]
    PR & PU & DEF --> D["codehealth delta --target HEAD --format json"]
    D --> R["report.py"]
    R --> SUM["job summary: mode, base, verdict, table"]
    R --> ANN["::warning / ::error on changed lines"]
    D --> EXIT["exit code: 0 pass or warn mode,<br/>1 fail mode and a failed file, 2 error"]
```

- **One pin for both.** The action runs the server from `../server` relative to the action's own folder ([`action/action.yml::33`](../action/action.yml#L33)), so from the same commit as the action, so a caller's single SHA fixes the steps and the analysis together. The plugin itself tracks the latest commit; CI deliberately does not, so a push here can't change another repo's checks.
- **The base.** [`action/action.yml::48`](../action/action.yml#L48) picks it: a pull request's checkout is a merge commit, and its first parent is the base branch as merged, so the diff is exactly the pull request; a push compares with the commit it replaced, unless that is all zeros (a new branch) or missing from the history, in which case the CLI's own default applies. A shallow clone stops the step with an error, since the base would be missing.
- **The gate is the CLI's.** The action passes no gate flag. `codehealth delta` reads `CODEHEALTH_GATE_IS_FAIL`, then `[tool.codehealth] gate_is_fail` ([section 6](#6-configuration)), so CI and a local run agree, and the step's exit code is the CLI's ([the table above](#17-the-cli)).
- **Report.** [`action/report.py::107`](../action/report.py#L107) appends the mode, the base, the CLI's summary and a table of changed files to `$GITHUB_STEP_SUMMARY`. [`action/report.py::88`](../action/report.py#L88) prints one workflow command per new smell, worse smell, copied block and unparsable file, as an error only for a failed file in fail mode. [`action/report.py::28`](../action/report.py#L28) and [`action/report.py::23`](../action/report.py#L23) encode the values, so a path or name can't end a command early. It uses only the standard library and runs on the runner's `python3 -I`.
- **Its own environment.** `UV_PROJECT_ENVIRONMENT` puts the server's venv under `$RUNNER_TEMP`, out of the checked-out repo.

The marketplace repo runs the action on its own changes from the commit under test (`uses: $/plugins/code-health/action`, the `code-health` job in `.github/workflows/checks.yml`), and `python-dev-toolkit`'s `ci-checks` template adds it, pinned, to other repos. For anyone else, [`../../templates/github-actions/python-checks.yml`](../../../templates/github-actions/python-checks.yml) is a standalone workflow to copy, with the same pin; a test keeps the two pins equal.

## 18. The plugin surface: skills, commands and python-dev-toolkit

The server only measures. The plugin's markdown files decide **when** Claude measures and **how** it explains the numbers.

```mermaid
flowchart TB
    accTitle: How the plugin's commands and skills route work to the tools and to python-dev-toolkit
    accDescr: Two commands lead into two skills; each skill has Claude call a fixed set of codehealth tools, and hands test work to python-dev-toolkit when that plugin is installed.

    user(["User<br/>[Person]<br/>Works with Claude Code"]):::person

    subgraph plugin["System: code-health plugin"]
        health["/code-health:health<br/>[Command: Markdown]<br/>staged or a base ref"]:::component
        hotspots["/code-health:hotspots<br/>[Command: Markdown]<br/>a glob or a since value"]:::component
        review["code-health-review<br/>[Skill: Markdown]<br/>Is this change OK?"]:::component
        triage["hotspot-triage<br/>[Skill: Markdown]<br/>Where is my debt?"]:::component
        server["codehealth MCP server<br/>[Container: Python]<br/>4 read-only tools"]:::container
    end

    toolkit["python-dev-toolkit<br/>[External system: plugin]<br/>Tests and validation"]:::external

    user -->|"Asks 'is this change OK?'"| review
    user -->|"Asks 'where is my debt?'"| triage
    user -->|"Types the command"| health
    user -->|"Types the command"| hotspots
    health -->|"Starts, with arguments"| review
    hotspots -->|"Starts, with arguments"| triage
    review -->|"Calls delta_review, then<br/>code_health_review (detail),<br/>change_coupling (path)"| server
    triage -->|"Calls list_hotspots,<br/>change_coupling, code_health_review<br/>(top files, detail)"| server
    review -->|"Hands tests to ai-code-test-gaps<br/>and review to ai-code-validator,<br/>if installed"| toolkit
    triage -->|"Points to pytest and<br/>ai-code-test-gaps, if installed"| toolkit

    classDef person fill:#08427b,stroke:#052e56,color:#ffffff
    classDef container fill:#438dd5,stroke:#2e6295,color:#ffffff
    classDef component fill:#85bbf0,stroke:#5d82a8,color:#000000
    classDef external fill:#999999,stroke:#6b6b6b,color:#ffffff
```

| Key | Meaning |
|---|---|
| Dark blue, rounded ends | Person |
| Light blue | A command or skill file in the plugin |
| Mid blue | The codehealth MCP server |
| Grey | Another plugin, outside code-health |
| Box with a `System:` label | The code-health plugin |

- [`skills/code-health-review/SKILL.md`](../skills/code-health-review/SKILL.md) runs `delta_review`, drills into the worst failed or warned files with `code_health_review` and `detail`, writes one line per decline (function, metric before and after, why it matters, one fix from its smell-to-fix table), and hands missing tests to `python-dev-toolkit`. It suggests fixes and changes code only when asked.
- [`skills/hotspot-triage/SKILL.md`](../skills/hotspot-triage/SKILL.md) gathers hotspots, coupling and detailed reviews of the top files, then picks three targets weighing rank, trend, coupling across modules and missing tests, says what to leave alone, and recommends which target to start with.
- [`commands/health.md`](../commands/health.md) and [`commands/hotspots.md`](../commands/hotspots.md) are shortcuts that map their arguments onto those skills (`staged` or a base ref; a glob or a `since` value).

Each skill's `allowed-tools` front matter pre-approves exactly the MCP tools it calls, using their full names `mcp__plugin_code-health_codehealth__<tool>`. Users who call the tools outside the skills can allow `mcp__plugin_code-health_codehealth__*` in their settings.

The plugin depends on `python-dev-toolkit` only by reference: the skills mention its skill and agent names and fall back to listing untested functions when it is absent. Nothing is duplicated between the two plugins.

## 19. How it is tested

98 tests run with `uv run pytest` in `server/`, plus `ty check` with every rule an error and ruff, all in CI (the `codehealth` job in `.github/workflows/checks.yml`, which also checks that this document is current).

```mermaid
flowchart TB
    accTitle: Which tests check which layer, and what each runs over
    accDescr: Pure functions are tested directly, the core over in-memory fakes and over throwaway git repos, and the front doors through the real MCP server and CLI.

    subgraph pure["Layer: Pure functions"]
        TA["test_analyzer.py<br/>[Test: pytest]<br/>metrics, smells, boundaries, bands"]
        TGL["test_globs.py, test_git.py<br/>[Test: pytest]<br/>globs, parse_log"]
        TCF["test_config.py<br/>[Test: pytest]<br/>gate_is_fail and the older gate"]
    end
    subgraph fakes["Layer: Core over in-memory fakes"]
        FH["FakeHistory + FakeCache<br/>[Fixture: fakes.py]<br/>Hand-built commits"]
        TAN["test_analysis.py<br/>[Test: pytest]<br/>compare_file, hotspots, coupling"]
    end
    subgraph realgit["Layer: Core over real git"]
        RP["Repo fixture<br/>[Fixture: conftest.py]<br/>git init in tmp, fixed clock,<br/>isolated cache dir"]
        TAG["test_analysis.py, test_git.py<br/>[Test: pytest]<br/>delta on worktree, staged, refs"]
    end
    subgraph doors["Layer: Front doors"]
        MC["mcp.Client(mcp)<br/>[Fixture: MCP SDK, in memory]<br/>Drives the real server"]
        TS["test_server.py<br/>[Test: pytest]<br/>tool list, calls, errors"]
        TC["test_cli.py<br/>[Test: pytest]<br/>exit codes, formats"]
        TE["test_edge_cases.py<br/>[Test: pytest]<br/>regressions"]
        BDD["delta.feature<br/>[Test: pytest-bdd]<br/>the delta's contract"]
    end

    FH -->|"Stands in for git and SQLite"| TAN
    RP -->|"Creates throwaway repos for"| TAG
    MC -->|"Calls the tools for"| TS
    pure ~~~ fakes
    fakes ~~~ realgit
    realgit ~~~ doors
```

- [`server/tests/fakes.py::30`](../server/tests/fakes.py#L30) and [`server/tests/fakes.py::10`](../server/tests/fakes.py#L10) implement the protocols in memory, so hotspot ranking, rename following, bulk skipping, trends and coupling percentages are tested with hand-built commit lists. `FakeCache` counts hits, which is how the cache is tested.
- [`server/tests/conftest.py::71`](../server/tests/conftest.py#L71) creates throwaway git repos with a deterministic clock and commits. An autouse fixture points `CODEHEALTH_CACHE_DIR` at a temp folder so tests never touch `~/.cache` ([`server/tests/conftest.py::24`](../server/tests/conftest.py#L24)).
- [`server/tests/test_server.py::11`](../server/tests/test_server.py#L11) drives the real `MCPServer` through the SDK's in-memory client and checks that all four tools are read-only and have output schemas.
- [`server/tests/test_edge_cases.py`](../server/tests/test_edge_cases.py) holds one regression test for each sharp edge fixed in December 2026 (see [section 21](#21-known-limits-and-sharp-edges)).
- [`../../tests/test_code_health_action.py`](../../../tests/test_code_health_action.py) covers the CI action, with the standard library only: escaping, which findings become warnings or errors, the summary, and, when uv is on `PATH`, the action's script itself on a scratch repo for a push in warn and fail mode. It runs in the `hooks` job; the `code-health` job then runs the real action on every push.
- [`server/tests/features/delta.feature::1`](../server/tests/features/delta.feature#L1) states the delta's contract in Gherkin: a deliberately worsened function fails, flattening it passes with the fix listed, and the gate (not the verdict) decides the exit code.

## 20. Extending codehealth

**Add a smell.** Add the kind to `SmellKind` in `models.py`, a weight to `WEIGHTS`, a threshold field to `Thresholds` (which also exposes it in `[tool.codehealth.thresholds]` and changes the fingerprint), a metric to `FunctionMetrics` and `measure()` if it needs one, and the rule to `function_smells()`. If the metric should show in `functions_worse`, add it to [`server/src/codehealth/analysis.py::37`](../server/src/codehealth/analysis.py#L37). Bump `ANALYZER_VERSION` so cached results are recomputed, add boundary tests to `test_analyzer.py`, and update the scoring table in the plugin README and the fix table in the review skill.

**Add a language.** Write a class with a `version` attribute and `analyze(path, source, thresholds) -> FileHealth`, and choose it in `app.build()`. Today the core assumes Python in two places: `_selected` requires `.py`, and `_select_paths` and `is_test_file` assume Python naming. Moving the extension and test-file rules onto the `LanguageAnalyzer` protocol would be the first step.

**Add a tool.** Add a method to `CodeHealth` that returns a new pydantic model with a `summary`, then a thin `@mcp.tool(annotations=READ_ONLY)` wrapper in `server.py` that calls `_call`, and a subcommand in `cli.py`. Add an in-memory MCP test next to the others. The intent doc's v1 tools (`function_xray`, `health_trend`) fit this shape.

**Swap history or cache.** Anything that satisfies `HistorySource` or `Cache` can be passed to `CodeHealth`; only `app.build()` changes. A `Cache` needs `get`, `put` and `flush`; `flush` may do nothing.

## 21. Known limits and sharp edges

### Fixed in December 2026

Writing the first version of this document turned up ten sharp edges in v0. All ten are fixed, each with a regression test in [`server/tests/test_edge_cases.py`](../server/tests/test_edge_cases.py) (the glob case is in [`server/tests/test_globs.py`](../server/tests/test_globs.py)).

| # | Was | Now | Test |
|---|---|---|---|
| 1 | Explicit `paths` bypassed `include` and `exclude`, so `review vendor/b.py` scored an excluded file | Paths narrow the selection and never bring back an excluded file | [`server/tests/test_edge_cases.py::40`](../server/tests/test_edge_cases.py#L40) |
| 2 | `[` counted as a glob but was matched literally, so `src/[ab].py` matched nothing | Character classes `[ab]`, `[a-z]`, `[!ab]` work | [`server/tests/test_edge_cases.py::54`](../server/tests/test_edge_cases.py#L54) |
| 3 | Two functions with one qualified name (property getter and setter) collided in the delta: the score dropped with no smell named | Repeats are numbered `C.x#2`; analyzer version bumped to 2 | [`server/tests/test_edge_cases.py::65`](../server/tests/test_edge_cases.py#L65) |
| 4 | A `since` git could not read gave "0 commits" instead of an error | `CH004` | [`server/tests/test_edge_cases.py::74`](../server/tests/test_edge_cases.py#L74) |
| 5 | `change_coupling` found nothing for `./src/a.py` | `./` and trailing `/` removed | [`server/tests/test_edge_cases.py::90`](../server/tests/test_edge_cases.py#L90) |
| 6 | Every tool call opened a new SQLite connection, and the build ran on the event loop | One connection per database for the process; build runs in the worker thread | [`server/tests/test_edge_cases.py::100`](../server/tests/test_edge_cases.py#L100) |
| 7 | One SQLite commit per file analysed | One commit per batch | [`server/tests/test_edge_cases.py::106`](../server/tests/test_edge_cases.py#L106) |
| 8 | Bulk-commit detection counted every file type | Counts analysed Python files only | [`server/tests/test_edge_cases.py::136`](../server/tests/test_edge_cases.py#L136) |
| 9 | Hotspot trends tried only one old name after a chain of renames | Tries every earlier name, nearest first | [`server/tests/test_edge_cases.py::145`](../server/tests/test_edge_cases.py#L145) |
| 10 | The `compare_file` docstring described the warn rule more narrowly than the code | Docstring matches the code | n/a |

Two of these change behaviour a user can see: naming an excluded file in `paths` now returns no file, and a date git cannot parse is now an error. Fix 3 bumped `ANALYZER_VERSION`, so cached scores are recomputed once after upgrading.

### Limits that remain, by design for v0

- **Python only.** The core still assumes `.py` files and Python test naming (see [section 20](#20-extending-codehealth)).
- **No history cache.** `git log` is read on every hotspot or coupling call; this was well under a second on a 1,500-commit repo.
- **Ranks are relative.** A hotspot's rank is scaled by the busiest file in the same result, so it compares files within one call, not across calls with a different `since` or `path_glob`.
- **Numbered names follow source order.** If two same-named functions swap places, their `#n` suffixes swap too, and the delta reports that as one smell fixed and one added.
- **Duplicates are syntactic.** The duplicate check matches statements with the same shape after renaming variables. It misses a copy that was reordered, partly rewritten or shorter than `duplicate_statements`, and it can match two pieces of boilerplate that happen to line up. That is why it only warns.
- **CI updates only when the pin moves.** Repos run the action at the commit their workflow names, so a fix here reaches them only when someone updates the SHA (`ci-checks`, "Updating a pinned action").
- **Annotations are capped.** [`action/report.py::20`](../action/report.py#L20), and GitHub keeps at most 10 warnings and 10 errors per step as annotations, so a large change shows its first findings on the lines; the job summary always lists every changed file up to [`action/report.py::19`](../action/report.py#L19).
- **"now" is not a window.** Any `since` that git resolves to the current time, including `now` and `0 days ago`, is refused as `CH004`.

## 22. Quick index for agents

| If you need to... | Start at |
|---|---|
| Change how a smell is detected | [`server/src/codehealth/analyzer.py::194`](../server/src/codehealth/analyzer.py#L194) |
| Change scoring or bands | [`server/src/codehealth/analyzer.py::320`](../server/src/codehealth/analyzer.py#L320), [`server/src/codehealth/models.py::37`](../server/src/codehealth/models.py#L37) |
| Change delta verdict rules | [`server/src/codehealth/analysis.py::497`](../server/src/codehealth/analysis.py#L497) |
| Change the default delta base | [`server/src/codehealth/analysis.py::151`](../server/src/codehealth/analysis.py#L151) |
| Change hotspot ranking or trends | [`server/src/codehealth/analysis.py::306`](../server/src/codehealth/analysis.py#L306), [`server/src/codehealth/analysis.py::331`](../server/src/codehealth/analysis.py#L331) |
| Change coupling or test matching | [`server/src/codehealth/analysis.py::363`](../server/src/codehealth/analysis.py#L363), [`server/src/codehealth/analysis.py::414`](../server/src/codehealth/analysis.py#L414) |
| Add or change a setting | [`server/src/codehealth/config.py::55`](../server/src/codehealth/config.py#L55) |
| Change which repo the server analyses | [`server/src/codehealth/server.py::52`](../server/src/codehealth/server.py#L52) |
| Add a git command | [`server/src/codehealth/git.py::41`](../server/src/codehealth/git.py#L41) and [`server/src/codehealth/protocols.py::40`](../server/src/codehealth/protocols.py#L40) |
| Change a tool's schema or description | [`server/src/codehealth/server.py::71`](../server/src/codehealth/server.py#L71) and its siblings, plus `models.py` |
| Change what Claude does with the results | [`skills/code-health-review/SKILL.md`](../skills/code-health-review/SKILL.md), [`skills/hotspot-triage/SKILL.md`](../skills/hotspot-triage/SKILL.md) |
| Change how the server starts | [`.mcp.json`](../.mcp.json) |
| Change the CI check | [`action/action.yml`](../action/action.yml), [`action/report.py`](../action/report.py) |

When you change behaviour, keep these in step: the plugin README's scoring and configuration tables and its CI section, the skills' notes, the tool docstrings in `server.py` (Claude reads them), `ANALYZER_VERSION` for any scoring change, and this document's line references.

## 23. Keeping this document accurate

`ARCHITECTURE.md` is generated; edit [`docs/ARCHITECTURE.src.md`](../docs/ARCHITECTURE.src.md) and rebuild. In the source, a code reference names a file and a piece of code on the line it should point to, rather than a line number, and [`docs/build_architecture.py`](../docs/build_architecture.py) turns each one into a `path::line` link. Its docstring gives the exact syntax.

```bash
python plugins/code-health/docs/build_architecture.py          # rebuild ARCHITECTURE.md
python plugins/code-health/docs/build_architecture.py --check  # what CI runs
```

The build stops, listing every problem, when a referenced file is gone, a piece of code is no longer found, or it now matches more than one line. CI runs `--check` in the `codehealth` job, so a code change that moves a referenced line fails until the document is rebuilt and committed. The repository's `diagrams` CI job checks this document's Mermaid diagrams with python-dev-toolkit's `hooks/diagram_check.py --render` and fails on an error, such as a diagram too wide to read; run `python3 hooks/diagram_check.py check --render plugins/code-health/docs/ARCHITECTURE.src.md` from the repository root with the `mermaid` 13.0.0 CLI before pushing a changed one.
