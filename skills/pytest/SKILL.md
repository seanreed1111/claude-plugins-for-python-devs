---
name: pytest
description: Use when writing, fixing or reviewing pytest tests in a Python project. Covers where tests and fixtures go, in-memory fakes instead of mocks, fake passwords, tokens and API keys (they contain FAKEFAKEFAKE), test naming, markers, parametrize, error-path tests and keeping tests fast and deterministic. Also use when a test is flaky, slow or touches the network.
---

# Writing pytest tests

## Quick path

Follow these steps in order. Each one points to the section with the detail.

0. If the behaviour is a business rule a domain expert signs off, or the user mentions a feature file, Gherkin or pytest-bdd, read "Which testing skill: the router" at the end of this skill first.
1. Read the project (section 0).
2. Put the test beside the code (section 1).
3. Use fakes, not mocks (section 3).
4. Cover the failure path (section 6).
5. Run the new test, then the suite (section 8).
6. Break the assert once to prove the test fails (section 8).

**Done when:** the suite passes and the new test was seen failing once.

Versions this skill was checked against (PyPI, 22 December 2026):

| Package | Version | Role |
|---|---|---|
| `pytest` | 9.2.0 | Test runner |
| `structlog` | 26.1.0 | `structlog.testing.capture_logs` for log assertions |
| `anyio` | 4.16.0 | Async tests (`pytest.mark.anyio`), set up as in the `async-http` skill |

## 0. Read the project first

The project's own rules win over this skill. Before writing a test, read:

- `pyproject.toml` → `[tool.pytest.ini_options]`: `testpaths` (src, when tests live beside the code), `addopts` (look for `--strict-markers` and any plugin or default `-m`), the registered `markers`.
- The project's `CLAUDE.md` for test commands and conventions.
- Every `conftest.py` on the path to the test you're writing, and the module that holds fakes (often `src/pkg/tests/fakes.py`).
- Two or three neighbouring test files, and copy their style.

Run tests with the command `CLAUDE.md` gives, or `uv run pytest` in a uv project.

## 1. Layout and naming

- Tests live as close as possible to the code they test: `src/pkg/billing/invoice.py` → `src/pkg/billing/tests/test_invoice.py`. Features bound to plain pytest (the default) go in `billing/tests/features/`, with their test modules beside that folder; in a pytest-bdd project they go in `billing/tests/bdd/features/` and the steps in `bdd/steps/` (see the router at the end of this skill). Make every `tests/` folder a package (`__init__.py`) and import by the installed package's full name (`from pkg.billing.invoice import total`), never relatively. Support shared by several packages (fakes, builders) goes in the lowest package that contains its users, usually `src/pkg/tests/`. There is no top-level `tests/` folder, and `testpaths = ["src"]` finds everything.
- Name a test for the behaviour: `test_<unit>_<does_what>_<when>`, e.g. `test_invoice_total_rounds_half_up`, `test_parse_rate_rejects_negative`. A reader should know what broke from the name alone.
- One behaviour per test, laid out as arrange, act, assert with a blank line between them.
- Assert on outcomes the caller can see (return values, stored state, raised errors), not on private attributes or call order.

## 2. Fixtures

- Put a fixture in the nearest `conftest.py` that covers every test using it; keep single-use setup inside the test.
- Default to function scope. Widen to `module` or `session` only for expensive, read-only things (a parsed fixture file), never for anything a test mutates.
- Use `yield` fixtures for teardown. Use factory fixtures (a fixture returning a function) when tests need variants.
- Prefer built-ins: `tmp_path` for files, `monkeypatch` for attributes, `capsys` for output.
- **Settings:** the project's configuration is one pydantic-settings `Settings` object (`python-project-setup`), so a test that needs other config builds `Settings(api_key=..., store=...)` with explicit arguments and passes it to the code under test (in FastAPI, through `app.dependency_overrides` on the settings dependency). Never set environment variables to steer code under test, and never touch `os.environ` in a test: only the settings module's own tests set variables, with `monkeypatch.setenv`, which puts the old values back (the example below).
- Avoid `autouse` except for safety nets, such as one that blocks real network calls.

## 3. Fakes over mocks

When the code under test depends on an interface (a `typing.Protocol`, an abstract base class, or a small client), give it an **in-memory fake**: a dataclass holding lists or dicts, with no I/O and no randomness.

```python
@dataclass
class FakeItemSource:
    items: list[Item] = field(default_factory=list)
    name: str = "fake"

    def fetch(self, since: datetime) -> Iterable[Item]:
        return [i for i in self.items if i.published_at >= since]
```

- One fake per interface, in the shared fakes module, reused by every test.
- Run the same contract tests against the fake and the real implementation (parametrize over factory functions) so the two can't drift apart.
- Use `unittest.mock` only for a boundary with no fake where the call itself is the behaviour (an email was sent). Then use `create_autospec(RealThing)` so a wrong signature fails, and never patch internals of the unit under test.

### Fake secrets contain FAKEFAKEFAKE

Every fake password, token, API key, connection-string password or other secret in a test, fixture, example or doc contains `FAKEFAKEFAKE`. gitleaks guards the repository's commits and CI, and its config (`.gitleaks.toml`, from the `ci-checks` skill) lets a secret-shaped value through only when the value itself contains FAKEFAKEFAKE. Anything else that looks like a secret stops the commit, and a fake that reads as real also teaches readers to paste real keys into tests.

Keep the real format where the code checks it, and put the marker inside the value:

```python
FAKE_ANTHROPIC_KEY = "sk-ant-api03-FAKEFAKEFAKE-test-key"
FAKE_GITHUB_TOKEN = "ghp_FAKEFAKEFAKE0123456789abcdefghij"
FAKE_DB_URL = "postgresql://app:FAKEFAKEFAKE-pw@localhost:5432/app"


# A test of the settings module itself, the one place a test sets an environment variable.
def test_settings_reads_the_api_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("APP_API_KEY", FAKE_ANTHROPIC_KEY)

    settings = Settings()

    assert settings.api_key.get_secret_value() == FAKE_ANTHROPIC_KEY
```

- Put shared fakes in the fakes module as named constants (`FAKE_...`), so every test uses the same few.
- The marker must sit in the value, not only in a variable name, comment or file path: gitleaks checks the secret itself, so a real-looking value with `# FAKEFAKEFAKE` beside it still stops the commit.
- To test code that must reject a real-looking secret (a redaction filter, a validator), build the value at run time from pieces (`"gh" + "p_" + "a" * 36`), so no secret-shaped literal sits in the file.
- Never get past a gitleaks finding with a `gitleaks:allow` comment, a `.gitleaksignore` entry or a wider allowlist. Rename the value to contain FAKEFAKEFAKE, or ask the user if it's a false positive.

## 4. Parametrize

```python
@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        pytest.param("1.5%", 0.015, id="percent"),
        pytest.param("150bp", 0.015, id="basis-points"),
        pytest.param("0", 0.0, id="zero"),
    ],
)
def test_parse_rate_accepts_common_formats(raw: str, expected: float) -> None:
    assert parse_rate(raw) == pytest.approx(expected)
```

- Give every case an `id` so failures read well.
- Parametrize inputs to one behaviour; don't fold different behaviours into one table.
- `pytest.param(..., marks=pytest.mark.xfail(reason="..."))` for a known gap, with a reason.

## 5. Markers

- Every marker must be registered under `markers` in `pyproject.toml`; with `--strict-markers` an unregistered one fails the run.
- Keep the set small and meaningful, for example `slow` and `live` (needs network, a real service or a real model). Exclude `live` from the default run with `addopts = ["-m", "not live"]` and run it on purpose.
- Don't invent a new marker when an existing one fits.

## 6. Error paths

Every public function that can fail gets at least one test for its failure:

```python
def test_jsonl_source_missing_file_raises_retryable_fetch_error(tmp_path: Path) -> None:
    source = JsonlItemSource(tmp_path / "nope.jsonl")

    with pytest.raises(AppError) as excinfo:
        list(source.fetch(since=datetime(2026, 1, 1, tzinfo=UTC)))

    assert excinfo.value.code is Code.SOURCE_FETCH_FAILED
    assert excinfo.value.retryable
```

- Check the error's type **and** its useful attributes (code, retryable flag, the context that names the bad input). `match=` on the message is fine for third-party errors.
- Test boundaries: empty input, one item, the maximum, just past the maximum, and wrong types where the API is public.
- If the error is logged, check the log fields with `structlog.testing.capture_logs()` or `caplog`, not by parsing output.

## 7. Fast and deterministic

- No real clock: inject a clock or pass timestamps. No unseeded randomness. No sleeps; wait on a condition instead.
- No network in the default run. Save real responses as files under the package's `tests/fixtures/` and load them.
- Async code and HTTP: test FastAPI routes and httpx2 calls as the `async-http` skill says (`${CLAUDE_PLUGIN_ROOT}/skills/async-http/SKILL.md`): `async def` tests on AnyIO's pytest plugin, `httpx2.AsyncClient` with `ASGITransport` for the app, and `httpx2.MockTransport` as the fake upstream.
- Tests must pass in any order and in parallel; don't rely on state left by another test.
- A flaky test is a bug: find the shared state or timing dependency, don't add retries.

## 8. Check before you finish

1. Run the new tests alone, then the whole suite (`-x` to stop at the first failure, `--lf` to rerun failures).
2. Make the test fail once on purpose (break the assertion) to prove it can fail.
3. Run the project's type checker on the tests too, if it covers them.
4. If the project measures coverage, look at uncovered branches in the code you touched, not at the total.
5. When the code or the tests were AI-written, or before merging an agent's change, review them with the `ai-code-test-gaps` skill (`${CLAUDE_PLUGIN_ROOT}/skills/ai-code-test-gaps/SKILL.md`): weak assertions, mock-only tests, invented APIs, swallowed errors and the other gaps a green run doesn't show. For new code, list the gaps that apply and write their tests first, as that skill says.

## Which testing skill: the router

Decide what kind of test the behaviour needs before writing any test or feature file. Most tests are plain pytest
and need no feature file at all. Gherkin earns its cost only when someone other than the developers reads the
scenarios, and pytest-bdd earns its extra cost only when those scenarios must run exactly as written.

**Step 1: does the behaviour need a feature file?** Plain pytest, no feature file, when any of these is true:

- No one outside the developers will read or approve the scenarios. A feature file nobody else reads is plain
  tests with an extra layer to maintain.
- It is unit level: one function or class, a parser, a validator, a helper, a data mapping.
- Its cases are many inputs or boundaries (a long table, a property test), exact error codes, log fields or types.
- It is a technical concern: timeouts, retries, concurrency, performance, caching, an adapter's contract.
- It drives a UI step by step. Test the flow with pytest and the browser tool directly; click-by-click Gherkin is a
  common BDD anti-pattern.

A feature file fits a business rule or user-visible flow that a product owner, analyst or domain expert states and
signs off: write it with `gherkin-feature-files`. Its edge cases still go to plain pytest tests beside it.

**Step 2: which binding for an approved feature?** Plain pytest (`features-with-plain-pytest`) is the default.
Use pytest-bdd (`features-with-pytest-bdd`) only when at least one of these holds **and** the user asked for it or
agreed to it:

- People who don't write code edit the feature file (add a scenario or an `Examples` row) and expect it to run with
  no code change.
- The feature file is the agreed contract (a signed-off acceptance spec, an audit trail), so the run must fail when
  its wording and the tests drift apart. With plain pytest the step comments can drift silently.
- An existing pytest-bdd step library already covers most of the feature's steps, so new glue code is small.

pytest-bdd is never mandatory. A project that has it installed still binds a feature with plain pytest when none of
those reasons applies, and both kinds of feature can live in one project. Never add pytest-bdd to a project on your
own: it is a new dependency.

**By kind of thing under test:**

| What you are testing | Feature file? | Binding / tool |
|---|---|---|
| Pure function, parser, validator, helper | No | `pytest` with `parametrize` |
| Many input combinations, boundaries, invariants | No | `pytest` `parametrize`, or Hypothesis if the project has it |
| Exact error codes, messages, log fields, types | No | `pytest` (error paths, section 6) |
| HTTP endpoint contract (status, body shape) checked by developers | No | `pytest` with the `async-http` skill's test clients |
| Adapter behind a Protocol (database, queue, external API) | No | `pytest` with fakes and contract tests (`protocol-adapter`) |
| Timeouts, retries, concurrency, performance | No | `pytest` |
| A UI flow driven by developers | No | `pytest` with the browser tool directly |
| A bug fix | No, unless the bug shows a business rule the feature file missed | `pytest` regression test; else add the scenario |
| A business rule or user flow a domain expert signs off | Yes | `features-with-plain-pytest` |
| Acceptance scenarios non-developers edit and expect to run, or a contract that must not drift | Yes | `features-with-pytest-bdd`, with the user's agreement |

**Signs pytest-bdd is the wrong tool for a feature** (move it to plain pytest, after asking): most steps are used by
one scenario only; steps call internals instead of the public API; no one outside the team reads the file; one
scenario per input combination; steps describe clicks and fields.

**Say which you chose.** When you report a feature or its tests, state the binding and the reason in one line
("plain pytest: developers own this feature and no step library exists"), so the user can overrule it.

Other testing work:

| Task | Skill |
|---|---|
| Reviewing code and tests for what a green run hides | `ai-code-test-gaps`, or the `ai-code-validator` agent |

Sources: Cucumber, [Behaviour-Driven Development](https://cucumber.io/docs/bdd/) (collaboration first; tests are a
side effect); Andy Knight, [BDD 101: Unit, Integration, and End-to-End Tests](https://automationpanda.com/2017/10/14/bdd-101-unit-integration-and-end-to-end-tests/)
("BDD test frameworks are not meant for writing unit tests"); Kevin Liddle,
[A Case Against Cucumber](https://8thlight.com/insights/a-case-against-cucumber) (only worth it if someone reads the
scenarios); Luis Iñesta, [When Cucumber Grows Too Big](https://dev.to/luiinge/when-cucumber-grows-too-big-pain-points-lessons-learned-and-alternatives-21pm)
(glue-code cost; the author sells an alternative tool); [pytest-bdd documentation](https://pytest-bdd.readthedocs.io/en/latest/).
