---
name: async-http
description: Use whenever Python code or a Python tutorial builds a web API or makes HTTP requests - a FastAPI app or route, a REST or webhook endpoint, calling another service or a third-party API, downloading, scraping or polling a URL, or writing an API client. The rule is async FastAPI for APIs and httpx.AsyncClient for every HTTP call, never requests, urllib or a sync client in async code. Also use when testing such code, when an endpoint is slow or blocks, or when code still uses requests or @app.on_event.
---

# Async HTTP: FastAPI and httpx

Build APIs with **async FastAPI** and make every HTTP call with **httpx's `AsyncClient`**, in project code and in tutorials alike. Templates: `${CLAUDE_PLUGIN_ROOT}/skills/async-http/templates/api.py` (app with a shared client) and `.../templates/test_api.py` (async tests).

Versions this skill was checked against (PyPI, December 2026):

| Package | Version | Role |
|---|---|---|
| `fastapi` | 0.167.0 | Web framework. Needs Python 3.11+; lifespan dependencies arrived in 0.166.0 |
| `starlette` | 1.10.0 | FastAPI's ASGI toolkit, installed with it |
| `httpx` | 0.29.0 | HTTP client, sync and async. Needs Python 3.10+ |
| `uvicorn` | 0.56.0 | ASGI server, via `fastapi[standard]` |
| `anyio` | 4.16.0 | Async runtime under FastAPI and httpx; its pytest plugin runs async tests |
| `asgi-lifespan` | 2.1.0 | Runs app startup and shutdown in async tests |
| `pytest` | 9.2.0 | Test runner |
| `pytest-asyncio` | 1.5.0 | Alternative async test plugin; keep it only where a project already uses it |

These move fast (FastAPI shipped more than fifty releases in October and November 2026). Before stating version-specific behaviour, check the current release notes, and cite the version you checked.

**httpx2:** Pydantic now maintains [httpx2](https://github.com/pydantic/httpx2) (2.18.1) as the continuation of httpx, with the same API under `import httpx2`. FastAPI's docs use it, and Starlette's `TestClient` prefers it and warns when only httpx is installed. This skill uses httpx because that is the user's rule. If a project already depends on httpx2, use it the same way, and never mix the two in one codebase.

## 0. Read the project first

The project's own rules win. Read `pyproject.toml` (is it on `httpx` or `httpx2`? `pytest-asyncio` or AnyIO for tests?), the project's `CLAUDE.md`, the app factory or `main.py`, and any existing client module. Extend what's there: one shared client per upstream, one async test plugin.

## 1. Install

```bash
uv add "fastapi[standard]" httpx     # [standard] brings uvicorn and the `fastapi` CLI
uv add --dev pytest asgi-lifespan    # anyio, and its pytest plugin, come with fastapi and httpx
uv run fastapi dev src/<pkg>/api.py  # auto-reload in development; `fastapi run` in production
```

## 2. Async FastAPI

- **Routes are `async def`** and await everything slow: `await client.get(...)`, an async database driver, `await anyio.sleep(...)`. Nothing in an `async def` may block: no `requests`, no `time.sleep`, no sync file or database I/O. If a library has no async API, call it with `await anyio.to_thread.run_sync(fn, arg)`, or make that one route a plain `def` so FastAPI runs it in a thread pool.
- **Dependencies with `Annotated`**: `ClientDep = Annotated[httpx.AsyncClient, Depends(http_client, scope="lifespan")]`, then `async def route(client: ClientDep)`. Write async dependencies as `async def`, and `yield` when there's cleanup.
- **Startup and shutdown with lifespan dependencies** (FastAPI 0.166.0+): `Depends(fn, scope="lifespan")` runs `fn` once at startup and its code after `yield` at shutdown. This is how the shared HTTP client, a connection pool or a model gets created. `@app.on_event("startup")` is deprecated. `FastAPI(lifespan=...)` with an `@asynccontextmanager` still works for an existing handler or one a library gives you.
- **Typed responses:** declare the return type as a Pydantic model (`-> Release`) so FastAPI validates and documents it. Parse upstream JSON into a model too, instead of passing dicts along.
- **Configuration** comes from the project's `Settings` (see `python-project-setup`): base URLs, timeouts and tokens are settings, and the lifespan dependency reads them.

## 3. httpx for every HTTP call

- **One `AsyncClient` per upstream, shared**, created with `async with` so it always closes. In FastAPI, that's a lifespan dependency (template). In a script or CLI, open it in `main()` and pass it down:
  ```python
  async def main() -> None:
      async with httpx.AsyncClient(base_url=settings.api_url, timeout=httpx.Timeout(10.0, connect=5.0)) as client:
          await sync_everything(client)

  anyio.run(main)
  ```
- **Timeouts are explicit.** httpx's default is 5 s for each phase; set what the upstream needs with `httpx.Timeout(total, connect=...)` on the client, and per call only when one call differs.
- **Check the status:** `response.raise_for_status()`, then handle `httpx.HTTPStatusError` (the server answered with 4xx or 5xx) separately from `httpx.RequestError` (timeout, DNS, refused connection: usually retryable). In a FastAPI route, turn them into `HTTPException(502)` and `HTTPException(503)`; elsewhere, into the project's error type with a retryable flag (`structlog-errors`).
- **Concurrency:** run calls side by side in a task group (`async with anyio.create_task_group() as tg:` or `asyncio.TaskGroup`) on the same client, and cap them with `httpx.Limits(max_connections=...)` on the client or an `anyio.CapacityLimiter`.
- **Retries:** `httpx.AsyncHTTPTransport(retries=3)` retries failed connections only. Retry status codes yourself, with backoff, and only for idempotent requests.
- **Large bodies:** stream with `async with client.stream("GET", url) as response:` and `async for chunk in response.aiter_bytes():`.
- **Auth and headers** go on the client (`headers=`, `auth=`), with tokens from `SecretStr` settings, never in code.

## 4. Testing

Tests are `async def` and run on AnyIO's pytest plugin, which FastAPI's docs use and which needs no extra package. Mark them with `pytestmark = pytest.mark.anyio`; the plugin registers the marker itself, so `--strict-markers` is fine, and it runs each test on asyncio. Keep the rest of the `pytest` skill: fakes over mocks, `id`s on parametrize, no network in the default run.

- **Call the app** with `httpx.AsyncClient(transport=httpx.ASGITransport(app=...), base_url="http://test")`. `ASGITransport` doesn't run startup, so wrap it in `asgi_lifespan.LifespanManager(app)` and pass `manager.app`. Without it, a lifespan dependency fails with `DependencyScopeError: ... was not initialized`.
- **Fake the upstream** with `httpx.MockTransport(handler)`, where `handler(request) -> httpx.Response` is a plain function: that is the in-memory fake at the HTTP boundary. Override the client dependency (`app.dependency_overrides[http_client] = fake`) **before** startup, because lifespan dependencies resolve when the app starts, and remove the override in `finally`.
- **Error paths:** a handler that returns `httpx.Response(500)`, and one that raises `httpx.ConnectTimeout("...", request=request)`.
- Sync tests can still use `with TestClient(app) as client:` (the `with` runs startup).
- If the project already uses `pytest-asyncio`, keep it and set `asyncio_default_fixture_loop_scope` in `pyproject.toml` (1.x warns when it's unset). Don't install both plugins.

The template `templates/test_api.py` does all of this with one `serve(upstream)` helper; it passes with `-W error` on the versions above.

## 5. Dos and don'ts

✅ **Do**
- ✅ Write routes and dependencies as `async def` and await every I/O call.
- ✅ Create one `httpx.AsyncClient` per upstream in a lifespan dependency, and share it.
- ✅ Open clients with `async with`, and set timeouts explicitly.
- ✅ Call `raise_for_status()` and handle `HTTPStatusError` and `RequestError` separately.
- ✅ Use `Annotated[..., Depends(...)]` and Pydantic models for requests and responses.
- ✅ Test with `httpx.AsyncClient` + `ASGITransport` + `LifespanManager`, and fake upstreams with `MockTransport`.
- ✅ Read base URLs, timeouts and tokens from the project's `Settings`.

❌ **Don't**
- ❌ Use `requests`, `urllib.request`, `aiohttp` or `http.client` for HTTP, in code or in tutorials.
- ❌ Call `httpx.Client` (sync), `time.sleep` or blocking I/O inside `async def`; it stalls every request on the event loop.
- ❌ Create an `AsyncClient` per request or per call; it throws away the connection pool.
- ❌ Use `@app.on_event("startup")`, or keep clients in module-level globals.
- ❌ Use `httpx.AsyncClient(app=app)`; the `app=` shortcut was removed in httpx 0.28. Use `transport=httpx.ASGITransport(app=app)`.
- ❌ Set `verify=False` or a string for `verify`, or leave timeouts off "for now".
- ❌ Hit real services in the default test run; mark such tests `live`.
- ❌ Mix `httpx` and `httpx2`, or `pytest-asyncio` and the AnyIO plugin, in one project.

## 6. Check before you finish

```bash
uv run ruff check . && uv run ruff format --check .
uv run ty check
uv run pytest -W error           # surfaces deprecation warnings from FastAPI, Starlette and httpx
uv run fastapi dev src/<pkg>/api.py   # then open /docs
```

## References

[FastAPI lifespan dependencies](https://fastapi.tiangolo.com/advanced/lifespan/), [testing lifespan dependencies](https://fastapi.tiangolo.com/advanced/testing-lifespan/), [async tests](https://fastapi.tiangolo.com/advanced/async-tests/), [FastAPI release notes](https://fastapi.tiangolo.com/release-notes/), [httpx async](https://www.python-httpx.org/async/), [httpx transports](https://www.python-httpx.org/advanced/transports/), [httpx changelog](https://github.com/encode/httpx/blob/master/CHANGELOG.md), [AnyIO pytest plugin](https://anyio.readthedocs.io/en/stable/testing.html), [asgi-lifespan](https://github.com/florimondmanca/asgi-lifespan)
