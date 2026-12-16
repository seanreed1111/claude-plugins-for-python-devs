---
name: beads-setup
description: Use when creating a new repository or a new project, so it gets Beads (the `bd` issue tracker) - first check whether `bd` is installed, install it for the user's OS if it isn't, then run `bd init` in the repo. Also use when the user mentions beads or `bd`, asks to track issues, tasks or work in the repo, when `bd` is "command not found", or when a repo has a `.beads/` folder and work needs planning or tracking.
---

# Beads setup: check, install, init

Beads (`bd`) is an issue tracker that lives in the repository: issues sit in a local Dolt database under `.beads/`, and agents read and update them with the `bd` CLI instead of keeping markdown TODO lists. The user wants every new repository to use it. This skill is the order to do that in: **check that `bd` is installed, install it if it isn't, then `bd init` the repo.**

Versions this skill was checked against (December 2026):

| Tool | Version | Notes |
|---|---|---|
| `bd` (Beads) | 1.4.0 | Latest release on npm (`@beads/bd`). Project home: https://github.com/gastownhall/beads (it lived at `steveyegge/beads` before, and older docs still use that address) |
| Go | 1.24+ | Only for `go install` or building from source, which this skill avoids |

Beads changes fast. Before you state version-specific behaviour, check the installation guide (https://github.com/gastownhall/beads/blob/main/docs/getting-started/installation.md) and `bd <command> --help` for the installed version.

## 0. Read the project first

- Is there a `.beads/` folder already? Then the repo uses Beads: skip to section 4, and only run `bd init` if section 3's check says the database is missing.
- The project's `CLAUDE.md` and `AGENTS.md`: if they say how issues are tracked, or that the repo uses another tracker, the project's rule wins. Ask the user before adding Beads beside another tracker.
- Is the folder a git repository (`git rev-parse --show-toplevel`)? `bd init` installs git hooks, so run `git init` first (`uv init` already does this for a new Python project).

## 1. Check that `bd` is installed

Run this first, every time, before installing anything:

```bash
bd version
```

- It prints `bd version 1.x.y (...)`: `bd` is installed. Go to section 3. If it's much older than the version in the table above, tell the user and suggest the upgrade steps in the installation guide ("Updating bd"); don't upgrade unasked, because an upgrade can include a database migration.
- `command not found` (bash), `bd : The term 'bd' is not recognized` (PowerShell) or `'bd' is not recognized` (cmd): it isn't installed, or isn't on `PATH`. Check the usual places before installing a second copy: `~/.local/bin/bd`, `$(go env GOPATH)/bin/bd`, `$(npm prefix -g)/bin/bd` on macOS and Linux; `where.exe bd` and `%USERPROFILE%\go\bin\bd.exe` on Windows. If one is there, the fix is `PATH`, not a new install.

## 2. Install `bd` when it's missing

Pick the method by OS. All of these install a prebuilt release binary that supports Beads' embedded database, so no Go, C compiler or Dolt install is needed. Claude Code asks the user to approve each install command; say in one line what you're about to install and how.

**Windows (PowerShell):**

```powershell
irm https://raw.githubusercontent.com/gastownhall/beads/main/install.ps1 | iex
```

The script downloads the latest Windows release ZIP, checks it against the release's `checksums.txt`, and installs `bd.exe`. If it warns that its folder isn't on `PATH`, add that folder (the script prints the `setx` line), then open a new terminal. Allow `bd.exe` loopback traffic if a firewall asks: Beads talks to its database over `127.0.0.1`. If Node.js is already installed, `npm install -g @beads/bd` works too; note that it installs `bd` as a `bd.cmd` shim, so code that starts it with Node's `execFile` or `spawn` needs `shell: true`.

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
bd version
bd help
```

If `bd version` still fails, stop and tell the user what happened, with the installer's last lines. Don't try another installer on top without saying so.

## 3. Initialize Beads in the repository

From the repository root, after the first files are in place (for a Python project, after `uv init` and the `.gitignore` from the `python-project-setup` template):

```bash
bd init --init-if-missing --quiet
```

- `--init-if-missing` makes it safe to run twice: on a repo that's already set up it does nothing and exits 0. Never use `--force`, `--reinit-local` or `--discard-remote` unless the user asks: they replace existing issue data.
- The issue prefix defaults to the folder name (issues look like `my-project-a1b`). Pass `--prefix <name>` if the user wants another.
- From a script or Claude Code's shell (no terminal), `bd init` runs non-interactively and takes the defaults: role `maintainer`, no auto-export.

What `bd init` adds, all meant to be committed:

| Path | What it is |
|---|---|
| `.beads/` | `config.yaml`, `metadata.json`, the git hooks, and its own `.gitignore` that keeps the Dolt data and lock files out of git |
| `.gitignore` | A "Beads / Dolt files (added by bd init)" block. If the `python-project-setup` gitignore template is already there, `bd init` sees its Beads block and adds nothing |
| `AGENTS.md`, `CLAUDE.md` | A short Beads section between `BEGIN/END BEADS INTEGRATION` markers. Existing files keep their content; the section is added |
| `.claude/settings.json` | A SessionStart hook that runs `bd prime`, so each Claude Code session starts with the Beads workflow (about 1-2k tokens) |
| `.agents/`, `.codex/`, `.cursor/` | The same integration for Codex and Cursor |

It also sets git's `core.hooksPath` to `.beads/hooks` in the local clone. Hooks in `.git/hooks` stop running there, so if the project later adds another git-hook tool (pre-commit, husky), wire it through `.beads/hooks` or check that its hooks still fire.

Then check the integration and commit:

```bash
bd setup claude --check
git add .beads .gitignore AGENTS.md CLAUDE.md .claude .agents .codex .cursor
git commit -m "Track issues with Beads"
```

`bd` sends anonymous usage metrics (which commands run, the `bd` version and OS; no issue text, paths or identity). `bd metrics off` turns them off. Mention this to the user once when you first install or init Beads for them; it's their call.

## 4. Use Beads for the work

In a repo with `.beads/`, track work in `bd`, not in markdown TODO lists or ad hoc notes:

```bash
bd ready                         # issues with no open blockers: what to work on next
bd create "Title" -t task -p 2   # new issue (type defaults to task; priority 0-4, 0 highest)
bd show <id>                     # details
bd update <id> --claim           # take it before starting
bd close <id>                    # done
bd prime                         # the full workflow, if the session didn't get it at start
```

Create an issue for work that won't be finished in this session or that you find along the way, and close the ones you finish. `bd <command> --help` has the rest.

## 5. Check before you finish

```bash
bd version                 # installed and on PATH
bd setup claude --check    # Claude Code hook and CLAUDE.md section present
bd ready                   # the database opens
git status --short         # the files from section 3 are committed
```

## 6. Dos and don'ts

✅ Run `bd version` before any install, and look for an existing binary off `PATH` before installing a second one.
✅ Use the PowerShell installer on Windows and Homebrew or the install script elsewhere: prebuilt, checksum-verified, embedded-database capable.
✅ Run `bd init --init-if-missing` so a repeat run is harmless.
✅ Commit `.beads/` (minus what its own `.gitignore` excludes) and the agent files `bd init` writes.
✅ Tell the user about the anonymous metrics and `bd metrics off` the first time.

❌ Don't `go install` bd or build it from source for normal use: the plain build can't open the embedded database.
❌ Don't clone the Beads repository into the project; Beads is installed system-wide and the project only holds `.beads/`.
❌ Don't re-init over existing data (`--force`, `--reinit-local`, `--discard-remote`) or upgrade `bd` without the user asking.
❌ Don't keep a parallel TODO list in markdown once the repo has Beads.
❌ Don't commit `.beads/embeddeddolt/`, `.dolt/` or lock files; `.beads/.gitignore` and the gitignore template already exclude them.
