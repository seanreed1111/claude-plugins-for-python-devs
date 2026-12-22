---
name: beads-setup
description: Use when work needs Beads (the `bd` issue tracker) and `bd` may not be installed - before tracking a plan or a new project's steps in beads, when `bd --version` fails or `bd` is "command not found", or when the user asks to install or set up beads. Checks whether `bd` is installed, installs it for the user's OS if it isn't, then hands off to the beads standing rule, which asks the user before `bd init`.
---

# Beads setup: check and install `bd`

Beads (`bd`) is an issue tracker that lives in the repository: issues sit in a local Dolt database under `.beads/`, and agents read and update them with the `bd` CLI instead of keeping markdown TODO lists. The user's standing rule says how beads is used: planned work is tracked in `bd`, `bd init` runs only after the user says yes, and beads' configuration and git hooks path are left alone. That rule also says to install `bd` when it's missing. This skill is the install part: **check that `bd` is installed, install it for the OS if it isn't, then follow the standing rule.**

## Quick path

Follow these steps in order. Each one points to the section with the detail.

1. Read the project (section 0).
2. Run `bd --version` (section 1).
3. Install `bd` for the OS if it's missing (section 2).
4. If there's no `.beads/`, ask the user before `bd init --non-interactive --skip-agents` (section 3).
5. File one issue per step and link the dependencies (section 3).

**Done when:** `bd --version` prints a version and, in a set-up repo, `bd ready` opens the database (section 4).

Versions this skill was checked against (December 2026):

| Tool | Version | Notes |
|---|---|---|
| `bd` (Beads) | 1.4.0 | Latest release on npm (`@beads/bd`). Project home: https://github.com/gastownhall/beads (it lived at `steveyegge/beads` before, and older docs still use that address) |
| Go | 1.24+ | Only for `go install` or building from source, which this skill avoids |

Beads changes fast. Before you state version-specific behaviour, check the installation guide (https://github.com/gastownhall/beads/blob/main/docs/getting-started/installation.md) and `bd <command> --help` for the installed version.

## 0. Read the project first

- The project's `CLAUDE.md` and `AGENTS.md`: if they say how issues are tracked, or that the repo uses another tracker, the project's rule wins. Ask the user before adding Beads beside another tracker.
- Is there a `.beads/` folder already? Then the repo is set up: once `bd` works, use it as the standing rule says, and never run `bd init` there again.

## 1. Check that `bd` is installed

Run this first, every time, before installing anything:

```bash
bd --version
```

- It prints `bd version 1.x.y (...)`: `bd` is installed. Go to section 3. If it's much older than the version in the table above, tell the user and suggest the upgrade steps in the installation guide ("Updating bd"); don't upgrade unasked, because an upgrade can include a database migration.
- `command not found` (bash), `bd : The term 'bd' is not recognized` (PowerShell) or `'bd' is not recognized` (cmd): it isn't installed, or isn't on `PATH`. Check the usual places before installing a second copy: `~/.local/bin/bd`, `$(go env GOPATH)/bin/bd`, `$(npm prefix -g)/bin/bd` on macOS and Linux; `where.exe bd` and `%USERPROFILE%\go\bin\bd.exe` on Windows. If one is there, the fix is `PATH`, not a new install.

## 2. Install `bd` when it's missing

Say in one line what you're about to install and how; Claude Code then asks the user to approve the command. Pick the method by OS. All of these install a prebuilt release binary that supports Beads' embedded database, so no Go, C compiler or Dolt install is needed.

**Windows (PowerShell):**

```powershell
irm https://raw.githubusercontent.com/gastownhall/beads/main/install.ps1 | iex
```

The script downloads the latest Windows release ZIP, checks it against the release's `checksums.txt`, and installs `bd.exe`. If it warns that its folder isn't on `PATH`, add that folder (the script prints the `setx` line), then open a new terminal. Allow `bd.exe` loopback traffic if a firewall asks: Beads talks to its database over `127.0.0.1`. If Node.js is already installed, `npm install -g @beads/bd` works too; it installs `bd` as a `bd.cmd` shim, so code that starts it with Node's `execFile` or `spawn` needs `shell: true`.

**macOS and Linux with Homebrew** (Beads' recommended method):

```bash
brew install beads
```

**Linux, macOS or FreeBSD without Homebrew:**

```bash
curl -fsSL https://raw.githubusercontent.com/gastownhall/beads/main/scripts/install.sh | bash
```

The script detects the platform, downloads the release archive and checks it against `checksums.txt`, and tells you if its install folder needs adding to `PATH`.

**Other ways,** when the above don't fit: `npm install -g @beads/bd` (any OS with Node.js), or `mise install github:gastownhall/beads` then `mise use -g github:gastownhall/beads` (any OS with mise). Avoid `go install` and source builds: the plain `go install` binary is server-mode only and can't use the embedded database `bd init` sets up by default.

Then confirm, in a new shell if `PATH` changed:

```bash
bd --version
```

If it still fails, stop and tell the user what happened, with the installer's last lines. Don't try another installer on top without saying so, and don't switch to another tracker.

## 3. Hand off to the standing rule

With `bd` working, follow the user's beads standing rule. In short:

- In a git repository with no `.beads/`, ask the user for a yes, then run `bd init --non-interactive --skip-agents`. Never run it unasked, outside a git repository, or a second time. It adds `.beads/` (with its own `.gitignore` for the Dolt data and lock files), appends a Beads block to `.gitignore` (or leaves it alone if the `python-project-setup` gitignore template already has one), and points git's `core.hooksPath` at `.beads/hooks`. `--skip-agents` keeps it from writing `AGENTS.md`, `CLAUDE.md` or other agent files.
- Track the plan's steps as issues: `bd create`, `bd dep add`, claim before starting, close with a reason, `--json` when parsing output (exact syntax in "Commands you'll use" below).
- Leave beads' configuration, its `.beads/` files and the git hooks path alone.

### Commands you'll use

Checked with `bd` 1.4.0 in a scratch git repository: each line below ran and did what it says. `bd <command> --help` has the rest.

```bash
bd create "Write the parser" -d "Parse the input rows" -t task -p 1   # title, description, type, priority 0-4 (0 is highest, default 2)
bd create "Write the parser" -t task -p 1 --silent                     # prints only the new id, for scripts
bd dep add <later-id> <earlier-id>                                     # <later-id> waits for <earlier-id>
bd dep add <found-id> <source-id> -t discovered-from                   # <found-id> was found while working on <source-id>
bd ready                                                               # open issues with nothing blocking them
bd update <id> --claim                                                 # take it: assignee is you, status in_progress
bd close <id> --reason "Parser done"                                   # close with a short reason
bd show <id> --json                                                    # one issue, as JSON
bd list --json                                                         # open issues, as JSON
```

The order in `bd dep add` is the classic mistake: the **first** id is the issue that waits, the **second** is the one it waits for (`--blocked-by` says the same thing as a flag: `bd dep add <later-id> --blocked-by <earlier-id>`). Check with `bd ready`: the waiting issue doesn't appear until the other one is closed. Types are `task`, `bug`, `feature`, `epic` and `decision`.

`bd` sends anonymous usage metrics (which commands run, the `bd` version and OS; no issue text, paths or identity), and `bd metrics off` turns them off. Mention this once when you first install `bd` for the user; whether to turn them off is their call.

## 4. Check before you finish

```bash
bd --version               # installed and on PATH
bd ready                   # in a repo with .beads/: the database opens
```

## 5. Dos and don'ts

✅ Run `bd --version` before any install, and look for an existing binary off `PATH` before installing a second one.
✅ Use the PowerShell installer on Windows and Homebrew or the install script elsewhere: prebuilt, checksum-verified, embedded-database capable.
✅ Say what you're installing before you run the installer.
✅ Tell the user about the anonymous metrics and `bd metrics off` the first time.

❌ Don't `go install` bd or build it from source for normal use: the plain build can't open the embedded database.
❌ Don't clone the Beads repository into the project; Beads is installed system-wide and the project only holds `.beads/`.
❌ Don't run `bd init` without the user's yes, and never with `--force`, `--reinit-local` or `--discard-remote`.
❌ Don't upgrade `bd` unasked, or change beads' configuration or git hooks path.
❌ Don't fall back to markdown TODO lists or another tracker when `bd` won't install; say so plainly.
