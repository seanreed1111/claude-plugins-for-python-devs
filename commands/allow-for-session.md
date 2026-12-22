---
description: Allow an MCP server or tool for the rest of this session only, so its calls stop asking for permission, or let one script the script scan flagged run ("script <path>"; "list" shows what's allowed, "clear" ends it)
argument-hint: "<server or tool>[, ...] | script <path> | list | clear"
disable-model-invocation: true
---

The user typed `/python-dev-toolkit:allow-for-session $ARGUMENTS`.

python-dev-toolkit's hook handles this command before it reaches you and shows the user the result, so you are reading this only because the hook didn't run. Nothing was allowed. Tell the user in one line that the session allow wasn't saved, because the plugin's hooks are off in this repo (`PYTHON_DEV_TOOLKIT_HOOKS_IS_ON=false`) or `python3` isn't on `PATH`, and that their tool calls will keep Claude Code's usual permission prompts. With `script <path>` it records the file's SHA-256 and the rules it raised, and a flagged script then runs for the rest of the session until the file changes; that form follows `PYTHON_DEV_TOOLKIT_SKIPS_SCRIPT_SCAN`, not the hooks' switch. Don't allow, approve or change any permission yourself.
