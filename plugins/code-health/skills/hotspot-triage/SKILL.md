---
name: hotspot-triage
description: Use when asked "where is my tech debt", "what should I refactor first", "which files hurt the most", at the start of a cleanup or refactoring session, or before planning work in an unfamiliar Python repo. Crosses code health with git change frequency (hotspots) and change coupling from the codehealth MCP server and returns the top three refactoring targets with the reason and the expected payoff. Read-only.
allowed-tools: mcp__plugin_code-health_codehealth__list_hotspots, mcp__plugin_code-health_codehealth__change_coupling, mcp__plugin_code-health_codehealth__code_health_review, Read, Grep, Glob
---

# Hotspot triage: where debt actually costs you

A red file nobody touches costs little; a yellow file edited every week costs a lot. Rank by both.

## 0. Read the project first

Read `CLAUDE.md` and any `[tool.codehealth]` table in `pyproject.toml`. If the user named an area ("the ingest code"), pass it as `path_glob`.

## 1. Gather

1. `list_hotspots` (default window 12 months, top 10). If `commits_analysed` is under about 20, widen `since` (for example `"3 years ago"`) and say the repo is young. If `shallow_clone` is true, say the history is cut short and suggest `git fetch --unshallow`.
2. `change_coupling` (whole repo) for the pairs and the source files that change without their tests.
3. `code_health_review` with `paths` set to the top three or four hotspots and `detail: true`.

If the MCP tools aren't available, run the same three steps with the CLI:

```bash
uvx --from "git+https://github.com/seanreed1111/claude-plugins-for-python-devs#subdirectory=plugins/code-health/server" codehealth hotspots              # --since "3 years ago", --path-glob, --limit 10
uvx --from "git+https://github.com/seanreed1111/claude-plugins-for-python-devs#subdirectory=plugins/code-health/server" codehealth coupling              # the pairs, and source changed without its tests
uvx --from "git+https://github.com/seanreed1111/claude-plugins-for-python-devs#subdirectory=plugins/code-health/server" codehealth review --detail <file> <file> <file>
```

## 2. Pick three targets

Take the top four by `rank` (the files step 3 of section 1 reviewed). From that order, move a file up one place if its trend is `down` or it is coupled over 50 percent to a file in another module; move it down one place if its trend is `up`. Trends `flat`, `new` and `unknown` don't move it. Apply all moves at once from the original order; where two files land on the same place, the higher `rank` goes first. Keep the top three. Missing tests don't change the order; they change the first step (characterisation tests first). The reasons behind the rule:

- **trend**: `down` (getting worse) moves a file up; `up` means someone is already fixing it.
- **coupling**: a hotspot strongly coupled to files in another module (over about 50 percent) points at a leaky boundary, often a better target than the file alone.
- **missing tests**: a hotspot that usually changes without its tests is riskier to refactor; plan characterisation tests first.
- **smells**: one or two brain or complex methods in a hot file are cheap, focused wins.

Write the result in this shape:

```text
1. <file>: health <score> (<band>)
   Commits: <n> in the window, trend <trend>
   Where to start: <functions or smells>
   Why now: <the commits it absorbs, the coupling or the missing tests>
   First safe step: <characterisation tests, or one small refactor>
2. ...
3. ...

Leave alone: <file and why, for example a red but stable file>
Start with: <one of the three, and why>
```

## 3. Start the work, if asked

Suggest; don't refactor unasked. When the user picks a target and python-dev-toolkit is installed, follow `/python-dev-toolkit:pytest` and `/python-dev-toolkit:ai-code-test-gaps` to pin current behaviour with tests first, then refactor in small steps and check each with the `code-health-review` skill (`delta_review`).

## Notes

- `rank = commits / max commits x (10 - health)`. Commits touching more than 30 analysed Python files are skipped as bulk changes, and renames are followed.
- Coupling is shared commits divided by the mean commit count of the two files, shown at 5 or more shared commits and 30 percent by default.
