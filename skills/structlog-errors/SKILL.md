---
name: structlog-errors
description: Use when adding or changing error handling or logging in a Python project that uses structlog - defining a new error code, raising or catching the project's errors, configuring structlog, binding context, or writing an error log line. The goal is that an error line alone says what failed, where, on which input, whether a retry can help, what to do next, and how to reproduce it.
---

# Structured errors and structlog

An error line should answer six questions without opening the code: **what** failed (a stable code), **where** (bound context), **on which input** (ids and fingerprints), **can I retry**, **what do I do** (a remediation that names the file, key or entity), and **how do I reproduce it** (a trace id and a ready-to-run command).

Templates: `${CLAUDE_PLUGIN_ROOT}/skills/structlog-errors/templates/errors.py` and `.../templates/logging_setup.py`.

Versions this skill was checked against (PyPI, 22 December 2026):

| Package | Version | Role |
|---|---|---|
| `structlog` | 26.1.0 | Structured logging |
| `opentelemetry-api` | 1.46.2 | Optional: adds trace ids to log lines when it's installed |

## 0. Read the project first

Find the project's error base class and code list (`rg -n 'class \w+Error\(' src`), where structlog is configured (`rg -n 'structlog.configure' src`), and what `CLAUDE.md` says about errors and logging. Extend those; don't add a second error hierarchy or a second config.

No error module yet: `uv add structlog`, copy `templates/errors.py` to `src/<pkg>/errors.py` and `templates/logging_setup.py` to `src/<pkg>/logging_setup.py`, replace the example codes with the project's, add the `log_is_json` and `log_level` fields to `Settings`, and call `configure_logging` once in the composition root with them (section 2).

## 1. The error type

One base exception for the project (the template calls it `AppError`), raised with a code from a catalog:

```python
raise AppError(Code.CONFIG_MISSING_KEY, "no api key", key="api_key", file="app.toml", env_var="APP_API_KEY")
```

Each code maps to an `ErrorSpec` with:

- **`category`**: config, data, source, provider, persistence, internal, plus the project's own. It groups dashboards and alerts.
- **`retryable`**: can the *same* call succeed later without anyone changing anything? Timeouts and rate limits: yes. Bad config, bad data, auth failures: no.
- **`remediation`**: a template filled from the error's context, naming the exact file, key, row or entity and the next step. "Set api_key in app.toml or as env var APP_API_KEY", not "check your config".

The context keyword arguments carry the input identifiers. Prefer ids, hashes and sizes over raw payloads.

### Adding a code

1. Add it to the `Code` enum and the `CATALOG`, with category, retryable and remediation. Codes are `UPPER_SNAKE`, prefixed by area (`SOURCE_FETCH_FAILED`), and **never renamed** once logged, because dashboards and alerts depend on them.
2. Raise it where the problem is first known, with the context the remediation needs. Chain the original: `raise AppError(...) from exc`.
3. Test it: the code, the retryable flag and the remediation text (see the `pytest` skill).
4. If the project documents its error table (README, spec, `CLAUDE.md`), add the row.

## 2. Configuring structlog

Configure once, in the composition root, from `templates/logging_setup.py`, right after the project's one `Settings` object is built. Its arguments come from `Settings` fields (`python-project-setup`), never from `os.environ`: for example `log_is_json: bool` and `log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"]`, passed as `configure_logging(json=settings.log_is_json, level=logging.getLevelNamesMapping()[settings.log_level])`. The processor chain:

1. `merge_contextvars`: picks up everything bound with `structlog.contextvars`.
2. Log level, then an ISO-8601 UTC timestamp.
3. Trace ids: with OpenTelemetry installed, `add_otel_ids` adds `trace_id` and `span_id` from the current span (the tracing backend's own processors go here too, before the renderer). Without it, the `trace_id` bound by `bind_run` ties a run's lines together.
4. Structured tracebacks with `show_locals=False`. structlog's plain `dict_tracebacks` includes **local variables**, which can hold secrets.
5. Renderer: JSON lines when not on a terminal or in CI, `ConsoleRenderer` for local development.

If the project uses stdlib logging libraries (httpx2, SDKs), route them through `structlog.stdlib.ProcessorFormatter` so every line has the same shape.

## 3. Binding context

Bind context with `structlog.contextvars.bind_contextvars(...)` where it becomes known, never by passing loggers or dicts around by hand:

| Where | What to bind |
|---|---|
| Entry point | `run_id`, mode, `seed`, version or git SHA, a config hash, `trace_id`, `replay_cmd` (`bind_run` does the last two) |
| Each unit of work (request, item, job) | its id and source |
| Each step or retry loop | step name, `attempt` |
| External calls | target, a hash of the arguments |

Use `structlog.contextvars.bound_contextvars(...)` as a context manager for scoped keys so they don't leak into the next item.

## 4. Logging errors

**Log once, where the error is handled.** Lower layers raise with context; they don't log and re-raise. At the handler:

```python
try:
    process(item)
except AppError as err:
    log.error("item_failed", **err.as_log_fields(), exc_info=True)
```

- `event` names are stable `snake_case` past-tense facts: `run_started`, `item_failed`, `run_finished`.
- **Levels:** DEBUG for payloads (off by default, redacted); INFO for lifecycle; WARNING for recovered problems (a retry worked, an item was skipped); ERROR when one unit fails and the run goes on; CRITICAL when the run stops.
- End every run with one summary line (`run_finished`) with counts by status and by error code.
- **Never log secrets.** Keep keys in `SecretStr`, log ids and hashes instead of raw inputs, and add a redaction processor if payloads are logged at DEBUG.
- **Reproduce:** `replay_cmd` must re-run exactly this run (same seed, same inputs, same flags). If the project can replay a single item or step, put that narrower command in the error's context.
- Unexpected exceptions get caught once at the top, logged as category `internal` with the full traceback, and re-raised or turned into a non-zero exit.

## 5. Testing logs

Assert on fields, never on formatted text:

```python
def test_error_log_line_carries_code_and_remediation() -> None:
    err = AppError(Code.STORE_WRITE_FAILED, "disk full", path="/data/app.db")
    with structlog.testing.capture_logs() as logs:
        structlog.get_logger().error("item_failed", **err.as_log_fields())

    assert logs[0]["error"]["code"] == "STORE_WRITE_FAILED"
    assert logs[0]["error"]["retryable"] is True
```

## 6. Check before you finish

- The new code is in the catalog with a remediation that names something concrete.
- Each raise site passes the context the remediation uses (a missing key shows as `<key?>` in the text: test for it).
- Nothing both logs and re-raises the same error.
- Run the project's lint, type check and tests:

```bash
uv run ruff check . && uv run ruff format --check .
uv run ty check
uv run pytest
```
