---
name: code-health-review
description: Use before a commit or pull request, after Claude or anyone changed Python code, or when asked "is this change OK", "did I make it worse", "check code health" or "review the health of this file". Runs the codehealth delta check against the base branch, explains each decline in plain words with the function, line and a concrete fix, and hands test gaps to python-dev-toolkit's ai-code-test-gaps skill when that plugin is installed. Suggests fixes; changes code only when asked.
allowed-tools: mcp__plugin_code-health_codehealth__delta_review, mcp__plugin_code-health_codehealth__code_health_review, mcp__plugin_code-health_codehealth__change_coupling, Read, Grep, Glob
---

# Code health review of a change

The question is "did this change make the code worse?", judged against the base branch, not as an absolute grade. The `codehealth` MCP server answers it with numbers; your job is to turn them into a short review a person can act on.

## 0. Read the project first

Read the project's `CLAUDE.md` and the `[tool.codehealth]` table in `pyproject.toml` if there is one: it sets thresholds, include and exclude globs and the gate (`gate_is_fail`). Every result echoes the thresholds it used, so quote those, never the defaults from memory.

## 1. Run the delta

If `delta_review` isn't available (the MCP tools aren't loaded), run `codehealth delta` instead and read its table:

```bash
uvx --from "git+https://github.com/seanreed1111/claude-plugins-for-python-devs#subdirectory=plugins/code-health/server" codehealth delta
```

This is the same command the `ci-checks` skill runs. Pass `--staged`, or `--base` and `--target`, where this section says `target` or `base`; for section 2, `codehealth review --detail <file>` stands in for `code_health_review`.

Call `delta_review` with no arguments for everything on this branch plus uncommitted edits (base: merge-base of HEAD with main). Use `target: "staged"` before a commit, or `base` and `target` refs for a pull request. The verdict is per file and overall:

- **fail**: the file's score dropped, a new red smell appeared (value 1.5x its threshold or more), or the file no longer parses.
- **warn**: an existing smell got worse without changing the score, a new file has smells, or the change added statements that copy code found elsewhere (`duplicates_added`, with the other copy's file and line).
- **pass**: nothing got worse. Fixed smells are listed too; mention them, briefly.

If the verdict is pass with nothing fixed, say so in one line and stop.

## 2. Explain each decline

For each failed or warned file, call `code_health_review` with `paths: [<file>]` and `detail: true` on the worst one or two files, then read the function at the line given. For each decline write one line: the function, what got worse (metric before and after against its threshold), why it matters for the next change, and one concrete fix:

| Smell | Typical fix |
|---|---|
| `deep_nesting`, `bumpy_road` | Guard clauses and early returns; extract the inner loop body into a named function |
| `complex_method`, `brain_method` | Split by responsibility; replace if/elif ladders with a dict dispatch or `match` |
| `complex_conditional` | Name the condition: `is_stale = ...` or a small predicate function |
| `large_method` | Extract steps into functions named for what they do |
| `many_arguments` | Group related parameters into a dataclass or pydantic model |
| `large_module` | Split along the seams the hotspot and coupling data show |
| `large_assertion_block` | Compare whole objects, or parametrize the test |
| Duplicate block (`duplicates_added`) | Read both copies. If they do the same job, call the existing one or move both into one helper; if they only look alike and will change for different reasons, say so and leave them |

Lead with the verdict and the files that failed. Keep it to what changed; don't re-review untouched code.

An example review (the file, function and numbers are made up):

```text
Verdict: fail. 1 of 3 changed files got worse.
- src/pkg/ingest.py: fail, 8.2 to 6.9.
  - parse_rows (line 41): deep_nesting 3 to 5 against a threshold of 4. The next change to row parsing has to
    read five levels of branching. Fix: guard clauses for empty and header rows, and move the per-cell loop into
    a parse_cell() function.
- Fixed along the way: many_arguments in store.py's save() is gone.
```

## 3. Hand test gaps to python-dev-toolkit

This plugin measures structure; it does not judge tests. When `python-dev-toolkit` is installed (its skills show as `python-dev-toolkit:*`):

- For a changed function that got more complex, follow `/python-dev-toolkit:ai-code-test-gaps` for the missing tests, and write them before refactoring.
- Before calling the change done, ask the `python-dev-toolkit:ai-code-validator` agent to review the changed files. Its Stop hook may already ask for this; don't ask twice.
- `change_coupling` with `path: <file>` lists commits where the file changed without its test file. Mention it when the current change also skipped the tests.

Without python-dev-toolkit, list the functions that need tests and stop there.

## 4. Fix only when asked

Offer the fixes; apply them only when the user asks. After a fix, run `delta_review` again and report the before and after score.

## Notes

- Scores are this tool's, from Python's `ast`: start at 10, lose a fixed penalty per smell (1.5x when red), floor at 1. Green is 9 to 10, yellow 4 to 8.9, red below 4. They are not CodeScene's scores.
- Only `.py` files that match `include` and not `exclude` are analysed.
- The same check runs in a terminal: `codehealth delta` (or `--staged`), with `--gate-is-fail true` to exit 1 on a failed file.
