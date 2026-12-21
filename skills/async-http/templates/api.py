"""Async FastAPI app that calls an upstream API through one shared httpx2.AsyncClient.

Copy to src/<pkg>/api.py and rename yourpkg. Checked with fastapi 0.167.0, httpx2 2.18.1 and
pydantic-settings 2.16.4. It reads the upstream's base URL from the project's one Settings object
(python-project-setup), so add this field to Settings in src/<pkg>/settings.py:

    upstream_url: HttpUrl = Field(
        default=HttpUrl("https://api.github.com"),
        description="Base URL of the upstream API.",
    )
"""

from collections.abc import AsyncGenerator
from typing import Annotated

import httpx2
from fastapi import Depends, FastAPI, HTTPException, status
from pydantic import BaseModel

from yourpkg.settings import Settings

# Always set timeouts: 10 s overall, 5 s to connect. httpx2's default is 5 s for each.
UPSTREAM_TIMEOUT = httpx2.Timeout(10.0, connect=5.0)


def app_settings() -> Settings:
    # The one place the app builds its configuration: a lifespan dependency runs once at
    # startup and every request reuses the result. Tests replace it through
    # app.dependency_overrides[app_settings] with a Settings(...) built from arguments.
    return Settings()


AppSettings = Annotated[Settings, Depends(app_settings, scope="lifespan")]


async def http_client(settings: AppSettings) -> AsyncGenerator[httpx2.AsyncClient]:
    # Created once at startup, closed at shutdown; every request reuses its connection pool.
    async with httpx2.AsyncClient(
        base_url=str(settings.upstream_url), timeout=UPSTREAM_TIMEOUT
    ) as client:
        yield client


HttpClient = Annotated[httpx2.AsyncClient, Depends(http_client, scope="lifespan")]


class Release(BaseModel):
    tag_name: str


app = FastAPI()


@app.get("/version")
async def read_version(client: HttpClient) -> Release:
    try:
        response = await client.get("/repos/fastapi/fastapi/releases/latest")
        response.raise_for_status()
    except httpx2.HTTPStatusError as exc:
        raise HTTPException(
            status.HTTP_502_BAD_GATEWAY,
            f"Upstream returned {exc.response.status_code}",
        ) from exc
    except httpx2.RequestError as exc:  # timeouts, DNS and connection errors
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE, "Upstream unreachable"
        ) from exc
    return Release.model_validate(response.json())
