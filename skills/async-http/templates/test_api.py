"""Async tests for templates/api.py: httpx2.AsyncClient + ASGITransport, run by AnyIO's pytest plugin.

Copy to src/<pkg>/tests/test_api.py (tests live beside the code; see the pytest skill).
Checked with anyio 4.16.0, asgi-lifespan 2.1.0 and pytest 9.2.0.
"""

from collections.abc import AsyncGenerator, Callable
from contextlib import asynccontextmanager

import httpx2
import pytest
from asgi_lifespan import LifespanManager

from yourpkg.api import app, http_client

pytestmark = pytest.mark.anyio

Handler = Callable[[httpx2.Request], httpx2.Response]


@asynccontextmanager
async def serve(upstream: Handler) -> AsyncGenerator[httpx2.AsyncClient]:
    """Run the app with its upstream replaced by `upstream`, and yield a client for it."""

    async def fake_http_client() -> AsyncGenerator[httpx2.AsyncClient]:
        async with httpx2.AsyncClient(
            base_url="https://upstream.test", transport=httpx2.MockTransport(upstream)
        ) as client:
            yield client

    # Override before startup: lifespan dependencies are resolved when the app starts.
    app.dependency_overrides[http_client] = fake_http_client
    try:
        async with (
            LifespanManager(app) as manager,
            httpx2.AsyncClient(
                transport=httpx2.ASGITransport(app=manager.app),
                base_url="http://test",
            ) as client,
        ):
            yield client
    finally:
        app.dependency_overrides.pop(http_client, None)


def github_ok(request: httpx2.Request) -> httpx2.Response:
    assert request.url.path == "/repos/fastapi/fastapi/releases/latest"
    return httpx2.Response(200, json={"tag_name": "1.2.3"})


def github_down(request: httpx2.Request) -> httpx2.Response:
    return httpx2.Response(500)


def github_unreachable(request: httpx2.Request) -> httpx2.Response:
    raise httpx2.ConnectTimeout("timed out", request=request)


async def test_read_version_returns_latest_tag() -> None:
    async with serve(github_ok) as api:
        response = await api.get("/version")

    assert response.status_code == 200
    assert response.json() == {"tag_name": "1.2.3"}


@pytest.mark.parametrize(
    ("upstream", "expected_status"),
    [
        pytest.param(github_down, 502, id="upstream-500"),
        pytest.param(github_unreachable, 503, id="upstream-timeout"),
    ],
)
async def test_read_version_maps_upstream_failures(
    upstream: Handler, expected_status: int
) -> None:
    async with serve(upstream) as api:
        response = await api.get("/version")

    assert response.status_code == expected_status
