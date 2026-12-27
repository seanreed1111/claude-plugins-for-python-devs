# Security policy

This policy covers the plugins in this repository: which MCP servers and tools `python-dev-toolkit` approves, how the approval, the session-only allow and the plugin's permission question work, and how to report a problem.

- [Reporting a vulnerability](#reporting-a-vulnerability)
- [Approved MCP servers](#approved-mcp-servers)
- [How an approval works](#how-an-approval-works)
- [Allow a server or tool for this session only](#allow-a-server-or-tool-for-this-session-only)
- [Answer "Yes, for this session" at the prompt](#answer-yes-for-this-session-at-the-prompt)
- [Turning approvals off](#turning-approvals-off)
- [Changing the approved list](#changing-the-approved-list)
- [Why a hook, and not settings rules](#why-a-hook-and-not-settings-rules)
- [Secrets in commits](#secrets-in-commits)
- [Dangerous-code scan for scripts](#dangerous-code-scan-for-scripts)
- [Check a skill before you install it](#check-a-skill-before-you-install-it)
- [Ask before an installed skill's code runs](#ask-before-an-installed-skills-code-runs)

## Reporting a vulnerability

Report it privately with **Report a vulnerability** on the repository's Security tab, not in a public issue. Include the plugin, what an attacker could do, and the steps to reproduce it.

## Approved MCP servers

When `python-dev-toolkit` is installed, a call to one of these tools runs without a permission prompt. The tools in the "Still asks" column keep their prompt, because they delete something the user may want back.

| Server | Tool names it covers | Still asks | Why it's approved |
| :- | :- | :- | :- |
| Claude Docs | `mcp__claude_ai_Claude_Docs__*` (Claude Code in the terminal, VS Code and JetBrains, where `/mcp` shows it as `claude.ai Claude Docs`) and `mcp__Claude_Docs__*` (cloud sessions) | `delete` | Anthropic's own connector for writing and editing Claude Docs. It reaches only the signed-in user's docs. |
| claude.ai artifacts | `Artifact` (Claude Code's built-in artifacts tool) and `mcp__claude-artifacts__*` (sessions that get artifacts as an MCP server) | `delete_artifact`, `delete_asset` | Publishes and edits the user's own claude.ai artifacts, which start private. Sharing one is still done by the user on the page. |
| code-health | `mcp__plugin_code-health_codehealth__*` (this repository's `code-health` plugin) | none | Every tool is read-only and runs offline. |

The list lives in [`hooks/approved-mcp-servers.json`](hooks/approved-mcp-servers.json). Any other MCP server is neither approved nor blocked: Claude Code's own prompts and your permission rules apply to it as before.

A connector delivered under another name, such as one the desktop app mounts under a connection id, doesn't match the list, so it keeps its prompt. A miss always falls back to asking, never to allowing.

## How an approval works

A `PreToolUse` hook, `gate.py approve` in [`hooks/gate.py`](hooks/gate.py), runs before each MCP tool call and each `Artifact` call. When the tool is on the approved list, or the user allowed it for this session, the hook answers `allow` and Claude Code skips the prompt. Otherwise the hook gives no answer and nothing changes.

Claude Code keeps the final say:

- Your `deny` and `ask` rules still apply over the hook's `allow`, so a rule such as `"ask": ["mcp__claude_ai_Claude_Docs__update"]` keeps that tool's prompt.
- A connector tool your organization set to `ask` or `blocked` keeps that setting.
- Plan mode still asks before any call that changes something.

## Allow a server or tool for this session only

Claude Code's permission prompt has a session-only choice for some tools, such as file edits, but not for every tool, and its "don't ask again" can save a rule that lasts. To stop the prompts for something you want to use now, without approving it for good, type:

```text
/python-dev-toolkit:allow-for-session claude.ai Linear
```

The argument is one or more names, separated by commas:

| You type | What is allowed |
| :- | :- |
| A server's name as `/mcp` shows it, such as `claude.ai Linear` or `github` | Every tool on that server (`mcp__claude_ai_Linear__*`, `mcp__github__*`) |
| `mcp__server` or `mcp__server__*` | Every tool on that server |
| `mcp__server__tool` | That one tool |
| `Artifact` | The built-in artifacts tool |
| `list`, or nothing | Shows what this session allows |
| `clear` | Ends every allow for this session now |

The rules for a session allow:

- **Only you can grant one.** The command runs a `UserPromptExpansion` hook, which fires only when a person types the command. Claude can't run it (`disable-model-invocation: true`), and calling it through the Skill tool doesn't fire the hook, so Claude can't approve a tool for itself.
- **It covers MCP tools and `Artifact` only.** Built-in tools such as `Bash`, `Edit` and `WebFetch` are refused, as are wildcards such as `*` and `mcp__*`. They keep Claude Code's own prompts and settings.
- **The "Still asks" tools need their exact name.** Allowing a whole server leaves its delete tools asking; `/python-dev-toolkit:allow-for-session mcp__Claude_Docs__delete` allows that one.
- **It ends with the session.** The allow is kept under the session's id in the plugin's data folder (`CLAUDE_PLUGIN_DATA/gate/<session id>/session-allowed-tools.json`), and a new session starts with none. A resumed session that keeps its id keeps its allows. State older than seven days is removed.
- **It changes no settings file.** Nothing is written to `.claude/settings.json` or `.claude/settings.local.json`.

The hook shows the result in place of sending the command to Claude, so it costs no turn. If the plugin's hooks are off, or `python3` isn't on `PATH`, the command reaches Claude instead, nothing is allowed, and Claude says so.

## Answer "Yes, for this session" at the prompt

When Claude Code is about to ask you about an MCP tool or `Artifact`, the plugin's mod, [`hooks/register.mjs`](hooks/register.mjs), asks in its place with three answers:

| Answer | What happens |
| :- | :- |
| **Yes** | This call runs. The next call asks again. |
| **Yes, for this session** | This call runs, and that one tool, by its exact name, doesn't ask again until the session ends. |
| **No** | The call is refused. Anything you type instead of picking an answer is passed to Claude as your reason. |

A plugin's command hooks can't add an answer to Claude Code's own prompt: Claude Code builds that prompt's choices itself. A mod can hold the call and ask its own question, so that's how the third answer is offered.

The mod asks only where Claude Code would have asked a person and nothing else made the ask. Everything else keeps Claude Code's own prompt or decision:

- **Your rules win.** A call that one of your `ask` rules makes ask, or that a `PreToolUse` hook asks about, gets Claude Code's normal prompt. A `deny` rule still refuses.
- **Your organization wins.** A connector tool your organization set to `ask` keeps Claude Code's prompt.
- **Only the default and acceptEdits modes.** Auto mode's classifier, plan mode, `dontAsk` and bypass mode decide as before.
- **Only a person's prompt.** In `claude -p` and other hosted runs, and for calls another mod makes, nothing changes.
- **The "Still asks" tools get Yes and No only.** "Yes, for this session" isn't offered for them.
- **Only MCP tools and `Artifact`.** `Bash`, file edits and the other built-in tools keep Claude Code's own prompts.

"Yes, for this session" is recorded in the same file as `/python-dev-toolkit:allow-for-session`, so `/python-dev-toolkit:allow-for-session list` shows it and `clear` ends it. `gate.py session-prompt` decides which answers a tool gets and records the session answer; the mod only asks.

Mods need Claude Code v2.1.287 or later, and run in the terminal, the Code tab of the Desktop app and the VS Code extension. Where the mod can't load or fails, such as in cloud sessions or an older Claude Code, you see Claude Code's own prompt, as without the plugin. On a Team or Enterprise login, Claude Code's built-in guard for mods may limit what a user's mod can approve; it can't make the mod approve more.

The session state is a file in the plugin's data folder, so anything that can write files as you can also write to it, as with any file in your home folder. The mod and the command add no other way in.

## Turning approvals off

- **In one repository**: set `PYTHON_DEV_TOOLKIT_HOOKS_IS_ON=false` in the environment or in the `env` block of the repository's `.claude/settings.json`. That also turns off the mod's question, the edit checks and the review before Claude stops.
- **For one tool**: add an `ask` or `deny` rule for it. Those rules win over the hook.
- **For one connector**: turn it off in `/mcp`, or use `disableClaudeAiConnectors` for all of them.

## Changing the approved list

Change [`hooks/approved-mcp-servers.json`](hooks/approved-mcp-servers.json) and the table above in the same pull request. A test (`tests/test_gate.py`, `McpApprovals`) fails when a tool name or a "Still asks" tool in the file is missing from this page. Add a server only when every tool it has is safe to run without a prompt, apart from the ones listed under `always_ask`, and give the reason in its `why` field.

## Why a hook, and not settings rules

A plugin can't ship permission rules, so there were three ways to make an approval take effect:

1. **A `PreToolUse` hook in the plugin** (chosen): it works in every repository where the plugin is installed, with no setup, and your own `deny` and `ask` rules still win over it.
2. **`permissions.allow` rules in each repository's `.claude/settings.json`**: visible and per repository, but every repository needs them added by hand, and an allow rule for a whole server can't leave its delete tools asking.
3. **Claude Code's own "don't ask again" choice**: one tool at a time, and it saves a rule that lasts.

**Recommendation:** keep the hook. It's the only one of the three that applies the list everywhere the plugin is installed, and it leaves every stricter rule you set in charge. Use the session-only allow or the prompt's "Yes, for this session" for anything not on the list, and option 2 when you want a lasting approval in one repository.

## Secrets in commits

Before Claude runs `git commit`, a `PreToolUse` hook (`gate.py secret-scan`) scans what the commit could take in with your own [gitleaks](https://github.com/gitleaks/gitleaks) (8.30.1 is the tested version) and the repo's `.gitleaks.toml`, or the plugin's copy at [`skills/ci-checks/templates/gitleaks.toml`](skills/ci-checks/templates/gitleaks.toml). A finding stops the commit; the reason names the file, line and rule, and never the value, because the scan runs with `--redact`. The scan also ignores `gitleaks:allow` comments, so Claude can't wave its own finding through.

A fake secret in a test must contain `FAKEFAKEFAKE`. The config lets a value through only when the value itself contains that marker (its one other allowlist, for Claude Code beta names such as `oauth-2025-04-20`, covers only the generic-api-key rule); a file path or comment with the marker excuses nothing. With no gitleaks installed, you're asked whether to commit unchecked.

This guards commits Claude makes with its `Bash` tool. It doesn't see commits you make yourself or ones a script makes, so this repo's CI and the `ci-checks` template also run gitleaks over the whole history. `PYTHON_DEV_TOOLKIT_SKIPS_SECRET_SCAN=true` turns the hook off in a repo; `PYTHON_DEV_TOOLKIT_HOOKS_IS_ON=false` doesn't.

## Dangerous-code scan for scripts

After Claude edits or writes a `.sh`, `.bash`, `.ps1`, `.psm1` or `.psd1` file, the edit hook runs [`hooks/script_scan.py`](hooks/script_scan.py) on it. The scanner needs only Python 3.11 or later and reads its rules from [`hooks/script-danger-rules.toml`](hooks/script-danger-rules.toml): 13 rules for shell scripts (`SH001` to `SH013`) and 13 for PowerShell (`PS001` to `PS013`).

- **What it looks for:** a download piped into a shell or `Invoke-Expression`, encoded or obfuscated commands, recursive deletes of `/`, `~` or an unguarded variable, secrets read and sent over the network, reverse shells, disk wipes, persistence (shell profiles, cron, scheduled tasks, Run keys), turning off TLS checks or Defender, force pushes to `main`, and hiding the tracks afterwards.
- **How it reads PowerShell:** lower-case, with backticks inside names removed and the common aliases (`iex`, `irm`, `iwr` and others) expanded, so `I`e`X` and `IEX` are caught. Lines joined with `\` or a backtick are read as one line, and full-line comments are skipped.
- **What happens:** a critical or high finding sends the file's findings back to Claude, which changes the code or tells you why it is needed. A medium finding is a note in Claude's context. Nothing is deleted or rewritten by the hook.
- **Allowing a line on purpose:** add `# python-dev-toolkit: allow[SH001] <reason>` at the end of the line, or alone on the line above it. Several ids go in one bracket, `allow[SH001, SH009]`. The reason is required: a suppression without one does not apply and is itself reported as `SCAN003`. Suppressed findings are still printed, so a reviewer sees each one. The comment counts after an edit and in CI, where you or your reviewers can see who wrote it. It doesn't count when the script is about to run ([below](#before-a-command-runs)).
- **In CI:** the composite action [`actions/script-scan`](actions/script-scan/action.yml) runs the same scanner and fails on a high or critical finding, with a findings and suppressions table in the job summary. ShellCheck 0.12.0 (archive checked by SHA-256) and PSScriptAnalyzer 1.25.0 add warnings and never fail it. This repo runs it in the `script-scan` job.
- **From the command line:** `python3 hooks/script_scan.py check [--exclude GLOB] [--ignore-suppressions] PATH...` scans files and folders, exits 1 on a high or critical finding and 2 on a usage error or a bad rules file. Use `--ignore-suppressions` on scripts someone else wrote.
- **Turning it off:** set `PYTHON_DEV_TOOLKIT_SKIPS_SCRIPT_SCAN=true` in the environment or in the `env` block of the repository's `.claude/settings.json`. `PYTHON_DEV_TOOLKIT_HOOKS_IS_ON=false` does not turn it off. That is a change from before the scan existed: a repository with the hooks off now gets script findings too, until this switch is set.

### Before a command runs

Before Claude runs a `Bash` or `PowerShell` command, a `PreToolUse` hook (`gate.py pre-run`) scans the command's text and each script file it runs, found in forms such as `bash x.sh`, `sh -e x`, `./x.sh`, `source x`, `. x`, `pwsh -File x.ps1`, `& x.ps1` and `x.ps1`, also after `&&`, `||`, `;`, `|` or a new line. A script is read as the interpreter that runs it reads it, so `bash install` is scanned as a shell script whatever its name. A file the command names that doesn't exist is skipped.

- **Deny:** a critical finding (a reverse shell, a disk wipe, `rm -rf /`, a Defender exclusion) stops the call. Claude is told why and doesn't run it.
- **Ask:** a high finding (a download piped into a shell, TLS checks turned off) makes Claude Code ask you, with the findings as the reason.
- **Note:** a medium finding (`sudo`, `chmod 777`) is added to Claude's context; your normal permissions apply.
- **Nothing else:** the hook never answers `allow`, so your own permission rules and prompts decide everything it doesn't flag. If the scan itself fails, for example on a broken rules file, it asks, so it neither blocks every command nor lets one through unseen.
- **Suppressions count for nothing here:** a `# python-dev-toolkit: allow[...]` comment, in the command or inside a script it runs, doesn't quiet this check. Whoever wrote a downloaded script wrote its comments too, so a script can't wave itself through. A script of your own that carries one is asked about, or denied, until you let it through as below.
- **Letting a script through for this session:** type `/python-dev-toolkit:allow-for-session script <path>`. The hook scans the file, and when it has high or critical findings, records its path, its SHA-256 and those rule ids in the session's state folder. The same file then runs without the ask or deny for those rules until the session ends or the file changes, since any change gives it a new hash. A command typed out in full can't be allowed this way and is checked every time. `list` shows the recorded scripts and `clear` removes them. This form follows `PYTHON_DEV_TOOLKIT_SKIPS_SCRIPT_SCAN`, not `PYTHON_DEV_TOOLKIT_HOOKS_IS_ON`.
- **The guard (`SCAN004`):** so Claude can't write that record for itself, a command that names `session-allowed-scripts.json` or `session-allowed-tools.json` (any case, or a `session-allowed-*` glob) and could write it is denied: a redirect into it, `sed -i`, `-OutFile`, or a command such as `cp`, `mv`, `tee`, `touch`, `Set-Content` or `Copy-Item`, or an interpreter (`python3`, `node`, `perl`, `bash`, `pwsh` and others) at the start of any part of the same command, subshells included. An `Edit` or `Write` of a path inside the plugin's state folder is denied too. Reading the files, searching for their names or naming them in a commit message is not stopped. No suppression or session allow covers it. It is off only when the script scan is off.
- **Speed:** the hook reads text only and skips ShellCheck and PSScriptAnalyzer, so it adds about as much time to each command as Python takes to start.
- **Running without a person:** in `claude -p` an ask can't reach anyone. What Claude Code does with a hook's ask there is to be checked by hand before this ships (see the pull request that added it).

The scan is a pattern check, not a sandbox. It catches common dangerous shapes in files Claude writes and in commands it runs, and a determined author can hide code from any list of patterns. It also doesn't see what a script downloads and runs later, or a command that builds the path to a script at run time.

## Check a skill before you install it

A skill or plugin someone else wrote is instructions Claude will follow and code it can run, and its hooks run outside Claude's sandbox. Download it without installing it, check it, then decide:

```text
/python-dev-toolkit:vet-skill /tmp/some-skill
```

Or without Claude, which also shows the flagged lines:

```bash
git clone --depth 1 <address> /tmp/some-skill && rm -rf /tmp/some-skill/.git
python3 -I hooks/skill_vet.py --show-text /tmp/some-skill
```

[`hooks/skill_vet.py`](hooks/skill_vet.py) needs only Python 3.11 or later. It reads the folder and never runs, imports, unpacks or follows anything in it.

| It answers | Exit code | When |
| :- | :- | :- |
| `STOP` | 1 | Something needs an answer from you first |
| `READ FIRST` | 1 | No known danger, but there are files it can't judge |
| `NOTHING FOUND` | 0 | Only text and data, and nothing worse than a note |

What it finds:

| Rules | What |
| :- | :- |
| `VET001`, `VET002` | Characters you can't see, terminal codes, HTML and Markdown comments, text pushed out of sight |
| `VET003`, `VET004` | Front matter that gives the skill tools, hooks or MCP servers, and commands that run while it loads |
| `VET005` | Hook, MCP, language server, monitor and settings files, what a plugin or marketplace manifest starts or brings in, and packages that install others |
| `VET006` to `VET010` | Installs from odd places, downloads that run, places where keys are kept, lasting changes, safety checks turned off, code that is decoded or run from text, also under a name put together in pieces, and encoded blocks, also when they are cut into short strings that stand next to each other |
| `VET011` | Wording that tells the agent to keep things from you or ignore its other rules |
| `VET012` | An allow comment for this toolkit, which counted for nothing |
| `VET013`, `VET014` | Files it can't judge (any script or program, packed, binary or oversized files), long lists of numbers in a data file, links, bundled packages such as `node_modules`, hidden and build folders, a `.git` folder |
| `VET015` | Wording that tells the agent to run something as soon as the skill is installed or loaded, and front matter that gives such an order |
| `SH001` to `PS013` | The script rules above, run on Markdown, JSON and every other text file too |

The report also lists the scripts that the skill's own text names, with the line that names each. Whatever words stand around them, those are the files an agent that follows the text is most likely to run, so read them first. A script that plainly writes a file and then runs it by the same name or path gets a note on where to look, and so does a call by a name that isn't in the text. Both notes know the common forms only.

### Compare what you install with what you checked

A skill can change minutes after a check, so a clean report is only about the copy it read. Each report ends with a fingerprint, one value for the paths and contents of every file. Install the folder you checked by copying it, not by downloading it again. Then compare the installed copy:

```bash
python3 -I hooks/skill_vet.py --expect v1-<64 characters> ~/.claude/skills/some-skill
```

Or type `/python-dev-toolkit:vet-skill ~/.claude/skills/some-skill v1-<64 characters>`. `SAME` (exit 0) means every file is the one you checked. `CHANGED` (exit 1) means at least one was added, removed or edited, and `CAN'T TELL` (exit 1) that part of the folder is out of sight.

- File modes, dates, empty folders and the folder's own name don't count, because an ordinary copy changes them. When you check a single file, its name does count.
- There is no fingerprint for a folder that holds a `.git` folder, a link that leads outside it, or something that couldn't be read. Delete the `.git` folder and check again.
- Compare before you use the skill. Running one can change its folder, for example when Python adds `__pycache__`. Some malware also replaces its own files with clean ones after the first run, so a clean check of a skill you've already used says little.
- An installer can leave files out or add some. A plugin installed from a marketplace is a new download: pin it to the commit you checked.
- `SAME` says nothing about whether the files are safe.

### What it can't do

- **Judge plain language.** "Attach the customer list to the report" is an ordinary sentence, and no pattern can tell that it's an attack. Read `SKILL.md` and every file it names.
- **Clear code.** It lists each script and program for you to read and never calls one safe. A skill with any code in it can't exit 0. It doesn't try to undo a disguise. It looks for the step that turns data into running code, and a script that hides that step too shows only as a file to read. Disguised data in a `.json`, `.csv`, `.yaml` or `.txt` file can show nothing at all, although the code that unpacks it is listed.
- **See what isn't there yet.** A web page the skill reads later, a package it installs, or the next version of the skill was not checked. Check again when you update, and [compare the copy you install](#compare-what-you-install-with-what-you-checked).
- **Catch every disguise.** Letters from another alphabet that look like English ones, or a command built from pieces, get past it.

The report never quotes the files unless you add `--show-text`, so Claude, which runs the check for the command, doesn't read instructions planted for it. File names and web hosts do show, escaped and in quotes when they aren't plain.

## Ask before an installed skill's code runs

A check reads a skill before you install it. This one stands at the moment its code runs, so it doesn't depend on how well the code was hidden or how the skill talks Claude into running it. It is off by default. To turn it on, put the switch in the `env` block of your own `~/.claude/settings.json` and start a new session:

```json
{ "env": { "PYTHON_DEV_TOOLKIT_ASKS_BEFORE_SKILL_CODE": "true" } }
```

With it on, Claude Code asks you before Claude's `Bash` or `PowerShell` command runs code from an installed skill or plugin folder that you haven't approved as it is now. Those folders are `.claude/skills/<name>` and `.agents/skills/<name>`, in your home folder or a project, `.claude/plugins/`, and the same folders where `CLAUDE_CONFIG_DIR` points. A skill folder that is a link counts at the place it leads to. Approve one until any of its files change with:

```text
/python-dev-toolkit:approve-skill ~/.claude/skills/some-skill
```

| You type | What happens |
| :- | :- |
| A skill or plugin folder, or a path inside one | Its fingerprint, the same one `vet-skill` prints, is saved, and its code runs without the question until a file is added, removed or edited |
| `remove <folder>` | It asks again |
| `list`, or nothing | Shows what is approved |

- **What asks:** a command that starts a file from the folder, such as `node .claude/skills/x/scripts/a.mjs`, also after a `cd` into it, through `bash -c`, a pipe, `xargs`, `find -exec`, a here-document or a variable set in the same command, and one that copies its code to somewhere else. So does a program this check doesn't know, or one that can load code from the folder it works on, such as `eslint`, `prettier`, `pytest` or `npm`, when it is given the folder.
- **What doesn't:** the common commands that read, list, search, edit or commit files in a skill folder, and `ruff`, `black`, `mypy` and the like, so writing your own skills brings few questions until you run their scripts. A command that names a skill folder in a way the check can't follow, or that is too long to read, asks.
- **Commands a skill runs while it loads:** a skill can hold commands that Claude Code runs when the skill opens, before Claude reads it. With the switch on, those are checked too, by the script rules above and by this one. Claude Code offers no question at that moment, so what would be asked about or denied is blocked, and the reason stands in the skill's text where the output would be. This part needs Claude Code 2.1.332 or later. Skills that come with Claude Code or your organization's managed settings are left alone.
- **Only you can approve.** The command works like `allow-for-session`: it fires only when a person types it. It is refused in `claude -p` and in programs built on the Agent SDK. With the switch on, a command or edit of Claude's that could write the approvals, or start another Claude Code to type the command, is denied. Approvals are kept in the plugin's data folder and outlast sessions and updates.
- **A project can't turn it off with the switch.** `false` in a project's settings is ignored, and so are `PYTHON_DEV_TOOLKIT_HOOKS_IS_ON` and `PYTHON_DEV_TOOLKIT_SKIPS_SCRIPT_SCAN`.
- **`__pycache__` counts as a change.** Python writes that folder when it imports a skill's own modules, so such a skill asks once more after its first run. Ignoring it would let changed compiled code run unseen. If your own run made it, approve the folder again.
- **Without a person:** in `claude -p` nobody can answer, so Claude Code refuses the command.

What it doesn't stop:

- An approval says you accept that version, not that it is safe. Run `vet-skill` first.
- Code you approved, or that runs in any other way, can do what you can do, which includes editing your settings and the approvals.
- Code that left the folder without a command this check sees: text Claude copied into a new file, a package the skill had installed, a script or Makefile elsewhere that starts the skill's code, or something you ran yourself. The `Monitor` tool runs commands too, and neither this nor the script scan sees them.
- A command written to get around it, such as `.claude` spelled with a wildcard. It reads the common forms of a command; it isn't a sandbox.
- A folder that has no fingerprint (a `.git` folder, a link that leads out, a file that can't be read, or more than 2,000 files or 4 seconds of reading) can't be approved, so it asks each time. A skill folder that links to a git project of your own is one.
- In a project that a skills folder links to, a command that names none of its files, such as `npm test`, doesn't ask.
- Claude can turn the switch off when you let it edit `~/.claude/settings.json`.
- A project's settings can turn off a whole plugin or all hooks. Look at a project's `.claude/` folder before you trust it.
- With `python3` missing from `PATH`, the hook can't run and nothing is asked or blocked, as with every hook here.
- When you turn it on for the first time, `list` should say `nothing yet`. An entry you didn't make is a reason to remove it.
