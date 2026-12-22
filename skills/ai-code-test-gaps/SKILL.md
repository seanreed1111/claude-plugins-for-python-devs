---
name: ai-code-test-gaps
description: Use when reviewing, testing or hardening Python code and its tests, above all code an AI wrote or that has AI-written tests - "review this", "is this tested properly", "why did this pass CI and break in prod", "check the tests", before merging an agent's change. Looks for the gaps AI code and AI tests usually leave (weak assertions, mock-only tests, invented APIs, happy-path-only tests, swallowed errors, missing timeouts and idempotency, async mistakes, naive datetimes and float money, injection, invented packages, edited tests, logic that duplicates an existing helper), reports each finding with the fix and the missing test, and changes code only when asked. Also use before writing new Python code, to list the gaps that apply and write their tests first.
---

# Finding what AI-written code and tests miss

AI-written code usually compiles and passes its own tests; the bugs sit where those tests don't look. This skill reviews code and tests for the fourteen gaps that 2026 studies and practitioners keep finding, then **reports** each one with a concrete fix and the test that would have caught it. Suggest; don't rewrite. Change code or tests only when the user asks, and then write the failing test first.

Templates, a worked example you can run:

- `${CLAUDE_PLUGIN_ROOT}/skills/ai-code-test-gaps/templates/invoice_client_before.py`: an AI-style async httpx2 client with the gaps marked by number.
- `.../templates/invoice_client.py`: the fixed version the review suggests.
- `.../templates/test_invoice_client.py`: the tests that catch the gaps. 19 of its 20 tests fail on the "before" file (only the empty-total test passes); all 20 pass on the fixed one with `-W error`.

Versions this skill was checked against (PyPI, December 2026):

| Package | Version | Role |
|---|---|---|
| `pytest` | 9.2.0 | Test runner |
| `hypothesis` | 6.173.0 | Property-based tests: an oracle that doesn't copy the code |
| `mutmut` | 3.10.0 | Mutation testing: shows assertions that check too little. Linux and macOS; on Windows run it under WSL |
| `ruff` | 0.17.7 | Lint rules for swallowed errors, blocking async calls, naive datetimes, insecure calls |
| `httpx2` | 2.18.1 | `MockTransport` fakes the network under a real client |
| `anyio` | 4.16.0 | Async tests and task groups for concurrency tests |
| `time-machine` | 3.6.0 | Freezes or moves the clock for code that calls `datetime.now()` |
| `pytest-timeout` | 2.4.0 | Fails a hung async or concurrency test instead of hanging CI |
| `pip-audit` | 2.10.1 | Known vulnerabilities in installed dependencies |
| `deptry` | 0.25.1 | Imports with no declared dependency, and declared ones never used |
| `semgrep` | 1.189.0 | Optional deeper security rules |

Check current release notes before stating version-specific behaviour, and cite the version you checked.

## 0. Read the project first

The project's own rules win. Read `pyproject.toml` (test plugins, ruff rules, `addopts`), the project's `CLAUDE.md`, the code under review **and** its tests, the fakes module and `conftest.py`. Find the spec: the issue, the docstring, the user's request, the README. You review code and tests against the spec, never tests against the code. Follow the `pytest` skill for how tests are written here and the `async-http` skill for FastAPI and httpx2.

## 1. How to run a review

1. **Scope:** the diff (`git diff main...HEAD`) or the files named. Include every changed test file.
2. **Run what exists:** the project's tests with `-W error`, its type checker, and the checks in section 3. Note what fails before you start reading.
3. **Walk the checklist** (section 2) over the code and the tests together. For each gap, ask: could this bug exist here, and would any current test fail if it did?
4. **Prove the important findings.** Where a finding is a claimed bug, write a throwaway test that shows it (or run the snippet) before reporting it. Say "suspected" when you couldn't.
5. **Report** in the format of section 4, most severe first, then stop and offer to make the fixes.
6. **When asked to fix:** for each finding, write the missing test, watch it fail, make the smallest code change, watch it pass, then run the whole suite.

## Writing new code: the gap tests come first

When you are about to write or change code (yours or a user's request), use the checklist before the code exists:

1. Search the project for code that already does what you are about to write (`rg` for the key call, literal or verb, such as `rg -n 'def (parse|load|read)_config' src`), and reuse or extend it rather than writing a second copy (gap 14).
2. List the gaps from section 2 that apply to this change, in one line each: "6: calls a payment API, so timeouts, retries and an idempotency key", "8: stores due dates". Skip the ones that can't apply, and say so.
3. For each one, write the failing test first, from the spec: the failure path, the boundary, the hostile input, the concurrent call, the clock at a DST change. Run the tests and watch them fail for the right reason.
4. Write the code until they pass, then run the whole suite with `-W error`.
5. Before you finish, have the change reviewed with a fresh context: the `python-dev-toolkit:ai-code-validator` subagent does that review from this checklist. The plugin's Stop hook asks for it on its own when Python files changed (see "The plugin's hooks" below).

## 2. The checklist

Numbers match the report this skill is based on.

1. **Weak oracles and mirrored tests.** Look for: expected values computed the way the code computes them; asserts only on type, length or "not None"; tests with no assert; snapshot tests nobody read. Suggest: expected values from the spec, a Hypothesis property with an independent oracle, mutmut on the changed module.
2. **Mock-only tests.** Look for: `MagicMock()`/`AsyncMock()` or `patch(...)` without `autospec`; tests that assert on the mock's own return value; patching internals of the unit under test. Suggest: an in-memory fake with contract tests shared with the real thing (`pytest` skill), `create_autospec(Real, instance=True)` where a mock must stay, `httpx2.MockTransport` under a real `httpx2.AsyncClient` for HTTP.
3. **Invented, wrong or outdated APIs.** Look for: arguments or methods you can't find in the installed library's signature (`client.get(url, retries=3)`), removed APIs (`AsyncClient(app=...)`, `@app.on_event`), `import httpx` in a project that has moved to `httpx2`, calls only ever exercised through mocks. Check with `inspect.signature` or the docs for the installed version. Suggest: one test through the real library, the type checker over code and tests, `-W error`.
4. **Happy-path bias.** Look for: tests of normal input only. Suggest a boundary table per public function: empty, one, maximum, just past maximum, `None`, wrong type, Unicode, very long, duplicate, out of order.
5. **Silent failures.** Look for: `except Exception`, `except: pass`, `contextlib.suppress(Exception)`, a default or `None` returned on error, success reported after a failed write, errors logged and dropped, startup that catches and continues. Suggest: let it raise, or raise the project's error type with a retryable flag (`structlog-errors`); a test per failure path that asserts the error type and its fields; separate "not found" from "failed".
6. **Network and resource robustness.** Look for: no timeout or `timeout=None`; retries on POST/PATCH without an idempotency key; retrying 4xx; a client or file opened without `async with`/`with`; a new client per call. Suggest: explicit timeouts; retry only `RequestError`, 429 and 5xx, with backoff and the same idempotency key; `MockTransport` handlers that time out then succeed, and a call count; `-W error::ResourceWarning`.
7. **Async and concurrency.** Look for: `requests`, `time.sleep`, sync file or DB I/O inside `async def`; `asyncio.create_task` with the task dropped; module-level mutable state shared across requests; check-then-act on shared data. Suggest: the `async-http` patterns; task groups; a test that runs the operation from 50 tasks in an AnyIO task group and asserts the final state; `pytest-timeout` on such tests.
8. **Time, money and precision.** Look for: `datetime.now()`/`utcnow()` without a zone, naive comparisons, `float` for money, `round()` on money, local-time scheduling. Suggest: aware datetimes in UTC and an injected clock (or `time-machine`), tests at DST changes, month ends and Feb 29; `Decimal` with an explicit rounding rule and a property test against integer cents.
9. **Security.** Look for: user input in paths, SQL, shell commands or URLs; `verify=False`; secrets in code or tests (a fake one in a test must contain `FAKEFAKEFAKE`); `pickle`/`yaml.load` on untrusted data; auth checks only in the UI. Suggest: validation at the boundary, parameterised queries, a test per hostile input (`../`, `'; --`, `$(...)`, oversized body) that asserts rejection **and** that nothing downstream was called.
10. **Dependencies and slopsquatting.** Look for: a new import or package in the diff. Confirm each new package exists on PyPI, under that exact name, with a real source repo, maintainers and history; flag anything created recently or with few downloads. Never install a package only because generated code imports it. Suggest: `deptry`, `pip-audit`, a lockfile (`uv.lock`).
11. **Performance.** Look for: a call inside a loop that could be one batched call (N+1), repeated parsing or fetching of the same data, string building in loops, quadratic membership tests on lists. Suggest: count requests on the fake upstream or queries on the fake repository and assert the number; benchmark only hot paths.
12. **Requirements drift and integration.** Look for: requirements from the request or issue with no test; callers of a changed function that weren't updated; behaviour that only works in isolation. Suggest: an acceptance test per requirement (Gherkin where the project uses it), and one integration test through the real entry point (route, CLI, job).
13. **Tests edited to pass.** In the diff, look for removed or loosened assertions, `pytest.raises(Exception)`, new `skip`/`xfail` without a reason, expected values changed to match new output, lowered coverage thresholds. Flag each one and ask for the reason; a test change needs the same review as a code change.
14. **Duplicated logic.** Agents write a new helper more often than they find the one that exists, and a bug fixed in one copy stays in the other. Look for: a new function, method or block that does what existing code already does under another name (parsing, validation, retries, formatting, path or date handling); a second copy of a constant, regex or mapping; a change applied to one copy of logic that exists twice. Search before judging: `rg -n '<distinctive call or literal from the new code>'` and the obvious verb names; the `code-health` plugin's `delta_review`, when installed, lists blocks the change copied. Suggest: call the existing code, or move both copies into one function with one set of tests; a test that runs the shared behaviour through each caller. Report a duplicate only when you can name the other copy's file and line.

## 3. Automated checks

Static tools find only a few of these gaps (on the "before" template, ruff flags two of the nine), so they start a review; they don't replace reading the tests.

```bash
uv run pytest -W error -p no:randomly          # deprecations, unclosed resources and warnings fail
uv run ruff check --extend-select S,DTZ,ASYNC,BLE,PT,RUF006,FBT001,FBT002,ERA001 --extend-per-file-ignores '**/tests/**:S101' .
uv run ty check                                 # or the project's type checker, over src (tests live beside the code)
uvx pip-audit                                   # known CVEs in the environment
uvx deptry .                                    # undeclared and unused dependencies
```

Ruff 0.17 already enables some of these rules by default (`BLE001`, `S110`, `S112`, `ASYNC210`, `ASYNC251`); the extra select adds the rest, such as `DTZ005` (naive `now()`), `S113` (request without timeout), `S608` (SQL built from strings), `PT011` (`pytest.raises` too broad), `RUF006` (dropped task), `FBT001`/`FBT002` (a `bool` parameter that callers can pass positionally, so `f(x, True)` says nothing at the call site; fix with a keyword-only `*` or a `Literal`) and `ERA001` (commented-out code; git keeps the old version).

**Mutation testing** shows what the assertions don't check. Run it on the changed modules only; it is slow on whole projects:

```toml
# pyproject.toml (mutmut 3.10.0; the older paths_to_mutate and tests_dir names are deprecated)
[tool.mutmut]
source_paths = ["src/yourpkg/invoice_client.py"]
pytest_add_cli_args_test_selection = ["src/yourpkg/tests/test_invoice_client.py"]
```

```bash
uv run mutmut run && uv run mutmut results     # lists surviving mutants
uv run mutmut show <mutant-name>               # the diff a test should have caught
```

Add `mutants/` to `.gitignore`, to ruff's `extend-exclude` and to pytest's `norecursedirs`, or a plain `pytest` run collects the mutated copies and fails with "import file mismatch". With `testpaths = ["src"]`, as in the `python-project-setup` template, a plain `pytest` run doesn't look in `mutants/`; in a project without `testpaths`, add `mutants` to `norecursedirs`. Read each survivor: some are equivalent (changing a header name's case changes nothing over HTTP) and need no test; the rest are missing assertions. On the template, reading survivors added two assertions (the request body and the error message) and a boundary test for `attempts`, and cut survivors from 25 to 13.

## 4. The findings report

One table, most severe first, then the offer. Keep each cell to a line; put code in the "Suggested fix" and "Missing test" cells or in a short block after the table. When a gap has more than one sound fix, the "Suggested fix" is the one you recommend: the one that fits the codebase's existing structure and conventions.

| # | Gap | Where | What can go wrong | Suggested fix | Missing test |
|---|---|---|---|---|---|
| 1 | 3 Invented API | `billing.py:14` | `client.get(..., retries=3)` raises `TypeError` on every real call | Drop `retries`; retry with a transport or a loop | Call through a real `AsyncClient` on `MockTransport` |

End with what you ran (commands and results), what you couldn't check, and one question: "Should I add these tests and fixes?"

## 5. Worked example

The Medium article this skill grew from shows a passing test over a broken function. Here it is in httpx2 form (`invoice_client_before.py`):

```python
async def fetch_invoice(client: httpx2.AsyncClient, invoice_id: str) -> dict | None:
    try:
        response = await client.get(f"/invoices/{invoice_id}", retries=3)  # no such argument
        return response.json()["invoice"]  # no status check
    except Exception:
        return None  # hides the TypeError, and means both "absent" and "failed"
```

This test passes, because a mock accepts any arguments:

```python
async def test_fetch_invoice() -> None:
    client = MagicMock()
    client.get = AsyncMock(return_value=MagicMock(json=lambda: {"invoice": {"total": 4200}}))
    assert (await fetch_invoice(client, "inv_1"))["total"] == 4200
```

With `create_autospec(httpx2.AsyncClient, instance=True)` the `TypeError` happens, but `except Exception` turns it into `None`, so the failure shows up only as `assert None == {...}`. That is gap 5 hiding gap 3. The review reports gaps 3, 5 and 9 (the id goes into the path unchecked), suggests `invoice_client.py`'s version, and the tests in `test_invoice_client.py`: a real `AsyncClient` over a recording `MockTransport` fake, one test per failure path, and ids such as `../admin` rejected before any request is made.

## 6. Dos and don'ts

✅ **Do**
- ✅ Review tests against the spec, and code against the tests and the spec.
- ✅ Prove a suspected bug with a throwaway test or a run before reporting it as fact.
- ✅ Give every finding a concrete fix and the test that would catch it.
- ✅ Prefer fakes and `MockTransport` under real clients; use `create_autospec` where a mock must stay.
- ✅ Test failure paths, boundaries, concurrency and time, not just the example input.
- ✅ Use an oracle that doesn't share the code's logic: the spec, integer arithmetic, a round-trip, a property.
- ✅ Check every new package on PyPI before anyone installs it.
- ✅ Read surviving mutants and say which are equivalent.
- ✅ Review every change to a test as closely as a change to the code.
- ✅ Search for an existing helper before writing a new one, and name the other copy when you report a duplicate.
- ✅ Make `bool` parameters keyword-only (`def fetch(url, *, follow: bool = False)`).

❌ **Don't**
- ❌ Rewrite the code or the tests unasked; report and offer.
- ❌ Accept a green run or a coverage number as proof of correct behaviour.
- ❌ Suggest `MagicMock()` or `patch()` without `autospec` for a dependency you could fake.
- ❌ Compute a test's expected value by running the code under test.
- ❌ Suggest `except Exception`, `return None` on error, or a default value that hides a failure.
- ❌ Retry a non-idempotent request without an idempotency key, or retry a 4xx.
- ❌ Loosen an assertion, add `skip`, or widen `pytest.raises` to make a test pass.
- ❌ Install a package an AI suggested without checking it exists and is the one you meant.
- ❌ Run mutation testing over a whole large project in CI; target the changed modules.
- ❌ Copy a block and edit it when one shared function would do.
- ❌ Leave the old version of code behind in comments.

## The plugin's hooks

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

## References

Report behind this skill: "What tests miss when AI writes the code" (Claude Doc, December 2026). Main sources: [Hamidi et al., traditional test criteria on LLM code (Sep 2026)](https://arxiv.org/abs/2609.09315), [Tufano et al., spec-driven test generation at Google (Aug 2026)](https://arxiv.org/abs/2608.17177), [SWE-Mutation (May 2026)](https://arxiv.org/abs/2605.22175), [AI-generated code issues taxonomy (2026)](https://arxiv.org/abs/2611.32676), [AIRA inspection checks (2026)](https://arxiv.org/abs/2604.17587), [Liu et al., AI code in the wild (2026)](https://arxiv.org/abs/2603.28592), [Veracode 2026 GenAI code security](https://www.veracode.com/blog/2026-genai-code-security-report), [CodeRabbit AI vs human PRs (Dec 2025)](https://www.coderabbit.ai/blog/state-of-ai-vs-human-code-generation-report), [Spracklen et al., package hallucinations](https://arxiv.org/abs/2406.10279), [ImpossibleBench](https://arxiv.org/abs/2510.20270), [the Medium article (Dec 2026)](https://medium.com/@kakamber07/what-the-tests-miss-when-ai-writes-the-code-7af26adcaf2b). Tools: [Hypothesis](https://hypothesis.readthedocs.io/), [mutmut](https://mutmut.readthedocs.io/), [ruff rules](https://docs.astral.sh/ruff/rules/), [httpx2 docs](https://pydantic.dev/docs/httpx2/), [time-machine](https://time-machine.readthedocs.io/), [pip-audit](https://github.com/pypa/pip-audit), [deptry](https://deptry.com/).
