# The python-dev-toolkit plugin's hooks

The detail behind the "The plugin's hooks" section of the `ai-code-test-gaps` skill.

The python-dev-toolkit plugin ships two hooks that run this skill's checks while Claude works. They are on in every repo where the plugin is installed, and do nothing when there is nothing to check:

- **After each Edit or Write of a `.py` file:** runs `ruff check`, `ruff format --check`, `ty check` and the file's tests (`test_<name>.py` next to it, in its own `tests/` folder (also `test_<name>_*.py` there), or under a top-level `tests/`) with the project's own tools from `.venv` or `PATH`. It never installs anything, and skips any tool the project doesn't have. Failures go back to Claude to fix. While you write the failing tests first, those failures are expected.
- **When Claude is about to stop:** if Python files edited in this session still differ from `HEAD` and haven't been reviewed in their current state, and the change adds up to at least 5 lines (`PYTHON_DEV_TOOLKIT_REVIEW_MIN_LINES`, `0` reviews every change), it asks Claude once to run the `python-dev-toolkit:ai-code-validator` subagent on those files and fix what it finds. Review state is kept per file: after a review, only the files edited again are reviewed again, and a change smaller than the limit passes without a review and counts toward the next one. A file reviewed earlier in the session is asked for as a re-check: the validator verifies the earlier findings against what changed since, and does not repeat the full review. While a validator is running (SubagentStart and SubagentStop hooks) the hook does not block, and the review is recorded when the validator stops. It checks `stop_hook_active`, so it never loops, and it says nothing when no Python file changed. With `PYTHON_DEV_TOOLKIT_MUTMUT_IS_ON=true` it also asks for mutmut on the changed modules.
- **`gate.py validate`:** the validator runs this once to gather its evidence in parallel: the diff since the last review, the changed modules' tests with `-W error`, the whole suite under a 60 s limit, ruff with extra rules, `ty check` and a PyPI lookup of each dependency added since `HEAD`. The report's `review:` line says whether it is a first review or a re-check. A step it could not run is reported as `not run`, never as passed. You can run it yourself: `python3 <plugin root>/hooks/gate.py validate -- <files>`.

To turn both off in one repo, add this to the repo's `.claude/settings.json` (shared) or `.claude/settings.local.json` (just you), or set the variable in your shell:

```json
{ "env": { "PYTHON_DEV_TOOLKIT_HOOKS_IS_ON": "false" } }
```

The older `PYTHON_DEV_TOOLKIT_HOOKS=off` and `PYTHON_DEV_TOOLKIT_MUTMUT=1` still work when the `_IS_ON` name is unset.

The hooks need `python3` on `PATH`. Files changed only through shell commands, not Edit or Write, are not tracked.
