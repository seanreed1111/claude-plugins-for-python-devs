# Security policy

This policy covers the plugins in this repository: which MCP servers and tools `python-dev-toolkit` approves, how the approval and the session-only allow work, and how to report a problem.

- [Reporting a vulnerability](#reporting-a-vulnerability)
- [Approved MCP servers](#approved-mcp-servers)
- [How an approval works](#how-an-approval-works)
- [Allow a server or tool for this session only](#allow-a-server-or-tool-for-this-session-only)
- [Turning approvals off](#turning-approvals-off)
- [Changing the approved list](#changing-the-approved-list)
- [Why a hook, and not settings rules](#why-a-hook-and-not-settings-rules)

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

## Turning approvals off

- **In one repository**: set `PYTHON_DEV_TOOLKIT_HOOKS_IS_ON=false` in the environment or in the `env` block of the repository's `.claude/settings.json`. That also turns off the edit checks and the review before Claude stops.
- **For one tool**: add an `ask` or `deny` rule for it. Those rules win over the hook.
- **For one connector**: turn it off in `/mcp`, or use `disableClaudeAiConnectors` for all of them.

## Changing the approved list

Change [`hooks/approved-mcp-servers.json`](hooks/approved-mcp-servers.json) and the table above in the same pull request. A test (`tests/test_gate.py`, `McpApprovals`) fails when a tool name or a "Still asks" tool in the file is missing from this page. Add a server only when every tool it has is safe to run without a prompt, apart from the ones listed under `always_ask`, and give the reason in its `why` field.

## Why a hook, and not settings rules

A plugin can't ship permission rules, so there were three ways to make an approval take effect:

1. **A `PreToolUse` hook in the plugin** (chosen): it works in every repository where the plugin is installed, with no setup, and your own `deny` and `ask` rules still win over it.
2. **`permissions.allow` rules in each repository's `.claude/settings.json`**: visible and per repository, but every repository needs them added by hand, and an allow rule for a whole server can't leave its delete tools asking.
3. **Claude Code's own "don't ask again" choice**: one tool at a time, and it saves a rule that lasts.

**Recommendation:** keep the hook. It's the only one of the three that applies the list everywhere the plugin is installed, and it leaves every stricter rule you set in charge. Use the session-only allow for anything not on the list, and option 2 when you want a lasting approval in one repository.
