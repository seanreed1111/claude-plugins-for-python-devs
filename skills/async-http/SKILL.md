---
name: async-http
description: Use whenever Python code or a Python tutorial builds a web API or makes HTTP requests - a FastAPI app or route, a REST or webhook endpoint, calling another service or a third-party API, downloading, scraping or polling a URL, or writing an API client. The rule is async FastAPI for APIs and httpx2.AsyncClient for every HTTP call, never requests, urllib or a sync client in async code. Also use when testing such code, when an endpoint is slow or blocks, or when code still uses requests, httpx or @app.on_event.
---

# Async HTTP: FastAPI and httpx2

Build APIs with **async FastAPI** and make every HTTP call with **httpx2's `AsyncClient`**, in project code and in tutorials alike. Templates: `${CLAUDE_PLUGIN_ROOT}/skills/async-http/templates/api.py` (app with a shared client) and `.../templates/test_api.py` (async tests).

## Quick path

Follow these steps in order. Each one points to the section with the detail.

1. Read the project (section 0).
2. Install (section 1).
3. Copy `templates/api.py` to `src/<pkg>/api.py`, add the `upstream_url` field its docstring names to `Settings`, and copy `templates/test_api.py` to `src/<pkg>/tests/test_api.py`; replace `yourpkg` and the example names.
4. Add routes as `async def` functions that take `HttpClient` and `AppSettings` (section 2).
5. Add a test per route with a `MockTransport` fake (section 4).
6. Run the section 6 commands.

**Done when:** `uv run pytest -W error -v` passes and lists the tests in `src/<pkg>/tests/test_api.py`.

Versions this skill was checked against (PyPI, December 2026):

| Package | Version | Role |
|---|---|---|
| `fastapi` | 0.167.0 | Web framework. Needs Python 3.11+; lifespan dependencies arrived in 0.166.0 |
| `starlette` | 1.10.0 | FastAPI's ASGI toolkit, installed with it |
| `httpx2` | 2.18.1 | HTTP client, sync and async; Pydantic's continuation of httpx. Needs Python 3.11+ |
| `pydantic-settings` | 2.16.4 | The project's one `Settings` object, which the template's lifespan dependency builds (`python-project-setup`) |
| `httpx` | 0.29.0 | The original client. Don't add it to new code (section 3) |
| `uvicorn` | 0.56.0 | ASGI server, via `fastapi[standard]` |
| `anyio` | 4.16.0 | Async runtime under FastAPI and httpx2; its pytest plugin runs async tests |
| `asgi-lifespan` | 2.1.0 | Runs app startup and shutdown in async tests |
| `pytest` | 9.2.0 | Test runner |
| `pytest-asyncio` | 1.5.0 | Alternative async test plugin; keep it only where a project already uses it |

These move fast (FastAPI shipped more than fifty releases in October and November 2026). Before stating version-specific behaviour, check the current release notes, and cite the version you checked.

**Why httpx2:** Pydantic now maintains [httpx2](https://github.com/pydantic/httpx2) as the continuation of httpx, which has seen little activity since 0.28. It forked from httpx 0.28.1 with the same API under a new name. FastAPI's docs use it, and Starlette's `TestClient` imports it first and warns when only httpx is installed.

## 0. Read the project first

The project's own rules win. Read `pyproject.toml` (is it on `httpx` or `httpx2`? `pytest-asyncio` or AnyIO for tests?), the project's `CLAUDE.md`, the app factory or `main.py`, and any existing client module. Extend what's there: one shared client per upstream, one async test plugin. If the project is still on httpx, offer to move it to httpx2 (section 3) rather than adding more httpx code.

## 1. Install

```bash
uv add "fastapi[standard]" httpx2    # [standard] brings uvicorn and the `fastapi` CLI
uv add --dev pytest asgi-lifespan    # anyio, and its pytest plugin, come with fastapi and httpx2
uv run fastapi dev src/<pkg>/api.py  # auto-reload in development; `fastapi run` in production
```

## 2. Async FastAPI

- **Routes are `async def`** and await everything slow: `await client.get(...)`, an async database driver, `await anyio.sleep(...)`. Nothing in an `async def` may block: no `requests`, no `time.sleep`, no sync file or database I/O. If a library has no async API, call it with `await anyio.to_thread.run_sync(fn, arg)`, or make that one route a plain `def` so FastAPI runs it in a thread pool.
- **Dependencies with `Annotated`**: `HttpClient = Annotated[httpx2.AsyncClient, Depends(http_client, scope="lifespan")]`, then `async def route(client: HttpClient)`. Write async dependencies as `async def`, and `yield` when there's cleanup.
- **Startup and shutdown with lifespan dependencies** (FastAPI 0.166.0+): `Depends(fn, scope="lifespan")` runs `fn` once at startup and its code after `yield` at shutdown. This is how the shared HTTP client, a connection pool or a model gets created. `@app.on_event("startup")` is deprecated. `FastAPI(lifespan=...)` with an `@asynccontextmanager` still works for an existing handler or one a library gives you. If you remember `@app.on_event` or `FastAPI(lifespan=...)` as the way to create a client, that is the older pattern; start from the template.
- **Typed responses:** declare the return type as a Pydantic model (`-> Release`) so FastAPI validates and documents it. Parse upstream JSON into a model too, instead of passing dicts along.
- **Configuration** comes from the project's one `Settings` object (see `python-project-setup`): base URLs, timeouts and tokens are settings. Build it once in a lifespan dependency (`AppSettings = Annotated[Settings, Depends(app_settings, scope="lifespan")]`, as in the template), and the client's lifespan dependency takes it as an argument. Never read `os.environ` or `os.getenv` in a route, a dependency or the client setup.

## 3. httpx2 for every HTTP call

- **One `AsyncClient` per upstream, shared**, created with `async with` so it always closes. In FastAPI, that's a lifespan dependency (template). In a script or CLI, open it in `main()` and pass it down:
  ```python
  async def main() -> None:
      async with httpx2.AsyncClient(base_url=settings.api_url, timeout=httpx2.Timeout(10.0, connect=5.0)) as client:
          await sync_everything(client)

  anyio.run(main)
  ```
- **Timeouts are explicit.** httpx2's default is 5 s for each phase; set what the upstream needs with `httpx2.Timeout(total, connect=...)` on the client, and per call only when one call differs.
- **Check the status:** `response.raise_for_status()`, then handle `httpx2.HTTPStatusError` (the server answered with 4xx or 5xx) separately from `httpx2.RequestError` (timeout, DNS, refused connection: usually retryable). In a FastAPI route, turn them into `HTTPException(502)` and `HTTPException(503)`; elsewhere, into the project's error type with a retryable flag (`structlog-errors`).
- **Concurrency:** run calls side by side in a task group (`async with anyio.create_task_group() as tg:` or `asyncio.TaskGroup`) on the same client, and cap them with `httpx2.Limits(max_connections=...)` on the client or an `anyio.CapacityLimiter`.
- **Retries:** `httpx2.AsyncHTTPTransport(retries=3)` retries failed connections only. Retry status codes yourself, with backoff, and only for idempotent requests.
- **Large bodies:** stream with `async with client.stream("GET", url) as response:` and `async for chunk in response.aiter_bytes():`.
- **Auth and headers** go on the client (`headers=`, `auth=`), with tokens from `SecretStr` settings, never in code.
- **Certificates:** httpx2 checks TLS against the operating system's trust store (through `truststore`, since 2.3.0), where httpx used `certifi`'s bundle. A corporate root CA installed on the machine just works; pass `verify=ssl_context` only for a custom CA.
- **Moving from httpx:** `uv remove httpx && uv add httpx2`, then `import httpx` → `import httpx2` and `httpx.` → `httpx2.`. At the fork nothing else in the public API changed; since then httpx2 has changed defaults such as the certificate store (above) and, in 2.18.0, a 1,048,576-character cap on one line in `aiter_lines()`. Code that imports `httpcore` switches to `httpcore2`, and logging config for the `httpx` logger moves to `httpx2`. A library you depend on may still pull in httpx; that's fine, as long as your own code imports only httpx2.

## 4. Testing

Tests are `async def` and run on AnyIO's pytest plugin, which FastAPI's docs use and which needs no extra package. Mark them with `pytestmark = pytest.mark.anyio`; the plugin registers the marker itself, so `--strict-markers` is fine, and it runs each test on asyncio. Keep the rest of the `pytest` skill: fakes over mocks, `id`s on parametrize, no network in the default run.

- **Call the app** with `httpx2.AsyncClient(transport=httpx2.ASGITransport(app=...), base_url="http://test")`. `ASGITransport` doesn't run startup, so wrap it in `asgi_lifespan.LifespanManager(app)` and pass `manager.app`. Without it, a lifespan dependency fails with `DependencyScopeError: ... was not initialized`.
- **Fake the upstream** with `httpx2.MockTransport(handler)`, where `handler(request) -> httpx2.Response` is a plain function: that is the in-memory fake at the HTTP boundary. Override the client dependency (`app.dependency_overrides[http_client] = fake`) **before** startup, because lifespan dependencies resolve when the app starts, and remove the override in `finally`.
- **Settings in tests:** to change configuration, override the settings dependency with a `Settings(...)` built from arguments (`app.dependency_overrides[app_settings] = lambda: Settings(upstream_url="https://upstream.test")`), before startup like the client override. Don't set environment variables to steer the app.
- **Error paths:** a handler that returns `httpx2.Response(500)`, and one that raises `httpx2.ConnectTimeout("...", request=request)`.
- Sync tests can still use `with TestClient(app) as client:` (the `with` runs startup). With httpx2 installed it raises no deprecation warning.
- If the project already uses `pytest-asyncio`, keep it and set `asyncio_default_fixture_loop_scope` in `pyproject.toml` (1.x warns when it's unset). Don't install both plugins.

The template `templates/test_api.py` does all of this with one `serve(upstream)` helper; it passes with `-W error` on the versions above.

## 5. Dos and don'ts

✅ **Do**
- ✅ Write routes and dependencies as `async def` and await every I/O call.
- ✅ Use `httpx2` for every HTTP call, in code and in tutorials.
- ✅ Create one `httpx2.AsyncClient` per upstream in a lifespan dependency, and share it.
- ✅ Open clients with `async with`, and set timeouts explicitly.
- ✅ Call `raise_for_status()` and handle `HTTPStatusError` and `RequestError` separately.
- ✅ Use `Annotated[..., Depends(...)]` and Pydantic models for requests and responses.
- ✅ Test with `httpx2.AsyncClient` + `ASGITransport` + `LifespanManager`, and fake upstreams with `MockTransport`.
- ✅ Read base URLs, timeouts and tokens from the project's one `Settings` object, built once at startup in a lifespan dependency.

❌ **Don't**
- ❌ Use `requests`, `urllib.request`, `aiohttp` or `http.client` for HTTP, in code or in tutorials.
- ❌ Add `httpx` to new code, or mix `httpx` and `httpx2` imports in one project.
- ❌ Call `httpx2.Client` (sync), `time.sleep` or blocking I/O inside `async def`; it stalls every request on the event loop.
- ❌ Create an `AsyncClient` per request or per call; it throws away the connection pool.
- ❌ Use `@app.on_event("startup")`, or keep clients in module-level globals.
- ❌ Use `AsyncClient(app=app)`; the `app=` shortcut was removed in httpx 0.28, before the fork. Use `transport=httpx2.ASGITransport(app=app)`.
- ❌ Set `verify=False` or a string for `verify`, or leave timeouts off "for now".
- ❌ Hit real services in the default test run; mark such tests `live`.
- ❌ Mix `pytest-asyncio` and the AnyIO plugin in one project.

## 6. Check before you finish

```bash
uv run ruff check . && uv run ruff format --check .
uv run ty check
uv run pytest -W error           # surfaces deprecation warnings from FastAPI, Starlette and httpx2
uv run fastapi dev src/<pkg>/api.py   # then open /docs
```

## References

[FastAPI lifespan dependencies](https://fastapi.tiangolo.com/advanced/lifespan/), [testing lifespan dependencies](https://fastapi.tiangolo.com/advanced/testing-lifespan/), [async tests](https://fastapi.tiangolo.com/advanced/async-tests/), [FastAPI release notes](https://fastapi.tiangolo.com/release-notes/), [httpx2 docs](https://pydantic.dev/docs/httpx2/), [httpx2 async](https://pydantic.dev/docs/httpx2/guides/async/), [httpx2 changelog](https://github.com/pydantic/httpx2/blob/main/src/httpx2/CHANGELOG.md), [AnyIO pytest plugin](https://anyio.readthedocs.io/en/stable/testing.html), [asgi-lifespan](https://github.com/florimondmanca/asgi-lifespan)
